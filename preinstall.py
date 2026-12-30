#!/usr/bin/env python3
"""KirraDeploy/KirraRescue Pre-Install Checklist engine.

Before Windows installs: detect device (brand/model/serial), computer name
BRAND-SERIAL by default, brand support agent, Autopilot hardware hash +
Intune add-or-skip guide, first-boot winget apps/packs, summary, then start.
Clean-room. Concept/founder/project management: Rasel Mahmud.
Developers: Ashi, Arizrah. MIT. KirraSyncAU@gmail.com
Hash CSV is inventory-sensitive: store on USB/NAS/Deploy host only, never
publish it. No tenant credentials are ever stored.
"""
import csv, io, json, os, pathlib, platform, re, subprocess
try:
    import debloat as _debloat
    import customize as _customize
    import kirra_sources as _src
except Exception:  # pragma: no cover - modules ship together
    _debloat = _customize = _src = None
try:
    import preinstall_essential8 as _e8
    import preinstall_kirrasecure as _ks
    import preinstall_kirraapps as _kapp
    import preinstall_drivers as _pdrv
except Exception:  # pragma: no cover
    _e8 = _ks = _kapp = _pdrv = None

# Parity with KirraRescue Pre-Install/Post-Install (Rasel 31 Dec 2026):
# same section names/order in Rescue, Deploy and OEM Builder.
PARITY_SECTIONS = ["Pre-Install Checklist","Computer name","Debloat","Privacy/AI",
 "Optimize","Customize Theme/Taskbar/Wallpaper","Wallpaper/Lock/Logon",
 "Region/Locale","Accounts/OOBE","Intune hash","Apps/WinGet","Drivers",
 "Branding","Essential Eight","KirraSecure Firewall","Windows ISO Browse",
 "Export destination","Create custom ISO","Summary","Post-Install"]

def _sel_list(sel):
    if isinstance(sel, dict):
        return sel.get("selected") or sel.get("items") or []
    return sel
def resolve_debloat(sel=None):
    if isinstance(sel, dict) and sel.get("enabled") is False:
        return {"enabled": False, "selected": [], "summary": "Debloat: off"}
    clean = _debloat.validate(_sel_list(sel))[0] if _debloat else list(_sel_list(sel) or [])
    clean = clean or []
    return {"enabled": bool(clean), "selected": clean,
            "summary": f"Debloat: {len(clean)} item(s) ticked"}
def resolve_customize(sel=None):
    if isinstance(sel, dict) and sel.get("enabled") is False:
        return {"enabled": False, "selected": [], "summary": "Customise: off"}
    clean = _customize.validate(_sel_list(sel))[0] if _customize else list(_sel_list(sel) or [])
    clean = clean or []
    return {"enabled": bool(clean), "selected": clean,
            "summary": f"Customise: {len(clean)} item(s) ticked"}
def debloat_script_lines(sel=None):
    return _debloat.first_boot_lines(resolve_debloat(sel)["selected"]) if _debloat else []
def customize_script_lines(sel=None):
    return _customize.first_boot_lines(resolve_customize(sel)["selected"]) if _customize else []
def _resolve_images(form=None):
    form = form or {}
    slots = form.get("slots") or {}
    set_slots = [k for k,v in slots.items() if isinstance(v,dict) and v.get("set")]
    return {"slots": slots, "same": bool(form.get("same")),
            "screensaver": form.get("screensaver") or {},
            "usericon": form.get("usericon") or {},
            "summary": "Wallpaper/lock images: " + (", ".join(set_slots) if set_slots else "none picked (browse/drag-drop in Wallpaper/Lock/Logon)")}


# --------------------------------------------------------------- brand/agent
BRAND_MAP = [
    (r"hewlett|\bhp\b", "HP"), (r"dell", "DELL"), (r"lenovo", "LENOVO"),
    (r"acer", "ACER"), (r"asus", "ASUS"), (r"micro-star|\bmsi\b", "MSI"),
    (r"microsoft", "SURFACE"), (r"samsung", "SAMSUNG"),
    (r"toshiba|dynabook", "DYNABOOK"), (r"fujitsu", "FUJITSU"),
    (r"gigabyte", "GIGABYTE"), (r"intel", "INTEL"), (r"apple", "APPLE"),
    (r"lg electronics|\blg\b", "LG"), (r"huawei", "HUAWEI"),
]
# winget ids are best-effort catalogue entries: the first-boot script verifies
# with `winget search` and logs/continues plainly if an id is unavailable in
# that region/store. Installers are never bundled/redistributed by Kirra.
BRAND_AGENTS = {
    "HP": {"name": "HP Support Assistant", "winget_id": "HP.HPSupportAssistant",
           "official": "https://support.hp.com/au-en/help/hp-support-assistant"},
    "DELL": {"name": "Dell SupportAssist", "winget_id": "Dell.SupportAssist",
             "official": "https://www.dell.com/support/home/en-au/product-support/product/supportassist"},
    "LENOVO": {"name": "Lenovo Vantage + System Update", "winget_id": "Lenovo.SystemUpdate",
               "official": "https://support.lenovo.com/au/en/solutions/ht003029"},
    "ACER": {"name": "Acer Care Center", "winget_id": "Acer.AcerCareCenter",
             "official": "https://www.acer.com/au-en/support"},
    "ASUS": {"name": "MyASUS", "winget_id": "ASUSTeK.MyASUS",
             "official": "https://www.asus.com/au/support/"},
    "MSI": {"name": "MSI Center", "winget_id": "MSI.MSICenter",
            "official": "https://www.msi.com/support"},
    "SURFACE": {"name": "Surface app", "winget_id": "Microsoft.Surface",
                "official": "https://support.microsoft.com/en-au/surface"},
    "SAMSUNG": {"name": "Samsung Update", "winget_id": "Samsung.SamsungUpdate",
                "official": "https://www.samsung.com/au/support/"},
    "DYNABOOK": {"name": "dynabook support tools", "winget_id": "",
                 "official": "https://support.dynabook.com/"},
    "FUJITSU": {"name": "Fujitsu DeskUpdate", "winget_id": "",
                "official": "https://support.ts.fujitsu.com/"},
    "GIGABYTE": {"name": "GIGABYTE Control Center", "winget_id": "",
                 "official": "https://www.gigabyte.com/Support"},
    "INTEL": {"name": "Intel Driver & Support Assistant", "winget_id": "Intel.IntelDriverAndSupportAssistant",
              "official": "https://www.intel.com/content/www/us/en/support/detect.html"},
}
def brand_short(manufacturer):
    m = str(manufacturer or "").strip()
    for pat, short in BRAND_MAP:
        if re.search(pat, m, re.I):
            return short
    word = re.sub(r"[^A-Za-z0-9]", "", m.split()[0]) if m.split() else ""
    return word.upper()[:8] or "PC"

