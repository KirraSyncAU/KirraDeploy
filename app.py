#!/usr/bin/env python3
"""KirraDeploy v1 — deploy any OS image to any machine (port 8773).

Separate server app: installed from KirraNAS it auto-connects to This
KirraNAS with SSO; standalone it has its own login + agent token.
Windows ISO is never bundled — user supplies their own official ISO/image.
Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah.
MIT. KirraSyncAU@gmail.com
"""
import argparse, hashlib, hmac, json, os, pathlib, secrets, shutil, socket
import threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
try:
    import account_recovery as _acct
except Exception:
    _acct = None
try:
    import oem as _oem
except Exception:
    _oem = None
try:
    import preinstall as _pre
except Exception:
    _pre = None
try:
    import kirra_sources as _src
except Exception:
    _src = None
try:
    import postinstall as _post
except Exception:
    _post = None
POSTJOBS = {}

VERSION = "0.5.9"
PORT = 8773
# Portable Windows zip: config/data beside the folder (portable.flag).
# Installed Windows: ProgramData. KirraNAS/Linux: /srv/kirra-apps.
DATA = _src.default_data_dir() if _src else pathlib.Path(
    os.environ.get("KIRRADEPLOY_DATA", "/srv/kirra-apps/kirradeploy"))
PORTABLE = bool(_src and _src.is_portable())
# Portable = NO login, local-only (Rasel 31 Dec 2026); installed/NAS keeps
# login + SSO. Optional lock: config portable_lock / env *_PORTABLE_LOCK=1.
def portable_lock():
    return bool(PORTABLE and (os.environ.get("KIRRADEPLOY_PORTABLE_LOCK") == "1"
                or os.environ.get("KIRRA_PORTABLE_LOCK") == "1"
                or load_cfg().get("portable_lock")))
def portable_no_login():
    return bool(PORTABLE and not portable_lock())
def _loopback(addr):
    return str(addr) in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
try:
    DATA.mkdir(parents=True, exist_ok=True)
except Exception:
    DATA = pathlib.Path.home() / ".kirradeploy"; DATA.mkdir(parents=True, exist_ok=True)
CFG_PATH = DATA / "config.json"
JOURNAL = DATA / "journal.jsonl"
STATE_PATH = DATA / "state.json"
SESSIONS = {}
LOCK = threading.Lock()

def load_cfg():
    try: return json.loads(CFG_PATH.read_text())
    except Exception:
        return {"users": {}, "acl": {"allow": [], "deny": []}, "token_hash": "",
                "nas_url": os.environ.get("KIRRANAS_URL", "")}
def save_cfg(c): CFG_PATH.write_text(json.dumps(c, indent=2))
def load_state():
    try: return json.loads(STATE_PATH.read_text())
    except Exception: return {"images": [], "hosts": [], "jobs": [], "profiles": []}
def save_state(s): STATE_PATH.write_text(json.dumps(s, indent=2))
def journal(event, detail="", actor="system"):
    with LOCK:
        with open(JOURNAL, "a") as f:
            f.write(json.dumps({"ts": int(time.time()), "event": event,
                                "detail": detail, "actor": actor}) + "\n")
def read_journal(n=200):
    try: lines = JOURNAL.read_text().strip().splitlines()[-n:]
    except Exception: return []
    out = []
    for ln in lines:
        try: out.append(json.loads(ln))
        except Exception: pass
    return list(reversed(out))
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 120000).hex()
def check_pw(pw, stored):
    try: return hmac.compare_digest(hash_pw(pw, stored.split("$")[0]), stored)
    except Exception: return False
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024: return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"

# ---------------------------------------------------------------- PXE config
def pxe_configs(server_ip, images):
    """Generate dnsmasq + iPXE menu + TFTP layout. Pure text, no writes."""
    menu = ["#!ipxe", "set menu-timeout 10000", ":start",
            "menu KirraDeploy — Pre-Install first, then deploy",
            "item preinstall Pre-Install Checklist (before Windows: name/agent/Intune/apps)"]
    for i, img in enumerate(images):
        menu.append(f"item img{i} {img['name']} ({img.get('os','OS')}, {img.get('size_h','')})")
    menu += ["item shell iPXE shell", "item reboot Reboot",
             "choose --timeout ${menu-timeout} target && goto ${target}"]
    menu += [":preinstall",
             "echo Booting Kirra boot agent — Pre-Install wizard opens before Windows Setup",
             f"kernel http://{server_ip}:{PORT}/boot/vmlinuz initrd=initrd.img "
             f"kirradeploy.server={server_ip}:{PORT} kirra.preinstall=1",
             f"initrd http://{server_ip}:{PORT}/boot/initrd.img", "boot", "goto start"]
    for i, img in enumerate(images):
        if str(img.get("os","")).lower().startswith("win"):
            menu += [f":img{i}",
                     f"echo Windows Setup via wimboot kirradeploy.image={img['id']} — answer file from Pre-Install checklist",
                     f"kernel http://{server_ip}:{PORT}/boot/wimboot",
                     f"initrd http://{server_ip}:{PORT}/boot/{img['id']}/BCD BCD",
                     f"initrd http://{server_ip}:{PORT}/boot/{img['id']}/boot.sdi boot.sdi",
                     f"initrd http://{server_ip}:{PORT}/boot/{img['id']}/boot.wim boot.wim",
                     "boot", "goto start"]
            continue
        menu += [f":img{i}",
                 f"echo Deploying {img['name']} — KirraRescue boot agent will apply it",
                 f"kernel http://{server_ip}:{PORT}/boot/vmlinuz initrd=initrd.img "
                 f"kirradeploy.server={server_ip}:{PORT} kirradeploy.image={img['id']}",
                 f"initrd http://{server_ip}:{PORT}/boot/initrd.img", "boot", "goto start"]
    menu += [":shell", "shell", "goto start", ":reboot", "reboot"]
    dnsmasq = f"""# KirraDeploy PXE — add to dnsmasq (proxyDHCP: your router keeps giving IPs)
port=0
dhcp-range={server_ip},proxy
dhcp-boot=tag:!ipxe,undionly.kpxe
dhcp-boot=tag:ipxe,http://{server_ip}:{PORT}/boot/menu.ipxe
dhcp-match=set:ipxe,175
enable-tftp
tftp-root=/srv/kirra-apps/kirradeploy/tftp
"""
    return {"menu_ipxe": "\n".join(menu) + "\n", "dnsmasq": dnsmasq,
            "tftp_layout": ["tftp/undionly.kpxe (BIOS)", "tftp/ipxe.efi (UEFI)",
                            "boot/menu.ipxe (served by KirraDeploy)",
                            "boot/vmlinuz + boot/initrd.img (KirraRescue boot agent)"],
            "notes": ["ProxyDHCP: no change to your router/DHCP server.",
                      "UEFI: point DHCP option 67 to ipxe.efi, or use proxyDHCP above.",
                      "Windows images: user-supplied official ISO/image only, never bundled.",
                      "Pre-Install first: PXE menu boots checklist before Windows; autounattend.xml + first-boot script generated there, profile/hash sync to this server (offline queues on USB).",
                      "Windows PXE uses wimboot (boot.wim/BCD/boot.sdi extracted from your ISO into boot/<image-id>/). Secure Boot: signed shim/MOK or disable — Kirra media is not Microsoft-signed yet."]}

def discovery_info():
    """What KirraRescue boot ISO finds via mDNS (_kirradeploy._tcp) or manual IP."""
    return {"service": "kirradeploy", "version": VERSION, "port": PORT,
            "portable": PORTABLE, "data_dir": str(DATA),
            "hostname": socket.gethostname(),
            "mdns": "_kirradeploy._tcp.local",
            "connect": "login or per-machine token",
            "api": "/api/discover"}

# ---------------------------------------------------------------- deploy jobs
def create_job(state, host_id, image_id, profile_id=""):
    host = next((h for h in state["hosts"] if h["id"] == host_id), None)
    image = next((i for i in state["images"] if i["id"] == image_id), None)
    if not host: raise ValueError("host not found — add it in Hosts first")
    if not image: raise ValueError("image not found — add it in Image Library first")
    job = {"id": secrets.token_hex(6), "host": host["name"], "host_id": host_id,
           "image": image["name"], "image_id": image_id, "profile_id": profile_id,
           "status": "queued", "progress": 0, "stage": "waiting for machine to boot",
           "created": int(time.time()), "log": ["queued — boot the machine from PXE/USB"]}
    state["jobs"].append(job)
    return job

def job_progress(state, job_id, progress, stage=""):
    job = next((j for j in state["jobs"] if j["id"] == job_id), None)
    if not job: raise ValueError("job not found")
    job["progress"] = max(0, min(100, int(progress)))
    if stage: job["stage"] = stage; job["log"].append(stage)
    job["status"] = "done" if job["progress"] >= 100 else "deploying"
    if job["status"] == "done": job["log"].append("deploy complete — post-deploy profile applied")
    return job

