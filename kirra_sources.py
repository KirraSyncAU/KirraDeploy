#!/usr/bin/env python3
"""KirraDeploy ISO sources + export destinations (shared Pre-Install / OEM).

One picker everywhere (Rasel 30 Dec 2026):
  Source:  server/NAS browse · This computer picker/upload ·
           network share (UNC / mounted SMB-NFS) · rclone/cloud remote ·
           official https download link
  Export:  server/NAS folder browse · This computer save/download ·
           network share folder · rclone/cloud remote

Honest rules: a Windows ISO is never bundled — the user supplies their own
official ISO. Cloud credentials are never stored by Kirra: rclone uses the
user's own `rclone config`. Server browse is confined to allowed roots;
on the Windows portable/installed app the user's own drives are the roots.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""
import hashlib, os, re, shutil, subprocess
from pathlib import Path

VERSION = "0.5.9"


def fmt_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def app_dir():
    return Path(__file__).resolve().parent


def is_portable():
    return (os.environ.get("KIRRADEPLOY_PORTABLE") == "1"
            or os.environ.get("KIRRA_PORTABLE") == "1"
            or "--portable" in __import__("sys").argv
            or (app_dir() / "portable.flag").exists())


def default_data_dir():
    """Config/data beside the folder when portable; ProgramData installed;
    /srv/kirra-apps on KirraNAS/Linux. Env always wins."""
    env = os.environ.get("KIRRADEPLOY_DATA")
    if env:
        return Path(env)
    if is_portable():
        return app_dir() / "data"
    if os.name == "nt":
        return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "KirraOEMBuilder"
    return Path("/srv/kirra-apps/kirradeploy")


def browse_roots(extra=None):
    """Allowed browse roots for this install."""
    env = os.environ.get("KIRRADEPLOY_BROWSE_ROOTS", "")
    roots = [Path(p) for p in env.split(os.pathsep) if p.strip()]
    if roots:
        return roots + [Path(p) for p in (extra or [])]
    if os.name == "nt":
        # Windows OEMBuilder (portable or installed): the user's own PC.
        home = Path.home()
        roots = [home, home / "Downloads", home / "Desktop",
                 home / "Documents", default_data_dir()]
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            drive = Path(f"{letter}:\\")
            if drive.exists():
                roots.append(drive)
        return roots + [Path(p) for p in (extra or [])]
    return [Path(p) for p in ("/srv", "/mnt", "/home", "/media",
                              "/srv/kirra-apps/kirradeploy")] + \
        [Path(p) for p in (extra or [])]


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


def safe_path(path, must_exist=True, extra_roots=None):
    """Resolve a user path inside allowed roots (or a UNC network share on
    Windows, which the user typed explicitly). Refuse everything else."""
    if not path or "\x00" in str(path):
        return None
    text = str(path).strip()
    if os.name == "nt" and text.startswith("\\\\"):
        # Explicit UNC share the user typed, e.g. \\NAS\isos\Win11.iso
        p = Path(text)
        return p if (p.exists() or not must_exist) else None
    roots = browse_roots(extra_roots) + [default_data_dir()]
    rp = _under(text, roots)
    if rp is None:
        return None
    if must_exist and not rp.exists():
        return None
    return rp


def roots_label():
    if os.name == "nt":
        return "This computer (your drives) + network shares (\\\\NAS\\share)"
    return "/srv, /mnt, /home, /media (NAS shares mounted there)"


def browse(path="", extra_roots=None):
    roots = browse_roots(extra_roots)
    if not path:
        entries = []
        seen = set()
        for r in roots:
            if r.exists() and str(r) not in seen:
                seen.add(str(r))
                entries.append({"name": str(r), "path": str(r),
                                "dir": True, "size": "", "kind": "root"})
        return {"ok": True, "path": "", "parent": "", "entries": entries,
                "roots": [str(r) for r in roots],
                "message": f"Browse: {roots_label()}"}
    rp = safe_path(path, extra_roots=extra_roots)
    if rp is None or not rp.is_dir():
        return {"ok": False,
                "error": f"Folder not allowed or not found. Browse under {roots_label()}."}
    entries = []
    try:
        children = sorted(rp.iterdir(),
                          key=lambda c: (not c.is_dir(), c.name.lower()))[:500]
    except OSError as e:
        return {"ok": False, "error": f"Cannot read folder: {e}"}
    for child in children:
        try:
            is_dir = child.is_dir()
            entries.append({
                "name": child.name, "path": str(child), "dir": is_dir,
                "size": "" if is_dir else fmt_bytes(child.stat().st_size),
                "size_bytes": 0 if is_dir else child.stat().st_size,
                "iso": child.suffix.lower() == ".iso",
                "kind": "dir" if is_dir else "file"})
        except OSError:
            continue
    parent = ""
    if rp.parent != rp and safe_path(str(rp.parent), extra_roots=extra_roots):
        parent = str(rp.parent)
    return {"ok": True, "path": str(rp), "parent": parent, "entries": entries,
            "roots": [str(r) for r in roots]}


# ------------------------------------------------------------------- rclone
_RCLONE_REMOTE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}:.*$", re.S)


def rclone_path():
    found = shutil.which("rclone")
    if found:
        return found
    for cand in (app_dir() / "tools" / "rclone.exe", app_dir() / "tools" / "rclone"):
        if cand.exists():
            return str(cand)
    return ""


def valid_rclone_target(target):
    """remote:path with a plain remote name; no flags/shell tricks."""
    t = str(target or "").strip()
    if not t or t.startswith("-") or "\x00" in t or "\n" in t:
        return False
    if not _RCLONE_REMOTE_RE.match(t):
        return False
    remote = t.split(":", 1)[0]
    return remote.lower() not in ("http", "https", "ftp")


def rclone_remotes(runner=None):
    exe = rclone_path()
    if not exe and runner is None:
        return {"ok": False, "available": False, "remotes": [],
                "error": "rclone is not installed on this machine.",
                "guide": ("Install rclone (Windows: Get-Tools / winget "
                          "Rclone.Rclone; Linux: apt install rclone), then run "
                          "`rclone config` once to connect your cloud/NAS. "
                          "Kirra never stores your cloud credentials.")}
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True,
                                                text=True, timeout=30))
    try:
        r = run([exe or "rclone", "listremotes"])
    except Exception as e:
        return {"ok": False, "available": bool(exe), "remotes": [],
                "error": f"rclone listremotes failed: {e}",
                "guide": "Run `rclone config` to connect a cloud/NAS remote."}
    remotes = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    return {"ok": True, "available": True, "remotes": remotes,
            "guide": ("Pick a remote, browse to your ISO, Fetch copies it here "
                      "with progress + SHA-256." if remotes else
                      "No rclone remotes yet — run `rclone config` once to "
                      "connect OneDrive/Google Drive/S3/SMB/SFTP etc. Kirra "
                      "never stores your cloud credentials.")}


def parse_rclone_lsf(text):
    """Parse `rclone lsf --format sp` style output (also plain names)."""
    entries = []
    for ln in (text or "").splitlines():
        ln = ln.rstrip("\n")
        if not ln.strip():
            continue
        size = ""
        name = ln
        if ";" in ln:
            name, _, size = ln.rpartition(";")
            size = size.strip()
        is_dir = name.endswith("/")
        entries.append({"name": name.rstrip("/"), "dir": is_dir,
                        "size": fmt_bytes(int(size)) if size.isdigit() else "",
                        "iso": name.lower().endswith(".iso")})
    return entries


def rclone_list(target, runner=None):
    if not valid_rclone_target(target):
        return {"ok": False, "error": "Pick an rclone remote like  mycloud:ISOs  "
                                      "(remote name, colon, folder)."}
    exe = rclone_path()
    if not exe and runner is None:
        return rclone_remotes()
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True,
                                                text=True, timeout=60))
    try:
        r = run([exe or "rclone", "lsf", "--format", "sp", "--separator", ";",
                 str(target).strip()])
    except Exception as e:
        return {"ok": False, "error": f"rclone list failed: {e}"}
    if getattr(r, "returncode", 0):
        return {"ok": False,
                "error": "rclone could not list that remote/folder: "
                         + (r.stderr or r.stdout or "")[:300]}
    base = str(target).strip()
    entries = parse_rclone_lsf(r.stdout)
    for e in entries:
        e["path"] = base.rstrip("/") + "/" + e["name"] + ("/" if e["dir"] else "")
    return {"ok": True, "path": base, "entries": entries}


# ------------------------------------------------------------- source picker
def source_options():
    """The one ISO-source picker shown in Pre-Install and OEM Builder."""
    return {
        "ok": True,
        "options": [
            {"id": "server", "icon": "🗄", "label": "Browse server / NAS",
             "guide": f"Pick an ISO already on {roots_label()}."},
            {"id": "this-computer", "icon": "💻", "label": "This computer",
             "guide": "Pick the ISO file on the computer you are browsing "
                      "from — it uploads here with progress, then Inspect "
                      "shows SHA-256 + editions."},
            {"id": "network", "icon": "🌐", "label": "Network share",
             "guide": "Type a share path — Windows \\\\NAS\\isos\\Win11.iso, "
                      "or a mounted SMB/NFS folder under /mnt or /media."},
            {"id": "rclone", "icon": "☁", "label": "rclone / cloud",
             "guide": "Fetch from your own rclone remote (OneDrive, Google "
                      "Drive, S3, SFTP, SMB…). Kirra stores no cloud "
                      "credentials; run `rclone config` once."},
            {"id": "download", "icon": "⬇", "label": "Official download link",
             "guide": "Paste the official Microsoft direct https link. "
                      "Downloaded with progress + SHA-256."},
        ],
        "never_bundled": "Windows ISO is never bundled or redistributed — "
                         "you supply your own official ISO.",
        "rclone": rclone_remotes(),
    }


def export_options():
    return {
        "ok": True,
        "options": [
            {"id": "server", "icon": "🗄", "label": "Server / NAS folder",
             "guide": f"Copy into a folder under {roots_label()}, checksum "
                      "verified after copy."},
            {"id": "this-computer", "icon": "💻", "label": "This computer",
             "guide": "Save/download to the computer you are browsing from "
                      "(save-picker where the browser supports it)."},
            {"id": "network", "icon": "🌐", "label": "Network share folder",
             "guide": "Copy to \\\\NAS\\share\\folder or a mounted SMB/NFS folder."},
            {"id": "rclone", "icon": "☁", "label": "rclone / cloud",
             "guide": "Upload to your own rclone remote with progress. "
                      "Kirra stores no cloud credentials."},
        ],
    }


# ---------------------------------------------------------------- export plan
def export_plan(source_path, dest_kind, dest, overwrite=False,
                extra_roots=None):
    """Pure plan + refusals for exporting a built ISO / bundle file.

    Returns steps the UI shows before anything moves. Never overwrites the
    source, never writes outside allowed roots (server/network), validates
    rclone targets, and always ends with a SHA-256 verify step.
    """
    kind = str(dest_kind or "").strip().lower()
    if kind not in ("server", "this-computer", "network", "rclone"):
        return {"ok": False, "error": "Choose an export destination: server/NAS "
                                      "folder, This computer, network share, "
                                      "or rclone/cloud."}
    src = safe_path(source_path, extra_roots=extra_roots) if source_path else None
    if src is None or not src.is_file():
        return {"ok": False, "error": "Export source not found (build or pick "
                                      "the ISO first)."}
    plan = {"ok": True, "kind": kind, "source": str(src), "name": src.name,
            "size": fmt_bytes(src.stat().st_size),
            "size_bytes": src.stat().st_size, "overwrite": bool(overwrite),
            "steps": [f"Read {src.name} ({fmt_bytes(src.stat().st_size)})"]}
    if kind == "this-computer":
        plan.update({"dest": src.name,
                     "download_url": "/api/download?path=" + str(src)})
        plan["steps"] += ["Browser save/download to This computer",
                          "Compare the SHA-256 shown here after saving"]
        return plan
    if kind == "rclone":
        target = str(dest or "").strip()
        if not valid_rclone_target(target):
            return {"ok": False, "error": "Enter an rclone destination like  "
                                          "mycloud:ISOs/  (remote name, colon, folder)."}
        if not target.endswith("/") and not target.lower().endswith(".iso"):
            target += "/"
        final = target if target.lower().endswith(".iso") else target + src.name
        plan.update({"dest": final, "rclone_target": final})
        plan["steps"] += [f"rclone copyto → {final} (progress shown)",
                          "rclone check / SHA-256 verify where the remote supports it"]
        if not rclone_path():
            plan["warning"] = ("rclone is not installed here yet — install it "
                               "(Get-Tools / winget Rclone.Rclone / apt install "
                               "rclone) and run `rclone config` first.")
        return plan
    # server / network folder
    dest_text = str(dest or "").strip()
    if not dest_text:
        return {"ok": False, "error": "Browse to (or type) the destination folder."}
    dest_dir = safe_path(dest_text, must_exist=False, extra_roots=extra_roots)
    if dest_dir is None:
        return {"ok": False,
                "error": f"Destination folder is outside allowed folders "
                         f"({roots_label()})."}
    final = dest_dir / src.name
    if final.resolve() == src.resolve():
        return {"ok": False, "error": "Destination is the source file itself — "
                                      "refused. Pick a different folder."}
    if src.resolve() in final.resolve().parents:
        return {"ok": False, "error": "Destination is inside the source — refused."}
    if final.exists() and not overwrite:
        return {"ok": False, "exists": True, "dest": str(final),
                "error": f"{src.name} already exists in that folder. Tick "
                         "overwrite or pick another folder."}
    try:
        free = shutil.disk_usage(dest_dir if dest_dir.exists()
                                 else dest_dir.parent).free
    except OSError:
        free = None
    if free is not None and free < src.stat().st_size:
        return {"ok": False, "error": f"Not enough free space in {dest_dir} "
                                      f"({fmt_bytes(free)} free, need "
                                      f"{fmt_bytes(src.stat().st_size)})."}
    plan.update({"dest": str(final), "dest_dir": str(dest_dir),
                 "free": fmt_bytes(free) if free is not None else ""})
    plan["steps"] += [f"Copy → {final} (progress shown)",
                      "SHA-256 verify the copy matches the source"]
    return plan


def sha256_file(path, progress=None):
    h, done = hashlib.sha256(), 0
    total = Path(path).stat().st_size
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


def copy_with_progress(src, dest, progress=None, cancel=None):
    """Copy + hash in one pass; returns sha256 of the copy. Temp-then-rename
    so a cancelled export never leaves a half ISO looking finished."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".kirra-part")
    h, done, total = hashlib.sha256(), 0, src.stat().st_size
    try:
        with open(src, "rb") as fin, open(tmp, "wb") as fout:
            while True:
                if cancel and cancel():
                    raise ValueError("Export cancelled.")
                chunk = fin.read(1024 * 1024)
                if not chunk:
                    break
                fout.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return h.hexdigest()