def brand_agent(brand):
    a = BRAND_AGENTS.get(brand)
    if not a:
        return {"brand": brand, "name": "", "winget_id": "", "official": "",
                "available": False,
                "message": f"No default support agent known for {brand} — install the maker's support app from their official site if wanted. Installation continues either way."}
    return {"brand": brand, **a, "available": bool(a["winget_id"]),
            "message": (f"{a['name']} installs at first boot via winget ({a['winget_id']}); "
                        "if winget cannot find it, the script logs it and continues — "
                        f"official page: {a['official']}")}

# --------------------------------------------------------------- naming
def sanitise_name(raw, maxlen=15):
    s = re.sub(r"[^A-Za-z0-9-]", "-", str(raw or "").upper())
    s = re.sub(r"-+", "-", s).strip("-")
    if len(s) > maxlen:  # keep brand prefix + tail of serial (unique part)
        head, _, tail = s.partition("-")
        keep = maxlen - len(head) - 1
        s = (head + "-" + tail[-keep:]) if keep > 0 else s[:maxlen]
        s = s.strip("-")
    return s or "PC"

def computer_name(device, fmt="brand-serial", prefix="", manual=""):
    brand = brand_short(device.get("manufacturer") or device.get("brand"))
    serial = re.sub(r"[^A-Za-z0-9]", "", str(device.get("serial") or "")).upper()
    model = re.sub(r"[^A-Za-z0-9]", "", str(device.get("model") or "")).upper()
    if fmt == "manual" and manual.strip():
        return sanitise_name(manual)
    if fmt == "brand-model-serial":
        # fit 15 chars keeping brand + model start + serial tail
        budget = 15 - len(brand) - 2
        m = model[:max(0, budget // 2)]
        raw = "-".join(x for x in (brand, m, serial[-(budget - len(m)):]) if x)
    elif fmt == "prefix-serial":
        raw = "-".join(x for x in (sanitise_name(prefix, 8), serial) if x)
    else:  # brand-serial default, e.g. HP-5DXXXXXX
        raw = "-".join(x for x in (brand, serial) if x)
    return sanitise_name(raw)

NAMING_FORMATS = [
    {"id": "brand-serial", "label": "Brand-Serial (default, e.g. HP-5DXXXXXX)"},
    {"id": "brand-model-serial", "label": "Brand-Model-Serial"},
    {"id": "prefix-serial", "label": "Custom prefix-Serial (e.g. office/site code)"},
    {"id": "manual", "label": "Manual name"},
]

# --------------------------------------------------------------- detection
def _clean(v):
    v = str(v or "").strip()
    return "" if v.lower() in ("", "none", "to be filled by o.e.m.", "default string",
                               "not specified", "system serial number", "0") else v

def parse_wmi(data):
    """Windows WMI/CIM JSON fixture -> device dict."""
    if isinstance(data, str):
        data = json.loads(data or "{}")
    cs = data.get("computer_system") or data.get("ComputerSystem") or {}
    bios = data.get("bios") or data.get("BIOS") or {}
    base = data.get("baseboard") or data.get("BaseBoard") or {}
    tpm = data.get("tpm") or data.get("TPM") or {}
    nics = data.get("nics") or data.get("NICs") or []
    macs = [n.get("MACAddress") or n.get("mac") for n in nics if isinstance(n, dict)]
    return {"manufacturer": _clean(cs.get("Manufacturer")),
            "model": _clean(cs.get("Model")),
            "serial": _clean(bios.get("SerialNumber") or base.get("SerialNumber")),
            "sku": _clean(cs.get("SystemSKUNumber")),
            "uuid": _clean(data.get("uuid") or (data.get("csp") or {}).get("UUID")),
            "tpm": bool(tpm.get("IsEnabled_InitialValue") or tpm.get("enabled")),
            "tpm_version": _clean(tpm.get("SpecVersion") or tpm.get("version")),
            "macs": [m for m in macs if m],
            "source": "windows-wmi"}

def parse_dmidecode(text):
    out, section = {}, ""
    for line in str(text or "").splitlines():
        if line and not line[0].isspace():
            section = line.strip().lower()
        elif ":" in line:
            k, v = line.split(":", 1)
            out[(section, k.strip().lower())] = v.strip()
    def g(sec, key):
        return _clean(out.get((sec, key), ""))
    return {"manufacturer": g("system information", "manufacturer"),
            "model": g("system information", "product name"),
            "serial": g("system information", "serial number") or g("base board information", "serial number"),
            "sku": g("system information", "sku number"),
            "uuid": g("system information", "uuid"),
            "tpm": None, "tpm_version": "", "macs": [], "source": "dmidecode"}

def parse_sys_dmi(values):
    """Linux /sys/class/dmi/id values dict -> device."""
    return {"manufacturer": _clean(values.get("sys_vendor")),
            "model": _clean(values.get("product_name")),
            "serial": _clean(values.get("product_serial") or values.get("board_serial")),
            "sku": _clean(values.get("product_sku")),
            "uuid": _clean(values.get("product_uuid")),
            "tpm": values.get("tpm"), "tpm_version": _clean(values.get("tpm_version")),
            "macs": values.get("macs") or [], "source": "sys-dmi"}

def detect_device(runner=None):
    """Best-effort live detection. Never raises; unknown fields stay blank."""
    runner = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout)
    try:
        if os.name == "nt":
            ps = ("$cs=Get-CimInstance Win32_ComputerSystem; $b=Get-CimInstance Win32_BIOS;"
                  "$bb=Get-CimInstance Win32_BaseBoard; $csp=Get-CimInstance Win32_ComputerSystemProduct;"
                  "$tpm=Get-CimInstance -Namespace root\\cimv2\\Security\\MicrosoftTpm -Class Win32_Tpm -ErrorAction SilentlyContinue;"
                  "$nics=Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=True';"
                  "[pscustomobject]@{computer_system=$cs;bios=$b;baseboard=$bb;uuid=$csp.UUID;"
                  "tpm=$tpm;nics=@($nics)} | ConvertTo-Json -Depth 4")
            dev = parse_wmi(runner(["powershell", "-NoProfile", "-Command", ps]))
        else:
            base = pathlib.Path("/sys/class/dmi/id")
            if base.exists():
                vals = {}
                for name in ("sys_vendor", "product_name", "product_serial", "board_serial",
                             "product_sku", "product_uuid"):
                    try: vals[name] = (base / name).read_text().strip()
                    except Exception: vals[name] = ""
                vals["tpm"] = pathlib.Path("/sys/class/tpm/tpm0").exists()
                macs = []
                for nic in sorted(pathlib.Path("/sys/class/net").glob("*")):
                    if nic.name == "lo": continue
                    try: macs.append((nic / "address").read_text().strip())
                    except Exception: pass
                vals["macs"] = [m for m in macs if m and m != "00:00:00:00:00:00"]
                dev = parse_sys_dmi(vals)
            else:
                dev = parse_dmidecode(runner(["dmidecode", "-t", "system", "-t", "baseboard"]))
    except Exception as e:
        dev = {"manufacturer": "", "model": "", "serial": "", "sku": "", "uuid": "",
               "tpm": None, "tpm_version": "", "macs": [], "source": "unavailable",
               "error": f"Detection unavailable here ({e}) — type brand/model/serial manually."}
    dev["brand"] = brand_short(dev.get("manufacturer"))
    dev["computer_name"] = computer_name(dev)
    dev["agent"] = brand_agent(dev["brand"])
    return dev

# --------------------------------------------------------------- apps/packs
# Photo Viewer is a legacy Windows feature enable, not a winget package.
APPS = [
    {"id": "Microsoft.PowerToys", "name": "Microsoft PowerToys", "default": True, "pack": "productivity"},
    {"id": "Notepad++.Notepad++", "name": "Notepad++", "default": True, "pack": "productivity"},
    {"id": "Microsoft.PCManager", "name": "Microsoft PC Manager", "default": True, "pack": "productivity",
     "note": "Store/winget availability varies by region — script logs and continues if not found."},
    {"id": "kirra.photo-viewer", "name": "Windows Photo Viewer (legacy)", "default": True,
     "pack": "productivity", "kind": "legacy-feature",
     "note": "Enables the legacy Photo Viewer file associations; not a winget package."},
    {"id": "7zip.7zip", "name": "7-Zip", "pack": "productivity"},
    {"id": "Google.Chrome", "name": "Google Chrome", "pack": "browser"},
    {"id": "Mozilla.Firefox", "name": "Mozilla Firefox", "pack": "browser"},
    {"id": "Microsoft.Edge", "name": "Microsoft Edge", "pack": "browser"},
    {"id": "VideoLAN.VLC", "name": "VLC media player", "pack": "media"},
    {"id": "OBSProject.OBSStudio", "name": "OBS Studio", "pack": "media"},
    {"id": "Spotify.Spotify", "name": "Spotify", "pack": "media"},
    {"id": "Microsoft.VisualStudioCode", "name": "VS Code", "pack": "dev"},
    {"id": "Git.Git", "name": "Git", "pack": "dev"},
    {"id": "Python.Python.3.12", "name": "Python 3.12", "pack": "dev"},
    {"id": "Microsoft.WindowsTerminal", "name": "Windows Terminal", "pack": "it"},
    {"id": "PuTTY.PuTTY", "name": "PuTTY", "pack": "it"},
    {"id": "WinSCP.WinSCP", "name": "WinSCP", "pack": "it"},
    {"id": "WiresharkFoundation.Wireshark", "name": "Wireshark", "pack": "it"},
    {"id": "Microsoft.Teams", "name": "Microsoft Teams", "pack": "business"},
    {"id": "Zoom.Zoom", "name": "Zoom", "pack": "business"},
    {"id": "Adobe.Acrobat.Reader.64-bit", "name": "Adobe Acrobat Reader", "pack": "business"},
    {"id": "Microsoft.OneDrive", "name": "Microsoft OneDrive", "pack": "business"},
    {"id": "GeoGebra.Classic", "name": "GeoGebra Classic", "pack": "school"},
    {"id": "Scratch.Scratch", "name": "Scratch", "pack": "school"},
    {"id": "Audacity.Audacity", "name": "Audacity", "pack": "school"},
]
PACKS = [
    {"id": "productivity", "label": "Office / Productivity"},
    {"id": "browser", "label": "Browsers"},
    {"id": "media", "label": "Media"},
    {"id": "it", "label": "IT Tools"},
    {"id": "dev", "label": "Developer"},
    {"id": "school", "label": "School"},
    {"id": "business", "label": "Business"},
]
def default_apps():
    return [a["id"] for a in APPS if a.get("default")]
def apps_for_packs(pack_ids):
    return [a["id"] for a in APPS if a["pack"] in set(pack_ids or [])]
def resolve_apps(selected=None, packs=None):
    chosen = list(selected) if selected is not None else default_apps()
    for aid in apps_for_packs(packs):
        if aid not in chosen: chosen.append(aid)
    known = {a["id"]: a for a in APPS}
    return [known[a] for a in chosen if a in known]

# --------------------------------------------------------------- Intune/hash
HASH_HEADER = ["Device Serial Number", "Windows Product ID", "Hardware Hash", "Group Tag"]
def hash_csv(serial, product_id="", hardware_hash="", group_tag=""):
    """Autopilot import CSV (capture-only). Hash is sensitive inventory data."""
    if not str(serial or "").strip():
        raise ValueError("serial number required for Autopilot CSV")
    buf = io.StringIO(); w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(HASH_HEADER)
    w.writerow([serial, product_id or "", hardware_hash or "", group_tag or ""])
    return buf.getvalue()

def hash_capture_scripts():
    return {
        "oobe_powershell": (
            "# Run in OOBE (Shift+F10) or on installed Windows, admin PowerShell.\n"
            "# Saves Autopilot hash CSV to USB — treat the file as sensitive inventory.\n"
            "Set-ExecutionPolicy -Scope Process Bypass -Force\n"
            "Install-Script -Name Get-WindowsAutopilotInfo -Force\n"
            "Get-WindowsAutopilotInfo.ps1 -OutputFile D:\\AutopilotHWID.csv -GroupTag \"KirraDeploy\"\n"
            "# D: = your USB drive letter. Then import the CSV in Intune (guide step 3)."),
        "winpe_oa3": (
            "WinPE route (before Windows exists): OA3Tool.exe from the Windows ADK\n"
            "(Deployment Tools) captures the hardware hash in WinPE:\n"
            "  oa3tool.exe /Report /ConfigFile=OA3.cfg /NoKeyCheck\n"
            "Then convert the OA3 XML hardware hash to the Autopilot CSV columns\n"
            "(Device Serial Number, Windows Product ID, Hardware Hash, Group Tag).\n"
            "ADK is a Microsoft download you install — Kirra never bundles it."),
        "notes": ["Autopilot v1 (hash import) is the classic route; Autopilot device "
                  "preparation (v2) needs no hash but needs Entra/Intune setup first.",
                  "Direct Microsoft Graph upload is optional and only with your own "
                  "tenant admin sign-in at that moment — Kirra stores no credentials.",
                  "Skip is always allowed: installation continues and finishes normally; "
                  "the device can be enrolled later."],
    }

INTUNE_GUIDE = [
    "1. Capture the hash CSV (OOBE PowerShell script or WinPE OA3Tool) and save it to USB/NAS/Deploy host.",
    "2. On another PC open Intune admin center (intune.microsoft.com) with your tenant admin account.",
    "3. Devices → Windows → Windows enrollment → Devices (Windows Autopilot) → Import → choose the CSV.",
    "4. Wait for import, click Sync, then assign the Autopilot deployment profile (and Group Tag if used).",
    "5. Only then start/continue Windows setup on the device and connect it to the internet at OOBE — it enrols automatically.",
    "6. Or choose Skip: installation continues and finishes; enrol later from Settings → Accounts → Access work or school.",
]

NAMING_GUIDE = [
    "Default name is BRAND-SERIAL from the device itself, e.g. HP-5DXXXXXX — unique, support-friendly, no typing.",
    "Names are NetBIOS-safe: uppercase letters/numbers/hyphens, max 15 characters; long serials keep the unique tail.",
    "The name is written into autounattend.xml (specialize pass) and verified/renamed by the first-boot script, which logs the result.",
    "Check the live preview before starting — renaming after Intune enrolment is extra work.",
]

# --------------------------------------------------------------- checklist
STEPS = ["device", "name", "agent", "intune", "debloat", "privacy",
         "optimize", "customize", "region", "accounts", "apps",
         "drivers", "branding", "summary", "start"]
# SOP left-submenu sections for the Pre-Install tab (same as OEM Builder).
SECTIONS = _customize.SECTIONS if _customize else []
def build_checklist(form):
    """Validate/normalise checklist form -> saved profile + summary. Pure."""
    form = form or {}
    device = dict(form.get("device") or {})
    for k in ("manufacturer", "model", "serial", "sku", "uuid"):
        device[k] = _clean(device.get(k))
    device["brand"] = brand_short(device.get("manufacturer") or device.get("brand"))
    fmt = form.get("naming_format") or "brand-serial"
    if fmt not in {f["id"] for f in NAMING_FORMATS}:
        raise ValueError("unknown naming format")
    name = computer_name(device, fmt, form.get("prefix", ""), form.get("manual_name", ""))
    agent = brand_agent(device["brand"])
    agent_on = bool(form.get("brand_agent", True)) and agent["available"]
    intune_choice = form.get("intune") or "skip"
    if intune_choice not in ("add", "skip"):
        raise ValueError("Intune choice must be add or skip")
    apps = resolve_apps(form.get("apps"), form.get("packs"))
    debloat_sel, _err = (_debloat.validate(form.get("debloat"))
                         if _debloat else (form.get("debloat") or [], None))
    if _err:
        raise ValueError(_err)
    customize_sel, _err = (_customize.validate(form.get("customize"))
                           if _customize else (form.get("customize") or [], None))
    if _err:
        raise ValueError(_err)
    debloat_sum = _debloat.summary(debloat_sel) if _debloat else {"count": 0, "line": "Debloat: 0"}
    customize_sum = _customize.summary(customize_sel) if _customize else {"count": 0, "line": "Customise: 0"}
    checklist = {
        "device": device, "naming_format": fmt, "prefix": form.get("prefix", ""),
        "computer_name": name,
        "brand_agent": {"enabled": agent_on, **agent},
        "intune": {"choice": intune_choice, "group_tag": str(form.get("group_tag") or "KirraDeploy"),
                   "hash_csv_saved": bool(form.get("hash_csv_saved")),
                   "guide": INTUNE_GUIDE},
        "apps": [a["id"] for a in apps], "packs": form.get("packs") or [],
        "debloat_profile": form.get("debloat_profile") or "",
        "debloat": debloat_sel, "debloat_summary": debloat_sum,
        "customize": customize_sel, "customize_summary": customize_sum,
        "region": {"language": str(form.get("language") or "en-AU")[:20],
                   "locale": str(form.get("locale") or "en-AU")[:20],
                   "timezone": str(form.get("timezone") or "AUS Eastern Standard Time")[:60],
                   "keyboard": str(form.get("keyboard") or "0c09:00000409")[:30]},
        "accounts": {"user_name": str(form.get("user_name") or "")[:20],
                     "oobe_hide_eula": bool(form.get("oobe_hide_eula", True)),
                     "oobe_hide_online_account": bool(form.get("oobe_hide_online_account", True)),
                     "hardware_bypass": bool(form.get("hardware_bypass", False)),
                     "must_change_first_login": bool(form.get("must_change_first_login", True)),
                     "password_guide": "Local admin: set username + temporary password HERE, before Windows installs. Sign in with it at first login; 'must change at first login' is ON by default so Windows asks for a new password then. Password is never stored in the profile, log or share — it only goes into autounattend.xml at Generate/Build time, so keep that USB/ISO private and clear the field after."},
        "drivers": {"driver_model": str(form.get("driver_model") or "")[:80]},
        "branding": {"oem_manufacturer": str(form.get("oem_manufacturer") or "KirraSyncAU")[:80],
                     "oem_model": str(form.get("oem_model") or "")[:80],
                     "oem_support_url": str(form.get("oem_support_url") or "https://github.com/KirraSyncAU")[:200],
                     "oem_support_email": str(form.get("oem_support_email") or "KirraSyncAU@gmail.com")[:120],
                     "oem_support_phone": str(form.get("oem_support_phone") or "")[:40],
                     "oem_logo": str(form.get("oem_logo") or "")[:300]},
        "target_disk": form.get("target_disk") or "",
        "images": _resolve_images(form.get("images")),
        "essential8": _e8.resolve(form.get("essential8")) if _e8 else {},
        "kirrasecure": _ks.resolve(form.get("kirrasecure")) if _ks else {},
        "kirraapps": _kapp.resolve_selection(form.get("kirraapps")) if _kapp else {},
    }
    _ka = form.get("kirraapps") or {}
    if (form.get("kirrasecure") or {}).get("enabled") is False or ("enabled" in _ka and "kirrasecure" not in (_ka.get("enabled") or [])):
        if checklist["kirrasecure"]:
            checklist["kirrasecure"] = {**checklist["kirrasecure"], "enabled": False}
    checklist["summary"] = [
        f"Device: {device['manufacturer'] or device['brand']} {device['model']} serial {device['serial'] or '(unknown)'}",
        f"Computer name: {name} ({fmt})",
        f"Brand support agent: {agent['name'] if agent_on else 'off / unavailable — ' + agent['message']}",
        ("Intune: ADD — import hash CSV + assign profile before OOBE" if intune_choice == "add"
         else "Intune: SKIP — installation continues and finishes; enrol later if wanted"),
        f"First-boot apps ({len(apps)}): " + ", ".join(a["name"] for a in apps),
        debloat_sum["line"] + " — applied at first boot / in the OEM ISO.",
        customize_sum["line"] + " — Optimize/Customize applied at first boot.",
        f"Region/Locale: {checklist['region']['language']} · {checklist['region']['timezone']}",
        ("Local admin: " + (checklist["accounts"].get("user_name") or "(none — OOBE asks)") + " — temporary password set at Generate/Build only, never stored; must change at first login: " + str(checklist["accounts"].get("must_change_first_login", True))),
        checklist["images"]["summary"],
        (checklist["essential8"].get("summary") or "Essential Eight: ML2 suggested"),
        (checklist["kirrasecure"].get("summary") or "KirraSecure Firewall: optional, ticked by default"),
        "Then: Windows ISO Browse → Export destination → Create custom ISO / Summary → Start installation.",
    ]
    return checklist

def first_boot_script(checklist):
    """PowerShell run at first boot/logon: rename verify, agent, winget apps.
    Progress + log + retry; offline = log and continue, never block setup."""
    name = checklist["computer_name"]
    lines = ["# KirraDeploy pre-install checklist — first boot (generated).",
             "# Concept: Rasel Mahmud (KirraSyncAU). Log: C:\\KirraDeploy\\logs\\first-boot.log",
             "$ErrorActionPreference = 'Continue'",
             "New-Item -ItemType Directory -Force -Path 'C:\\KirraDeploy\\logs' | Out-Null",
             "Start-Transcript -Path 'C:\\KirraDeploy\\logs\\first-boot.log' -Append | Out-Null",
             f"$desired = '{name}'",
             "if ($env:COMPUTERNAME -ne $desired) { Rename-Computer -NewName $desired -Force -ErrorAction SilentlyContinue; "
             "Write-Host \"Computer renamed to $desired (takes effect after restart)\" } else { Write-Host \"Computer name already $desired\" }"]
    agent = checklist.get("brand_agent") or {}
    winget_ids = []
    if agent.get("enabled") and agent.get("winget_id"):
        winget_ids.append((agent["winget_id"], agent["name"]))
    known = {a["id"]: a for a in APPS}
    for aid in checklist.get("apps") or []:
        a = known.get(aid)
        if not a: continue
        if a.get("kind") == "legacy-feature":
            lines += ["# Windows Photo Viewer (legacy) file associations",
                      "New-Item -Force 'HKLM:\\SOFTWARE\\Microsoft\\Windows Photo Viewer\\Capabilities\\FileAssociations' | Out-Null",
                      "foreach ($ext in '.jpg','.jpeg','.png','.bmp','.gif','.tif','.tiff') { "
                      "Set-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows Photo Viewer\\Capabilities\\FileAssociations' -Name $ext -Value 'PhotoViewer.FileAssoc.Tiff' }"]
        else:
            winget_ids.append((aid, a["name"]))
    lines += ["$winget = Get-Command winget -ErrorAction SilentlyContinue",
              "if (-not $winget) { Write-Host 'winget not found (offline/old build) — apps skipped, install later from KirraDeploy checklist.' } else {"]
    for wid, label in winget_ids:
        lines.append(f"  # {label}")
        lines.append(f"  for ($try=1; $try -le 3; $try++) {{ winget install --id {wid} --exact --silent "
                     "--accept-source-agreements --accept-package-agreements; "
                     "if ($LASTEXITCODE -eq 0) { break }; Start-Sleep -Seconds 20 }")
        lines.append(f"  if ($LASTEXITCODE -ne 0) {{ Write-Host 'FAILED (logged, continuing): {label} ({wid}) — check winget search / region availability.' }}")
    lines += ["}"]
    if _debloat:
        lines += _debloat.first_boot_lines(checklist.get("debloat"))
    if _customize:
        lines += _customize.first_boot_lines(checklist.get("customize"))
    try:
        import preinstall_images as _pimg
        lines += _pimg.first_boot_image_lines()
        lines += _pimg.first_boot_extra_lines((checklist.get("images") or {}).get("screensaver"))
    except Exception:
        lines.append("Write-Host 'preinstall_images module missing - wallpaper/lock images not applied'")
    if _e8:
        lines += _e8.first_boot_lines(checklist.get("essential8"))
    if _ks:
        lines += _ks.first_boot_lines(checklist.get("kirrasecure"))
    if _kapp:
        lines += _kapp.first_boot_kirra_lines(checklist.get("kirraapps"))
    lines += ["Stop-Transcript | Out-Null"]
    return "\r\n".join(lines) + "\r\n"

BOOT_GUIDE = []
INTUNE_TIMING = []
INTUNE_STEPS = []
def catalogue():
    return {"ok": True, "steps": STEPS, "naming_formats": NAMING_FORMATS,
            "naming_guide": NAMING_GUIDE, "intune_guide": INTUNE_GUIDE,
            "hash_scripts": hash_capture_scripts(), "apps": APPS, "packs": PACKS,
            "default_apps": default_apps(), "brand_agents": BRAND_AGENTS,
            "boot_guide": BOOT_GUIDE, "intune_timing": INTUNE_TIMING, "intune_steps": INTUNE_STEPS, "boot_mode": os.environ.get("KIRRA_BOOT_MODE", ""),
            "sections": SECTIONS,
            "debloat_catalogue": _debloat.catalogue() if _debloat else {},
            "customize_catalogue": _customize.catalogue() if _customize else {},
            "parity_sections": PARITY_SECTIONS,
            "essential8": _e8.catalogue() if _e8 else {},
            "kirrasecure": _ks.catalogue() if _ks else {},
            "kirraapps": _kapp.catalogue() if _kapp and hasattr(_kapp,"catalogue") else {},
            "sources": _src.source_options() if _src else {},
            "export_options": _src.export_options() if _src else {}}

# --------------------------------------------------------------- boot ISO flow
# Boot Kirra ISO/USB/PXE -> checklist BEFORE Windows Setup -> autounattend +
# first-boot script -> save to Deploy/USB -> select Windows ISO -> Setup.
# Offline works; profile queues and syncs to Deploy when network returns.
import hashlib, time
from xml.sax.saxutils import escape as _xml

BOOT_GUIDE = [
    "1. Boot the KirraRescue/KirraDeploy ISO, KirraBoot USB or PXE — Pre-Install opens first, before Windows.",
    "2. Device is detected (brand/model/serial). Complete name, brand agent, Intune add-or-skip, apps/packs, debloat profile.",
    "3. Summary generates autounattend.xml + first-boot script and saves profile (+ hash CSV if captured) to this USB and/or the Deploy server. Offline is fine — it syncs later.",
    "4. Select the Windows ISO: KirraBoot USB /ISO folder, Deploy Image Library, or export autounattend.xml to a USB root for manual Setup.",
    "5. Start Windows Setup with the answer file. Intune add: import hash + assign profile BEFORE OOBE. Skip: installation finishes normally.",
    "Secure Boot: Kirra boot media is not Microsoft-signed yet — disable Secure Boot or enrol the key (MOK) if the PC refuses to boot. Windows ISO boot via PXE uses the wimboot route; where unavailable, export to USB and run Setup manually. Windows ISO is never bundled — use your official ISO.",
]

def autounattend_xml(checklist, locale="en-AU", timezone="AUS Eastern Standard Time",
                     keyboard="en-AU", edition="", local_account="", local_password="", must_change_first_login=True):
    """autounattend.xml; local_password transient build-time only, never in profile/log/share."""
    name = _xml(checklist["computer_name"])
    loc, tz, kb = _xml(locale), _xml(timezone), _xml(keyboard)
    edition_xml = (f"<InstallFrom><MetaData wcm:action=\"add\"><Key>/IMAGE/NAME</Key>"
                   f"<Value>{_xml(edition)}</Value></MetaData></InstallFrom>") if edition else ""
    _cust = checklist.get("customize"); _acct = ((_cust.get("accounts") if isinstance(_cust, dict) else None) or checklist.get("accounts") or {})
    local_account = local_account or _acct.get("local_account") or _acct.get("user_name") or ""
    if must_change_first_login is None:
        must_change_first_login = _acct.get("must_change_first_login", True)
    _pw_xml = (f"<Password><Value>{_xml(local_password)}</Value><PlainText>true</PlainText></Password>" if local_password else "")
    account_xml = ""
    if local_account:
        account_xml = (f"<UserAccounts><LocalAccounts><LocalAccount wcm:action=\"add\">"
                       f"<Name>{_xml(local_account)}</Name><Group>Administrators</Group>{_pw_xml}"
                       f"</LocalAccount></LocalAccounts></UserAccounts>")
    _must_xml = ""
    if local_account and must_change_first_login:
        _must_xml = ("<FirstLogonCommands><SynchronousCommand wcm:action=\"add\"><Order>1</Order>"
                     f"<CommandLine>net user \"{_xml(local_account)}\" /logonpasswordchg:yes</CommandLine>"
                     "<Description>Local admin must change temporary password at first login</Description>"
                     "</SynchronousCommand></FirstLogonCommands>")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!-- KirraDeploy/KirraRescue Pre-Install answer file. Concept: Rasel Mahmud (KirraSyncAU). -->
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
 <settings pass="windowsPE">
  <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
   <SetupUILanguage><UILanguage>{loc}</UILanguage></SetupUILanguage>
   <InputLocale>{kb}</InputLocale><SystemLocale>{loc}</SystemLocale>
   <UILanguage>{loc}</UILanguage><UserLocale>{loc}</UserLocale>
  </component>
  <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
   <ImageInstall><OSImage>{edition_xml}<InstallToAvailablePartition>false</InstallToAvailablePartition></OSImage></ImageInstall>
   <UserData><AcceptEula>true</AcceptEula></UserData>
  </component>
 </settings>
 <settings pass="specialize">
  <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
   <ComputerName>{name}</ComputerName><TimeZone>{tz}</TimeZone>
  </component>
 </settings>
 <settings pass="oobeSystem">
  <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
   <OOBE><HideEULAPage>true</HideEULAPage><ProtectYourPC>3</ProtectYourPC></OOBE>
   {account_xml}
   {_must_xml}<FirstLogonCommands><SynchronousCommand wcm:action="add"><Order>2</Order>
    <CommandLine>powershell -NoProfile -ExecutionPolicy Bypass -File C:\\KirraDeploy\\first-boot.ps1</CommandLine>
    <Description>KirraDeploy first boot: name verify, brand agent, winget apps</Description>
   </SynchronousCommand></FirstLogonCommands>
  </component>
 </settings>
</unattend>
"""

def boot_bundle(checklist, windows_iso="", iso_source="", hardware_hash="",
                locale="en-AU", edition="", local_account="", local_password="", must_change_first_login=True):
    """All files + launch routes for starting Windows Setup from boot media."""
    profile = {k: v for k, v in dict(checklist).items() if "password" not in k.lower()}
    profile["windows_iso"] = windows_iso
    profile["iso_source"] = iso_source or ("kirraboot" if windows_iso else "manual-export")
    profile["created"] = int(time.time())
    files = {
        "autounattend.xml": autounattend_xml(checklist, locale=locale, edition=edition,
                                             local_account=local_account, local_password=local_password,
                                             must_change_first_login=must_change_first_login),
        "KirraPreInstall/first-boot.ps1": first_boot_script(checklist),
        "KirraPreInstall/preinstall-profile.json": json.dumps(profile, indent=2),
        "KirraPreInstall/README.txt": "\n".join(BOOT_GUIDE) + "\n\nSummary:\n" +
            "\n".join(checklist.get("summary") or []) + "\n",
    }
    if hardware_hash and checklist["device"].get("serial"):
        files["KirraPreInstall/AutopilotHWID.csv"] = hash_csv(
            checklist["device"]["serial"], "", hardware_hash,
            checklist["intune"].get("group_tag", "KirraDeploy"))
    iso_name = pathlib.PurePath(windows_iso.replace("\\", "/")).name if windows_iso else "Windows.iso"
    return {"files": files, "profile": profile, "guide": BOOT_GUIDE,
            "sha256": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()},
            "launch": {
                "winpe": ("In WinPE with the Windows ISO mounted/extracted: "
                          "setup.exe /unattend:X:\\autounattend.xml  (X: = answer-file drive). "
                          "Copy KirraPreInstall\\first-boot.ps1 to C:\\KirraDeploy\\ during Setup via $OEM$ or first logon."),
                "pxe_wimboot": ("PXE: iPXE wimboot loads boot.wim + BCD + boot.sdi from the Deploy server; "
                                "answer file served at /preinstall/autounattend.xml. Secure Boot needs signed shim/MOK or disable."),
                "manual_usb": ("Export autounattend.xml to the root of a USB stick, boot official Windows media, "
                               "Setup picks the answer file up automatically."),
                "kirraboot_iso": f"KirraBoot /ISO/{iso_name} selected in boot menu; answer file on KIRRA_ISOS root.",
            },
            "offline": "Profile + hash CSV saved on USB now; syncs to Deploy server when network is available. No credentials stored."}

def export_bundle(bundle, dest_dir):
    """Write bundle to USB root / folder. Returns written paths. Never formats."""
    dest = pathlib.Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for rel, content in bundle["files"].items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        written.append(str(p))
    return written

def find_windows_isos(roots):
    """Scan KirraBoot /ISO folders + Deploy library paths for Windows ISOs."""
    found = []
    for root in roots or []:
        base = pathlib.Path(root)
        if not base.exists():
            continue
        count = 0
        for p in sorted(base.rglob("*.iso")):
            count += 1
            if count > 200:
                break
            found.append({"name": p.name, "path": str(p), "size": p.stat().st_size,
                          "source": "kirraboot" if "ISO" in p.parts else "library"})
    return found

def sync_payload(checklist, hardware_hash=""):
    """Offline queue item to POST to Deploy /api/preinstall when online."""
    return {"action": "submit", "checklist": checklist, "hardware_hash": hardware_hash,
            "queued_at": int(time.time()), "source": "boot-iso"}

# --------------------------------------------------------------- Intune timing
# WHEN: hash capture + import/Graph push happens BEFORE Windows installation
# (boot wizard). Actual Intune ENROLMENT cannot happen before install — there
# is no Windows OS yet. Enrolment happens during OOBE at first work sign-in
# after Windows installs; the Autopilot profile assigned to the hash applies
# then. Hash not imported before OOBE = normal install, manual enrol after.
INTUNE_TIMING = [
    "Before installation (boot wizard): capture hash, Connect Intune, Push hash, wait sync + profile assigned = Ready.",
    "During OOBE after Windows installs: user signs in with work account — device enrols in Intune automatically, Autopilot profile applies.",
    "Cannot enrol before installation: no Windows OS exists yet to enrol. Pre-registering the hash is what makes OOBE enrolment automatic.",
    "Hash not imported before OOBE: normal Windows install finishes, then enrol manually Settings > Accounts > Access work or school.",
]
INTUNE_STEPS = ["connect", "push-hash", "waiting-sync-profile", "ready", "start-installation", "oobe-enrolment"]

def intune_flow_state(choice="skip", connected=False, pushed=False, synced=False, profile_assigned=False):
    if choice == "skip":
        return {"choice": "skip", "step": "start-installation", "ready": True,
                "message": "Skip Intune: start Windows installation now, finishes normally, enrol manually later if wanted."}
    if not connected:
        step, msg = "connect", "Connect Intune: admin device-code sign-in (no credentials stored by Kirra)."
    elif not pushed:
        step, msg = "push-hash", "Connected. Push hash to Intune with Group Tag."
    elif not (synced and profile_assigned):
        step, msg = "waiting-sync-profile", "Hash pushed. Waiting for Intune sync + Autopilot profile assigned — check status, do not start OOBE yet."
    else:
        step, msg = "ready", "Ready: hash imported, synced, profile assigned. Start Windows installation; enrolment happens at OOBE work sign-in."
    return {"choice": "add", "step": step, "ready": step == "ready", "message": msg,
            "steps": INTUNE_STEPS, "timing": INTUNE_TIMING}

def graph_device_code_request(tenant="common", client_id=""):
    """Microsoft identity device-code sign-in request (admin signs in on phone/PC).
    client_id = tenant's app registration with DeviceManagementServiceConfig
    permissions; Kirra stores no credentials, token lives in memory only."""
    if not client_id:
        return {"ok": False, "error": "Intune app (client) ID required — create app registration with "
                "DeviceManagementServiceConfig.ReadWrite.All + DeviceManagementManagedDevices.ReadWrite.All, "
                "or use CSV import guide instead. No credentials are stored."}
    return {"ok": True, "method": "POST",
            "url": f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/devicecode",
            "form": {"client_id": client_id,
                     "scope": "https://graph.microsoft.com/DeviceManagementServiceConfig.ReadWrite.All "
                              "https://graph.microsoft.com/DeviceManagementManagedDevices.ReadWrite.All offline_access"},
            "guide": "Open microsoft.com/devicelogin, enter the code, sign in as Intune admin, approve. Then Push hash."}

def graph_push_hash_payload(serial, hardware_hash, group_tag="KirraDeploy"):
    if not serial or not hardware_hash:
        raise ValueError("serial + hardware hash required to push to Intune")
    return {"method": "POST",
            "url": "https://graph.microsoft.com/v1.0/deviceManagement/importedWindowsAutopilotDeviceIdentities",
            "body": {"@odata.type": "#microsoft.graph.importedWindowsAutopilotDeviceIdentity",
                     "serialNumber": serial, "hardwareIdentifier": hardware_hash,
                     "groupTag": group_tag, "state": {"deviceImportStatus": "pending"}}}

def graph_status_request(serial):
    return {"method": "GET",
            "url": "https://graph.microsoft.com/v1.0/deviceManagement/windowsAutopilotDeviceIdentities"
                   f"?$filter=contains(serialNumber,'{serial}')",
            "ready_when": "device found + deploymentProfileAssignmentStatus = assigned"}