# ---------------------------------------------------------------- HTTP
PAGE = """<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>KirraDeploy — Deploy any OS</title><link rel="icon" type="image/png" href="/assets/icon.png"><link rel="shortcut icon" href="/favicon.ico"><script>try{document.documentElement.dataset.theme=localStorage.getItem('kirra-theme')||'kirra'}catch(e){document.documentElement.dataset.theme='kirra'}</script><style>
/* Themes (Rasel 23:51): selector persists; status colours FIXED in every theme */
:root,[data-theme=kirra]{--bg:#1b0f33;--bg2:#160a2e;--surface:#2a1454;--surface2:#241047;--surface3:#3b1d73;--border:#4a2a8a;--text:#f4efff;--muted:#c9b8f5;--accent:#f2b63c;--accent2:#7c3aed;--good-bg:#123a2e}
[data-theme=dark]{--bg:#0f172a;--bg2:#020617;--surface:#1e293b;--surface2:#16213a;--surface3:#334155;--border:#475569;--text:#e2e8f0;--muted:#94a3b8;--accent:#f2b63c;--accent2:#2563eb;--good-bg:#052e22}
[data-theme=light]{--bg:#f4f1fb;--bg2:#e9e2f7;--surface:#ffffff;--surface2:#efe9fb;--surface3:#ddd0f5;--border:#b7a3e0;--text:#241047;--muted:#5b4a86;--accent:#b7791f;--accent2:#6d28d9;--good-bg:#dcfce7}
[data-theme=midnight]{--bg:#050816;--bg2:#02040d;--surface:#0b1226;--surface2:#0a0f22;--surface3:#16213a;--border:#26365e;--text:#dbeafe;--muted:#93a7c9;--accent:#f2b63c;--accent2:#2563eb;--good-bg:#052e22}
[data-theme=teal]{--bg:#04201d;--bg2:#021512;--surface:#07332e;--surface2:#062a26;--surface3:#0b4a42;--border:#147a6e;--text:#e6fff9;--muted:#9fd8cf;--accent:#f2b63c;--accent2:#0d9488;--good-bg:#064e3b}
/* Semantic status: identical green/yellow/red/blue in ALL themes, badge contrast */
:root{--status-good:#16a34a;--status-caution:#eab308;--status-bad:#dc2626;--status-info:#2563eb}
.good,.st-good{background:var(--status-good)!important;color:#fff!important;border-radius:999px;padding:1px 9px;font-weight:700}
.caution,.st-caution{background:var(--status-caution)!important;color:#111!important;border-radius:999px;padding:1px 9px;font-weight:700}
.bad,.st-bad{background:var(--status-bad)!important;color:#fff!important;border-radius:999px;padding:1px 9px;font-weight:700}
.info,.st-info{background:var(--status-info)!important;color:#fff!important;border-radius:999px;padding:1px 9px;font-weight:700}
.logchart div{background:var(--status-good)}.logchart div.err{background:var(--status-bad)}
#themesel{padding:5px;border-radius:999px}

*{box-sizing:border-box}body{font-family:system-ui;margin:0;background:var(--bg);color:var(--text)}
header{display:flex;gap:12px;align-items:center;padding:10px 16px;background:var(--surface);position:sticky;top:0;z-index:30;min-height:64px}
header img{width:40px;height:40px;border-radius:8px}
/* Top first-row menu + left column menu (Rasel 23:18), both sticky, synced active */
#topmenu{display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:7px 14px;background:var(--surface2);border-bottom:1px solid var(--surface3);position:sticky;top:64px;z-index:29}
#topmenu button{background:var(--surface3);border:1px solid var(--border);border-radius:999px;padding:6px 13px;font-size:13px;white-space:nowrap}
#topmenu button:hover{border-color:var(--accent)}
#topmenu button.on{background:var(--accent);color:var(--bg);font-weight:700;border-color:var(--accent)}
#layout{display:grid;grid-template-columns:200px minmax(0,1fr);align-items:start}
/* Left column = submenu of the selected main-menu page (starred main first) */
#submenu{display:flex;flex-direction:column;gap:6px;padding:14px 10px;background:var(--surface2);position:sticky;top:112px;height:calc(100vh - 112px - 52px);overflow-y:auto;overscroll-behavior:contain;align-self:start}
#submenu .subhead{font-weight:800;color:var(--accent);padding:2px 6px 6px;font-size:13px;text-transform:uppercase;letter-spacing:.04em}
#submenu button{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:9px 12px;text-align:left;color:var(--text)}
#submenu button:hover{border-color:var(--accent)}
#submenu button.star{border-color:var(--accent);font-weight:700;background:var(--surface3)}
button{background:var(--accent2);color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer}
button.ghost{background:var(--surface3)} main{padding:16px;max-width:1100px;margin:auto}
.card{background:var(--surface);border-radius:12px;padding:16px;margin:12px 0}
input,select,textarea{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px;margin:4px}
pre{white-space:pre-wrap;background:var(--bg2);padding:12px;border-radius:8px;overflow:auto}
.bar{height:14px;background:var(--surface3);border-radius:7px}.bar i{display:block;height:100%;background:var(--status-good);border-radius:7px}
small{color:var(--muted)} .dock{position:fixed;right:14px;bottom:64px;display:flex;gap:6px}
.gauges{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
.gauge{background:var(--bg);border:1px solid var(--surface3);border-radius:14px;padding:14px;text-align:center}
.gauge .big{font-size:30px;font-weight:800}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px}
.diskcard{background:var(--bg);border:1px solid var(--surface3);border-radius:16px;padding:16px;word-break:break-word}
.donut{width:74px;height:74px;border-radius:50%;display:grid;place-items:center;font-weight:800;font-size:13px;flex:none}
.donut b{background:var(--bg);border-radius:50%;width:54px;height:54px;display:grid;place-items:center}
.partbar{display:flex;height:26px;border-radius:8px;overflow:hidden;background:var(--bg2);margin:10px 0 4px}
.partbar div{min-width:3px;display:grid;place-items:center;font-size:10px;color:var(--bg);font-weight:700}
.chip{display:inline-block;padding:2px 10px;border-radius:999px;background:var(--surface);border:1px solid var(--accent);margin:2px;font-size:12px}
#taskbar{position:fixed;left:0;right:0;bottom:0;background:var(--bg2);padding:8px 16px;display:flex;gap:14px;align-items:center}
#taskbar .bar{flex:1;max-width:420px}
.guide{background:var(--good-bg);border:1px solid var(--status-good);border-radius:12px;padding:12px;margin:10px 0}
body.advanced .guide{display:none}
.dropzone{border:2px dashed var(--border);border-radius:14px;padding:18px;margin:10px 0;text-align:center;color:var(--muted)}
.dropzone.over{border-color:var(--status-good);background:var(--good-bg);color:#fff}
.logchart{display:flex;gap:4px;align-items:flex-end;height:70px;margin:10px 0}
.logchart div{flex:1;background:var(--status-good);border-radius:4px 4px 0 0;min-height:4px}
body{padding-bottom:64px}
.togglegrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin:8px 0}
.togglecard{background:var(--bg);border:1px solid var(--surface3);border-radius:14px;padding:12px;display:block;cursor:pointer}
.togglecard:has(input:checked){border-color:var(--status-good);background:var(--good-bg)}
.togglecard small{display:block;margin-top:4px}
.seccard{scroll-margin-top:170px}
.srcgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px;margin:8px 0}
.srccard{background:var(--bg);border:1px solid var(--surface3);border-radius:14px;padding:12px;text-align:left;color:var(--text);width:100%}
.srccard.on{border-color:var(--accent);background:var(--surface3)}
.browselist{max-height:260px;overflow:auto;background:var(--bg2);border-radius:10px;padding:8px;margin:8px 0}
.browselist button{display:block;width:100%;text-align:left;background:transparent;color:var(--text);padding:6px 8px;border-radius:8px}
.browselist button:hover{background:var(--surface)}
.sumbar{position:sticky;bottom:58px;background:var(--good-bg);border:1px solid var(--status-good);border-radius:12px;padding:10px 14px;margin:12px 0;z-index:15}
.card{scroll-margin-top:170px}
@media(max-width:760px){#layout{grid-template-columns:minmax(0,1fr)}
#submenu{flex-direction:row;flex-wrap:nowrap;overflow-x:auto;overflow-y:hidden;height:auto;top:106px;z-index:20;padding:8px;-webkit-overflow-scrolling:touch}
#submenu .subhead{display:none}#submenu button{flex:none;white-space:nowrap;border-radius:999px;padding:7px 12px}
#topmenu{flex-wrap:nowrap;overflow-x:auto;top:60px;padding:6px 8px;-webkit-overflow-scrolling:touch}
#topmenu button{flex:none;padding:7px 12px}
main{padding:12px}header{flex-wrap:wrap;min-height:60px;padding:8px 12px}}

/* SOP card/list view toggle (Rasel 31 Dec 2026): cards default, list compact, persisted */
#viewsel{padding:5px;border-radius:999px}
.togglegrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin:8px 0}
.togglecard{background:var(--surface2,var(--bg));border:1px solid var(--border,var(--surface3));border-radius:14px;padding:12px;display:block;cursor:pointer}
.togglecard:has(input:checked){border-color:var(--status-good,#22c55e);background:var(--good-bg,rgba(34,197,94,.14))}
.togglecard small{display:block;margin-top:4px}
body[data-view=list] .grid,body[data-view=list] .togglegrid,body[data-view=list] .filegrid,body[data-view=list] .gauges{grid-template-columns:minmax(0,1fr);gap:6px}
body[data-view=list] .togglecard,body[data-view=list] .diskcard,body[data-view=list] .filecard,body[data-view=list] .gauge{padding:7px 12px;border-radius:10px;text-align:left}
body[data-view=list] .togglecard small{display:inline;margin:0 0 0 8px}
body[data-view=list] .card{padding:10px 14px;margin:8px 0}
body[data-view=list] .diskicon{font-size:20px}
body[data-view=list] .donut{width:44px;height:44px;font-size:10px}
body[data-view=list] .donut b{width:32px;height:32px}
body[data-view=list] .gauge .big{font-size:18px;display:inline;margin-right:8px}
</style></head><body>
<header><img src=/assets/icon.png alt="KirraDeploy lifebuoy"><div><b>KirraDeploy</b> <small id=ver title="Help → About" style="cursor:pointer;text-decoration:underline dotted" onclick="show('help')"></small><br>
<small>Deploy any OS image to any machine — no subscription</small></div><span style="margin-left:auto"></span><label class=chip title="App theme — status colours stay green/yellow/red/blue in every theme">🎨 Theme <select id=themesel aria-label="Theme" onchange="setTheme(this.value)"><option value=kirra>Kirra Purple</option><option value=dark>Dark</option><option value=light>Light</option><option value=midnight>Midnight</option><option value=teal>Teal</option></select></label><label class=chip title="Card view (default, like Deploy Customize) or compact list view — remembered on this browser">▦ View <select id=viewsel aria-label="Card or list view" onchange="setView(this.value)"><option value=cards>▦ Cards</option><option value=list>☰ List</option></select></label><label class=chip title="Beginner shows teaching guides; Advanced hides them"><input type=checkbox onchange="document.body.classList.toggle('advanced',this.checked)"> Advanced mode</label></header>
<nav id=topmenu aria-label="Main menu"></nav>
<div id=layout><nav id=submenu aria-label="Section submenu"></nav><main id=main>Loading…</main></div>
<div id=taskbar><span>🛡 KirraDeploy</span><span id=taskjob><small>No jobs</small></span><div class=bar id=taskprog style="display:none"><i style="width:0%"></i></div><span id=pill style="margin-left:auto"><small>Ready</small></span></div>
<div class=dock><button class=ghost onclick="show('dashboard')">☰ Menu</button>
<button class=ghost onclick="show('log')">⚠ Action <span id=act></span></button>
<button class=ghost onclick="window.scrollTo({top:0,behavior:'smooth'})">↑ Top</button></div>
<script>
let S=null;
async function api(p,m,b){const c=new AbortController();const t=setTimeout(()=>c.abort(),12000);
 try{const r=await fetch(p,{method:m||'GET',headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):undefined,signal:c.signal});
 const j=await r.json();if(!r.ok)throw new Error(j.error||r.status);return j}
 catch(e){throw new Error(e.name=='AbortError'?'Timed out after 12s — host busy, press Retry':e.message)}finally{clearTimeout(t)}}
function skeleton(label){return `<div class=card><h2>⏳ ${label}…</h2>${progBar(35,'working — page stays responsive')}<div class=gauges><div class=gauge><div class=big>💾 …</div>images</div><div class=gauge><div class=big>🖥 …</div>hosts</div><div class=gauge><div class=big>⏳ …</div>jobs</div></div></div>`}


/* Build SOP: in-app modal instead of browser alert/confirm/prompt */
function kirraModal(html){return new Promise(res=>{document.querySelectorAll('.kirra-modal').forEach(e=>e.remove());
 const w=document.createElement('div');w.className='kirra-modal';w.setAttribute('role','dialog');w.setAttribute('aria-modal','true');
 w.style.cssText='position:fixed;inset:0;background:rgba(0,0,0,.55);display:grid;place-items:center;z-index:9999;padding:16px';
 w.innerHTML=`<div class=card style="max-width:520px;width:100%;max-height:88vh;overflow:auto;text-align:left">${html}</div>`;
 document.body.appendChild(w);const f=w.querySelector('button,input');if(f)f.focus();res(w)})}
function kirraClose(v){const w=document.querySelector('.kirra-modal');if(w)w.remove();return v}
async function kirraAlert(msg){msg=String(msg??'');
 const codes=msg.match(/[A-Z0-9]{4,}-[A-Z0-9]{4,}(?:-[A-Z0-9]{4,})*/g);
 if(/recovery codes/i.test(msg)&&codes&&codes.length>=3)return kirraRecoveryModal(codes,msg);
 const w=await kirraModal(`<h3>ℹ️ Kirra</h3><p style="white-space:pre-wrap">${esc(msg)}</p>
 <button class=btn id=kmOk>OK</button>`);
 return new Promise(r=>{w.querySelector('#kmOk').onclick=()=>{kirraClose();r(true)}})}
async function kirraRecoveryModal(codes,msg){
 const w=await kirraModal(`<h3>🔑 Save your recovery codes</h3>
 <p class=guide>🧭 Shown <b>ONCE</b> — each code works once if you forget your password or lose 2FA. No backdoor, no default password.</p>
 <pre id=kmCodes style="font-size:16px;line-height:1.7">${codes.join(String.fromCharCode(10))}</pre>
 <p><button class=btn id=kmMask>🙈 Hide codes</button>
 <button class=btn id=kmCopy>📋 Copy</button>
 <button class=btn id=kmDl>⬇️ Download .txt</button>
 <button class=btn id=kmPrint>🖨 Print</button></p>
 <label class=chip><input type=checkbox id=kmSaved> I have saved these recovery codes</label>
 <p><button class=btn id=kmOk disabled>Continue</button></p>`);
 let masked=false;const pre=w.querySelector('#kmCodes');
 w.querySelector('#kmMask').onclick=e=>{masked=!masked;
  pre.textContent=masked?codes.map(c=>'••••-••••-••••').join(String.fromCharCode(10)):codes.join(String.fromCharCode(10));
  e.target.textContent=masked?'👁 Show codes':'🙈 Hide codes'};
 w.querySelector('#kmCopy').onclick=async()=>{await navigator.clipboard.writeText(codes.join(String.fromCharCode(10)));
  w.querySelector('#kmCopy').textContent='✓ Copied'};
 w.querySelector('#kmDl').onclick=()=>{const a=document.createElement('a');
  a.href='data:text/plain;charset=utf-8,'+encodeURIComponent('Kirra recovery codes — keep private, each works once'+String.fromCharCode(10,10)+codes.join(String.fromCharCode(10)));
  a.download='kirra-recovery-codes.txt';a.click()};
 w.querySelector('#kmPrint').onclick=()=>{const p=window.open('','_blank');
  p.document.write('<h1>Kirra recovery codes</h1><p>Keep private. Each code works once.</p><pre style="font-size:18px">'+codes.join(String.fromCharCode(10))+'</pre>');p.document.close();p.print()};
 const ok=w.querySelector('#kmOk');
 w.querySelector('#kmSaved').onchange=e=>ok.disabled=!e.target.checked;
 return new Promise(r=>{ok.onclick=()=>{kirraClose();r(true)}})}
async function kirraConfirm(msg){const w=await kirraModal(`<h3>⚠ Are you sure?</h3>
 <p style="white-space:pre-wrap">${esc(String(msg))}</p>
 <button class=btn id=kmYes>Yes, continue</button> <button class=btn id=kmNo>Cancel</button>`);
 return new Promise(r=>{w.querySelector('#kmYes').onclick=()=>{kirraClose();r(true)};
  w.querySelector('#kmNo').onclick=()=>{kirraClose();r(false)}})}
async function kirraPrompt(msg){const w=await kirraModal(`<h3>✏️ Kirra</h3><p>${esc(String(msg))}</p>
 <input id=kmIn style="width:100%"><p><button class=btn id=kmOk>OK</button>
 <button class=btn id=kmNo>Cancel</button></p>`);
 return new Promise(r=>{w.querySelector('#kmOk').onclick=()=>{const v=w.querySelector('#kmIn').value;kirraClose();r(v)};
  w.querySelector('#kmNo').onclick=()=>{kirraClose();r(null)}})}

/* Build SOP login: password eye + strength + Essential Eight (all Kirra apps) */
function pwEyes(root){(root||document).querySelectorAll('input[type=password]:not([data-eye])').forEach(i=>{
 i.dataset.eye=1;const w=document.createElement('span');
 w.style.cssText='position:relative;display:inline-flex;vertical-align:middle';
 i.parentNode.insertBefore(w,i);w.appendChild(i);i.style.paddingRight='38px';
 const b=document.createElement('button');b.type='button';b.textContent='👁';b.title='Show/hide password';
 b.setAttribute('aria-label','Show/hide password');b.className='pweye';
 b.style.cssText='position:absolute;right:4px;top:50%;transform:translateY(-50%);margin:0;padding:2px 6px;background:transparent;border:0;cursor:pointer;font-size:15px';
 b.onclick=()=>{i.type=i.type=='password'?'text':'password';b.textContent=i.type=='password'?'👁':'🙈';i.focus()};
 w.appendChild(b);
 if(!/token|secret/i.test((i.id||'')+' '+(i.placeholder||''))){ /* strength on setup/reset/change AND sign-in hint */
  const m=document.createElement('div');m.className='pwstrength';m.setAttribute('aria-live','polite');
  m.style.cssText='font-size:12px;margin:2px 0 6px';w.after(m);
  const upd=()=>{const v=i.value;let s=0;if(v.length>=8)s++;if(v.length>=12)s++;
   if(/[a-z]/.test(v)&&/[A-Z]/.test(v))s++;if(/\d/.test(v))s++;if(/[^A-Za-z0-9]/.test(v))s++;
   const lab=['','Weak','Fair','Good','Strong','Excellent'][s];
   const col=['#888','#e5484d','#f5a524','#f5d90a','#30a46c','#30a46c'][s];
   m.innerHTML=v?`Password strength: <b style="color:${col}">${lab}</b> <span style="display:inline-block;width:90px;height:7px;background:#333;border-radius:4px;vertical-align:middle"><i style="display:block;height:7px;border-radius:4px;width:${s*20}%;background:${col}"></i></span> ${v.length<12?'— 12+ characters recommended (Essential Eight)':''}`:`Password strength: <b style="color:#888">—</b> <span style="display:inline-block;width:90px;height:7px;background:#333;border-radius:4px;vertical-align:middle"></span> 12+ characters recommended (Essential Eight)`};
  i.addEventListener('input',upd);upd();}
});}
try{new MutationObserver(()=>pwEyes()).observe(document.body,{childList:true,subtree:true});
document.addEventListener('DOMContentLoaded',()=>pwEyes());}catch(e){}
function essential8Card(){return `<div class=card style="margin-top:12px;text-align:left"><h3>🛡 Essential Eight recommendation</h3>
<p class=guide>🧭 <b>Recommended for every Kirra install:</b> strong unique password (12+), turn on <b>2FA</b> after first login, save recovery codes, keep updates on, use a separate admin account, restrict admin rights, application control, macro settings, user hardening and regular backups.</p>
<p><span class="badge good">Good</span> <span class="badge caution">Caution</span> <span class="badge bad">Bad</span> <span class="badge info">Info</span> status colours stay the same in every theme.</p></div>`}

function guide(txt){return `<div class=guide>🧭 <b>New here?</b> ${txt}</div>`}
function taskProgress(jobs){const run=(jobs||[]).find(j=>j.status!='done');const tp=document.getElementById('taskprog'),tj=document.getElementById('taskjob');
 if(run){tp.style.display='';tp.querySelector('i').style.width=run.progress+'%';tj.innerHTML='<small>'+run.image+' → '+run.host+' '+run.progress+'% '+(run.stage||'')+'</small>'}
 else{tp.style.display='none';tj.innerHTML='<small>No jobs</small>'}}
function setTheme(t){document.documentElement.dataset.theme=t;try{localStorage.setItem('kirra-theme',t)}catch(e){}const s=document.getElementById('themesel');if(s)s.value=t}
function setView(v){v=(v=='list')?'list':'cards';document.body.dataset.view=v;try{localStorage.setItem('kirra-view',v)}catch(e){}const s=document.getElementById('viewsel');if(s)s.value=v}
try{setView(localStorage.getItem('kirra-view')||'cards')}catch(e){setView('cards')}
setTheme(document.documentElement.dataset.theme||'kirra');
const TABS=['dashboard','preinstall','postinstall','images','hosts','deploy','oem','pxe','integrations','log','help'];
const TABLABEL={dashboard:'Dashboard',preinstall:'Pre-Install',postinstall:'⭐ Post-Install',images:'Images',hosts:'Hosts',deploy:'Deploy',oem:'OEM Builder',pxe:'PXE',integrations:'Integrations',log:'Log Viewer',help:'Help'};
let cur='dashboard';
function tabs(){document.getElementById('topmenu').innerHTML=TABS.map(t=>`<button class="${cur==t?'on':''}" onclick="show('${t}')">${TABLABEL[t]||t}</button>`).join('')}
tabs();
const CUSTOM_SECTIONS=[['debloat','🧹 Debloat'],['privacy','🔒 Privacy / AI'],['optimize','⚡ Optimize'],['customize','🎨 Customize Theme/Taskbar/Wallpaper'],['wallpaper','🖼 Wallpaper/Lock/Logon'],['region','🌏 Region / Locale'],['accounts','👤 Accounts / OOBE'],['apps','📦 Apps / WinGet'],['drivers','🧩 Drivers'],['branding','🏷 Branding'],['essential8','🛡 Essential Eight'],['kirrasecure','🧱 KirraSecure Firewall']];
const SUB={dashboard:[['⭐ Overview',''],['Jobs','']],
preinstall:[['⭐ Pre-Install Checklist','pre-sec-device'],['✏ Computer name','pre-sec-name'],['🛡 Brand agent','pre-sec-agent']].concat(CUSTOM_SECTIONS.slice(0,4).map(x=>[x[1],'pre-sec-'+x[0]])).concat([['🖼 Wallpaper/Lock/Logon','pre-sec-wallpaper'],['🌏 Region / Locale','pre-sec-region'],['👤 Accounts / OOBE','pre-sec-accounts'],['☁ Intune hash','pre-sec-intune'],['📦 Apps / WinGet','pre-sec-apps'],['🧩 Drivers','pre-sec-drivers'],['🏷 Branding','pre-sec-branding'],['🛡 Essential Eight','pre-sec-essential8'],['🧱 KirraSecure Firewall','pre-sec-kirrasecure'],['💿 Windows ISO Browse','pre-sec-isobrowse'],['📤 Export destination','pre-sec-export'],['💿 Create custom ISO','pre-sec-createiso'],['✅ Summary','pre-sec-summary']]),
postinstall:[['⭐ Post-Install portable','sec-post'],['⬇ Install allowed apps','sec-post-install'],['🩹 Patch applications','sec-post-patch'],['🗑 Uninstall apps','sec-post-uninstall'],['🔑 Intune enrol/hash','sec-post-intune'],['📡 KirraWatch policy','sec-post-watch'],['▶ Apply / progress','sec-post-run']],
images:[['⭐ Image Library','']],hosts:[['⭐ Hosts','']],deploy:[['⭐ Deploy',''],['Jobs','']],
oem:[['⭐ OEM Builder','oem-sec-source'],['💿 Windows ISO Browse','oem-sec-source']].concat(CUSTOM_SECTIONS.map(x=>[x[1],'oem-sec-'+x[0]])).concat([['💿 Create custom ISO','oem-sec-build'],['📤 Export destination','oem-sec-export']]),
pxe:[['⭐ PXE',''],['iPXE menu','']],integrations:[['⭐ Integrations',''],['Agent token','']],log:[['⭐ Log Viewer','']],help:[['⭐ Help',''],['About','']]};
function goSec(id){const e=id&&document.getElementById(id);if(e)e.scrollIntoView({behavior:'smooth',block:'start'});else window.scrollTo({top:0,behavior:'smooth'})}
function submenu(t){document.getElementById('submenu').innerHTML=`<div class=subhead>${TABLABEL[t]||t}</div>`+(SUB[t]||[]).map(x=>`<button class="${x[0].startsWith('⭐')?'star':''}" onclick="goSec('${x[1]}')">${x[0]}</button>`).join('')}
function progBar(pct,label){pct=Math.max(0,Math.min(100,Math.round(pct||0)));return `<div class=bar role=progressbar aria-valuenow=${pct}><i style="width:${pct}%"></i></div><small>${pct}%${label?' · '+label:''}</small>`}
function jobCard(j){return `<div class=diskcard><div style="display:flex;gap:12px;align-items:center"><div class=donut style="background:conic-gradient(#22c55e ${j.progress}%,#020617 0)"><b>${j.progress}%</b></div><div><b>${j.image}</b> → ${j.host}<br><span class=chip>${j.status}</span></div></div><div class=partbar><div style="width:${j.progress}%;background:#22c55e">${j.progress>9?j.progress+'%':''}</div></div>${progBar(j.progress,j.stage)}<pre>${(j.log||[]).join('\\n')}</pre></div>`}
// ---- Shared ISO source / export picker + Debloat/Customize cards (0.5.0)
function esc(x){return String(x==null?'':x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function jp(x){return esc(String(x==null?'':x).replace(/\\\\/g,'\\\\\\\\').replace(/'/g,"\\\\'"))}
function collect(cls){return [...document.querySelectorAll('.'+cls+':checked')].map(x=>x.value)}
function toggleCards(prefix,items,cls){
 return '<div class=togglegrid>'+items.map(i=>`<label class=togglecard><input type=checkbox class="${cls}" value="${esc(i.id)}" ${i.recommended?'checked':''} onchange="updateSums('${prefix}')"> <b>${esc(i.label)}</b> ${i.recommended?'<span class=chip>★ Recommended</span>':''}<span class=chip>${esc(i.risk)} risk</span>${i.reversible?'':'<span class=chip>⚠ not reversible</span>'}<small>${esc(i.effect)}</small></label>`).join('')+'</div>'}
function debloatSection(prefix,cat,cats,cls){
 let h='';
 for(const c of cats){const items=(cat.categories||{})[c]||[];if(!items.length)continue;
  h+=`<h4>${esc(c)} <span class=chip>${items.length} options</span></h4>`+toggleCards(prefix,items,cls)}
 return h}
function customizeSection(prefix,cat,section,cls){
 const items=(cat.sections||{})[section]||[];
 return toggleCards(prefix,items,cls)}
function sumLine(prefix){
 const d=collect(prefix+'-debloat').length,dn=document.querySelectorAll('.'+prefix+'-debloat').length;
 const c=collect(prefix+'-customize').length,cn=document.querySelectorAll('.'+prefix+'-customize').length;
 return `🧹 Debloat: <b>${d} of ${dn}</b> ticked · ⚡🎨 Optimize/Customize: <b>${c} of ${cn}</b> ticked — applied at first boot / in the OEM ISO`}
function updateSums(prefix){
 const el=document.getElementById(prefix+'-sum');if(el)el.innerHTML=sumLine(prefix);
 const el2=document.getElementById(prefix+'-sum2');if(el2)el2.innerHTML=sumLine(prefix)}
function debloatButtons(prefix,cls){
 return `<button class=ghost onclick="setTicks('${cls}','rec')">★ Recommended</button> <button class=ghost onclick="setTicks('${cls}','none')">None</button> <button class=ghost onclick="setTicks('${cls}','all')">All</button>`}
function setTicks(cls,mode){
 document.querySelectorAll('.'+cls).forEach(x=>{
  const card=x.closest('.togglecard');
  x.checked=mode=='all'?true:mode=='none'?false:(card&&card.textContent.includes('★ Recommended'))});
 updateSums(cls.split('-')[0])}

// ---- Parity sections: Wallpaper/Lock/Logon + Essential Eight + KirraSecure (same as Rescue)
window._img=window._img||{};
function imgSlot(prefix,slot,label){
 return `<div class=togglecard><b>${label}</b><div class=dropzone ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')" ondrop="imgDrop2(event,'${prefix}','${slot}')"><small>⬇ Drag &amp; drop image here or browse — auto centre-crop 1920×1080 JPG/PNG, no manual sizing</small><br><input type=file accept="image/*" onchange="imgPick(this.files[0],'${prefix}','${slot}')"></div><img id="${prefix}-img-${slot}" style="max-width:220px;display:none;border-radius:8px"><small id="${prefix}-imgname-${slot}">none picked</small></div>`}
async function imgPick(f,prefix,slot){if(!f)return;const url=URL.createObjectURL(f);const im=document.getElementById(prefix+'-img-'+slot);im.src=url;im.style.display='';
 const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload?name='+encodeURIComponent(f.name));
 xhr.onload=()=>{try{const r=JSON.parse(xhr.responseText);window._img[prefix+slot]={set:true,name:f.name,path:r.path||''};document.getElementById(prefix+'-imgname-'+slot).textContent='✓ '+f.name+' (auto-adjusted on build)'}catch(e){}};
 xhr.send(f)}
function imgDrop2(e,prefix,slot){e.preventDefault();e.currentTarget.classList.remove('over');imgPick(e.dataTransfer.files[0],prefix,slot)}
function parityHtml(prefix,c){
 const e8=c.essential8||{};const ks=c.kirrasecure||{};const ka=c.kirraapps||[];
 return `<div class="card seccard" id=${prefix}-sec-wallpaper><h3>🖼 Wallpaper / Lock / Logon</h3>
 ${guide('Browse or drag & drop each image. Kirra auto centre-crops/resizes to Windows requirements (1920×1080) and stores it in the correct folder — you do not custom-size or convert format.')}
 <label class=togglecard><input type=checkbox id=${prefix}-imgsame> <b>Use same image for wallpaper + lock + logon</b></label>
 <div class=togglegrid>${imgSlot(prefix,'wallpaper','Wallpaper')}${imgSlot(prefix,'lock','Lock screen')}${imgSlot(prefix,'logon','Logon background')}</div>
 <label>Screensaver <select id=${prefix}-screensaver><option value="">None</option><option value="lock-slideshow">Lock screen image slideshow</option><option value="custom-scr">Custom .scr (upload in Drivers/files)</option></select></label>
 <label>Timeout minutes <input id=${prefix}-screensavermin type=number value=10 min=1 max=120 size=4></label>
 <h4>👤 Custom login user icon</h4>${imgSlot(prefix,'usericon','User icon (auto square-crop PNG)')}</div>
 <div class="card seccard" id=${prefix}-sec-essential8><h3>🛡 Essential Eight</h3>
 ${guide('Suggested ML2. Pick a maturity level — the 8 controls below are applied at first boot / in the ISO, with warnings in the summary report.')}
 <label>Maturity level <select id=${prefix}-e8level>${(e8.levels||[]).map(l=>`<option value=${l.id} ${l.id==(e8.suggested_level||2)?'selected':''}>${esc(l.label)} — ${esc(l.note)}</option>`).join('')}</select></label>
 <div class=togglegrid>${(e8.controls||[]).map(x=>`<div class=togglecard><b>${esc(x.icon||'')} ${esc(x.name)}</b><small>${esc(x.guide)}</small><small>${esc((x.levels||{})['2']||'')}</small></div>`).join('')}</div></div>
 <div class="card seccard" id=${prefix}-sec-kirrasecure><h3>🧱 KirraSecure Firewall</h3>
 ${guide('Optional, ticked by default — untick to skip. Ad blocker + content filtering categories + app filtering; filter lists auto-update daily with rollback/offline cache.')}
 <label class=togglecard><input type=checkbox id=${prefix}-ksenabled checked> <b>Install KirraSecure firewall agent</b><small>Optional — ticked by default.</small></label>
 <div class=togglegrid>${(ks.categories||[]).map(x=>`<label class=togglecard><input type=checkbox class=${prefix}-kscat value="${esc(x.id)}" ${x.default?'checked':''}> <b>${esc(x.icon||'')} ${esc(x.name)}</b><small>${esc(x.guide||'')}</small></label>`).join('')}</div>
 <label>Install mode <select id=${prefix}-ksmode><option value=msi>MSI agent (recommended)</option><option value=portable>Portable ZIP</option><option value=script>Script-only</option></select></label>
 <label class=togglecard><input type=checkbox id=${prefix}-ksauto checked> <b>Auto-update filter lists daily</b><small>Signed/checksum verified, rollback to last-good, offline cache.</small></label>
 <h4>Kirra apps (optional, KirraWatch + KirraSecure ticked by default)</h4>
 <div class=togglegrid>${ka.map(x=>`<label class=togglecard><input type=checkbox class=${prefix}-kirraapp value="${esc(x.id)}" ${x.default?'checked':''}> <b>${esc(x.name)}</b><small>${esc(x.note||'')}</small></label>`).join('')}</div></div>`}
function parityForm(prefix){
 const slots={};['wallpaper','lock','logon','usericon'].forEach(k=>{if(window._img[prefix+k])slots[k]=window._img[prefix+k]});
 const g=id=>document.getElementById(prefix+'-'+id);
 return {images:{slots,same:!!(g('imgsame')&&g('imgsame').checked),
   screensaver:{mode:g('screensaver')?g('screensaver').value:'',timeout_min:g('screensavermin')?+g('screensavermin').value:10,use_lock_image:!!(g('screensaver')&&g('screensaver').value=='lock-slideshow')},
   usericon:slots.usericon||{}},
  essential8:{level:g('e8level')?+g('e8level').value:2},
  kirrasecure:{enabled:!!(g('ksenabled')&&g('ksenabled').checked),categories:collect(prefix+'-kscat'),
   install_mode:g('ksmode')?g('ksmode').value:'msi',auto_update:!!(g('ksauto')&&g('ksauto').checked)},
  kirraapps:{enabled:collect(prefix+'-kirraapp')}}}

function sourcePicker(prefix,isoInputId){
 const opts=[['server','🗄 Browse server / NAS','ISO already on the server/NAS share'],
  ['this-computer','💻 This computer','Pick file here — uploads with progress'],
  ['network','🌐 Network share','\\\\\\\\NAS\\\\isos\\\\Win11.iso or mounted SMB/NFS'],
  ['rclone','☁ rclone / cloud','Fetch from your rclone remote'],
  ['download','⬇ Official download link','Microsoft direct https link']];
 return `<div class=srcgrid role=group aria-label="ISO source">`+opts.map(o=>
  `<button type=button class="srccard ${o[0]=='server'?'on':''}" id="${prefix}-src-${o[0]}" onclick="srcMode('${prefix}','${o[0]}','${isoInputId}')"><b>${o[1]}</b><br><small>${esc(o[2])}</small></button>`).join('')+`</div>
 <div id="${prefix}-srcpanel"></div>
 <p><small>Windows ISO is <b>never bundled</b> — you supply your own official ISO.</small></p>`}
function srcMode(prefix,mode,isoInputId){
 document.querySelectorAll('[id^="'+prefix+'-src-"]').forEach(b=>b.classList.remove('on'));
 const btn=document.getElementById(prefix+'-src-'+mode);if(btn)btn.classList.add('on');
 const panel=document.getElementById(prefix+'-srcpanel');if(!panel)return;
 if(mode=='server'||mode=='network'){
  panel.innerHTML=`<div class=guide>🧭 ${mode=='server'?'Browse the server/NAS folders and click an .iso file.':'Type a network share path (\\\\\\\\NAS\\\\isos) and press Browse, or browse mounted shares.'}</div>
  <input id="${prefix}-browsepath" size=44 placeholder="${mode=='network'?'\\\\\\\\NAS\\\\isos':'Folder path (blank = roots)'}">
  <button class=ghost onclick="browseInto('${prefix}','${isoInputId}')">Browse</button>
  <div class=browselist id="${prefix}-browselist"><small>Press Browse…</small></div>`;
  if(mode=='server')browseInto(prefix,isoInputId);
 }else if(mode=='this-computer'){
  panel.innerHTML=`<div class=dropzone id="${prefix}-drop" ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')" ondrop="dropUpload(event,'${prefix}','${isoInputId}')"><b>⬇ Drag &amp; drop your Windows ISO here</b><br><small>or pick it:</small><br>
  <input type=file accept=".iso" onchange="uploadIso(this.files[0],'${prefix}','${isoInputId}')"></div>
  <div id="${prefix}-upprog"></div>`;
 }else if(mode=='rclone'){
  panel.innerHTML=`<div class=guide>☁ rclone/cloud: your own remote (OneDrive/Google Drive/S3/SFTP/SMB). Kirra stores no cloud credentials — run <b>rclone config</b> once on this machine.</div>
  <button class=ghost onclick="rcloneRemotes('${prefix}')">List my rclone remotes</button>
  <input id="${prefix}-rclone" size=40 placeholder="mycloud:ISOs/Win11.iso">
  <button class=ghost onclick="rcloneList('${prefix}')">List folder</button>
  <button onclick="rcloneFetch('${prefix}','${isoInputId}')">Fetch ISO here</button>
  <div class=browselist id="${prefix}-rclonelist"></div><div id="${prefix}-rcloneprog"></div>`;
 }else{
  panel.innerHTML=`<div class=guide>⬇ Paste the official Microsoft direct https download link. It downloads here with progress + SHA-256.</div>
  <input id="${prefix}-dlurl" size=52 placeholder="https://… (official Microsoft ISO link)">
  <button onclick="downloadIso('${prefix}','${isoInputId}')">Download ISO</button><div id="${prefix}-dlprog"></div>`;
 }}
async function browseInto(prefix,isoInputId,path){
 const inp=document.getElementById(prefix+'-browsepath');
 const p=path!=null?path:(inp?inp.value:'');
 const list=document.getElementById(prefix+'-browselist');
 try{const r=await api('/api/oem','POST',{action:'browse',path:p});
  if(!r.ok){list.innerHTML='<small>⚠ '+esc(r.error)+'</small>';return}
  let h=r.parent?`<button onclick="browseInto('${prefix}','${isoInputId}','${jp(r.parent)}')">⬆ .. (up)</button>`:'';
  h+=r.entries.map(e=>e.dir
   ?`<button onclick="browseInto('${prefix}','${isoInputId}','${jp(e.path)}')">📁 ${esc(e.name)}</button>`
   :`<button onclick="pickIso('${isoInputId}','${jp(e.path)}')">${e.iso?'💿':'📄'} ${esc(e.name)} <small>${esc(e.size)}</small></button>`).join('');
  list.innerHTML=h||'<small>Empty folder</small>';
  if(inp&&r.path)inp.value=r.path;
 }catch(e){list.innerHTML='<small>⚠ '+esc(e.message)+'</small>'}}
function pickIso(inputId,path){const e=document.getElementById(inputId);if(e){e.value=path;e.focus()}kirraAlert('ISO selected: '+path)}
function dropUpload(e,prefix,isoInputId){e.preventDefault();e.currentTarget.classList.remove('over');const f=e.dataTransfer.files[0];if(f)uploadIso(f,prefix,isoInputId)}
function uploadIso(file,prefix,isoInputId){
 if(!file)return;
 const prog=document.getElementById(prefix+'-upprog');
 const xhr=new XMLHttpRequest();
 xhr.open('POST','/api/upload?name='+encodeURIComponent(file.name));
 xhr.upload.onprogress=ev=>{if(ev.lengthComputable&&prog)prog.innerHTML=progBar(ev.loaded*100/ev.total,'uploading '+file.name)};
 xhr.onload=()=>{try{const r=JSON.parse(xhr.responseText);
   if(r.ok){if(prog)prog.innerHTML=progBar(100,'uploaded — SHA-256 '+(r.sha256||'').slice(0,16)+'…');pickIso(isoInputId,r.path)}
   else if(prog)prog.innerHTML='⚠ '+esc(r.error||xhr.status)}catch(e){if(prog)prog.textContent='⚠ upload failed '+xhr.status}};
 xhr.onerror=()=>{if(prog)prog.textContent='⚠ upload failed — check connection and Retry'};
 xhr.send(file)}
async function rcloneRemotes(prefix){
 const list=document.getElementById(prefix+'-rclonelist');
 const r=await api('/api/oem','POST',{action:'rclone-remotes'});
 list.innerHTML='<small>'+esc(r.guide||r.error||'')+'</small>'+(r.remotes||[]).map(x=>
  `<button onclick="document.getElementById('${prefix}-rclone').value='${esc(x)}';rcloneList('${prefix}')">☁ ${esc(x)}</button>`).join('')}
async function rcloneList(prefix){
 const inp=document.getElementById(prefix+'-rclone');const list=document.getElementById(prefix+'-rclonelist');
 const r=await api('/api/oem','POST',{action:'rclone-list',target:inp.value});
 if(!r.ok){list.innerHTML='<small>⚠ '+esc(r.error||r.guide||'')+'</small>';return}
 list.innerHTML=r.entries.map(e=>`<button onclick="document.getElementById('${prefix}-rclone').value='${esc(e.path)}'${e.dir?";rcloneList('"+prefix+"')":''}">${e.dir?'📁':e.iso?'💿':'📄'} ${esc(e.name)} <small>${esc(e.size)}</small></button>`).join('')||'<small>Empty</small>'}
async function pollJob(jobId,elId,done){
 const el=document.getElementById(elId);
 for(let i=0;i<3600;i++){
  const r=await api('/api/oem','POST',{action:'job-status',job:jobId});
  if(!r.ok){if(el)el.textContent='⚠ '+r.error;return}
  const j=r.job;
  if(el)el.innerHTML=progBar(j.pct||0,esc(j.stage||'')+' '+(j.message?esc(j.message):''))+
    '<pre>'+esc((j.log||[]).slice(-12).join('\\n'))+'</pre>';
  if(j.status=='done'||j.status=='failed'){if(done)done(j);return}
  await new Promise(res=>setTimeout(res,1000));
 }}
async function rcloneFetch(prefix,isoInputId){
 const inp=document.getElementById(prefix+'-rclone');
 const r=await api('/api/oem','POST',{action:'rclone-fetch',target:inp.value});
 if(!r.ok){kirraAlert(r.error);return}
 pollJob(r.job,prefix+'-rcloneprog',j=>{if(j.result&&j.result.path)pickIso(isoInputId,j.result.path)})}
async function downloadIso(prefix,isoInputId){
 const inp=document.getElementById(prefix+'-dlurl');
 const r=await api('/api/oem','POST',{action:'download',url:inp.value,kind:'iso'});
 if(!r.ok){kirraAlert(r.error||r.message);return}
 if(r.job)pollJob(r.job,prefix+'-dlprog',j=>{if(j.result&&j.result.path)pickIso(isoInputId,j.result.path)});
 else kirraAlert(r.message||'started')}
function exportPicker(prefix,sourceFn){
 const opts=[['server','🗄 Server / NAS folder'],['this-computer','💻 This computer (save/download)'],
  ['network','🌐 Network share folder'],['rclone','☁ rclone / cloud']];
 return `<div class=srcgrid role=group aria-label="Export destination">`+opts.map(o=>
  `<button type=button class="srccard ${o[0]=='server'?'on':''}" id="${prefix}-exp-${o[0]}" onclick="expMode('${prefix}','${o[0]}')"><b>${o[1]}</b></button>`).join('')+`</div>
 <div id="${prefix}-exppanel"></div><div id="${prefix}-expprog"></div>`}
function expMode(prefix,mode){
 document.querySelectorAll('[id^="'+prefix+'-exp-"]').forEach(b=>b.classList.remove('on'));
 const btn=document.getElementById(prefix+'-exp-'+mode);if(btn)btn.classList.add('on');
 const panel=document.getElementById(prefix+'-exppanel');if(!panel)return;
 panel.dataset.mode=mode;
 if(mode=='this-computer'){
  panel.innerHTML=`<div class=guide>💻 Save/download to This computer — your browser asks where (save-picker where supported).</div>
  <button onclick="runExport('${prefix}')">⬇ Save / download now</button>`;
 }else if(mode=='rclone'){
  panel.innerHTML=`<div class=guide>☁ Upload to your rclone remote. Kirra stores no cloud credentials.</div>
  <input id="${prefix}-expdest" size=40 placeholder="mycloud:ISOs/">
  <label><input type=checkbox id="${prefix}-expover"> overwrite</label>
  <button class=ghost onclick="planExport('${prefix}')">Check plan</button>
  <button onclick="runExport('${prefix}')">Export to cloud</button>`;
 }else{
  panel.innerHTML=`<div class=guide>${mode=='server'?'🗄 Browse to a server/NAS folder, then Export. Copy is SHA-256 verified.':'🌐 Type a network share folder (\\\\\\\\NAS\\\\isos), then Export. Copy is SHA-256 verified.'}</div>
  <input id="${prefix}-expdest" size=44 placeholder="${mode=='network'?'\\\\\\\\NAS\\\\isos':'Destination folder'}">
  <button class=ghost onclick="browseDest('${prefix}')">Browse</button>
  <label><input type=checkbox id="${prefix}-expover"> overwrite</label>
  <div class=browselist id="${prefix}-expbrowse"></div>
  <button class=ghost onclick="planExport('${prefix}')">Check plan</button>
  <button onclick="runExport('${prefix}')">Export</button>`;
 }}
async function browseDest(prefix,path){
 const inp=document.getElementById(prefix+'-expdest');
 const list=document.getElementById(prefix+'-expbrowse');
 const r=await api('/api/oem','POST',{action:'browse',path:path!=null?path:(inp?inp.value:'')});
 if(!r.ok){list.innerHTML='<small>⚠ '+esc(r.error)+'</small>';return}
 let h=r.parent?`<button onclick="browseDest('${prefix}','${jp(r.parent)}')">⬆ .. (up)</button>`:'';
 h+=r.entries.filter(e=>e.dir).map(e=>`<button onclick="document.getElementById('${prefix}-expdest').value='${jp(e.path)}';browseDest('${prefix}','${jp(e.path)}')">📁 ${esc(e.name)}</button>`).join('');
 list.innerHTML=h||'<small>No sub-folders — Export writes into the folder above.</small>';
 if(inp&&r.path)inp.value=r.path}
function exportArgs(prefix){
 const panel=document.getElementById(prefix+'-exppanel');
 const mode=panel?panel.dataset.mode||'server':'server';
 const destEl=document.getElementById(prefix+'-expdest');
 const overEl=document.getElementById(prefix+'-expover');
 const srcEl=document.getElementById(prefix+'-expsource');
 return {source:srcEl?srcEl.value:'',dest_kind:mode,dest:destEl?destEl.value:'',
  overwrite:overEl&&overEl.checked?'1':''}}
async function planExport(prefix){
 const prog=document.getElementById(prefix+'-expprog');
 const r=await api('/api/oem','POST',Object.assign({action:'export-plan'},exportArgs(prefix)));
 prog.innerHTML=r.ok?('<div class=guide>✅ Export plan: '+esc((r.steps||[]).join(' → '))+(r.warning?'<br>⚠ '+esc(r.warning):'')+'</div>')
  :'<div class=guide>⚠ '+esc(r.error)+'</div>'}
async function runExport(prefix){
 const prog=document.getElementById(prefix+'-expprog');
 const args=exportArgs(prefix);
 if(!args.source){prog.innerHTML='<div class=guide>⚠ Pick the built ISO to export first (above).</div>';return}
 if(args.dest_kind=='this-computer'){
  const a=document.createElement('a');
  a.href='/api/download?path='+encodeURIComponent(args.source);a.download='';a.click();
  prog.innerHTML='<div class=guide>⬇ Download started to This computer. Compare SHA-256 in Built ISOs after saving.</div>';return}
 const r=await api('/api/oem','POST',Object.assign({action:'export'},args));
 if(!r.ok){prog.innerHTML='<div class=guide>⚠ '+esc(r.error)+'</div>';return}
 if(r.job)pollJob(r.job,prefix+'-expprog');
 else prog.innerHTML='<div class=guide>'+esc(r.message||'Export started')+'</div>'}

function hashRoute(){const h=location.hash.replace(/^#/,'').split('/');return TABS.includes(h[0])?h:['dashboard','']}
async function show(t,sec){cur=t;tabs();submenu(t);try{history.replaceState(null,'','#'+t+(sec?'/'+sec:''))}catch(e){}
 const m=document.getElementById('main');m.innerHTML=skeleton(t);
 try{
  if(t==='dashboard'){S=await api('/api/state');document.getElementById('ver').textContent='v'+S.version;
   taskProgress(S.jobs);m.innerHTML=guide('Pick a page from the top main menu; the left column is that page submenu, starred main first.')+`<div class=card><h2>⭐ Dashboard</h2><div class=gauges>
   <div class=gauge><div class=big>💾 ${S.images.length}</div>images in library</div>
   <div class=gauge><div class=big>🖥 ${S.hosts.length}</div>hosts</div>
   <div class=gauge><div class=big>⏳ ${S.jobs.filter(j=>j.status!=='done').length}</div>active jobs</div>
   <div class=gauge><div class=big>✅ ${S.jobs.filter(j=>j.status==='done').length}</div>deployments done</div></div>
   <p><small>Installed from KirraNAS: auto-connects to This KirraNAS with SSO. Standalone: own login + token. Windows ISO is never bundled — bring your own official ISO/image (OEM Builder output works).</small></p></div>`+
   '<div class=grid>'+S.jobs.slice(-5).reverse().map(jobCard).join('')+'</div>'}
  else if(t==='preinstall'){const c=await api('/api/preinstall');window._pre=c;
   const d=c.device;const dc=c.debloat_catalogue||{};const cc=c.customize_catalogue||{};
   m.innerHTML=guide('Before Windows installs: device → name → brand agent → Intune hash (add or skip) → 🧹 Debloat → 🔒 Privacy/AI → ⚡ Optimize → 🎨 Customize → 🌏 Region → 👤 Accounts/OOBE → 📦 Apps/WinGet → 🧩 Drivers → 🏷 Branding → summary → start. Left submenu jumps to each section.')+
   `<div class="card seccard" id=pre-sec-device><h2>⭐ Pre-Install Checklist</h2>
   <h3>🖥 1. Device detected</h3>
   <input id=pm oninput="preName()" onblur="preName()" placeholder="Manufacturer" value="${esc(d.manufacturer||'')}"><input id=pmo oninput="preName()" onblur="preName()" placeholder="Model" value="${esc(d.model||'')}">
   <input id=ps oninput="preName()" onblur="preName()" placeholder="Serial number" value="${esc(d.serial||'')}"><button class=ghost onclick="preDetect()">Re-detect this machine</button>
   <p><small>Source: ${esc(d.source)} · TPM: ${d.tpm===null?'unknown':d.tpm} · MAC: ${esc((d.macs||[]).join(', ')||'—')} ${esc(d.error||'')}</small></p></div>
   <div class="card seccard" id=pre-sec-name><h3>✏ 2. Computer name</h3><p><small>${c.naming_guide.join('<br>')}</small></p>
   <select id=pf onchange="preName()" onblur="preName()">${c.naming_formats.map(f=>`<option value=${f.id}>${f.label}</option>`).join('')}</select>
   <input id=pp placeholder="Custom prefix" oninput="preName()" onblur="preName()" onchange="preName()"><input id=pmn placeholder="Manual name" oninput="preName()" onblur="preName()" onchange="preName()">
   <b>Preview: <span id=pname>${esc(d.computer_name)}</span></b> <small id=pvalid></small></div>
   <div class="card seccard" id=pre-sec-agent><h3>🛡 3. Brand support agent</h3><label><input type=checkbox id=pa checked> Install brand support agent at first boot</label>
   <p><small id=pagent>${esc(d.agent.message)}</small></p></div>
   <div class="card seccard" id=pre-sec-intune><h3>☁ 4. Intune / Autopilot hash — when?</h3><p><small>${(c.intune_timing||[]).join('<br>')}<br>${c.intune_guide.join('<br>')}</small></p><p><small>Steps: Connect Intune → Push hash → Waiting sync/profile → Ready → Start Windows installation → OOBE enrolment.</small></p><input id=pclient placeholder="Intune app (client) ID for Graph push (optional)" size=36><button class=ghost onclick="preIntuneConnect()">Connect Intune (device-code sign-in)</button><button class=ghost onclick="preIntunePush()">Push hash to Intune</button><pre id=pintout></pre>
   <label><input type=radio name=pint value=add> Add to Intune (import hash CSV before OOBE)</label>
   <label><input type=radio name=pint value=skip checked> Skip — continue and finish installation</label>
   <input id=pgt placeholder="Group Tag" value="KirraDeploy"><input id=phash placeholder="Hardware hash (optional, sensitive)" size=40>
   <button class=ghost onclick="preHash()">Download hash CSV</button>
   <details><summary>Hash capture scripts</summary><pre>${esc(c.hash_scripts.oobe_powershell)}\\n\\n${esc(c.hash_scripts.winpe_oa3)}\\n\\n${esc(c.hash_scripts.notes.join('\\n'))}</pre></details></div>
   <div class="card seccard" id=pre-sec-debloat><h3>🧹 5. Debloat — remove built-in apps / capabilities / services</h3>
   ${guide('Tick what to remove. ★ Recommended are pre-ticked — untick anything you want to keep. Applied at first boot and in a custom OEM ISO; this PC is not changed now.')}
   <p>${debloatButtons('pre','pre-debloat')}</p>
   ${debloatSection('pre',dc,['Built-in apps','Capabilities','Services','Explorer / taskbar'],'pre-debloat')}</div>
   <div class="card seccard" id=pre-sec-privacy><h3>🔒 6. Privacy / AI</h3>
   ${guide('Telemetry, Recall/Copilot/Cortana, ads and suggestions. ★ Recommended are pre-ticked.')}
   ${debloatSection('pre',dc,['Privacy / AI'],'pre-debloat')}</div>
   <div class="card seccard" id=pre-sec-optimize><h3>⚡ 7. Optimize — Performance / Power / Update</h3>
   ${guide('Performance, power plan and Windows Update behaviour toggles. ★ Recommended are pre-ticked.')}
   <p>${debloatButtons('pre','pre-customize')}</p>
   ${customizeSection('pre',cc,'optimize','pre-customize')}</div>
   <div class="card seccard" id=pre-sec-customize><h3>🎨 8. Customize — Theme / Taskbar / Start / Explorer / Wallpaper-Lock-Logon</h3>
   ${guide('Theme, taskbar, Start, Explorer and lock-screen toggles. Wallpaper/lock/logon images are picked in OEM Builder → Customize.')}
   ${customizeSection('pre',cc,'customize','pre-customize')}
   <div class=sumbar id=pre-sum></div></div>
   <div class="card seccard" id=pre-sec-region><h3>🌏 9. Region / Locale</h3>
   <label>Language <input id=plang value="en-AU" size=10></label>
   <label>Locale <input id=plocale value="en-AU" size=10></label>
   <label>Time zone <input id=ptz value="AUS Eastern Standard Time" size=28></label>
   <label>Keyboard <input id=pkb value="0c09:00000409" size=14></label></div>
   <div class="card seccard" id=pre-sec-accounts><h3>👤 10. Accounts / OOBE</h3>
   <div class=guide>🧭 <b>Local admin password — where/when:</b> set username + temporary password HERE, before Windows installs. Sign in with it at <b>first login</b>; <b>must change at first login is ON by default</b>, so Windows asks for a new password then. Password is <b>never stored</b> in the profile, log or share — it only goes into autounattend.xml at Generate/Build time, so keep that USB/ISO private and clear the field after. Leave blank = OOBE asks / no password set.</div>
   <label>Local admin username <input id=puser placeholder="e.g. kirraadmin" autocomplete=username></label>
   <label>Temporary password <input id=plocalpw type=password autocomplete=new-password placeholder="masked — set here, before install"></label>
   <label>Confirm password <input id=plocalpw2 type=password autocomplete=new-password placeholder="repeat password"></label>
   <button type=button onclick="genAdminPw('plocalpw','plocalpw2')">🎲 Generate temporary password</button>
   <button type=button class=ghost onclick="toggleAdminPw('plocalpw','plocalpw2')">👁 Show / hide</button>
   <label class=togglecard><input type=checkbox id=pmustchange checked> <b>Must change password at first login</b><small>Default ON — Windows asks for a new password at first sign-in.</small></label>
   <label class=togglecard><input type=checkbox id=poobe1 checked> <b>Hide EULA page</b><small>Setup accepts the licence page for you.</small></label>
   <label class=togglecard><input type=checkbox id=poobe2 checked> <b>Hide online-account requirement</b><small>Allow a local account during OOBE.</small></label>
   <label class=togglecard><input type=checkbox id=phwb> <b>Hardware-check bypass (TPM/Secure Boot/RAM)</b><span class=chip>⚠ unsupported by Microsoft</span><small>Only for older PCs you own.</small></label></div>
   <div class="card seccard" id=pre-sec-apps><h3>📦 11. Apps / WinGet at first boot</h3>
   <p><small>Defaults selected. Offline at first boot = logged and skipped, never blocks setup.</small></p>
   ${c.packs.map(pk=>`<label><input type=checkbox class=ppack value=${pk.id}> ${pk.label} pack</label> `).join('')}
   <div class=togglegrid>${c.apps.map(a=>`<label class=togglecard><input type=checkbox class=papp value="${esc(a.id)}" ${a.default?'checked':''}> <b>${esc(a.name)}</b>${a.default?'<span class=chip>★ Recommended</span>':''}<small>${esc(a.id)}${a.note?' — '+esc(a.note):''}</small></label>`).join('')}</div></div>
   <div class="card seccard" id=pre-sec-drivers><h3>🧩 12. Drivers</h3>
   ${guide('Driver pack for this exact model (from the maker official support page) is imported in OEM Builder → Drivers and installed at first logon.')}
   <label>Driver model <input id=pdriver placeholder="e.g. EliteBook-840-G8"></label>
   <input id=pprof placeholder="OEM profile name (optional)"></div>
   <div class="card seccard" id=pre-sec-branding><h3>🏷 13. Branding</h3>
   <label>OEM manufacturer <input id=pbrand value="KirraSyncAU"></label>
   <label>OEM model <input id=pbrandmodel placeholder="(optional)"></label>
   <label>Support URL <input id=pbrandurl value="https://github.com/KirraSyncAU" size=30></label><label>Support email <input id=pbrandemail value="KirraSyncAU@gmail.com"></label><label>Support phone <input id=pbrandphone placeholder="optional"></label>${imgSlot('pre','oemlogo','OEM logo — drag & drop any image, auto 256×256 BMP')}</div>
   ${parityHtml('pre',c)}
   <div class="card seccard" id=pre-sec-isobrowse><h3>💿 Windows ISO Browse</h3>${sourcePicker('pre','piso')}
   <label>Selected ISO <input id=piso placeholder="Windows ISO path (picked above)" size=52></label></div>
   <div class="card seccard" id=pre-sec-export><h3>📤 Export destination</h3>
   ${guide('Generate downloads autounattend.xml to This computer. To also write the bundle to a server/NAS/network folder, browse/pick that folder below; rclone/cloud export is in OEM Builder → Export for built ISOs.')}
   <input id=pexp placeholder="Export folder on server/NAS/network (optional)" size=44>
   <button class=ghost onclick="browseDestPre()">Browse export folder</button>
   <div class=browselist id=pre-expbrowse></div></div>
   <div class="card seccard" id=pre-sec-createiso><h3>💿 Create custom ISO</h3>
   ${guide('Create a bootable custom Windows ISO from the ISO picked above + every tick on this page (debloat/customise/wallpaper/Essential Eight/KirraSecure/apps/drivers). Opens OEM Builder with the same sections.')}
   <button onclick="show('oem')">💿 Create custom ISO in OEM Builder</button></div>
   <div class="card seccard" id=pre-sec-summary><h3>✅ Summary → Start Windows installation</h3>
   <div class=sumbar id=pre-sum2></div>
   <p><small>${(c.boot_guide||[]).join('<br>')}</small></p>
   <button onclick="preSubmit()">Save checklist + summary</button> <button class=ghost onclick="preBundle()">Generate autounattend + boot bundle</button><pre id=pout></pre></div>`;
   updateSums('pre');srcMode('pre','server','piso')}


  else if(t==='postinstall'){const c=await api('/api/postinstall');window._postcat=c;
   m.innerHTML=guide('Portable on any PC, no install: debloat/customise/Essential Eight/KirraSecure/KirraWatch on the Windows already running, install allowed apps, patch applications, uninstall apps, Intune hash/enrol. Restore point first, preview, then Apply (UAC once).')+
   `<div class="card seccard" id=sec-post><h2>⭐ Post-Install — portable, any PC</h2>
   <p><small>${(c.guide||[]).map(esc).join('<br>')}</small></p>
   <label class=togglecard><input type=checkbox id=postrestore checked> <b>Create restore point first</b><small>Recommended.</small></label></div>
   <div class="card seccard" id=sec-post-install><h3>⬇ Install allowed apps</h3>
   <div class=togglegrid>${(c.allowed_apps||[]).map((x,i)=>`<label class=togglecard><input type=checkbox class=postinstallapp value=${i} ${x.default?'checked':''}> <b>${esc(x.name)}</b><small>${esc(x.category)} · ${esc(x.id)}</small></label>`).join('')}</div></div>
   <div class="card seccard" id=sec-post-patch><h3>🩹 Patch applications — winget upgrade</h3>
   <p><small id=postpatchnote>Checking updates…</small></p>
   <input id=postpatchq placeholder="Search updates…" oninput="postPatchFilter()">
   <button class=ghost onclick="postPatchAll(true)">Select all</button><button class=ghost onclick="postPatchAll(false)">Select none</button>
   <div id=postpatchlist class=togglegrid></div>
   <label class=togglecard><input type=checkbox id=postpatch> <b>Patch ALL apps now</b><small>winget upgrade --all, ignores pick list.</small></label>
   <label class=togglecard><input type=checkbox id=postsched> <b>Schedule automatic patching</b></label>
   <select id=postschedfreq><option value=weekly>Weekly</option><option value=daily>Daily</option></select>
   <select id=postschedday>${['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map(d=>`<option ${d=='Sunday'?'selected':''}>${d}</option>`).join('')}</select>
   <input type=time id=postschedtime value="03:00"></div>
   <div class="card seccard" id=sec-post-uninstall><h3>🗑 Uninstall applications</h3>
   <p><small id=postappsnote>Detecting installed apps…</small></p>
   <input id=postappq placeholder="Search apps…" oninput="postAppFilter()">
   <select id=postappcat onchange="postAppFilter()"><option value="">All categories</option>${(c.categories||[]).map(x=>`<option value=${x.id}>${esc(x.label)}</option>`).join('')}</select>
   <div id=postapps class=togglegrid></div></div>
   <div class="card seccard" id=sec-post-intune><h3>🔑 Intune — enrol this PC / Autopilot hash</h3>
   <p><small>${(c.intune_guide||[]).map(esc).join('<br>')}</small></p>
   <label><input type=radio name=postint value=skip checked> Skip</label>
   <label><input type=radio name=postint value=hash> Capture hardware hash CSV</label>
   <label><input type=radio name=postint value=enrol> Enrol now</label>
   <input id=postgt value=KirraDeploy placeholder="Group Tag"></div>
   <div class="card seccard" id=sec-post-watch><h3>📡 KirraWatch agent action / policy push</h3>
   <p><small>${esc(c.kirrawatch||'')} Same policy pushed from KirraWatch server; agent patches/installs/uninstalls allowed apps and reports progress/log.</small></p></div>
   <div class="card seccard" id=sec-post-run><h3>▶ Preview / Apply</h3>
   <button onclick="postPlan()">👁 Preview plan</button>
   <button class=ghost onclick="postScript()">⬇ Download post-install.ps1</button>
   <button onclick="postApply()">▶ Apply on this PC (admin)</button>
   <div id=postprog></div><pre id=postout></pre></div>`;
   window.POSTALLOWED=c.allowed_apps||[];
   const d=await api('/api/postinstall/apps');window.POSTAPPS=d.apps||[];
   const pd=await api('/api/postinstall/patchable');window.POSTPATCH=pd.apps||[];
   document.getElementById('postpatchnote').textContent=pd.note||'';
   document.getElementById('postappsnote').textContent=d.note||'';
   postPatchFilter();postAppFilter()}
  else if(t==='images'){S=await api('/api/state');
   m.innerHTML=guide('Images you can deploy: OEM custom ISOs, captured Rescue images, Linux ISOs. Drag an ISO file onto the box to fill its name.')+`<div class=card><h2>⭐ Image Library</h2><div class=grid>`+S.images.map(i=>`<div class=diskcard><div style="font-size:38px">💾</div><b>${i.name}</b><br><span class=chip>${i.os}</span><span class=chip>${i.size_h}</span><br><small>sha256 ${i.sha256.slice(0,12)}…</small><br><button class=ghost onclick="delImage('${i.id}')">Delete</button></div>`).join('')+'</div>'+
   `<div class=dropzone id=imgdrop ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')" ondrop="imgDrop(event)"><b>⬇ Drag &amp; drop an ISO/image file here</b><br><small>Fills the name below; enter its path on the server/NAS share, checksum is taken on add</small></div>
   <input id=imgname placeholder="Name"><select id=io><option>Windows</option><option>Linux</option><option>macOS</option><option>KirraNAS</option><option>Other</option></select>
   <input id=ip placeholder="Path on server/NAS share" size=40><button onclick="addImage()">Add image</button>
   <p><small>Checksum is taken on add. OEM Builder custom Windows ISOs and KirraRescue captured images belong here.</small></p></div>`}
  else if(t==='hosts'){S=await api('/api/state');
   m.innerHTML=guide('Machines that boot Rescue/PXE register here. Add a host manually with its MAC for PXE targeting.')+`<div class=card><h2>⭐ Hosts</h2><div class=grid>`+S.hosts.map(h=>`<div class=diskcard><div style="font-size:38px">🖥</div><b>${h.name}</b><br><span class=chip>${h.mac||'no MAC'}</span><span class=chip>${h.ip||'no IP'}</span><br><small>last seen ${h.last_seen?new Date(h.last_seen*1000).toLocaleString():'never'}</small></div>`).join('')+'</div>'+
   `<input id=hn placeholder="Hostname"><input id=hm placeholder="MAC (optional)"><button onclick="addHost()">Add host</button>
   <p><small>KirraRescue boot ISO auto-discovers this server (mDNS) or connect by IP + login/token; machines register here on first boot.</small></p></div>`}
  else if(t==='deploy'){S=await api('/api/state');
   taskProgress(S.jobs);m.innerHTML=guide('Choose host + image, press Deploy, watch progress here and in the bottom task bar. Post-deploy profile sets name/users/drivers.')+`<div class=card><h2>★ Deploy</h2>
   <select id=dh>${S.hosts.map(h=>`<option value=${h.id}>${h.name}</option>`).join('')}</select>
   <select id=di>${S.images.map(i=>`<option value=${i.id}>${i.name}</option>`).join('')}</select>
   <button onclick="deploy()">Deploy</button>
   <h3>Post-deploy profile</h3><input id=pn placeholder="Profile name"><input id=ph placeholder="Hostname pattern">
   <input id=pu placeholder="Users (comma list)"><input id=pd placeholder="Driver pack path">
   <textarea id=ps placeholder="First-boot script" rows=3 cols=50></textarea>
   <button onclick="addProfile()">Save profile</button>`+
   '<div class=grid>'+S.jobs.slice().reverse().map(jobCard).join('')+'</div></div>'}
  else if(t==='oem'){const o=await api('/api/oem');window._oem=o;try{window._pre=await api('/api/preinstall')}catch(e){window._pre=o}
   const dc=o.debloat_catalogue||{};const cc=o.customize_catalogue||{};const ts=o.tool_status||{tools:{}};
   const toolCards=Object.entries(ts.tools||{}).map(([k,v])=>`<div class=gauge><div class=big>${v.present?'✅':'❌'}</div><b>${esc(k)}</b><br><small>${esc(v.purpose)}<br>${v.present?esc(v.path):esc(v.install)}</small></div>`).join('');
   m.innerHTML=guide('Build your custom bootable Windows ISO: pick your own official ISO (never bundled), tick 🧹 Debloat / 🔒 Privacy-AI / ⚡ Optimize / 🎨 Customize, set 🌏 Region, 👤 Accounts/OOBE, 📦 Apps/WinGet, 🧩 Drivers, 🏷 Branding, then Build — progress, log and SHA-256 shown. Left submenu jumps to each section.')+
   `<div class="card seccard" id=oem-sec-source><h2>⭐ OEM Builder — custom Windows ISO</h2>
   <div class=gauges>${toolCards}</div>
   <p><small>${esc(ts.build_hint||'')}</small></p>
   <h3>💿 ISO source — Browse ISO</h3>${sourcePicker('oem','oi')}
   <label>Selected ISO <input id=oi placeholder="Windows ISO path (picked above)" size=54></label>
   <button onclick="oemInspect()">Inspect ISO (SHA-256 + editions)</button>
   <div id=oinspect></div><pre id=oout></pre>
   <label>Profile name <input id=oname value="My OEM build"></label>
   <label>Edition <input id=oe placeholder="Edition (click one from Inspect)"></label>
   <label>Computer name <input id=oc placeholder="(optional)"></label></div>
   <div class="card seccard" id=oem-sec-debloat><h3>🧹 Debloat — remove built-in apps / capabilities / services</h3>
   ${guide('Tick what to remove from the built ISO install. ★ Recommended are pre-ticked — untick anything to keep. Applied at first logon; your current PC is never changed by building.')}
   <p>${debloatButtons('oem','oem-debloat')}</p>
   ${debloatSection('oem',dc,['Built-in apps','Capabilities','Services','Explorer / taskbar'],'oem-debloat')}</div>
   <div class="card seccard" id=oem-sec-privacy><h3>🔒 Privacy / AI</h3>
   ${guide('Telemetry, Recall/Copilot/Cortana, ads and suggestions. ★ Recommended are pre-ticked.')}
   ${debloatSection('oem',dc,['Privacy / AI'],'oem-debloat')}</div>
   <div class="card seccard" id=oem-sec-optimize><h3>⚡ Optimize — Performance / Power / Update</h3>
   ${guide('Performance, power plan and Windows Update behaviour. ★ Recommended are pre-ticked.')}
   <p>${debloatButtons('oem','oem-customize')}</p>
   ${customizeSection('oem',cc,'optimize','oem-customize')}</div>
   <div class="card seccard" id=oem-sec-customize><h3>🎨 Customize — Theme / Taskbar / Start / Explorer / Wallpaper-Lock-Logon</h3>
   ${guide('Theme/taskbar/Start/Explorer toggles plus your wallpaper, lock/logon screen images (paths on server/NAS/This computer upload folder).')}
   ${customizeSection('oem',cc,'customize','oem-customize')}
   <label>Wallpaper image path <input id=obg size=40 placeholder="(optional)"></label>
   <label>Lock/logon image path <input id=olock size=40 placeholder="(optional)"></label>
   <div class=sumbar id=oem-sum></div></div>
   <div class="card seccard" id=oem-sec-region><h3>🌏 Region / Locale</h3>
   <label>Language <input id=olang value="en-AU" size=10></label>
   <label>Locale <input id=olocale value="en-AU" size=10></label>
   <label>Time zone <input id=otz value="AUS Eastern Standard Time" size=28></label>
   <label>Keyboard <input id=okb value="0c09:00000409" size=14></label></div>
   <div class="card seccard" id=oem-sec-accounts><h3>👤 Accounts / OOBE</h3>
   <div class=guide>🧭 <b>Local admin password — where/when:</b> set username + temporary password HERE, before Windows installs. Sign in with it at <b>first login</b>; <b>must change at first login is ON by default</b>, so Windows asks for a new password then. Password is <b>never stored</b> in the profile, log or share — it only goes into autounattend.xml at Generate/Build time, so keep that USB/ISO private and clear the field after. Leave blank = OOBE asks / no password set.</div>
   <label>Local admin username <input id=ou placeholder="e.g. kirraadmin" autocomplete=username></label>
   <label>Temporary password (build-time only, never saved in profile) <input id=opw type=password autocomplete=new-password placeholder="masked"></label>
   <label>Confirm password <input id=opw2 type=password autocomplete=new-password placeholder="repeat password"></label>
   <button type=button onclick="genAdminPw('opw','opw2')">🎲 Generate temporary password</button>
   <button type=button class=ghost onclick="toggleAdminPw('opw','opw2')">👁 Show / hide</button>
   <label class=togglecard><input type=checkbox id=omustchange checked> <b>Must change password at first login</b><small>Default ON.</small></label>
   <label>Product key (your own, optional) <input id=okey placeholder="XXXXX-XXXXX-XXXXX-XXXXX-XXXXX" size=30></label>
   <label class=togglecard><input type=checkbox id=ooobe1 checked> <b>Hide EULA page</b></label>
   <label class=togglecard><input type=checkbox id=ooobe2 checked> <b>Hide online-account requirement</b><small>Allow a local account during OOBE.</small></label>
   <label class=togglecard><input type=checkbox id=ohwb> <b>Hardware-check bypass (TPM/Secure Boot/RAM)</b><span class=chip>⚠ unsupported by Microsoft</span></label>
   <p><small>⚠ If you set a password/product key, it is inside autounattend.xml in the built ISO — keep that ISO private.</small></p></div>
   <div class="card seccard" id=oem-sec-apps><h3>📦 Apps / WinGet</h3>
   ${guide('WinGet apps install at first logon (needs internet then). Offline installers: point to a bundled apps folder on the server/NAS.')}
   <div class=togglegrid>${['Microsoft.PowerToys','7zip.7zip','Google.Chrome','Mozilla.Firefox','VideoLAN.VLC','Notepad++.Notepad++','Microsoft.VisualStudioCode','Git.Git'].map(a=>`<label class=togglecard><input type=checkbox class=oem-winget value="${a}"> <b>${a}</b><small>winget install -e --id ${a}</small></label>`).join('')}</div>
   <label>Extra WinGet ids (comma list) <input id=owinget size=40 placeholder="Publisher.App, …"></label>
   <label>Bundled offline apps folder <input id=oapps size=40 placeholder="(optional path)"></label></div>
   <div class="card seccard" id=oem-sec-drivers><h3>🧩 Drivers</h3>
   ${guide('Import the driver pack for the exact model from the maker official support page (folder/.zip on server/NAS/network, or official https link). Drivers install at first logon via pnputil; boot-image DISM injection only where DISM + admin are available — honest log either way.')}
   <label>Driver model <input id=od placeholder="e.g. EliteBook-840-G8"></label>
   <label>Driver source path <input id=odsrc size=40 placeholder="Folder/.zip path"></label>
   <button class=ghost onclick="oemDriverImport()">Import driver pack</button>
   <div class=grid>${(o.drivers||[]).map(d=>`<div class=diskcard><b>🧩 ${esc(d.model)}</b> <span class=chip>${esc(d.version)}</span><br><small>${d.inf_count} .inf file(s)</small></div>`).join('')||'<p><small>No driver packs imported yet.</small></p>'}</div></div>
   <div class="card seccard" id=oem-sec-branding><h3>🏷 Branding</h3>
   <label>OEM manufacturer <input id=om value="KirraSyncAU"></label>
   <label>OEM model <input id=omodel placeholder="(optional)"></label>
   <label>Support URL <input id=ourl size=32 value="https://github.com/KirraSyncAU"></label><label>Support email <input id=oemail value="KirraSyncAU@gmail.com"></label>
   <label>Support phone <input id=ophone placeholder="(optional)"></label>
   <label>OEM logo path (any image, auto BMP) <input id=ologo size=36 placeholder="optional — or drag & drop below"></label>${imgSlot('oem','oemlogo','OEM logo — drag & drop any image, auto 256×256 BMP')}</div>
   ${parityHtml('oem',window._pre||o)}
   <div class="card seccard" id=oem-sec-build><h3>💿 Create custom ISO — build bootable ISO</h3>
   <div class=sumbar id=oem-sum2></div>
   <label>Output ISO name <input id=ooutname placeholder="(source name)-KirraOEM"></label>
   <label><input type=checkbox id=oover> overwrite existing output</label>
   <button class=ghost onclick="oemBuildPlan()">Check build plan</button>
   <button onclick="oemBuild()">🔨 Build custom ISO</button>
   <button class=ghost onclick="oemLinux()">Linux preseed/cloud-init</button>
   <button class=ghost onclick="oemSettings()">All customise settings catalogue</button>
   <div id=obuildprog></div>
   <h4>Built ISOs</h4><div class=grid id=obuilt>${(o.outputs||[]).map(x=>`<div class=diskcard><b>💿 ${esc(x.name)}</b><br><span class=chip>${esc(x.size||'')}</span><span class=chip>${esc(x.built||'')}</span><br><small>sha256 ${esc((x.sha256||'').slice(0,16))}…<br>${esc(x.path||'')}</small><br><button class=ghost onclick="document.getElementById('oem-expsource').value='${jp(x.path||'')}';goSec('oem-sec-export')">📤 Export this ISO</button></div>`).join('')||'<p><small>None yet — pick your official Windows ISO above, tick Debloat/Customize, then Build.</small></p>'}</div></div>
   <div class="card seccard" id=oem-sec-export><h3>📤 Export destination</h3>
   ${guide('Export the built ISO to a server/NAS folder (browse), This computer (save/download), a network share, or rclone/cloud. Folder/cloud copies show progress and SHA-256 verify.')}
   <label>ISO to export <input id=oem-expsource size=54 placeholder="Built ISO path (pick from Built ISOs above)"></label>
   ${exportPicker('oem')}</div>`;
   updateSums('oem');srcMode('oem','server','oi');expMode('oem','server')}

  else if(t==='pxe'){const p=await api('/api/pxe');
   m.innerHTML=guide('PXE lets a blank machine boot over the network into Pre-Install, then install the chosen image. Menu builds from the Image Library.')+`<div class=card><h2>★ PXE Boot Server</h2><p><small>${p.notes.join('<br>')}</small></p>
   <h3>dnsmasq (proxyDHCP)</h3><pre>${p.dnsmasq}</pre><h3>iPXE menu (auto from Image Library)</h3><pre>${p.menu_ipxe}</pre>
   <h3>TFTP layout</h3><pre>${p.tftp_layout.join('\\n')}</pre></div>`}
  else if(t==='integrations'){const d=await api('/api/discover');
   m.innerHTML=guide('From KirraNAS this auto-connects with SSO. Standalone, boot agents use the token panel below — each Kirra app mints its own token.')+`<div class=card><h2>★ Integrations</h2><p>Discovery: <b>${d.mdns}</b> port ${d.port} — Rescue boot ISO finds this server automatically, or enter its IP manually.</p>
   <h3>🔑 Agent token panel</h3>
   <label>Agent URL <input readonly size=36 value="${location.origin}"></label>
   <p><small>Use the existing token if agents already connect — do not generate a new one unless replacing it. Existing token is stored hashed and cannot be shown again. ⚠ Generating a NEW token disconnects agents using the old one immediately.</small></p>
   <button onclick="rotate()">Generate NEW token</button> <span id=tok></span>
   <button class=ghost onclick="tokCopy()">Copy</button><button class=ghost onclick="tokHide()">Hide</button> <small id=tokstatus></small></div>`}
  else if(t==='log'){const j=await api('/api/journal');
   const errs=j.entries.filter(e=>/error|fail/i.test(e.event+' '+e.detail)).length;document.getElementById('act').textContent=errs||'';
   m.innerHTML=guide('Plain-English journal: what happened, what was actioned, by whom. Filter below.')+`<div class=card><h2>⭐ Log Viewer</h2><div class=gauges><div class=gauge><div class=big>${j.entries.length}</div>events</div><div class=gauge><div class=big>${errs}</div>errors</div><div class=gauge><div class=big>${new Set(j.entries.map(e=>e.event)).size}</div>action types</div></div>
   ${progBar(j.entries.length?100-errs/j.entries.length*100:100,'healthy events')}
   <input id=logq placeholder="Filter logs…" oninput="logFilter(this.value)">
   <div class=logchart>${j.entries.slice(-40).map(e=>`<div style="height:${30+((e.event.length*7)%40)}px" title="${e.event}"></div>`).join('')}</div>
   <div class=grid>`+j.entries.map(e=>`<div class=diskcard><b>${e.event}</b><br><small>${new Date(e.ts*1000).toLocaleString()} · by ${e.actor}</small><br>${e.detail}</div>`).join('')+'</div></div>'}
  else if(t==='help'){m.innerHTML=guide('Top row is the main menu, left column is the selected page submenu. Beginner guides on every tab; Advanced mode (top) hides them.')+`<div class=card><h2>Help → About</h2>
   <p>KirraDeploy v${(await api('/api/health')).version} · port ${location.port||8773}</p>
   <p><a style="color:#22c55e" href="https://github.com/KirraSyncAU/KirraDeploy">Repo</a> ·
   <a style="color:#22c55e" href="https://github.com/KirraSyncAU">KirraSyncAU</a> ·
   <a style="color:#22c55e" href="https://github.com/KirraSyncAU/KirraDeploy/releases">Releases / updates</a> ·
   <a style="color:#22c55e" href="https://github.com/KirraSyncAU/KirraDeploy/blob/main/CHANGELOG.md">Changelog</a> ·
   <a style="color:#22c55e" href="https://github.com/KirraSyncAU/KirraDeploy/issues">Report an issue</a></p>
   <p>Concept, founder and project management: <b>Rasel Mahmud</b>.<br>Developers: Ashi and Arizrah.<br>
   MIT · KirraSyncAU@gmail.com</p>
   <h3>Account security — forgot password</h3><p>Recovery codes (setup, shown once), 2FA authenticator, KirraNAS admin SSO reset, console reset <code>python3 app.py --reset-admin USER</code>, one-use reset file USB/share, first-setup only from console. No backdoor/default password. Guide: docs/ACCOUNT-RECOVERY.md</p><h3>How-to guide (with screenshots)</h3><p><a style="color:#22c55e" href="https://github.com/KirraSyncAU/KirraDeploy/blob/main/docs/HELP.md">docs/HELP.md — every feature, step by step</a></p><p>${TABS.map(x=>`<button class=ghost onclick="show('${x}')">${TABLABEL[x]||x}</button>`).join(' ')}</p>
   <button class=ghost onclick="copySysInfo()">Copy system info (no secrets)</button>
   <p><small>Windows ISO is never bundled or redistributed — deploy only images you have rights to. OEM Builder makes your custom Windows ISO; KirraDeploy delivers it.</small></p></div>`}
  if(sec){const _e=document.getElementById(sec);if(_e)_e.scrollIntoView({block:'start'})}
 }catch(e){ if(String(e.message).includes('login')||String(e.message).includes('setup')) login(m); else m.innerHTML=`<div class=card><h2>⚠ Could not load ${t}</h2><p>${e.message}</p><button onclick="show('${t}')">↻ Retry</button></div>` }
}
async function copySysInfo(){const d=await api('/api/health');await navigator.clipboard.writeText('KirraDeploy v'+d.version+' '+location.origin+' '+navigator.userAgent);kirraAlert('System info copied (no secrets)')}
function login(m){m.innerHTML=`<div class=card><h2>KirraDeploy login</h2>
 <input id=u placeholder="Username" autocomplete=username><input id=p type=password placeholder="Password" autocomplete=current-password><input id=p2 type=password placeholder="Confirm password (first setup only)" autocomplete=new-password><input id=otp placeholder="2FA code (only if enabled)" inputmode=numeric>
 <button onclick="doLogin()">Login / create admin</button><p><small>First open creates admin + 10 recovery codes shown ONCE - save them. No backdoor/default password. Installed from KirraNAS, SSO signs you in instead. Portable opens straight in with no login (local-only); optional portable lock in Settings.</small></p>
 <p><button class=ghost onclick="document.getElementById('forgot').style.display='block'">Forgot password?</button></p>
 <div id=forgot style="display:none"><h3>Reset password</h3><p><small>Recovery/backup code, 2FA code, or one-use reset file token USB/share (console-created, 15 min). KirraNAS admin can reset via SSO. Nothing set up + no physical access = no reset, by design.</small></p>
 <input id=fu placeholder="Username"><input id=fcode placeholder="Recovery / 2FA / reset token"><label><input type=checkbox id=ffile> Reset file on USB/share</label>
 <input id=fnew type=password placeholder="New password (8+)"><input id=fnew2 type=password placeholder="Confirm">
 <button onclick="forgotPw()">Reset password</button></div>${essential8Card()}</div>`}
async function forgotPw(){if(fnew.value!=fnew2.value)return kirraAlert('New passwords do not match');try{const d=await api('/api/forgot-password','POST',{user:fu.value,code:fcode.value,reset_file:ffile.checked,new_password:fnew.value});await kirraAlert('Password reset - sign in'+(d.recovery_codes?'\\n\\nNEW recovery codes save once:\\n'+d.recovery_codes.join('\\n'):''));location.reload()}catch(e){kirraAlert(e.message)}}
async function doLogin(){if(document.getElementById('p2').value&&p.value!=p2.value)return kirraAlert('Passwords do not match');try{const d=await api('/api/login','POST',{user:u.value,password:p.value,otp:document.getElementById('otp')?otp.value:''});if(d.recovery_codes)await kirraAlert('SAVE RECOVERY CODES NOW shown once:\\n\\n'+d.recovery_codes.join('\\n'));show('dashboard')}catch(e){kirraAlert(e.message)}}


function postAppFilter(){const q=(document.getElementById('postappq').value||'').toLowerCase();const cat=document.getElementById('postappcat').value;
 document.getElementById('postapps').innerHTML=(window.POSTAPPS||[]).filter(a=>(!cat||a.category==cat)&&(!q||a.name.toLowerCase().includes(q))).map(a=>{const i=window.POSTAPPS.indexOf(a);
 return `<label class=togglecard><input type=checkbox class=postuninstall value=${i} ${a.protected?'disabled':''}> <b>${esc(a.name)}</b>${a.protected?'<span class=chip>protected</span>':''}<small>${esc(a.category||'')} · ${esc(a.id||a.source||'')}</small></label>`}).join('')||'<small>No apps detected here — run portable on the Windows PC.</small>'}
function postPatchFilter(){const q=(document.getElementById('postpatchq').value||'').toLowerCase();
 document.getElementById('postpatchlist').innerHTML=(window.POSTPATCH||[]).filter(a=>!q||a.name.toLowerCase().includes(q)).map(a=>{const i=window.POSTPATCH.indexOf(a);
 return `<label class=togglecard><input type=checkbox class=postpatchpick value=${i}> <b>${esc(a.name)}</b><small>${esc(a.id||'')} ${esc(a.current||'')} → ${esc(a.available||'')}</small></label>`}).join('')||'<small>No patchable apps listed here — winget check runs on the Windows PC.</small>'}
function postPatchAll(v){document.querySelectorAll('.postpatchpick').forEach(x=>x.checked=v)}
function postBody(){return {restore_point:document.getElementById('postrestore').checked,
 install:[...document.querySelectorAll('.postinstallapp:checked')].map(e=>window.POSTALLOWED[+e.value]),
 uninstall:[...document.querySelectorAll('.postuninstall:checked')].map(e=>window.POSTAPPS[+e.value]),
 patch_apps:document.getElementById('postpatch').checked,
 patch_pick:[...document.querySelectorAll('.postpatchpick:checked')].map(e=>window.POSTPATCH[+e.value]),
 patch_schedule:{enabled:document.getElementById('postsched').checked,frequency:document.getElementById('postschedfreq').value,day:document.getElementById('postschedday').value,time:document.getElementById('postschedtime').value},
 intune:document.querySelector('input[name=postint]:checked').value,group_tag:document.getElementById('postgt').value}}
async function postPlan(){const d=await api('/api/postinstall','POST',{action:'plan',...postBody()});
 document.getElementById('postout').textContent=d.policy.summary+'\\n'+JSON.stringify(d.policy,null,1)}
async function postScript(){const d=await api('/api/postinstall','POST',{action:'script',...postBody()});
 const a=document.createElement('a');a.href='data:text/plain;charset=utf-8,'+encodeURIComponent(d.script);a.download='post-install.ps1';a.click();
 document.getElementById('postout').textContent=d.policy.summary}
async function postApply(){if(!await kirraConfirm('Apply Post-Install on THIS PC? Restore point first if ticked. Admin/UAC may prompt.'))return;
 const d=await api('/api/postinstall','POST',{action:'apply',...postBody()});
 if(!d.id){document.getElementById('postout').textContent=d.error||d.policy.summary;return}
 const iv=setInterval(async()=>{const j=await api('/api/postinstall/job?id='+d.id);
  document.getElementById('postprog').innerHTML=progBar(j.progress,'Post-Install '+j.status);
  document.getElementById('postout').textContent=(j.log||[]).join('\\n');
  if(j.status!='running')clearInterval(iv)},1000)}
async function preDetect(){show('preinstall')}
async function preName(){const r=await api('/api/preinstall','POST',{action:'naming',device:{manufacturer:pm.value,model:pmo.value,serial:ps.value},naming_format:pf.value,prefix:pp.value,manual_name:pmn.value});pname.textContent=r.computer_name;pagent.textContent=r.agent.message;pvalid.textContent=r.computer_name.length<=15?'✓ valid name ('+r.computer_name.length+'/15)':'⚠ too long';pvalid.style.color=r.computer_name.length<=15?'#2ee6a8':'#ff8080'}
async function preHash(){const r=await api('/api/preinstall','POST',{action:'hash-csv',serial:ps.value,hardware_hash:phash.value,group_tag:pgt.value});
 const a=document.createElement('a');a.href='data:text/csv;charset=utf-8,'+encodeURIComponent(r.csv);a.download='AutopilotHWID.csv';a.click()}

function genAdminPw(a,b){const cs='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$%';const r=new Uint32Array(16);crypto.getRandomValues(r);
 const pw=[...r].map(x=>cs[x%cs.length]).join('');const e1=document.getElementById(a),e2=document.getElementById(b);
 if(e1)e1.value=pw;if(e2)e2.value=pw;kirraAlert('Temporary password generated and filled in both fields (masked). Note it down for first login — it is not stored anywhere. Use Show to view it.')}
function toggleAdminPw(a,b){[a,b].forEach(id=>{const e=document.getElementById(id);if(e)e.type=e.type=='password'?'text':'password'})}
function adminPwCheck(a,b){const e1=document.getElementById(a),e2=document.getElementById(b);
 if(e1&&e1.value&&e1.value.length<8){kirraAlert('Local admin password needs 8+ characters');return false}
 if(e1&&e2&&e1.value!=e2.value){kirraAlert('Local admin password and confirm do not match');return false}return true}
function adminPwBody(){return {local_account:puser.value,local_password:document.getElementById('plocalpw').value,local_password_confirm:document.getElementById('plocalpw2').value,must_change_first_login:document.getElementById('pmustchange').checked}}
function preForm(){return {device:{manufacturer:pm.value,model:pmo.value,serial:ps.value},naming_format:pf.value,prefix:pp.value,manual_name:pmn.value,
 brand_agent:pa.checked,intune:document.querySelector('input[name=pint]:checked').value,group_tag:pgt.value,hardware_hash:phash.value,
 apps:[...document.querySelectorAll('.papp:checked')].map(x=>x.value),packs:[...document.querySelectorAll('.ppack:checked')].map(x=>x.value),
 debloat:collect('pre-debloat'),customize:collect('pre-customize'),
 language:plang.value,locale:plocale.value,timezone:ptz.value,keyboard:pkb.value,
 user_name:puser.value,must_change_first_login:document.getElementById('pmustchange').checked,oobe_hide_eula:poobe1.checked,oobe_hide_online_account:poobe2.checked,hardware_bypass:phwb.checked,
 driver_model:pdriver.value,oem_manufacturer:pbrand.value,oem_model:pbrandmodel.value,oem_support_url:pbrandurl.value,oem_support_email:pbrandemail.value,oem_support_phone:pbrandphone.value,oem_logo:(window._img['preoemlogo']||{}).path||'',
 debloat_profile:pprof.value,...parityForm('pre')}}
async function preSubmit(){try{const r=await api('/api/preinstall','POST',{action:'submit',checklist:preForm()});
 pout.textContent=r.checklist.summary.join('\\n')+'\\n\\nSaved to Deploy host inventory'+(r.hash_saved?' + hash CSV stored (sensitive)':'')+'.\\nNext: OEM Builder build / Deploy job / KirraBoot USB, then start installation.'}catch(e){pout.textContent='⚠ '+e.message}}
async function browseDestPre(path){
 const list=document.getElementById('pre-expbrowse');
 const r=await api('/api/oem','POST',{action:'browse',path:path!=null?path:pexp.value});
 if(!r.ok){list.innerHTML='<small>⚠ '+esc(r.error)+'</small>';return}
 let h=r.parent?`<button onclick="browseDestPre('${jp(r.parent)}')">⬆ .. (up)</button>`:'';
 h+=r.entries.filter(e=>e.dir).map(e=>`<button onclick="pexp.value='${jp(e.path)}';browseDestPre('${jp(e.path)}')">📁 ${esc(e.name)}</button>`).join('');
 list.innerHTML=h||'<small>No sub-folders — bundle writes into the folder above.</small>';
 if(r.path)pexp.value=r.path}
async function preBundle(){if(!adminPwCheck('plocalpw','plocalpw2'))return;try{const r=await api('/api/preinstall','POST',{action:pexp.value?'export-bundle':'boot-bundle',checklist:preForm(),windows_iso:piso.value,dest:pexp.value,...adminPwBody()});
 const a=document.createElement('a');a.href='data:text/xml;charset=utf-8,'+encodeURIComponent(r.bundle.files['autounattend.xml']);a.download='autounattend.xml';a.click();
 pout.textContent=r.checklist.summary.join('\\n')+'\\n\\nFiles: '+Object.keys(r.bundle.files).join(', ')+'\\n'+(r.written?'Exported: '+r.written.join(', ')+'\\n':'')+'Launch:\\n'+Object.values(r.bundle.launch).join('\\n')+'\\n'+r.bundle.offline}catch(e){pout.textContent='⚠ '+e.message}}
function imgDrop(e){e.preventDefault();e.currentTarget.classList.remove('over');const f=e.dataTransfer.files[0];if(!f)return;imgname.value=f.name.replace(/\\.(iso|img|wim|esd|vhd|vhdx|vmdk|qcow2)$/i,'');
 const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload?name='+encodeURIComponent(f.name));
 xhr.onload=()=>{try{const r=JSON.parse(xhr.responseText);if(r.ok){ip.value=r.path;kirraAlert('Uploaded to server: '+r.path)}else kirraAlert(r.error)}catch(err){kirraAlert('upload failed')}};
 xhr.send(f)}
async function addImage(){await api('/api/images','POST',{name:imgname.value,os:io.value,path:ip.value});show('images')}
async function delImage(id){await api('/api/images/delete','POST',{id});show('images')}
async function addHost(){await api('/api/hosts','POST',{name:hn.value,mac:hm.value});show('hosts')}
async function deploy(){await api('/api/jobs','POST',{host_id:dh.value,image_id:di.value});show('deploy')}
async function addProfile(){await api('/api/profiles','POST',{name:pn.value,hostname:ph.value,users:pu.value,drivers:pd.value,script:document.getElementById('ps').value});kirraAlert('profile saved')}
function oemProfile(){const extra=owinget.value.split(',').map(x=>x.trim()).filter(Boolean);
 return {name:oname.value,edition:oe.value,computer_name:oc.value,user_name:ou.value,must_change_first_login:document.getElementById('omustchange').checked,
  language:olang.value,locale:olocale.value,timezone:otz.value,keyboard:okb.value,
  oobe_hide_eula:ooobe1.checked,oobe_hide_online_account:ooobe2.checked,hardware_bypass:ohwb.checked,
  theme:collect('oem-customize').includes('theme-light')?'light':'dark',
  background:obg.value,lockscreen:olock.value,
  oem_manufacturer:om.value,oem_model:omodel.value,oem_support_url:ourl.value,oem_support_email:oemail.value,oem_support_phone:ophone.value,oem_logo:(window._img['oemoemlogo']||{}).path||ologo.value,
  apps_folder:oapps.value,driver_model:od.value,product_key:okey.value,
  debloat:collect('oem-debloat'),customize:collect('oem-customize'),
  winget_apps:collect('oem-winget').concat(extra),...parityForm('oem')}}
async function oemInspect(){const box=document.getElementById('oinspect');box.innerHTML=skeleton('Inspecting ISO');
 try{const r=await api('/api/oem','POST',{action:'inspect',iso:oi.value});
  if(!r.ok){box.innerHTML='<div class=guide>⚠ '+esc(r.error)+'</div>';return}
  box.innerHTML=`<div class=gauges>
   <div class=gauge><div class=big>💿 ${esc(r.size)}</div>${esc(r.name)}</div>
   <div class=gauge><div class=big>${r.is_windows_iso?'✅ Windows ISO':'⚠ Not Windows?'}</div>${r.file_count} files · ${esc(r.volume_label||'')}</div>
   <div class=gauge><div class=big>${r.bootable_uefi?'✅ UEFI':'❌ UEFI'}</div>boot image ${r.bootable_bios?'· ✅ BIOS':''}</div>
   <div class=gauge><div class=big>${(r.editions||[]).length}</div>editions found</div></div>
   <p><small>SHA-256 ${esc(r.sha256)}</small></p>
   ${(r.warnings||[]).map(w=>'<div class=guide>⚠ '+esc(w)+'</div>').join('')}
   <h4>Editions — click to select</h4><div class=grid>${(r.editions||[]).map(e=>`<button class=diskcard style="text-align:left;color:#e2e8f0" onclick="oe.value='${jp(e.name)}'"><b>${esc(e.name)}</b><br><small>index ${esc(e.index)} ${esc(e.description||'')}</small></button>`).join('')||'<p><small>No edition list read (large/multi-extent install image) — type the edition name exactly, or leave blank to choose in Setup.</small></p>'}</div>`;
  oout.textContent=r.message||''}catch(e){box.innerHTML='<div class=guide>⚠ '+esc(e.message)+'</div>'}}
async function oemBuildPlan(){try{const r=await api('/api/oem','POST',{action:'build-plan',iso:oi.value,profile:oemProfile()});
  document.getElementById('obuildprog').innerHTML=r.ok?
   `<div class=guide>✅ Build plan for <b>${esc(r.iso_name)}</b> (${esc(r.iso_size)})<br>${esc(r.debloat.line)}<br>${esc(r.customize.line)}<br>
    Injects: ${esc(r.injections.join(' · '))}<br>Stages: ${esc(r.stages.join(' → '))}<br>
    ${r.can_build?'✅ Tools ready to build a bootable ISO.':'⚠ '+esc(r.tools.build_hint)}
    ${(r.warnings||[]).map(w=>'<br>⚠ '+esc(w)).join('')}<br><small>${esc(r.never_bundled)}</small></div>`
   :'<div class=guide>⚠ '+esc(r.error)+'</div>'}catch(e){kirraAlert(e.message)}}
async function oemBuild(){try{
  const plan=await api('/api/oem','POST',{action:'build-plan',iso:oi.value,profile:oemProfile()});
  if(!plan.ok){kirraAlert(plan.error);return}
  if(!plan.can_build){kirraAlert(plan.tools.build_hint);oemBuildPlan();return}
  const r=await api('/api/oem','POST',{action:'build',iso:oi.value,profile:oemProfile(),
   password:opw.value,password_confirm:document.getElementById('opw2').value,must_change_first_login:document.getElementById('omustchange').checked,output_name:ooutname.value,overwrite:oover.checked?'1':''});
  if(!r.ok){kirraAlert(r.error||r.message);return}
  pollJob(r.job,'obuildprog',j=>{if(j.status=='done'){show('oem')}else kirraAlert(j.message||'build failed — see log')});
 }catch(e){kirraAlert(e.message)}}
async function oemDriverImport(){try{const r=await api('/api/oem','POST',{action:'driver-import',model:od.value,source:odsrc.value});
  kirraAlert(r.message||r.error);if(r.ok)show('oem')}catch(e){kirraAlert(e.message)}}
async function oemLinux(){const r=await api('/api/oem','POST',{action:'linux',profile:oemProfile()});oout.textContent=r.preseed+'\\n'+r.cloud_init}
async function oemSettings(){const r=await api('/api/oem','POST',{action:'settings'});oout.textContent=Object.entries(r.categories).map(([c,ss])=>c+':\\n'+ss.map(s=>' '+(s.recommended?'★':' ')+' '+s.label+' ['+s.risk+(s.reversible?'':', not reversible')+'] — '+s.technical).join('\\n')).join('\\n')+'\\nWinGet: '+r.winget.map(w=>w.name).join(', ')}
function logFilter(q){q=q.toLowerCase();document.querySelectorAll('.logrow').forEach(r=>r.style.display=r.textContent.toLowerCase().includes(q)?'':'none')}
async function rotate(){if(!await kirraConfirm('Generate NEW token? Old token stops immediately.'))return;const r=await api('/api/token/rotate','POST',{});tok.textContent=r.token;tokstatus.textContent='shown once, auto-hides in 60s';setTimeout(tokHide,60000)}
function tokHide(){const e=document.getElementById('tok');if(e)e.textContent='';const st=document.getElementById('tokstatus');if(st)st.textContent='hidden'}
async function tokCopy(){const v=document.getElementById('tok').textContent;if(!v)return kirraAlert('No token shown — generate first');await navigator.clipboard.writeText(v);kirraAlert('Token copied')}
api('/api/health').then(d=>document.getElementById('ver').textContent='v'+d.version).catch(()=>{});
api('/api/preinstall').then(c=>{const h=hashRoute();show(location.hash?h[0]:(c.boot_mode?'preinstall':'dashboard'),h[1])}).catch(()=>{const h=hashRoute();show(h[0],h[1])});
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        try: return json.loads(self.rfile.read(n) or b"{}")
        except Exception: return {}
    def authed_user(self):
        if portable_no_login() and _loopback(self.client_address[0]):
            return "portable"
        tok = ""
        for part in (self.headers.get("Cookie") or "").split(";"):
            if part.strip().startswith("kd_session="): tok = part.strip()[11:]
        return SESSIONS.get(tok)
    def token_ok(self):
        cfg = load_cfg()
        given = self.headers.get("X-Kirra-Token", "")
        return bool(cfg.get("token_hash") and given and
                    hmac.compare_digest(hashlib.sha256(given.encode()).hexdigest(), cfg["token_hash"]))
    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html", "/index", "/home"):
            body = PAGE.encode(); self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        if u.path in ("/assets/icon.png", "/favicon.ico"):
            p = pathlib.Path(__file__).parent / "assets" / "icon.png"
            if p.exists():
                body = p.read_bytes(); self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
        if u.path in ("/api/health", "/health"):
            return self.send_json({"ok": True, "app": "kirradeploy", "version": VERSION, "portable": PORTABLE, "no_login": portable_no_login()})
        if u.path == "/api/me":
            user = self.authed_user()
            return self.send_json({"user": user, "setup": (not portable_no_login()) and not load_cfg().get("users"),
                                   "portable": PORTABLE, "no_login": portable_no_login(),
                                   "portable_lock": portable_lock()})
        if u.path == "/api/discover":
            return self.send_json(discovery_info())
        if u.path == "/boot/menu.ipxe":
            st = load_state(); ip = self.headers.get("Host", "127.0.0.1").split(":")[0]
            body = pxe_configs(ip, st["images"])["menu_ipxe"].encode()
            self.send_response(200); self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        if not self.authed_user():
            return self.send_json({"error": "login required"}, 401)
        if u.path == "/api/download":
            # Export → This computer save/download (auth, allowed roots only)
            q = parse_qs(u.query)
            target = _src.safe_path((q.get("path") or [""])[0],
                                    extra_roots=[DATA]) if _src else None
            if target is None or not target.is_file():
                return self.send_json({"error": "file not found or outside allowed folders"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             f'attachment; filename="{target.name}"')
            self.send_header("Content-Length", str(target.stat().st_size))
            self.end_headers()
            with open(target, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    self.wfile.write(chunk)
            journal("export download", target.name, self.authed_user())
            return
        if u.path == "/api/sources":
            if _src is None: return self.send_json({"error": "sources unavailable"}, 500)
            return self.send_json({"ok": True, "sources": _src.source_options(),
                                   "export_options": _src.export_options(),
                                   "portable": PORTABLE, "data_dir": str(DATA)})
        if u.path == "/api/state":
            st = load_state(); st["version"] = VERSION; st["portable"] = PORTABLE; st["no_login"] = portable_no_login(); st["portable_lock"] = portable_lock()
            return self.send_json(st)
        if u.path == "/api/pxe":
            ip = self.headers.get("Host", "127.0.0.1").split(":")[0]
            return self.send_json(pxe_configs(ip, load_state()["images"]))
        if u.path == "/api/oem":
            if _oem is None: return self.send_json({"error": "OEM module unavailable"}, 500)
            return self.send_json(_oem.oem_overview())
        if u.path == "/api/preinstall":
            if _pre is None: return self.send_json({"error": "preinstall module unavailable"}, 500)
            cat = _pre.catalogue(); cat["device"] = _pre.detect_device()
            return self.send_json(cat)
        if u.path == "/api/postinstall":
            if _post is None: return self.send_json({"error": "postinstall module missing"}, 500)
            return self.send_json(_post.catalogue())
        if u.path == "/api/postinstall/apps":
            if _post is None: return self.send_json({"error": "postinstall module missing"}, 500)
            return self.send_json(_post.installed_apps())
        if u.path == "/api/postinstall/patchable":
            if _post is None: return self.send_json({"error": "postinstall module missing"}, 500)
            return self.send_json(_post.patchable_apps())
        if u.path == "/api/postinstall/job":
            jid = (parse_qs(u.query).get("id") or [""])[0]
            return self.send_json(POSTJOBS.get(jid) or {"error": "unknown job"}, 200 if jid in POSTJOBS else 404)
        if u.path == "/api/journal":
            return self.send_json({"entries": read_journal()})
        return self.send_json({"error": "not found"}, 404)
    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/upload":
            # This computer picker/upload: raw file body, streamed, SHA-256.
            user = self.authed_user()
            if not user:
                return self.send_json({"error": "login required"}, 401)
            q = parse_qs(u.query)
            name = pathlib.Path((q.get("name") or ["upload.iso"])[0]).name
            name = "".join(c for c in name if c.isalnum() or c in "._-") or "upload.iso"
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return self.send_json({"error": "empty upload"}, 400)
            dest_dir = DATA / "oem-data" / "uploads"
            dest_dir.mkdir(parents=True, exist_ok=True)
            try:
                free = shutil.disk_usage(dest_dir).free
            except OSError:
                free = None
            if free is not None and free < n:
                return self.send_json({"error": "not enough free space for upload"}, 400)
            dest = dest_dir / name
            if dest.exists():
                stem, suf = dest.stem, dest.suffix
                i = 1
                while dest.exists():
                    dest = dest_dir / f"{stem}-{i}{suf}"; i += 1
            h, remaining = hashlib.sha256(), n
            tmp = dest.with_name(dest.name + ".kirra-part")
            with open(tmp, "wb") as out:
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    out.write(chunk); h.update(chunk); remaining -= len(chunk)
            if remaining > 0:
                tmp.unlink(missing_ok=True)
                return self.send_json({"error": "upload incomplete — Retry"}, 400)
            tmp.replace(dest)
            journal("iso uploaded", f"{dest.name} ({human(n)})", user)
            return self.send_json({"ok": True, "path": str(dest), "name": dest.name,
                                   "size": human(n), "sha256": h.hexdigest(),
                                   "message": f"Uploaded {dest.name} — now Inspect it."})
        b = self.body_json()
        if u.path in ("/api/login", "/api/forgot-password", "/api/admin-reset-sso"):
            cfg = load_cfg(); cfg.setdefault("users", {})
            if u.path == "/api/admin-reset-sso":
                tok = self.headers.get("X-Kirra-Token", "") or b.get("token", "")
                if not (cfg.get("token_hash") and tok and hmac.compare_digest(
                        hashlib.sha256(tok.encode()).hexdigest(), cfg["token_hash"])):
                    journal("SSO admin reset refused", b.get("user", ""), "kirranas-admin")
                    return self.send_json({"error": "Bad KirraNAS integration token"}, 403)
                rec = cfg["users"].get((b.get("user") or "").strip().lower())
                if not rec: return self.send_json({"error": "Unknown app user"}, 404)
                temp = secrets.token_urlsafe(12)
                rec["password"] = hash_pw(temp); rec["must_change"] = True
                if _acct: _acct.record_success(rec)
                save_cfg(cfg); SESSIONS.clear()
                journal("Password reset by KirraNAS admin (SSO)", b.get("user", ""), "kirranas-admin")
                return self.send_json({"ok": True, "temporary_password": temp,
                                       "note": "Shown once to NAS admin; must change at login"})
            if u.path == "/api/forgot-password":
                user = (b.get("user") or "").strip().lower(); rec = cfg["users"].get(user)
                if len(b.get("new_password") or "") < 8:
                    return self.send_json({"error": "New password needs 8+ characters"}, 400)
                if not rec or not _acct:
                    journal("Password reset refused", user, user)
                    return self.send_json({"error": "Reset refused - check username and code"}, 401)
                if _acct.lockout_left(rec):
                    return self.send_json({"error": f"Locked - wait {_acct.lockout_left(rec)//60+1} min"}, 429)
                code = b.get("code", ""); method = ""
                if b.get("reset_file"):
                    token, where = _acct.find_reset_file(["/media", "/mnt", str(DATA / "reset-inbox")])
                    if token and _acct.consume_reset_token(cfg, user, token): method = "reset file " + where
                if not method and code and _acct.consume_reset_token(cfg, user, code): method = "physical reset token"
                if not method and code and _acct.consume_recovery_code(rec, code): method = "recovery/backup code"
                if not method and code and rec.get("totp_secret") and _acct.verify_totp(rec["totp_secret"], code): method = "2FA authenticator"
                if not method:
                    _acct.record_failure(rec); save_cfg(cfg)
                    journal("Password reset failed", user, user)
                    return self.send_json({"error": "Reset refused - code wrong/expired/used. Options: recovery code, 2FA, KirraNAS admin SSO reset, physical console reset."}, 401)
                rec["password"] = hash_pw(b["new_password"]); rec.pop("must_change", None)
                _acct.record_success(rec); codes = _acct.generate_recovery_codes(rec)
                save_cfg(cfg); SESSIONS.clear()
                journal("Password reset via " + method, user, user)
                return self.send_json({"ok": True, "method": method, "recovery_codes": codes})
            user = (b.get("user") or "").strip().lower(); pw = b.get("password") or ""
            if not user or len(pw) < 6:
                return self.send_json({"error": "username + password (6+ chars) required"}, 400)
            codes = None
            if not cfg["users"]:
                if len(pw) < 8:
                    return self.send_json({"error": "First admin password needs 8+ characters"}, 400)
                rec = {"password": hash_pw(pw), "role": "admin"}
                codes = _acct.generate_recovery_codes(rec) if _acct else []
                cfg["users"][user] = rec
                if user not in cfg["acl"]["allow"]: cfg["acl"]["allow"].append(user)
                save_cfg(cfg); journal("admin created + recovery codes issued", user, user)
            else:
                rec = cfg["users"].get(user)
                if rec and _acct and _acct.lockout_left(rec):
                    return self.send_json({"error": f"Locked - wait {_acct.lockout_left(rec)//60+1} min or Forgot password"}, 429)
                ok = bool(rec) and check_pw(pw, rec.get("password", ""))
                if ok and rec.get("totp_secret"):
                    otp = b.get("otp", "")
                    ok = _acct.verify_totp(rec["totp_secret"], otp) or _acct.consume_recovery_code(rec, otp)
                    if not ok:
                        _acct.record_failure(rec); save_cfg(cfg)
                        return self.send_json({"error": "Password OK but 2FA/backup code wrong or missing"}, 401)
                if not ok:
                    if rec and _acct: _acct.record_failure(rec); save_cfg(cfg)
                    journal("login failed", user, user)
                    return self.send_json({"error": "login failed"}, 401)
                if _acct: _acct.record_success(rec)
                save_cfg(cfg)
            if user in cfg["acl"].get("deny", []):
                return self.send_json({"error": "access denied by ACL"}, 403)
            tok = secrets.token_hex(24); SESSIONS[tok] = user
            body = json.dumps({"ok": True, "user": user, "recovery_codes": codes}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", f"kd_session={tok}; Path=/; HttpOnly")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        # boot-agent progress with token (no session)
        if u.path == "/api/agent/progress":
            if not self.token_ok():
                return self.send_json({"error": "bad agent token"}, 401)
            st = load_state()
            try: job = job_progress(st, b.get("job_id", ""), b.get("progress", 0), b.get("stage", ""))
            except ValueError as e: return self.send_json({"error": str(e)}, 400)
            save_state(st); journal("deploy progress", f"{job['image']} -> {job['host']} {job['progress']}%", "boot-agent")
            return self.send_json({"ok": True, "job": job})
        if u.path == "/api/agent/register":
            if not self.token_ok():
                return self.send_json({"error": "bad agent token"}, 401)
            st = load_state(); name = (b.get("name") or "unknown").strip()
            host = next((h for h in st["hosts"] if h["name"] == name), None)
            if not host:
                host = {"id": secrets.token_hex(6), "name": name, "mac": b.get("mac", ""), "ip": b.get("ip", "")}
                st["hosts"].append(host)
            host["last_seen"] = int(time.time()); host["ip"] = b.get("ip", host.get("ip", ""))
            save_state(st); journal("host registered", name, "boot-agent")
            return self.send_json({"ok": True, "host": host})
        user = self.authed_user()
        if not user:
            return self.send_json({"error": "login required"}, 401)
        st = load_state()
        try:
            if u.path == "/api/images":
                p = pathlib.Path(b.get("path", ""))
                if not p.is_file(): raise ValueError("image file not found at that path")
                img = {"id": secrets.token_hex(6), "name": b.get("name") or p.name,
                       "os": b.get("os", "Other"), "path": str(p),
                       "size": p.stat().st_size, "size_h": human(p.stat().st_size),
                       "sha256": sha256_file(p), "added": int(time.time())}
                st["images"].append(img); save_state(st)
                journal("image added", f"{img['name']} ({img['size_h']})", user)
                return self.send_json({"ok": True, "image": img})
            if u.path == "/api/images/delete":
                st["images"] = [i for i in st["images"] if i["id"] != b.get("id")]
                save_state(st); journal("image removed", b.get("id", ""), user)
                return self.send_json({"ok": True})
            if u.path == "/api/hosts":
                if not (b.get("name") or "").strip(): raise ValueError("hostname required")
                host = {"id": secrets.token_hex(6), "name": b["name"].strip(),
                        "mac": b.get("mac", ""), "ip": b.get("ip", ""), "last_seen": 0}
                st["hosts"].append(host); save_state(st)
                journal("host added", host["name"], user)
                return self.send_json({"ok": True, "host": host})
            if u.path == "/api/profiles":
                prof = {"id": secrets.token_hex(6), "name": b.get("name", "profile"),
                        "hostname": b.get("hostname", ""), "users": b.get("users", ""),
                        "drivers": b.get("drivers", ""), "script": b.get("script", "")}
                st["profiles"].append(prof); save_state(st)
                journal("profile saved", prof["name"], user)
                return self.send_json({"ok": True, "profile": prof})
            if u.path == "/api/jobs":
                job = create_job(st, b.get("host_id", ""), b.get("image_id", ""), b.get("profile_id", ""))
                save_state(st); journal("deploy queued", f"{job['image']} -> {job['host']}", user)
                return self.send_json({"ok": True, "job": job})
            if u.path == "/api/sources":
                if _oem is None: return self.send_json({"error": "OEM module unavailable"}, 500)
                result = _oem.oem_action(dict(b))
                return self.send_json(result, 200 if result.get("ok", True) else 400)
            if u.path == "/api/oem":
                if _oem is None: return self.send_json({"error": "OEM module unavailable"}, 500)
                if b.get("action") == "settings":
                    return self.send_json(_oem.oem_settings_catalogue())
                if b.get("action") == "review":
                    return self.send_json(_oem.oem_profile_review(b.get("profile") or {}))
                if b.get("action") == "linux":
                    return self.send_json(_oem.linux_preseed(b.get("profile") or {}))
                form = dict(b)
                if isinstance(form.get("profile"), dict):
                    form["profile"] = json.dumps(form["profile"])
                result = _oem.oem_action(form)
                journal("oem " + str(b.get("action", "")), str(result.get("message", result.get("error", "")))[:120], user)
                return self.send_json(result, 200 if result.get("ok", True) else 400)
            if u.path == "/api/preinstall":
                if _pre is None: return self.send_json({"error": "preinstall module unavailable"}, 500)
                act = b.get("action")
                if act == "naming":
                    dev = b.get("device") or {}
                    return self.send_json({"ok": True,
                        "computer_name": _pre.computer_name(dev, b.get("naming_format","brand-serial"), b.get("prefix",""), b.get("manual_name","")),
                        "agent": _pre.brand_agent(_pre.brand_short(dev.get("manufacturer")))})
                if act == "hash-csv":
                    return self.send_json({"ok": True, "csv": _pre.hash_csv(b.get("serial",""), b.get("product_id",""), b.get("hardware_hash",""), b.get("group_tag",""))})
                if act == "submit":
                    form = dict(b.get("checklist") or {})
                    hw_hash = form.pop("hardware_hash", "")
                    cl = _pre.build_checklist(form)
                    prof = {"id": secrets.token_hex(6), "name": "preinstall-" + cl["computer_name"],
                            "hostname": cl["computer_name"], "users": "", "drivers": "",
                            "script": _pre.first_boot_script(cl), "checklist": cl}
                    st["profiles"].append(prof)
                    host = next((h for h in st["hosts"] if h["name"] == cl["computer_name"]), None)
                    if not host:
                        host = {"id": secrets.token_hex(6), "name": cl["computer_name"], "mac": "", "ip": "", "last_seen": 0}
                        st["hosts"].append(host)
                    host.update({"brand": cl["device"]["brand"], "model": cl["device"]["model"],
                                 "serial": cl["device"]["serial"], "intune": cl["intune"]["choice"]})
                    hash_saved = False
                    if hw_hash and cl["device"]["serial"]:
                        hd = DATA / "intune-hashes"; hd.mkdir(parents=True, exist_ok=True)
                        (hd / (cl["device"]["serial"] + ".csv")).write_text(
                            _pre.hash_csv(cl["device"]["serial"], "", hw_hash, cl["intune"]["group_tag"]))
                        hash_saved = True
                    save_state(st)
                    journal("preinstall checklist", cl["computer_name"] + " intune=" + cl["intune"]["choice"], user)
                    return self.send_json({"ok": True, "checklist": cl, "hash_saved": hash_saved,
                                           "first_boot_script": prof["script"]})
                if act == "intune-flow":
                    return self.send_json({"ok": True, **_pre.intune_flow_state(b.get("choice","skip"), b.get("connected",False), b.get("pushed",False), b.get("synced",False), b.get("profile_assigned",False))})
                if act == "intune-connect":
                    return self.send_json(_pre.graph_device_code_request(b.get("tenant","common"), b.get("client_id","")))
                if act == "intune-push":
                    return self.send_json({"ok": True, "push": _pre.graph_push_hash_payload(b.get("serial",""), b.get("hardware_hash",""), b.get("group_tag","KirraDeploy")), "status": _pre.graph_status_request(b.get("serial","")), "flow": _pre.intune_flow_state("add", True, True)})
                if act in ("boot-bundle", "export-bundle", "iso-list"):
                    form = dict(b.get("checklist") or {}); hw = form.pop("hardware_hash", "") or b.get("hardware_hash", "")
                    cl = _pre.build_checklist(form)
                    pw = b.get("local_password", "");
                    if pw and pw != b.get("local_password_confirm", pw): return self.send_json({"error": "Local admin password and confirm do not match"}, 400)
                    if pw and len(pw) < 8: return self.send_json({"error": "Local admin password needs 8+ characters"}, 400)
                    bundle = _pre.boot_bundle(cl, b.get("windows_iso", ""), b.get("iso_source", ""), hw,
                                              b.get("locale", "en-AU"), b.get("edition", ""), b.get("local_account", ""), pw, b.get("must_change_first_login", True))
                    out = {"ok": True, "checklist": cl, "bundle": bundle,
                           "isos": _pre.find_windows_isos(b.get("iso_roots") or ["/mnt", "/media", "/srv/kirra-apps"])}
                    if act == "export-bundle":
                        dest = b.get("dest") or ""
                        if not dest: return self.send_json({"error": "dest USB/folder required for export"}, 400)
                        safe = _src.safe_path(dest, must_exist=False,
                                              extra_roots=[DATA]) if _src else None
                        if safe is None:
                            return self.send_json({"error": "Export folder is outside allowed folders ("
                                                   + (_src.roots_label() if _src else "") + "). Browse to a server/NAS/network folder."}, 400)
                        out["written"] = _pre.export_bundle(bundle, str(safe))
                        journal("preinstall bundle exported", str(safe), user)
                    return self.send_json(out)
                return self.send_json({"error": "unknown preinstall action"}, 400)
            if u.path == "/api/postinstall":
                if _post is None: return self.send_json({"error": "postinstall module missing"}, 500)
                act = b.get("action"); policy = _post.build_policy(b)
                if act == "plan":
                    return self.send_json({"ok": True, "policy": policy})
                if act == "script":
                    journal("Post-Install script", policy["summary"], user)
                    return self.send_json({"ok": True, "policy": policy, "script": _post.script(policy)})
                if act == "apply":
                    if os.name != "nt":
                        return self.send_json({"error": "Apply runs on the Windows PC (portable mode). Here on NAS/LXC use Preview / Download script.", "policy": policy}, 400)
                    import subprocess as _sp
                    sp = DATA / "post-install.ps1"; sp.write_text(_post.script(policy))
                    jid = secrets.token_hex(4)
                    job = {"id": jid, "kind": "postinstall", "status": "running", "progress": 0,
                           "log": ["Post-Install starting: " + policy["summary"]]}
                    POSTJOBS[jid] = job
                    def _run_post():
                        try:
                            proc = _sp.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                              "-File", str(sp)], stdout=_sp.PIPE,
                                             stderr=_sp.STDOUT, text=True)
                            for line in proc.stdout:
                                line = line.rstrip()
                                if line.startswith("KIRRA-PROGRESS"):
                                    try: job["progress"] = int(line.split()[1])
                                    except Exception: pass
                                job["log"] = (job["log"] + [line])[-80:]
                            proc.wait()
                            job["status"] = "done" if proc.returncode == 0 else "error"
                            if proc.returncode == 0: job["progress"] = 100
                        except Exception as e:
                            job["status"] = "error"; job["log"].append(str(e))
                        journal("Post-Install apply", policy["summary"], user, job["status"])
                    threading.Thread(target=_run_post, daemon=True).start()
                    return self.send_json({"ok": True, "id": jid, "policy": policy})
                return self.send_json({"error": "unknown postinstall action"}, 400)
            if u.path == "/api/portable-lock":
                if not PORTABLE:
                    return self.send_json({"error": "Installed/NAS mode always uses login/SSO - portable lock is portable-only"}, 400)
                cfg = load_cfg(); cfg["portable_lock"] = bool(b.get("lock")); save_cfg(cfg)
                journal("Portable lock " + ("ON" if cfg["portable_lock"] else "off"), "", user)
                return self.send_json({"ok": True, "portable": True, "portable_lock": cfg["portable_lock"], "no_login": portable_no_login()})
            if u.path == "/api/account":
                cfg = load_cfg(); rec = cfg.get("users", {}).get(user, {})
                if not _acct or not check_pw(b.get("password", ""), rec.get("password", "")):
                    return self.send_json({"error": "Current password wrong"}, 401)
                act = b.get("action")
                if act == "change-password":
                    if len(b.get("new_password", "")) < 8:
                        return self.send_json({"error": "New password needs 8+ characters"}, 400)
                    rec["password"] = hash_pw(b["new_password"]); rec.pop("must_change", None)
                elif act == "regen-codes":
                    codes = _acct.generate_recovery_codes(rec); save_cfg(cfg)
                    journal("Recovery codes regenerated", user, user)
                    return self.send_json({"ok": True, "recovery_codes": codes})
                elif act == "totp-start":
                    rec["totp_pending"] = _acct.new_totp_secret(); save_cfg(cfg)
                    return self.send_json({"ok": True, "totp_secret": rec["totp_pending"],
                                           "totp_uri": _acct.totp_uri(rec["totp_pending"], user, "KirraDeploy")})
                elif act == "totp-confirm":
                    if not _acct.verify_totp(rec.get("totp_pending", ""), b.get("otp", "")):
                        return self.send_json({"error": "2FA code wrong"}, 401)
                    rec["totp_secret"] = rec.pop("totp_pending")
                elif act == "totp-disable":
                    if rec.get("totp_secret") and not (_acct.verify_totp(rec["totp_secret"], b.get("otp", ""))
                            or _acct.consume_recovery_code(rec, b.get("otp", ""))):
                        return self.send_json({"error": "Valid 2FA/backup code required"}, 401)
                    rec.pop("totp_secret", None); rec.pop("totp_pending", None)
                elif act == "status":
                    return self.send_json({"ok": True, "recovery_codes_left": _acct.recovery_codes_left(rec),
                                           "totp_enabled": bool(rec.get("totp_secret"))})
                else:
                    return self.send_json({"error": "Unknown account action"}, 400)
                save_cfg(cfg); journal("Account security " + str(act), user, user)
                return self.send_json({"ok": True, "message": "Done"})
            if u.path == "/api/token/rotate":
                cfg = load_cfg(); tok = secrets.token_hex(24)
                cfg["token_hash"] = hashlib.sha256(tok.encode()).hexdigest(); save_cfg(cfg)
                journal("agent token rotated", "", user)
                return self.send_json({"ok": True, "token": tok})
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        return self.send_json({"error": "not found"}, 404)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--host", default=os.environ.get(
        "KIRRADEPLOY_HOST", "127.0.0.1" if PORTABLE else "0.0.0.0"),
        help="portable Windows app binds 127.0.0.1 (local service, no admin)")
    ap.add_argument("--portable", action="store_true", help="portable: no login, 127.0.0.1 only, data beside folder")
    ap.add_argument("--portable-lock", action="store_true", help="portable but require login")
    ap.add_argument("--reset-admin", metavar="USER")
    ap.add_argument("--create-reset-file", metavar="USER")
    ap.add_argument("--reset-dir", default=".")
    ap.add_argument("--enable-first-setup", action="store_true")
    a = ap.parse_args()
    if a.reset_admin or a.create_reset_file or a.enable_first_setup:
        import getpass
        cfg = load_cfg(); cfg.setdefault("users", {})
        if a.enable_first_setup:
            cfg["users"] = {}; cfg.pop("admin_reset", None); save_cfg(cfg)
            journal("First-setup re-enabled from console", "", "console")
            print("First-setup re-enabled. Create admin; recovery codes shown once."); return
        user = (a.reset_admin or a.create_reset_file).strip().lower()
        if user not in cfg["users"]:
            print("Users:", ", ".join(cfg["users"]) or "(none)"); raise SystemExit("Unknown user")
        if a.create_reset_file:
            token = _acct.create_reset_token(cfg, user); save_cfg(cfg)
            dest = pathlib.Path(a.reset_dir) / _acct.RESET_FILENAME
            dest.parent.mkdir(parents=True, exist_ok=True); dest.write_text(token + "\n")
            journal("Reset file created from console", str(dest), "console")
            print(f"Wrote {dest} one-use expires {_acct.RESET_TOKEN_MINUTES} min"); return
        pw = getpass.getpass(f"New password for {user} (8+): ")
        if len(pw) < 8 or pw != getpass.getpass("Confirm: "): raise SystemExit("Mismatch/short")
        rec = cfg["users"][user]; rec["password"] = hash_pw(pw); rec.pop("must_change", None)
        _acct.record_success(rec); codes = _acct.generate_recovery_codes(rec); save_cfg(cfg)
        journal("Password reset from console", user, "console")
        print("Reset. NEW recovery codes save once:\n" + "\n".join(codes)); return
    if a.portable_lock: os.environ["KIRRADEPLOY_PORTABLE_LOCK"] = "1"
    if PORTABLE: a.host = "127.0.0.1"
    journal("kirradeploy started", f"v{VERSION} {a.host}:{a.port} portable={PORTABLE} no_login={portable_no_login()}")
    print(f"KirraDeploy v{VERSION} on http://{a.host}:{a.port} "
          f"({'portable, data beside folder: ' + str(DATA) if PORTABLE else 'server'})")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()

if __name__ == "__main__":
    main()
