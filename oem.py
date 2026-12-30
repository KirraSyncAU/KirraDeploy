#!/usr/bin/env python3
"""KirraDeploy OEM Builder — core module (from KirraDisk 0.4.4 OEM Builder v1).

User brings/downloads their own official Windows ISO (never bundled or
redistributed), SHA-256 + edition select, drivers per model, autounattend,
debloat, locale/OOBE/privacy, background/lock screen, OEM branding, bundled
apps, build custom ISO with progress/log/checksum, then deploy that ISO via
PXE/KirraBoot from the Image Library. Linux preseed/cloud-init included.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""
import hashlib, json, os, re, shutil, socket, subprocess, threading, time
from pathlib import Path

try:
    import kirra_sources as _src
    import debloat as _debloat
    import customize as _customize
except Exception:  # pragma: no cover - modules ship together
    _src = _debloat = _customize = None

ROOT = _src.default_data_dir() if _src else Path(
    os.environ.get("KIRRADEPLOY_DATA", "/srv/kirra-apps/kirradeploy"))
DEMO = False
LOCK = threading.Lock()
JOBS = {}
VERSION = "0.5.9"

# ---------------------------------------------------------------- KirraOEM Builder
# Clean-room Windows OEM ISO customisation. The user supplies their own
# Windows ISO and drivers (or downloads them from official Microsoft /
# vendor routes); KirraDeploy never redistributes Microsoft media or drivers.
import struct as _struct
import urllib.request as _urlreq
import urllib.parse as _urlparse
import zipfile as _zipfile
import tarfile as _tarfile
import xml.etree.ElementTree as _ET
from xml.sax.saxutils import escape as _xml_escape

OEM_ROOT = Path(os.environ.get("KIRRADEPLOY_OEM_DIR", ROOT / "oem-data"))
# Browse roots: server/NAS folders on Linux, the user's own drives +
# network shares on the Windows OEMBuilder (portable or installed).
OEM_BROWSE_ROOTS = _src.browse_roots() if _src else [
    Path(p) for p in ("/srv", "/mnt", "/home", "/media")]
# Debloat tick-list (debloat.py): built-in apps/capabilities, privacy/AI,
# services, explorer. Legacy tuple view kept for older callers.
OEM_DEBLOAT = ({k: (v["label"], v["effect"], v["appx"], v["registry"])
                for k, v in _debloat.DEBLOAT.items()} if _debloat else {})
OEM_PROFILE_DEFAULTS = {
    "name": "My OEM build", "edition": "", "language": "en-AU", "locale": "en-AU",
    "timezone": "AUS Eastern Standard Time", "keyboard": "0c09:00000409",
    "computer_name": "", "must_change_first_login": True, "user_name": "", "oobe_hide_eula": True,
    "oobe_hide_online_account": True, "oobe_hide_wireless": False,
    "privacy_express": True, "hardware_bypass": False, "theme": "dark",
    "background": "", "lockscreen": "", "oem_manufacturer": "KirraSyncAU", "oem_model": "",
    "oem_support_url": "https://github.com/KirraSyncAU", "oem_support_email": "KirraSyncAU@gmail.com", "oem_support_phone": "", "oem_logo": "",
    "apps_folder": "", "driver_model": "",
    "debloat": _debloat.recommended() if _debloat else [],
    "customize": _customize.recommended() if _customize else [],
    "winget_apps": [], "product_key": "",
    "preinstall": None,  # pre-install checklist dict (preinstall.py), no secrets/hash
}
OEM_PROFILE_FIELDS = set(OEM_PROFILE_DEFAULTS)

def _oem_dir(*parts):
    p = OEM_ROOT.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p

def fmt_bytes(n):
    return _src.fmt_bytes(n) if _src else f"{n} B"

def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default

def save_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=2))

def audit(event, detail=""):
    try:
        OEM_ROOT.mkdir(parents=True, exist_ok=True)
        with open(OEM_ROOT / "audit.jsonl", "a") as f:
            f.write(json.dumps({"ts": int(time.time()), "event": event,
                                "detail": str(detail)[:300]}) + "\n")
    except Exception:
        pass

# --------------------------------------------------------------------- jobs
def _job_update(job, **kw):
    with LOCK:
        job.update(kw)
        job["updated"] = int(time.time())

def start_job(kind, label, fn):
    """Run fn(job) in a thread; UI polls job-status for %/stage/log."""
    import secrets as _secrets
    job = {"id": _secrets.token_hex(6), "kind": kind, "label": label,
           "status": "running", "pct": 0, "stage": "Starting",
           "message": "", "log": [], "cancel": False,
           "created": int(time.time())}
    with LOCK:
        JOBS[job["id"]] = job
    def _run():
        try:
            result = fn(job) or {}
            _job_update(job, status="done" if result.get("ok", True) else "failed",
                        pct=100, stage="Done", result=result,
                        message=result.get("message", ""))
        except Exception as e:
            _job_log(job, f"ERROR: {e}")
            _job_update(job, status="failed", stage="Failed",
                        message=str(e), result={"ok": False, "error": str(e)})
    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "job": job["id"], "kind": kind, "label": label,
            "message": f"{label} started — progress below."}

def job_status(job_id):
    with LOCK:
        job = JOBS.get(job_id)
        if not job:
            return {"ok": False, "error": "job not found"}
        out = {k: v for k, v in job.items() if k != "cancel"}
        out["log"] = list(job.get("log") or [])
        return {"ok": True, "job": out}

# -------------------------------------------------------------------- tools
_TOOL_INFO = {
    "7z": ("Extract your Windows ISO", "Windows: winget 7zip.7zip (Get-Tools) · Linux: apt install p7zip-full"),
    "xorriso": ("Rebuild bootable ISO (Linux/NAS)", "Linux: apt install xorriso"),
    "oscdimg": ("Rebuild bootable ISO (Windows ADK)", "Windows: install Windows ADK Deployment Tools (Microsoft download; Get-Tools tries winget Microsoft.WindowsADK) — never bundled by Kirra"),
    "wimlib-imagex": ("Inspect install.wim editions", "Linux: apt install wimlib · Windows: DISM covers this"),
    "dism": ("Windows image servicing / driver injection (admin)", "Built into Windows; DISM driver injection needs Administrator"),
    "rclone": ("Fetch/export ISOs to cloud/NAS remotes", "Windows: winget Rclone.Rclone (Get-Tools) · Linux: apt install rclone; then `rclone config`"),
}

def _find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    here = Path(__file__).resolve().parent
    for cand in (here / "tools" / (name + ".exe"), here / "tools" / name):
        if cand.exists():
            return str(cand)
    if name == "oscdimg" and os.name == "nt":
        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")):
            if base:
                cand = (Path(base) / "Windows Kits" / "10" / "Assessment and Deployment Kit"
                        / "Deployment Tools" / "amd64" / "Oscdimg" / "oscdimg.exe")
                if cand.exists():
                    return str(cand)
    if name == "7z" and os.name == "nt":
        for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
            if base and (Path(base) / "7-Zip" / "7z.exe").exists():
                return str(Path(base) / "7-Zip" / "7z.exe")
    return ""

def tool_status():
    """Honest tool check: what is present, what it is for, how to get it."""
    tools = {}
    for name, (purpose, install) in _TOOL_INFO.items():
        path = _find_tool(name)
        if name == "7z" and not path:
            path = _find_tool("7zz")
        tools[name] = {"present": bool(path), "path": path,
                       "purpose": purpose, "install": install}
    can_extract = tools["7z"]["present"]
    can_rebuild = tools["xorriso"]["present"] or tools["oscdimg"]["present"]
    return {"tools": tools,
            "can_extract": can_extract, "can_rebuild": can_rebuild,
            "can_build": can_extract and can_rebuild,
            "build_hint": ("Ready to build a bootable custom ISO." if can_extract and can_rebuild else
                           "Building needs an extractor (7-Zip) + an ISO rebuilder "
                           "(xorriso on Linux/NAS, oscdimg/ADK on Windows). "
                           "Missing tools are listed with install steps — "
                           "Kirra never bundles Microsoft ADK or a Windows ISO.")}

def _slug(text, fallback="item"):
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text or "").strip()).strip("-.")
    return s[:80] or fallback

def _under(path, roots):
    try:
        rp = Path(path).resolve()
    except Exception:
        return None
    for r in roots:
        try:
            rr = Path(r).resolve()
        except Exception:
            continue
        if rp == rr or rr in rp.parents:
            return rp
    return None

def oem_safe_path(path, must_exist=True):
    """Resolve a user path; refuse anything outside browse roots / OEM data."""
    if _src:
        return _src.safe_path(path, must_exist=must_exist,
                              extra_roots=[OEM_ROOT])
    if not path or "\x00" in str(path):
        return None
    rp = _under(path, OEM_BROWSE_ROOTS + [OEM_ROOT])
    if rp is None or (must_exist and not rp.exists()):
        return None
    return rp

def oem_browse(path=""):
    if _src:
        return _src.browse(path, extra_roots=[OEM_ROOT])
    return {"ok": False, "error": "browse unavailable"}

# ---- minimal ISO9660 (+Joliet) reader, stdlib only
def _iso_dir_records(f, extent, size, joliet):
    f.seek(extent * 2048)
    data = f.read(size)
    out, pos = [], 0
    while pos < len(data):
        rec_len = data[pos]
        if rec_len == 0:
            pos = ((pos // 2048) + 1) * 2048
            continue
        rec = data[pos:pos + rec_len]
        if len(rec) < 34:
            break
        ext = _struct.unpack_from("<I", rec, 2)[0]
        dsize = _struct.unpack_from("<I", rec, 10)[0]
        flags = rec[25]
        name_len = rec[32]
        raw = rec[33:33 + name_len]
        if raw == b"\x00":
            name = "."
        elif raw == b"\x01":
            name = ".."
        elif joliet:
            name = raw.decode("utf-16-be", "replace")
        else:
            name = raw.decode("ascii", "replace").split(";")[0]
        out.append({"name": name, "extent": ext, "size": dsize,
                    "dir": bool(flags & 2), "multi": bool(flags & 128)})
        pos += rec_len
    return out

def iso9660_list(path, max_entries=20000):
    """List files in an ISO9660/Joliet image. Returns (entries, volume_label)."""
    entries, label = [], ""
    with open(path, "rb") as f:
        root = None; joliet = False
        for sector in range(16, 32):
            f.seek(sector * 2048)
            vd = f.read(2048)
            if len(vd) < 2048 or vd[1:6] != b"CD001":
                break
            if vd[0] == 255:
                break
            if vd[0] == 1 and root is None:  # primary
                label = vd[40:72].decode("ascii", "replace").strip()
                rec = vd[156:190]
                root = (_struct.unpack_from("<I", rec, 2)[0],
                        _struct.unpack_from("<I", rec, 10)[0])
            if vd[0] == 2 and vd[88:91] in (b"%/@", b"%/C", b"%/E"):  # Joliet SVD
                rec = vd[156:190]
                root = (_struct.unpack_from("<I", rec, 2)[0],
                        _struct.unpack_from("<I", rec, 10)[0])
                joliet = True
        if root is None:
            raise ValueError("Not an ISO9660 image (no primary volume descriptor). "
                             "Windows ISOs are usually UDF+ISO9660; if this is a "
                             "valid ISO, install p7zip-full so 7z can read it.")
        stack = [("", root[0], root[1])]
        while stack and len(entries) < max_entries:
            prefix, extent, size = stack.pop()
            for rec in _iso_dir_records(f, extent, size, joliet):
                if rec["name"] in (".", ".."):
                    continue
                rel = f"{prefix}/{rec['name']}" if prefix else rec["name"]
                entries.append({"path": rel, "size": rec["size"], "dir": rec["dir"],
                                "extent": rec["extent"], "multi": rec["multi"]})
                if rec["dir"]:
                    stack.append((rel, rec["extent"], rec["size"]))
    return entries, label

def _wim_xml_info(f, extent, total_size):
    """Parse WIM/ESD header + XML metadata in place inside the ISO."""
    f.seek(extent * 2048)
    head = f.read(208)
    if len(head) < 120 or head[:8] != b"MSWIM\x00\x00\x00":
        return None
    image_count = _struct.unpack_from("<I", head, 44)[0]
    xml_size = int.from_bytes(head[72:79], "little")
    xml_offset = _struct.unpack_from("<Q", head, 80)[0]
    editions = []
    if 0 < xml_size < 16 * 1024 * 1024 and xml_offset + xml_size <= total_size:
        f.seek(extent * 2048 + xml_offset)
        xml = f.read(xml_size).decode("utf-16-le", "replace").lstrip("\ufeff")
        try:
            root = _ET.fromstring(xml)
            for img in root.iter("IMAGE"):
                def _t(tag):
                    el = img.find(tag)
                    return el.text.strip() if el is not None and el.text else ""
                editions.append({"index": img.get("INDEX", ""), "name": _t("DISPLAYNAME") or _t("NAME"),
                                 "description": _t("DISPLAYDESCRIPTION") or _t("DESCRIPTION"),
                                 "architecture": _t("WINDOWS/ARCH") if img.find("WINDOWS/ARCH") is not None else ""})
        except _ET.ParseError:
            pass
    return {"image_count": image_count, "editions": editions}

def oem_inspect(path):
    rp = oem_safe_path(path)
    if rp is None or not rp.is_file():
        return {"ok": False, "error": "ISO not found or outside allowed folders ("
                + (_src.roots_label() if _src else "/srv /mnt /home /media") + ")."}
    _ts = tool_status()
    info = {"ok": True, "path": str(rp), "name": rp.name,
            "size": fmt_bytes(rp.stat().st_size), "size_bytes": rp.stat().st_size,
            "tools": {t: v["present"] for t, v in _ts["tools"].items()},
            "tool_status": _ts,
            "files": [], "editions": [], "warnings": []}
    h = hashlib.sha256()
    with open(rp, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    info["sha256"] = h.hexdigest()
    try:
        entries, label = iso9660_list(rp)
    except (ValueError, OSError) as e:
        info["warnings"].append(str(e))
        entries, label = [], ""
    info["volume_label"] = label
    info["file_count"] = len(entries)
    lower = {e["path"].lower(): e for e in entries}
    for key in ("sources/install.wim", "sources/install.esd", "sources/boot.wim",
                "boot/etfsboot.com", "efi/microsoft/boot/efisys.bin", "setup.exe"):
        info["has_" + key.replace("/", "_").replace(".", "_")] = key in lower
    info["bootable_bios"] = info.get("has_boot_etfsboot_com", False)
    info["bootable_uefi"] = info.get("has_efi_microsoft_boot_efisys_bin", False)
    info["is_windows_iso"] = bool(lower.get("sources/install.wim")
                                  or lower.get("sources/install.esd"))
    info["files"] = [{"path": e["path"], "size": fmt_bytes(e["size"])}
                     for e in entries if not e["dir"]][:200]
    install = lower.get("sources/install.wim") or lower.get("sources/install.esd")
    if install:
        if install["multi"] or install["size"] >= 4 * 1024**3:
            info["warnings"].append("install image is large/multi-extent (normal for Windows). "
                                    "Edition list may need wimlib + 7z; building needs p7zip-full + xorriso.")
        try:
            with open(rp, "rb") as f:
                wim = _wim_xml_info(f, install["extent"], install["size"])
            if wim:
                info["editions"] = wim["editions"]
                info["image_count"] = wim["image_count"]
        except OSError as e:
            info["warnings"].append(f"Could not read install image metadata: {e}")
    elif entries:
        info["warnings"].append("No sources/install.wim or install.esd found — this may not be a Windows install ISO.")
    if not _ts["can_rebuild"]:
        info["warnings"].append("No ISO rebuilder found (xorriso on Linux/NAS, "
                                "oscdimg from Windows ADK on Windows) — inspect "
                                "works, building needs one. See tool list.")
    if not _ts["can_extract"]:
        info["warnings"].append("7-Zip is not installed — extracting a real "
                                "Windows ISO needs it (Get-Tools / winget "
                                "7zip.7zip / apt install p7zip-full).")
    info["message"] = (f"{rp.name}: {info['size']}, {len(entries)} entries, "
                       f"{len(info['editions'])} edition(s) found. SHA-256 {info['sha256'][:16]}…")
    return info

def oem_validate_profile(profile):
    if not isinstance(profile, dict):
        return None, "Profile must be a JSON object."
    p = dict(OEM_PROFILE_DEFAULTS)
    for k, v in profile.items():
        if k in OEM_PROFILE_FIELDS:
            p[k] = v
    if "password" in profile or "user_password" in profile:
        return None, "Passwords are never stored in a profile — enter the account password at build time only."
    p["name"] = str(p["name"]).strip()[:80] or "My OEM build"
    for k in ("edition", "language", "locale", "timezone", "keyboard", "computer_name",
              "user_name", "oem_manufacturer", "oem_model", "oem_support_url", "oem_support_email",
              "oem_support_phone", "product_key"):
        p[k] = str(p[k] or "").strip()[:200]
    if p["computer_name"] and not re.fullmatch(r"[A-Za-z0-9-]{1,15}", p["computer_name"]):
        return None, "Computer name: letters, numbers and hyphens only, max 15 characters."
    if p["user_name"] and not re.fullmatch(r"[^/\\\[\]:;|=,+*?<>@\"]{1,20}", p["user_name"]):
        return None, "User account name contains characters Windows does not allow."
    if p["product_key"] and not re.fullmatch(r"[A-Za-z0-9]{5}(-[A-Za-z0-9]{5}){4}", p["product_key"]):
        return None, "Product key must look like XXXXX-XXXXX-XXXXX-XXXXX-XXXXX (your own key; leave blank to enter it during setup)."
    if p["theme"] not in ("dark", "light", ""):
        return None, "Theme must be dark or light."
    if _debloat:
        p["debloat"], _err = _debloat.validate(p["debloat"])
        if _err:
            return None, _err
    elif not isinstance(p["debloat"], list):
        return None, "Unknown debloat option selected."
    if _customize:
        p["customize"], _err = _customize.validate(p.get("customize"))
        if _err:
            return None, _err
    if not isinstance(p.get("winget_apps"), list) or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,80}", str(a))
            for a in p.get("winget_apps") or []):
        return None, "WinGet app ids must look like Publisher.App."
    p["winget_apps"] = list(dict.fromkeys(p.get("winget_apps") or []))
    for k in ("oobe_hide_eula", "oobe_hide_online_account", "oobe_hide_wireless",
              "privacy_express", "hardware_bypass", "must_change_first_login"):
        p[k] = bool(p[k])
    for k in ("background", "lockscreen", "oem_logo", "apps_folder"):
        p[k] = str(p[k] or "").strip()
        if p[k] and oem_safe_path(p[k]) is None:
            return None, f"{k.replace('_', ' ').title()} path is outside allowed folders or does not exist."
    p["driver_model"] = _slug(p["driver_model"], "") if p["driver_model"] else ""
    if p.get("preinstall") is not None:
        if not isinstance(p["preinstall"], dict):
            return None, "Pre-install checklist must be an object."
        try:
            import preinstall as _pre
            p["preinstall"] = _pre.build_checklist(p["preinstall"])
            if not p["computer_name"]:
                p["computer_name"] = p["preinstall"]["computer_name"]
        except Exception as e:
            return None, f"Pre-install checklist invalid: {e}"
    return p, None

def oem_profiles():
    out = []
    d = _oem_dir("profiles")
    for f in sorted(d.glob("*.json")):
        prof = load_json(f, {})
        out.append({"file": f.name, "name": prof.get("name", f.stem)})
    return out

def oem_profile_action(form):
    action = form.get("action", "")
    d = _oem_dir("profiles")
    if action in ("profile-save", "profile-import"):
        try:
            raw = json.loads(form.get("profile", "{}"))
        except ValueError:
            return {"ok": False, "error": "Profile JSON is not valid JSON."}
        prof, err = oem_validate_profile(raw)
        if err:
            return {"ok": False, "error": err}
        fname = _slug(prof["name"], "profile") + ".json"
        save_json(d / fname, prof)
        audit("oem.profile-save", fname)
        return {"ok": True, "message": f"Profile saved: {prof['name']} (no password stored).",
                "file": fname, "profile": prof}
    fname = _slug(form.get("file", ""), "")
    target = d / fname if fname.endswith(".json") else None
    if target is None or not target.exists():
        return {"ok": False, "error": "Profile not found."}
    if action == "profile-load" or action == "profile-export":
        return {"ok": True, "profile": load_json(target, {}),
                "message": f"Profile loaded: {fname}"}
    if action == "profile-delete":
        target.unlink()
        return {"ok": True, "message": f"Profile deleted: {fname}"}
    return {"ok": False, "error": "unknown profile action"}

def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"

def oem_first_logon_script(p):
    lines = ["# KirraOEM first-logon customisation — generated by KirraDeploy.",
             "# Concept: Rasel Mahmud (KirraSyncAU). Runs once as SYSTEM via SetupComplete.",
             "$ErrorActionPreference = 'Continue'",
             "New-Item -ItemType Directory -Force -Path 'C:\\KirraOEM\\logs' | Out-Null",
             "Start-Transcript -Path 'C:\\KirraOEM\\logs\\first-logon.log' -Append | Out-Null"]
    if p["background"]:
        lines += [r"$bg = 'C:\Windows\Web\Wallpaper\KirraOEM\background.jpg'",
                  r"if (Test-Path $bg) { Set-ItemProperty 'HKCU:\Control Panel\Desktop' -Name Wallpaper -Value $bg; "
                  r"Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP' -Name DesktopImagePath -Value $bg -ErrorAction SilentlyContinue }"]
    if p["lockscreen"]:
        lines += [r"$ls = 'C:\Windows\Web\Screen\KirraOEM-lockscreen.jpg'",
                  r"if (Test-Path $ls) { New-Item -Force 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP' | Out-Null; "
                  r"Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP' -Name LockScreenImagePath -Value $ls; "
                  r"Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP' -Name LockScreenImageStatus -Value 1 }"]
    if p["theme"] in ("dark", "light"):
        val = 0 if p["theme"] == "dark" else 1
        lines.append(rf"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name AppsUseLightTheme -Value {val}; "
                     rf"Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name SystemUsesLightTheme -Value {val}")
    oem = [("Manufacturer", p["oem_manufacturer"]), ("Model", p["oem_model"]),
           ("SupportURL", p["oem_support_url"]), ("SupportPhone", p["oem_support_phone"])]
    if any(v for _k, v in oem) or p["oem_logo"]:
        lines.append(r"New-Item -Force 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\OEMInformation' | Out-Null")
        for k, v in oem:
            if v:
                lines.append(rf"Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\OEMInformation' -Name {k} -Value {_ps_quote(v)}")
        if p["oem_logo"]:
            lines.append(r"Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\OEMInformation' -Name Logo -Value 'C:\Windows\System32\oem-logo.bmp'")
    if _debloat:
        lines += _debloat.first_boot_lines(p.get("debloat"))
    if _customize:
        lines += _customize.first_boot_lines(p.get("customize"))
    for _app in p.get("winget_apps") or []:
        lines.append(f"# WinGet app {_app}")
        lines.append("winget install -e --id " + _app +
                     " --accept-source-agreements --accept-package-agreements "
                     "--silent | Out-File -Append 'C:\\KirraOEM\\logs\\winget.log'")
    lines += [r"# Drivers supplied with this build (vendor packs you downloaded / provided)",
              r"if (Test-Path 'C:\KirraOEM\Drivers') { pnputil /add-driver 'C:\KirraOEM\Drivers\*.inf' /subdirs /install | Out-File 'C:\KirraOEM\logs\drivers.log' }",
              r"# Bundled apps you supplied (offline installers)",
              r"if (Test-Path 'C:\KirraOEM\Apps') { Get-ChildItem 'C:\KirraOEM\Apps' -File | ForEach-Object { "
              r"if ($_.Extension -eq '.msi') { Start-Process msiexec.exe -ArgumentList '/i', $_.FullName, '/quiet', '/norestart' -Wait } "
              r"elseif ($_.Extension -eq '.exe') { Start-Process $_.FullName -ArgumentList '/S' -Wait } } }",
              "Stop-Transcript | Out-Null"]
    script = "\r\n".join(lines) + "\r\n"
    if p.get("preinstall"):
        try:
            import preinstall as _pre
            script += "\r\n" + _pre.first_boot_script(p["preinstall"])
        except Exception:
            pass
    return script

def oem_autounattend(p, password=""):
    e = _xml_escape
    lang, locale, kb = e(p["language"] or "en-AU"), e(p["locale"] or "en-AU"), e(p["keyboard"] or "0c09:00000409")
    parts = ['<?xml version="1.0" encoding="utf-8"?>',
             '<unattend xmlns="urn:schemas-microsoft-com:unattend" '
             'xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">']
    # windowsPE
    parts.append('<settings pass="windowsPE">')
    parts.append(f'''<component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
<InputLocale>{kb}</InputLocale><SystemLocale>{locale}</SystemLocale><UILanguage>{lang}</UILanguage><UserLocale>{locale}</UserLocale></component>''')
    image = f'<InstallFrom><MetaData wcm:action="add"><Key>/IMAGE/NAME</Key><Value>{e(p["edition"])}</Value></MetaData></InstallFrom>' if p["edition"] else ""
    key = f'<ProductKey><Key>{e(p["product_key"])}</Key><WillShowUI>OnError</WillShowUI></ProductKey>' if p["product_key"] else "<ProductKey><WillShowUI>OnError</WillShowUI></ProductKey>"
    parts.append(f'''<component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
<ImageInstall><OSImage>{image}<InstallToAvailablePartition>false</InstallToAvailablePartition></OSImage></ImageInstall>
<UserData><AcceptEula>{str(p["oobe_hide_eula"]).lower()}</AcceptEula>{key}</UserData></component>''')
    if p["hardware_bypass"]:
        parts.append('''<component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
<RunSynchronous>
<RunSynchronousCommand wcm:action="add"><Order>1</Order><Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassTPMCheck /t REG_DWORD /d 1 /f</Path></RunSynchronousCommand>
<RunSynchronousCommand wcm:action="add"><Order>2</Order><Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassSecureBootCheck /t REG_DWORD /d 1 /f</Path></RunSynchronousCommand>
<RunSynchronousCommand wcm:action="add"><Order>3</Order><Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassRAMCheck /t REG_DWORD /d 1 /f</Path></RunSynchronousCommand>
</RunSynchronous></component>''')
    parts.append('</settings>')
    # specialize
    spec = []
    if p["computer_name"]:
        spec.append(f"<ComputerName>{e(p['computer_name'])}</ComputerName>")
    spec.append(f"<TimeZone>{e(p['timezone'] or 'AUS Eastern Standard Time')}</TimeZone>")
    oem = "".join(f"<{k}>{e(v)}</{k}>" for k, v in
                  (("Manufacturer", p["oem_manufacturer"]), ("Model", p["oem_model"]),
                   ("SupportURL", p["oem_support_url"]), ("SupportPhone", p["oem_support_phone"])) if v)
    if oem:
        spec.append(f"<OEMInformation>{oem}</OEMInformation>")
    parts.append('<settings pass="specialize">'
                 '<component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" '
                 'publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">'
                 + "".join(spec) + '</component></settings>')
    # oobeSystem
    oobe = [f"<HideEULAPage>{str(p['oobe_hide_eula']).lower()}</HideEULAPage>",
            f"<HideOnlineAccountScreens>{str(p['oobe_hide_online_account']).lower()}</HideOnlineAccountScreens>",
            f"<HideWirelessSetupInOOBE>{str(p['oobe_hide_wireless']).lower()}</HideWirelessSetupInOOBE>",
            f"<ProtectYourPC>{1 if p['privacy_express'] else 3}</ProtectYourPC>"]
    accounts = ""
    if p["user_name"]:
        pw = f"<Password><Value>{e(password)}</Value><PlainText>true</PlainText></Password>" if password else ""
        accounts = (f'<UserAccounts><LocalAccounts><LocalAccount wcm:action="add">'
                    f"<Name>{e(p['user_name'])}</Name><DisplayName>{e(p['user_name'])}</DisplayName>"
                    f"<Group>Administrators</Group>{pw}</LocalAccount></LocalAccounts></UserAccounts>")
    parts.append('<settings pass="oobeSystem">'
                 '<component name="Microsoft-Windows-International-Core" processorArchitecture="amd64" '
                 'publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">'
                 f"<InputLocale>{kb}</InputLocale><SystemLocale>{locale}</SystemLocale>"
                 f"<UILanguage>{lang}</UILanguage><UserLocale>{locale}</UserLocale></component>"
                 '<component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" '
                 'publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">'
                 f"<OOBE>{''.join(oobe)}</OOBE>{accounts}" +
                 (f"<FirstLogonCommands><SynchronousCommand wcm:action=\"add\"><Order>1</Order><CommandLine>net user \"{e(p['user_name'])}\" /logonpasswordchg:yes</CommandLine><Description>Local admin must change temporary password at first login</Description></SynchronousCommand></FirstLogonCommands>" if p["user_name"] and p.get("must_change_first_login", True) else "") +
                 "<FirstLogonCommands><SynchronousCommand wcm:action=\"add\"><Order>2</Order>"
                 "<CommandLine>powershell -ExecutionPolicy Bypass -File C:\\Windows\\Setup\\Scripts\\KirraOEM-FirstLogon.ps1</CommandLine>"
                 "<Description>KirraOEM customisation</Description></SynchronousCommand></FirstLogonCommands>"
                 '</component></settings>')
    parts.append('</unattend>')
    xml = "\n".join(parts)
    _ET.fromstring(xml)  # must be well-formed or raise
    return xml

def _safe_extract_archive(archive, dest):
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
    dest_r = dest.resolve()
    count = 0
    if _zipfile.is_zipfile(archive):
        with _zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                target = (dest / member.filename).resolve()
                if dest_r != target and dest_r not in target.parents:
                    raise ValueError(f"Archive contains unsafe path: {member.filename}")
                z.extract(member, dest); count += 1
    elif _tarfile.is_tarfile(archive):
        with _tarfile.open(archive) as t:
            for member in t.getmembers():
                target = (dest / member.name).resolve()
                if dest_r != target and dest_r not in target.parents:
                    raise ValueError(f"Archive contains unsafe path: {member.name}")
            t.extractall(dest); count = len(t.getmembers())
    else:
        raise ValueError("Archive must be .zip or .tar/.tar.gz (vendor .exe driver packs: extract on Windows first, then import the folder).")
    return count

def oem_driver_library():
    out = []
    base = _oem_dir("drivers")
    for model_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        for ver_dir in sorted(p for p in model_dir.iterdir() if p.is_dir()):
            meta = load_json(ver_dir / "kirra-driver.json", {})
            infs = sum(1 for _ in ver_dir.rglob("*.inf"))
            out.append({"model": model_dir.name, "version": ver_dir.name,
                        "inf_count": infs, "source": meta.get("source", ""),
                        "added": meta.get("added", ""), "path": str(ver_dir)})
    return out

def _driver_dest(model, version):
    return _oem_dir("drivers") / _slug(model, "model") / _slug(version, time.strftime("%Y-%m-%d"))

def oem_driver_import(model, version, source_path):
    src = oem_safe_path(source_path)
    if src is None:
        return {"ok": False, "error": "Driver source not found or outside allowed folders."}
    if not str(model).strip():
        return {"ok": False, "error": "Enter the computer model first (e.g. the model name on the label)."}
    dest = _driver_dest(model, version)
    if dest.exists() and any(dest.iterdir()):
        return {"ok": False, "error": f"Driver library already has {_slug(model)} / {dest.name}. Use a new version label."}
    dest.mkdir(parents=True, exist_ok=True)
    try:
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        elif src.suffix.lower() in (".zip", ".tar", ".gz", ".tgz"):
            _safe_extract_archive(src, dest)
        else:
            shutil.copy2(src, dest / src.name)
    except (ValueError, OSError) as e:
        return {"ok": False, "error": str(e)}
    infs = sum(1 for _ in dest.rglob("*.inf"))
    save_json(dest / "kirra-driver.json",
              {"model": model, "version": dest.name, "source": str(src),
               "added": time.strftime("%Y-%m-%d %H:%M")})
    audit("oem.driver-import", f"{model} {dest.name} inf={infs}")
    warn = "" if infs else " No .inf files found — check this is an extracted driver pack, not an installer .exe."
    return {"ok": True, "message": f"Drivers imported for {model} ({dest.name}): {infs} .inf file(s).{warn}",
            "path": str(dest), "inf_count": infs}

def _check_public_https(url):
    u = _urlparse.urlparse(url)
    if u.scheme != "https" or not u.hostname:
        return "Only https:// download links are accepted. Paste the official Microsoft/vendor direct link."
    try:
        infos = socket.getaddrinfo(u.hostname, 443)
    except OSError:
        return f"Cannot resolve {u.hostname} — check the link and internet connection."
    import ipaddress
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return "That link points to a private/local address — refused. Use the official public download link."
    return None

def _download_job(job, url, dest):
    err = _check_public_https(url)
    if err:
        raise ValueError(err)
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    req = _urlreq.Request(url, headers={"User-Agent": "KirraDeploy-OEM/0.5.0"})
    h, done = hashlib.sha256(), 0
    with _urlreq.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        if _urlparse.urlparse(resp.geturl()).scheme != "https":
            raise ValueError("Download redirected away from HTTPS — refused.")
        total = int(resp.headers.get("Content-Length") or 0)
        while True:
            if job.get("cancel"):
                out.close(); dest.unlink(missing_ok=True)
                return {"ok": False, "message": "Download cancelled."}
            chunk = resp.read(1024 * 512)
            if not chunk:
                break
            out.write(chunk); h.update(chunk); done += len(chunk)
            _job_update(job, done_bytes=done, total_bytes=total,
                        pct=int(done * 100 / total) if total else 0,
                        stage="Downloading", message=f"{fmt_bytes(done)} downloaded")
    return {"ok": True, "path": str(dest), "sha256": h.hexdigest(),
            "message": f"Downloaded {dest.name} ({fmt_bytes(done)}). SHA-256 {h.hexdigest()[:16]}…"}

def oem_download_action(form):
    url = form.get("url", "").strip()
    kind = form.get("kind", "iso")
    name = _slug(form.get("name", "") or Path(_urlparse.urlparse(url).path).name, "download.iso")
    if kind == "iso" and not name.lower().endswith(".iso"):
        name += ".iso"
    dest = _oem_dir("downloads") / name
    if dest.exists():
        return {"ok": False, "error": f"{name} already exists in the download library. Rename it or delete the old one."}
    if DEMO:
        return {"ok": True, "message": "DEMO simulated download (nothing fetched). On a real install this downloads with progress + SHA-256."}
    def fn(job):
        return _download_job(job, url, dest)
    return start_job("oem-download", f"Download {name}", fn)

def oem_driver_download_action(form):
    model, version, url = form.get("model", ""), form.get("version", ""), form.get("url", "").strip()
    if not model.strip():
        return {"ok": False, "error": "Enter the computer model first."}
    if DEMO:
        return {"ok": True, "message": "DEMO simulated driver-pack download."}
    dest = _driver_dest(model, version)
    if dest.exists() and any(dest.iterdir()):
        return {"ok": False, "error": "That model/version already exists in the driver library."}
    archive = _oem_dir("downloads") / (_slug(model) + "-" + _slug(version, "drivers") + ".zip")
    def fn(job):
        r = _download_job(job, url, archive)
        if not r.get("ok"):
            return r
        _job_update(job, stage="Extracting drivers", pct=95)
        dest.mkdir(parents=True, exist_ok=True)
        _safe_extract_archive(archive, dest)
        infs = sum(1 for _ in dest.rglob("*.inf"))
        save_json(dest / "kirra-driver.json",
                  {"model": model, "version": dest.name, "source": url,
                   "added": time.strftime("%Y-%m-%d %H:%M")})
        return {"ok": True, "message": f"Driver pack for {model} downloaded and extracted: {infs} .inf file(s)."}
    return start_job("oem-driver-download", f"Driver pack {model}", fn)

def _job_log(job, text):
    with LOCK:
        job.setdefault("log", []).append(text)
        job["log"] = job["log"][-200:]

def _extract_iso(job, iso, dest):
    seven = _find_tool("7z") or _find_tool("7zz")
    dest.mkdir(parents=True, exist_ok=True)
    if seven:
        _job_log(job, f"Extracting with {seven} …")
        proc = subprocess.Popen([seven, "x", "-y", f"-o{dest}", str(iso)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            if job.get("cancel"):
                proc.terminate(); raise ValueError("Build cancelled.")
            if line.strip():
                _job_log(job, line.strip()[:200])
        if proc.wait() != 0:
            raise ValueError("7z could not extract this ISO. Check the file is a complete Windows ISO.")
        return "7z"
    _job_log(job, "7z not installed — using built-in ISO9660 reader (small ISOs only).")
    entries, _label = iso9660_list(iso)
    total = sum(e["size"] for e in entries if not e["dir"]) or 1
    done = 0
    with open(iso, "rb") as f:
        for e in entries:
            if job.get("cancel"):
                raise ValueError("Build cancelled.")
            if e["dir"]:
                (dest / e["path"]).mkdir(parents=True, exist_ok=True)
                continue
            if e["multi"] or e["size"] >= 4 * 1024**3:
                raise ValueError("This ISO has large/multi-extent files (normal for Windows). "
                                 "Install p7zip-full (the KirraDeploy installer adds it), then build again.")
            target = dest / e["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            f.seek(e["extent"] * 2048)
            remaining = e["size"]
            with open(target, "wb") as out:
                while remaining:
                    chunk = f.read(min(1024 * 512, remaining))
                    if not chunk:
                        break
                    out.write(chunk); remaining -= len(chunk)
            done += e["size"]
            _job_update(job, pct=5 + int(done * 35 / total), stage="Extracting ISO")
    return "iso9660"


def build_plan(iso_path, profile):
    """Pure preflight plan shown before building: stages, injections,
    debloat/customise counts, honest tool state, refusals. No writes."""
    prof, err = oem_validate_profile(profile or {})
    if err:
        return {"ok": False, "error": err}
    iso = oem_safe_path(iso_path or "")
    if iso is None or not iso.is_file():
        return {"ok": False, "error": "Choose your own official Windows ISO "
                "first (Browse server/NAS, This computer upload, network "
                "share, rclone/cloud, or official download link). "
                "A Windows ISO is never bundled."}
    ts = tool_status()
    deb = _debloat.summary(prof["debloat"]) if _debloat else {"count": 0, "line": ""}
    cus = _customize.summary(prof["customize"]) if _customize else {"count": 0, "line": ""}
    injections = ["autounattend.xml (edition/locale/accounts/OOBE/name/branding)",
                  "sources/$OEM$ first-logon script (debloat + customise + drivers + apps)"]
    if prof["background"]:
        injections.append("Desktop wallpaper (Customize → Wallpaper-Lock-Logon)")
    if prof["lockscreen"]:
        injections.append("Lock/logon screen image (Customize → Wallpaper-Lock-Logon)")
    if prof["oem_logo"] or prof["oem_manufacturer"]:
        injections.append("OEM branding (manufacturer/model/support/logo)")
    if prof["driver_model"]:
        injections.append(f"Driver pack for {prof['driver_model']} "
                          "(first-logon pnputil; boot-WIM DISM injection "
                          "only where DISM + admin are available)")
    if prof["apps_folder"]:
        injections.append("Bundled offline apps folder")
    if prof["winget_apps"]:
        injections.append(f"WinGet apps at first logon: {', '.join(prof['winget_apps'])}")
    if prof.get("preinstall"):
        injections.append("Pre-Install checklist (name/agent/Intune/apps/debloat)")
    warnings = list(deb.get("warnings") or []) + list(cus.get("warnings") or [])
    if not ts["can_build"]:
        warnings.append(ts["build_hint"])
    return {"ok": True, "iso": str(iso), "iso_name": iso.name,
            "iso_size": fmt_bytes(iso.stat().st_size),
            "profile": prof["name"], "edition": prof["edition"],
            "debloat": deb, "customize": cus, "injections": injections,
            "tools": ts, "can_build": ts["can_build"], "warnings": warnings,
            "stages": ["Inspect ISO (SHA-256 + editions)", "Extract ISO",
                       "Inject autounattend / debloat / customise / drivers / apps / branding",
                       "Rebuild bootable ISO (BIOS + UEFI boot images kept)",
                       "SHA-256 checksum", "Export (server / This computer / network / rclone)"],
            "never_bundled": "Your ISO stays yours — Kirra never bundles or "
                             "redistributes Windows media, drivers or ADK."}

def _rebuild_iso(job, src, out_path, label):
    """Rebuild bootable ISO with xorriso (Linux) or oscdimg (Windows ADK).
    Keeps BIOS (etfsboot.com) + UEFI (efisys.bin) El Torito boot images."""
    def _find(rel):
        cur = src
        for part in rel.split("/"):
            if not cur.is_dir():
                return None
            nxt = next((c for c in cur.iterdir()
                        if c.name.lower() == part.lower()), None)
            if nxt is None:
                return None
            cur = nxt
        return cur
    bios_f = _find("boot/etfsboot.com")
    uefi_f = _find("efi/microsoft/boot/efisys.bin")
    if not bios_f and not uefi_f:
        _job_log(job, "WARNING: no BIOS/UEFI boot image in source ISO — "
                      "output may not boot. Check this is a Windows install ISO.")
    xorriso, oscdimg = _find_tool("xorriso"), _find_tool("oscdimg")
    if xorriso:
        cmd = [xorriso, "-as", "mkisofs", "-iso-level", "3", "-J",
               "-joliet-long", "-V", label, "-o", str(out_path)]
        if bios_f:
            cmd += ["-b", str(bios_f.relative_to(src)), "-no-emul-boot",
                    "-boot-load-size", "8"]
        if uefi_f:
            if bios_f:
                cmd += ["-eltorito-alt-boot"]
            cmd += ["-e", str(uefi_f.relative_to(src)), "-no-emul-boot"]
        cmd.append(str(src))
        tool = "xorriso"
    elif oscdimg:
        boot = []
        if bios_f and uefi_f:
            boot = [f"-bootdata:2#p0,e,b{bios_f}#pEF,e,b{uefi_f}"]
        elif uefi_f:
            boot = [f"-bootdata:1#pEF,e,b{uefi_f}"]
        elif bios_f:
            boot = [f"-bootdata:1#p0,e,b{bios_f}"]
        cmd = [oscdimg, "-m", "-o", "-u2", "-udfver102", f"-l{label}"] + boot + [str(src), str(out_path)]
        tool = "oscdimg (Windows ADK)"
    else:
        raise ValueError("No ISO rebuilder found. Linux/NAS: install xorriso. "
                         "Windows: install Windows ADK Deployment Tools "
                         "(oscdimg) — Get-Tools tries winget "
                         "Microsoft.WindowsADK. Kirra never bundles ADK.")
    _job_log(job, f"Rebuilding bootable ISO with {tool} …")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    for line in proc.stdout:
        if job.get("cancel"):
            proc.terminate(); out_path.unlink(missing_ok=True)
            raise ValueError("Build cancelled.")
        if line.strip():
            _job_log(job, line.strip()[:200])
    if proc.wait() != 0 or not out_path.exists():
        raise ValueError(f"{tool} failed to rebuild the ISO — see the job log.")
    return tool

def oem_build_action(form):
    try:
        raw = json.loads(form.get("profile", "{}"))
    except ValueError:
        return {"ok": False, "error": "Profile data is not valid JSON."}
    p, err = oem_validate_profile(raw)
    if err:
        return {"ok": False, "error": err}
    if DEMO:
        if not form.get("iso", "").strip():
            return {"ok": False, "error": "Choose a Windows ISO first (browse, upload, or download)."}
        return {"ok": True, "message": "DEMO simulated OEM build (nothing written). On a real install: extract \u2192 inject autounattend/$OEM$/drivers/apps \u2192 xorriso bootable ISO + SHA-256."}
    iso = oem_safe_path(form.get("iso", ""))
    if iso is None or not iso.is_file():
        return {"ok": False, "error": "Choose a Windows ISO first (browse, upload, or download)."}
    password = form.get("password", "")
    if password and password != form.get("password_confirm", password):
        return {"ok": False, "error": "Local admin password and confirm do not match"}
    if password and len(password) < 8:
        return {"ok": False, "error": "Local admin password needs 8+ characters"}
    out_name = _slug(form.get("output_name", "") or (iso.stem + "-KirraOEM"), "KirraOEM") + ".iso"
    out_path = _oem_dir("output") / out_name
    if out_path.resolve() == iso.resolve():
        return {"ok": False, "error": "Output would overwrite the source ISO — refused. Choose a different output name."}
    if out_path.exists() and form.get("overwrite") != "1":
        return {"ok": False, "error": f"{out_name} already exists. Tick overwrite or choose a new name."}
    def fn(job):
        _ts = tool_status()
        if not _ts["can_rebuild"]:
            raise ValueError(_ts["build_hint"])
        _job_log(job, build_plan(str(iso), p).get("debloat", {}).get("line", ""))
        _job_log(job, build_plan(str(iso), p).get("customize", {}).get("line", ""))
        work = _oem_dir("work") / job["id"]
        src = work / "iso"
        try:
            _job_update(job, stage="Extracting ISO", pct=5)
            _extract_iso(job, iso, src)
            _job_update(job, stage="Injecting customisation", pct=45)
            (src / "autounattend.xml").write_text(oem_autounattend(p, password))
            scripts = src / "sources" / "$OEM$" / "$$" / "Setup" / "Scripts"
            scripts.mkdir(parents=True, exist_ok=True)
            (scripts / "KirraOEM-FirstLogon.ps1").write_text(oem_first_logon_script(p))
            _must = (f'net user "{p["user_name"]}" /logonpasswordchg:yes\r\n'
                     if p["user_name"] and p.get("must_change_first_login", True) else "")
            (scripts / "SetupComplete.cmd").write_text(
                "@echo off\r\n" + _must + "powershell -ExecutionPolicy Bypass -File "
                "C:\\Windows\\Setup\\Scripts\\KirraOEM-FirstLogon.ps1\r\n")
            def _copy_image(field, dest_rel):
                if p[field]:
                    sp = oem_safe_path(p[field])
                    if sp and sp.is_file():
                        d = src / dest_rel; d.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(sp, d)
            _copy_image("background", "sources/$OEM$/$$/Web/Wallpaper/KirraOEM/background.jpg")
            _copy_image("lockscreen", "sources/$OEM$/$$/Web/Screen/KirraOEM-lockscreen.jpg")
            if p["oem_logo"]:
                sp=oem_safe_path(p["oem_logo"])
                if sp and sp.is_file():
                    d=src/"sources/$OEM$/$$/System32"; d.mkdir(parents=True,exist_ok=True)
                    try:
                        import preinstall_images as _pi
                        (d/"oem-logo.bmp").write_bytes(_pi.process_oem_logo(sp.read_bytes(),sp.name)["bmp"])
                    except Exception:
                        shutil.copy2(sp,d/"oem-logo.bmp")
            if p["driver_model"]:
                lib = _oem_dir("drivers") / p["driver_model"]
                versions = sorted((d for d in lib.iterdir() if d.is_dir()), reverse=True) if lib.exists() else []
                if not versions:
                    raise ValueError(f"No drivers in the library for model {p['driver_model']}. Import a driver pack first, or clear the driver model.")
                dst = src / "sources" / "$OEM$" / "$1" / "KirraOEM" / "Drivers"
                shutil.copytree(versions[0], dst, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("kirra-driver.json"))
                _job_log(job, f"Drivers injected from {p['driver_model']}/{versions[0].name} "
                              "(installed at first logon via pnputil; boot-image WIM driver injection is not done in v1).")
            if p["apps_folder"]:
                sp = oem_safe_path(p["apps_folder"])
                if sp and sp.is_dir():
                    shutil.copytree(sp, src / "sources" / "$OEM$" / "$1" / "KirraOEM" / "Apps",
                                    dirs_exist_ok=True)
            _job_update(job, stage="Rebuilding bootable ISO", pct=60)
            label = _slug(p["name"], "KirraOEM")[:32]
            _rebuild_iso(job, src, out_path, label)
            _job_update(job, stage="Checksum", pct=95)
            h = hashlib.sha256()
            with open(out_path, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            save_json(str(out_path) + ".json",
                      {"profile": p["name"], "source_iso": iso.name,
                       "sha256": h.hexdigest(), "built": time.strftime("%Y-%m-%d %H:%M"),
                       "password_in_iso": bool(password)})
            audit("oem.build", f"{out_name} sha256={h.hexdigest()[:16]}")
            note = " NOTE: the account password is inside autounattend.xml in this ISO — keep the ISO private." if password else ""
            return {"ok": True, "path": str(out_path), "sha256": h.hexdigest(),
                    "message": f"OEM ISO built: {out_name} ({fmt_bytes(out_path.stat().st_size)}). "
                               f"SHA-256 {h.hexdigest()[:16]}… Test-boot it in a VM before using it on a real PC.{note}"}
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return start_job("oem-build", f"OEM build {out_name}", fn)

def oem_outputs():
    out = []
    for f in sorted(_oem_dir("output").glob("*.iso")):
        meta = load_json(str(f) + ".json", {})
        out.append({"name": f.name, "path": str(f),
                    "size": fmt_bytes(f.stat().st_size),
                    "sha256": meta.get("sha256", ""), "built": meta.get("built", ""),
                    "profile": meta.get("profile", "")})
    return out

def oem_overview():
    ts = tool_status()
    return {"ok": True, "version": VERSION, "demo": DEMO,
            "tools": {t: v["present"] for t, v in ts["tools"].items()},
            "tool_status": ts,
            "debloat": ([{"key": k, "label": v["label"], "effect": v["effect"]}
                         for k, v in _debloat.DEBLOAT.items()] if _debloat else []),
            "debloat_catalogue": _debloat.catalogue() if _debloat else {},
            "customize_catalogue": _customize.catalogue() if _customize else {},
            "sections": _customize.SECTIONS if _customize else [],
            "sources": _src.source_options() if _src else {},
            "export_options": _src.export_options() if _src else {},
            "defaults": OEM_PROFILE_DEFAULTS, "profiles": oem_profiles(),
            "drivers": oem_driver_library(), "outputs": oem_outputs(),
            "downloads": [{"name": f.name, "path": str(f), "size": fmt_bytes(f.stat().st_size)}
                          for f in sorted(_oem_dir("downloads").iterdir()) if f.is_file()],
            "uploads": [{"name": f.name, "path": str(f), "size": fmt_bytes(f.stat().st_size)}
                        for f in sorted(_oem_dir("uploads").iterdir()) if f.is_file()]}


def _export_job(form):
    """Export a built ISO: server/network folder copy or rclone upload,
    with progress + SHA-256 verify. This-computer is a browser download."""
    plan = _src.export_plan(form.get("source", ""), form.get("dest_kind", ""),
                            form.get("dest", ""),
                            overwrite=form.get("overwrite") in ("1", True),
                            extra_roots=[OEM_ROOT]) if _src else {"ok": False, "error": "sources unavailable"}
    if not plan.get("ok"):
        return plan
    if plan["kind"] == "this-computer":
        return {"ok": True, "plan": plan, "download_url": plan["download_url"],
                "message": "Save/download to This computer from the browser."}
    def fn(job):
        if plan["kind"] == "rclone":
            exe = _src.rclone_path()
            if not exe:
                raise ValueError(plan.get("warning") or "rclone is not installed.")
            _job_update(job, stage="Uploading via rclone", pct=5)
            proc = subprocess.Popen(
                [exe, "copyto", "--progress", "--stats", "1s",
                 plan["source"], plan["rclone_target"]],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                if job.get("cancel"):
                    proc.terminate(); raise ValueError("Export cancelled.")
                if line.strip():
                    _job_log(job, line.strip()[:200])
                    m = re.search(r"(\d+)%", line)
                    if m:
                        _job_update(job, pct=min(95, int(m.group(1))))
            if proc.wait() != 0:
                raise ValueError("rclone upload failed — see the job log. "
                                 "Check `rclone config` and the remote name.")
            return {"ok": True, "dest": plan["dest"],
                    "message": f"Exported to {plan['dest']} via rclone."}
        _job_update(job, stage="Copying", pct=5)
        def _prog(done, total):
            _job_update(job, pct=5 + int(done * 85 / total) if total else 5,
                        stage=f"Copying {fmt_bytes(done)} / {fmt_bytes(total)}")
        digest = _src.copy_with_progress(plan["source"], plan["dest"],
                                         progress=_prog,
                                         cancel=lambda: job.get("cancel"))
        _job_update(job, stage="Verifying SHA-256", pct=95)
        src_hash = _src.sha256_file(plan["source"])
        if digest != src_hash:
            raise ValueError("SHA-256 mismatch after copy — export not trusted, copy again.")
        audit("oem.export", f"{plan['name']} -> {plan['dest']}")
        return {"ok": True, "dest": plan["dest"], "sha256": digest,
                "message": f"Exported {plan['name']} → {plan['dest']} "
                           f"(SHA-256 verified {digest[:16]}…)."}
    return start_job("oem-export", f"Export {plan['name']}", fn)

def _rclone_fetch_job(form):
    """Fetch an ISO from the user's rclone/cloud remote into downloads/."""
    target = str(form.get("target", "")).strip()
    if not _src or not _src.valid_rclone_target(target):
        return {"ok": False, "error": "Pick an rclone file like  mycloud:ISOs/Win11.iso"}
    name = _slug(Path(target.split(":", 1)[1]).name, "download.iso")
    if not name.lower().endswith(".iso"):
        name += ".iso"
    dest = _oem_dir("downloads") / name
    if dest.exists() and form.get("overwrite") not in ("1", True):
        return {"ok": False, "error": f"{name} already downloaded. Tick overwrite or rename."}
    def fn(job):
        exe = _src.rclone_path()
        if not exe:
            raise ValueError("rclone is not installed — Get-Tools / winget "
                             "Rclone.Rclone / apt install rclone, then `rclone config`.")
        _job_update(job, stage="Fetching via rclone", pct=5)
        proc = subprocess.Popen([exe, "copyto", "--progress", "--stats", "1s",
                                 target, str(dest)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            if job.get("cancel"):
                proc.terminate(); dest.unlink(missing_ok=True)
                raise ValueError("Fetch cancelled.")
            if line.strip():
                _job_log(job, line.strip()[:200])
                m = re.search(r"(\d+)%", line)
                if m:
                    _job_update(job, pct=min(90, int(m.group(1))))
        if proc.wait() != 0 or not dest.exists():
            raise ValueError("rclone fetch failed — see the job log.")
        _job_update(job, stage="SHA-256", pct=95)
        digest = _src.sha256_file(dest)
        return {"ok": True, "path": str(dest), "sha256": digest,
                "message": f"Fetched {name} from {target}. SHA-256 {digest[:16]}… "
                           "Now Inspect it."}
    return start_job("oem-rclone-fetch", f"Fetch {name}", fn)

def oem_action(form):
    action = form.get("action", "")
    if action == "browse":
        return oem_browse(form.get("path", ""))
    if action == "sources":
        return _src.source_options() if _src else {"ok": False}
    if action == "export-options":
        return _src.export_options() if _src else {"ok": False}
    if action == "tools":
        return {"ok": True, **tool_status()}
    if action == "debloat":
        return _debloat.catalogue() if _debloat else {"ok": False}
    if action == "customize":
        return _customize.catalogue() if _customize else {"ok": False}
    if action == "summary":
        prof = form.get("profile") or {}
        if isinstance(prof, str):
            try: prof = json.loads(prof)
            except ValueError: prof = {}
        return {"ok": True,
                "debloat": _debloat.summary(prof.get("debloat")) if _debloat else {},
                "customize": _customize.summary(prof.get("customize")) if _customize else {}}
    if action == "build-plan":
        prof = form.get("profile") or {}
        if isinstance(prof, str):
            try: prof = json.loads(prof)
            except ValueError: return {"ok": False, "error": "Profile JSON invalid."}
        return build_plan(form.get("iso", ""), prof)
    if action == "rclone-remotes":
        return _src.rclone_remotes() if _src else {"ok": False}
    if action == "rclone-list":
        return _src.rclone_list(form.get("target", "")) if _src else {"ok": False}
    if action == "rclone-fetch":
        return _rclone_fetch_job(form)
    if action == "export-plan":
        return _src.export_plan(form.get("source", ""), form.get("dest_kind", ""),
                                form.get("dest", ""),
                                overwrite=form.get("overwrite") in ("1", True),
                                extra_roots=[OEM_ROOT]) if _src else {"ok": False}
    if action == "export":
        return _export_job(form)
    if action == "job-status":
        return job_status(form.get("job", ""))
    if action == "inspect":
        if DEMO:
            return {"ok": True, "message": "DEMO: inspection reads size, SHA-256, ISO contents and Windows editions from your ISO.",
                    "editions": [{"index": "1", "name": "Windows 11 Pro (demo)"}], "warnings": []}
        return oem_inspect(form.get("iso", ""))
    if action.startswith("profile-"):
        return oem_profile_action(form)
    if action == "download":
        return oem_download_action(form)
    if action == "driver-import":
        if DEMO:
            return {"ok": True, "message": "DEMO simulated driver import."}
        return oem_driver_import(form.get("model", ""), form.get("version", ""),
                                 form.get("source", ""))
    if action == "driver-download":
        return oem_driver_download_action(form)
    if action == "build":
        return oem_build_action(form)
    if action == "output-delete":
        name = _slug(form.get("name", ""), "")
        target = _oem_dir("output") / name
        if not name.endswith(".iso") or not target.exists():
            return {"ok": False, "error": "Output ISO not found."}
        target.unlink(); Path(str(target) + ".json").unlink(missing_ok=True)
        return {"ok": True, "message": f"Deleted {name}."}
    if action == "cancel":
        with LOCK:
            job = JOBS.get(form.get("job", ""))
            if job:
                job["cancel"] = True
        return {"ok": bool(job), "message": "Cancel requested" if job else "job not found"}
    return {"ok": False, "error": "unknown OEM action"}


HELP_TOPICS = [
    ("getting-started", "Getting started", "Open https://<server>:8769 — a fresh install lands on the setup wizard (/setup): create your own KirraDeploy admin account, or sign in with your Linux username/password (root/sudo/wheel = admin). Existing install? Sign in first, then open /setup to create a KirraDeploy account. Test with spare disks first — pool creation and formatting erase selected disks, always with typed confirmation. KirraDeploy never formats anything by itself."),
    ("disks", "Disk Manager & SMART", "Pick a disk to see model, serial, partitions and SMART health/temperature/power-on hours. Create/delete partitions, format ext4/btrfs/xfs/ntfs/vfat, mount/unmount, fsck check, run SMART short/long tests, or wipe a whole disk (type its name). The system disk is protected."),
    ("pools", "Pool wizard", "Select free disks, filesystem (btrfs/ZFS/ext4) and protection: Single, Mirror (2+), RAIDZ1/RAID5 (3+), RAID10 (4+). Btrfs pools mount with zstd:3 compression; ZFS with lz4, atime off, optional AES-256-GCM encryption. Type the pool name to confirm — disks are formatted."),
    ("zfs", "ZFS Manager", "Pool health/errors/fragmentation/last scrub, scrub scheduling, datasets with compression/quota/recordsize/atime, snapshots with schedule + keep-count retention, clone, rollback/destroy with typed confirmation. Snapshots live on the same pool — keep an off-site backup too."),
    ("btrfs", "Btrfs Manager", "Subvolumes, readonly snapshots in .kirra-snapshots with schedule/retention/rollback (previous kept as .pre-rollback), per-subvolume compression + defrag, quotas, scrub/balance scheduling, device add/remove/replace, send/receive replication to another pool or NAS mount."),
    ("health", "Disk Health", "Health tab: Good/Caution/Bad verdict with plain-English reasons, full SMART table (reallocated/pending/uncorrectable highlighted), NVMe life/spare/media errors, temperature and power-on hours, history and change alerts. Caution/Bad = back up now, plan replacement. A read-only surface scan maps slow/unreadable areas; software cannot repair physical sectors — image first."),
    ("imaging", "Imaging, clone & restore", "Imaging tab: capture a disk/partition image (raw, rescue via ddrescue for failing disks, used-block via partclone), optional gzip/zstd compression, checksum + metadata saved beside the image, destinations on local pools or mounted SMB/NFS shares. Restore/clone refuse the system disk and pool members and need typed ERASE /dev/<disk>. Browse an image's partitions, verify its checksum, extract files read-only. Golden rule: image first, recover from the image, never write back to the source."),
    ("oem", "OEM Builder — custom Windows ISO", "OEM Builder tab: browse/upload your own Windows ISO from NAS/share (or paste the official Microsoft direct download link), Inspect it to see size/SHA-256/editions, set a profile (edition, language, computer/user name, OOBE/privacy, debloat with plain-English effects, theme, desktop background, logon/lock screen, OEM branding, bundled apps), import a driver pack for the exact model from the maker's official support page, then Build. The account password is entered at build time only, never saved in a profile — but it is inside the built ISO, so keep that ISO private. Drivers install at first logon; boot-image driver injection is not done in v1. Needs xorriso + p7zip-full + wimlib (installer adds them). Test-boot the ISO in a VM before using it on a real PC."),
    ("troubleshooting", "Troubleshooting", "Disk missing: check cables/power, refresh, read journal logs. SMART warning: back up now and replace. Tool missing: install the named package for your distro (see README). Login fails: PAM account must exist; 5 failures = 5-minute lockout. Certificate warning is expected with the self-signed LAN certificate."),
]


# ---------------------------------------------------------- Linux OEM
def linux_preseed(profile):
    """Debian/Ubuntu preseed + cloud-init user-data from an OEM profile."""
    p, err = oem_validate_profile(profile or {})
    if err: return {"ok": False, "error": err}
    user = p.get("user_name") or "user"
    host = p.get("computer_name") or "kirra-pc"
    lang = p.get("language") or "en_AU.UTF-8"
    preseed = f"""# KirraDeploy Linux OEM preseed — generated, review before use
d-i debian-installer/locale string {lang}
d-i keyboard-configuration/xkb-keymap select {p.get('keyboard') or 'us'}
d-i netcfg/get_hostname string {host}
d-i passwd/username string {user}
d-i time/zone string {p.get('timezone') or 'Australia/Melbourne'}
d-i partman-auto/method string regular
d-i pkgsel/include string openssh-server
d-i finish-install/reboot_in_progress note
"""
    cloud = f"""#cloud-config
hostname: {host}
locale: {lang}
timezone: {p.get('timezone') or 'Australia/Melbourne'}
users:
  - name: {user}
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
package_update: true
"""
    return {"ok": True, "preseed": preseed, "cloud_init": cloud,
            "note": "Linux OEM: use with Debian/Ubuntu installer preseed or cloud-init; no ISO bundled."}

# ------------------------------------------------- OEM settings catalogue
# Clean-room decided feature set. Every tweak: plain label, risk, reversible,
# recommended flag, technical detail (registry/service/task) shown in UI.
# Builder mode never changes the current PC; applying to a live PC first makes
# a restore point + registry backup, records change history, offers rollback.
def _s(id, label, cat, risk="low", reversible=True, recommended=False, tech=""):
    return {"id": id, "label": label, "category": cat, "risk": risk,
            "reversible": reversible, "recommended": recommended, "technical": tech}
OEM_SETTINGS = [
 _s("remove-copilot","Remove Copilot","Apps","low",True,True,"Appx Microsoft.Copilot; policy TurnOffWindowsCopilot"),
 _s("remove-recall","Disable Recall","Privacy/AI","low",True,True,"Optional feature Recall; policy DisableAIDataAnalysis"),
 _s("remove-onedrive","Remove OneDrive","Apps","medium",True,False,"OneDriveSetup /uninstall; policy DisableFileSyncNGSC"),
 _s("remove-edge","Remove Edge (keep WebView2)","Apps","high",False,False,"Edge uninstall; some apps need WebView2 — warning shown"),
 _s("remove-games","Remove Xbox/games/trialware","Apps","low",True,True,"Appx Microsoft.Xbox*, GamingApp, CandyCrush etc"),
 _s("remove-teams-chat","Remove Teams Chat / Widgets","Apps","low",True,True,"Appx MicrosoftTeams; taskbar Widgets off"),
 _s("capabilities","Optional features/capabilities picker","Apps","medium",True,False,"DISM /Get-Capabilities, add/remove per selection"),
 _s("winget-apps","External apps via WinGet catalogue","Apps","low",True,True,"winget install --id <id> at first logon, offline cache option"),
 _s("telemetry-off","Privacy: telemetry to minimum","Privacy/AI","low",True,True,"AllowTelemetry=0 (Security/Basic by edition)"),
 _s("ad-id-off","Privacy: advertising ID + tailored experiences off","Privacy/AI","low",True,True,"HKCU AdvertisingInfo, TailoredExperiences"),
 _s("activity-off","Privacy: activity history / timeline off","Privacy/AI","low",True,True,"PublishUserActivities=0"),
 _s("ai-features-off","AI features off (Copilot/Recall/Click-to-Do)","Privacy/AI","low",True,True,"Policies per feature, listed individually"),
 _s("defender-keep","Security: keep Defender + firewall on","Security","low",True,True,"No change — recommended baseline"),
 _s("smb1-off","Security: SMBv1 off","Security","low",True,True,"Optional feature SMB1Protocol disabled"),
 _s("remote-assistance-off","Security: Remote Assistance off","Security","low",True,False,"fAllowToGetHelp=0"),
 _s("power-high","Power plan: High performance","Power","low",True,False,"powercfg -setactive SCHEME_MIN"),
 _s("power-balanced","Power plan: Balanced (recommended laptop)","Power","low",True,True,"powercfg -setactive SCHEME_BALANCED"),
 _s("gaming-mode","Gaming: Game Mode on, Game Bar capture off","Gaming","low",True,False,"AllowAutoGameMode=1, AppCaptureEnabled=0"),
 _s("visual-perf","Performance: visual effects for performance","Gaming","low",True,False,"VisualFXSetting=2"),
 _s("update-control","Windows Update: notify before download","Update","medium",True,False,"AUOptions=2 policy; feature-update deferral option"),
 _s("update-drivers-off","Windows Update: no driver updates","Update","medium",True,False,"ExcludeWUDriversInQualityUpdate=1"),
 _s("notifications-quiet","Notifications: quiet hours / tips off","Notifications","low",True,True,"SubscribedContent tips off"),
 _s("sound-off","Sound scheme: none","Notifications","low",True,False,"HKCU AppEvents scheme .None"),
 _s("services-manual","Services: manual list with explanation","Services","high",True,False,"Per-service: name, what it does, risk, start type — never bulk-blind"),
 _s("tasks-off","Scheduled tasks: telemetry tasks off","Services","medium",True,True,"DiagTrack etc, listed per task"),
 _s("theme-dark","Theme: dark mode","Customize","low",True,False,"AppsUseLightTheme=0, SystemUsesLightTheme=0"),
 _s("taskbar-left","Taskbar: align left, search icon only","Customize","low",True,False,"TaskbarAl=0, SearchboxTaskbarMode=1"),
 _s("start-clean","Start: no recommendations/ads","Customize","low",True,True,"Start_IrisRecommendations=0"),
 _s("explorer-ext","Explorer: show extensions + hidden files","Customize","low",True,True,"HideFileExt=0, Hidden=1"),
 _s("wallpaper","Wallpaper / lock screen / logon image","Customize","low",True,False,"OEM background paths in profile"),
 _s("region-locale","Region, timezone, keyboard, locale","Region","low",True,True,"autounattend International-Core"),
 _s("oobe-local","OOBE: local account, skip online account","OOBE","medium",True,True,"HideOnlineAccountScreens; BypassNRO note"),
 _s("oem-branding","OEM branding: manufacturer/model/support/logo","OEM","low",True,False,"OEMInformation registry + logo bmp"),
 _s("driver-export","Export drivers from current PC","Drivers","low",True,True,"pnputil /export-driver * <folder> (Windows app, admin)"),
 _s("driver-inject","Inject drivers: WinPE + install image","Drivers","medium",True,False,"DISM /Add-Driver into boot.wim + install.wim per model library"),
 _s("updates-slipstream","Slipstream updates where possible","Update","medium",True,False,"DISM /Add-Package .msu/.cab into install.wim"),
 _s("wim-editions","WIM/ESD edition inspect / remove editions","Image","medium",False,False,"DISM /Get-WimInfo, /Delete-Image — source ISO untouched, work on copy"),
]
OEM_WINGET_CATALOGUE = [
 {"id":"Google.Chrome","name":"Google Chrome"},{"id":"Mozilla.Firefox","name":"Firefox"},
 {"id":"7zip.7zip","name":"7-Zip"},{"id":"VideoLAN.VLC","name":"VLC"},
 {"id":"Notepad++.Notepad++","name":"Notepad++"},{"id":"Microsoft.VisualStudioCode","name":"VS Code"},
 {"id":"Git.Git","name":"Git"},{"id":"OBSProject.OBSStudio","name":"OBS Studio"},
 {"id":"Zoom.Zoom","name":"Zoom"},{"id":"Microsoft.Teams","name":"Microsoft Teams"},
]
def oem_settings_catalogue():
    cats = {}
    for s in OEM_SETTINGS: cats.setdefault(s["category"], []).append(s)
    return {"ok": True, "categories": cats, "winget": OEM_WINGET_CATALOGUE,
            "legend": {"recommended": "★ safe default", "risk": "low/medium/high shown per tweak",
                       "reversible": "can be undone; irreversible items warn before build"},
            "safety": ["Builder mode never changes the current PC.",
                       "Live-PC apply: restore point + registry backup first, change history + rollback.",
                       "Risky tweaks warn individually; nothing is bulk-applied blind."]}
def oem_profile_review(profile):
    """Per-setting review list for a profile before build/apply."""
    p, err = oem_validate_profile(profile or {})
    if err: return {"ok": False, "error": err}
    chosen = set((profile or {}).get("settings") or [])
    rows = [{"id": s["id"], "label": s["label"], "category": s["category"],
             "risk": s["risk"], "reversible": s["reversible"],
             "technical": s["technical"], "selected": s["id"] in chosen}
            for s in OEM_SETTINGS]
    return {"ok": True, "profile": p["name"], "settings": rows,
            "selected_count": sum(1 for r in rows if r["selected"]),
            "warnings": [r["label"] + " is not reversible" for r in rows
                         if r["selected"] and not r["reversible"]]}
