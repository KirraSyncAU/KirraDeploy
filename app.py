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

VERSION = "0.5.1"
PORT = 8773
# Portable Windows zip: config/data beside the folder (portable.flag).
# Installed Windows: ProgramData. KirraNAS/Linux: /srv/kirra-apps.
DATA = _src.default_data_dir() if _src else pathlib.Path(
    os.environ.get("KIRRADEPLOY_DATA", "/srv/kirra-apps/kirradeploy"))
PORTABLE = bool(_src and _src.is_portable())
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
</style></head><body>
<header><img src=/assets/icon.png alt="KirraDeploy lifebuoy"><div><b>KirraDeploy</b> <small id=ver title="Help → About" style="cursor:pointer;text-decoration:underline dotted" onclick="show('help')"></small><br>
<small>Deploy any OS image to any machine — no subscription</small></div><span style="margin-left:auto"></span><label class=chip title="App theme — status colours stay green/yellow/red/blue in every theme">🎨 Theme <select id=themesel aria-label="Theme" onchange="setTheme(this.value)"><option value=kirra>Kirra Purple</option><option value=dark>Dark</option><option value=light>Light</option><option value=midnight>Midnight</option><option value=teal>Teal</option></select></label><label class=chip title="Beginner shows teaching guides; Advanced hides them"><input type=checkbox onchange="document.body.classList.toggle('advanced',this.checked)"> Advanced mode</label></header>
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
function guide(txt){return `<div class=guide>🧭 <b>New here?</b> ${txt}</div>`}
function taskProgress(jobs){const run=(jobs||[]).find(j=>j.status!='done');const tp=document.getElementById('taskprog'),tj=document.getElementById('taskjob');
 if(run){tp.style.display='';tp.querySelector('i').style.width=run.progress+'%';tj.innerHTML='<small>'+run.image+' → '+run.host+' '+run.progress+'% '+(run.stage||'')+'</small>'}
 else{tp.style.display='none';tj.innerHTML='<small>No jobs</small>'}}
function setTheme(t){document.documentElement.dataset.theme=t;try{localStorage.setItem('kirra-theme',t)}catch(e){}const s=document.getElementById('themesel');if(s)s.value=t}
setTheme(document.documentElement.dataset.theme||'kirra');
const TABS=['dashboard','preinstall','images','hosts','deploy','oem','pxe','integrations','log','help'];
const TABLABEL={dashboard:'Dashboard',preinstall:'Pre-Install',images:'Images',hosts:'Hosts',deploy:'Deploy',oem:'OEM Builder',pxe:'PXE',integrations:'Integrations',log:'Log Viewer',help:'Help'};
let cur='dashboard';
function tabs(){document.getElementById('topmenu').innerHTML=TABS.map(t=>`<button class="${cur==t?'on':''}" onclick="show('${t}')">${TABLABEL[t]||t}</button>`).join('')}
tabs();
const CUSTOM_SECTIONS=[['debloat','🧹 Debloat'],['privacy','🔒 Privacy / AI'],['optimize','⚡ Optimize'],['customize','🎨 Customize'],['region','🌏 Region / Locale'],['accounts','👤 Accounts / OOBE'],['apps','📦 Apps / WinGet'],['drivers','🧩 Drivers'],['branding','🏷 Branding']];
const SUB={dashboard:[['⭐ Overview',''],['Jobs','']],preinstall:[['⭐ Pre-Install','pre-sec-device'],['🖥 Device','pre-sec-device'],['✏ Computer name','pre-sec-name'],['🛡 Brand agent','pre-sec-agent'],['☁ Intune hash','pre-sec-intune']].concat(CUSTOM_SECTIONS.map(x=>[x[1],'pre-sec-'+x[0]])).concat([['✅ Summary → Start','pre-sec-summary']]),images:[['⭐ Image Library','']],hosts:[['⭐ Hosts','']],deploy:[['⭐ Deploy',''],['Jobs','']],oem:[['⭐ OEM Builder','oem-sec-source'],['💿 ISO source','oem-sec-source']].concat(CUSTOM_SECTIONS.map(x=>[x[1],'oem-sec-'+x[0]])).concat([['🔨 Build ISO','oem-sec-build'],['📤 Export','oem-sec-export']]),pxe:[['⭐ PXE',''],['iPXE menu','']],integrations:[['⭐ Integrations',''],['Agent token','']],log:[['⭐ Log Viewer','']],help:[['⭐ Help',''],['About','']]};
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
function pickIso(inputId,path){const e=document.getElementById(inputId);if(e){e.value=path;e.focus()}alert('ISO selected: '+path)}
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
 if(!r.ok){alert(r.error);return}
 pollJob(r.job,prefix+'-rcloneprog',j=>{if(j.result&&j.result.path)pickIso(isoInputId,j.result.path)})}
async function downloadIso(prefix,isoInputId){
 const inp=document.getElementById(prefix+'-dlurl');
 const r=await api('/api/oem','POST',{action:'download',url:inp.value,kind:'iso'});
 if(!r.ok){alert(r.error||r.message);return}
 if(r.job)pollJob(r.job,prefix+'-dlprog',j=>{if(j.result&&j.result.path)pickIso(isoInputId,j.result.path)});
 else alert(r.message||'started')}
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
   <label>OEM manufacturer <input id=pbrand placeholder="(optional)"></label>
   <label>OEM model <input id=pbrandmodel placeholder="(optional)"></label>
   <label>Support URL <input id=pbrandurl placeholder="https://…" size=30></label></div>
   <div class="card seccard" id=pre-sec-summary><h3>✅ 14. Summary → Start Windows installation</h3>
   <div class=sumbar id=pre-sum2></div>
   <p><small>${(c.boot_guide||[]).join('<br>')}</small></p>
   <h4>💿 Windows ISO source</h4>${sourcePicker('pre','piso')}
   <label>Selected ISO <input id=piso placeholder="Windows ISO path (picked above)" size=52></label>
   <h4>📤 Export autounattend / boot bundle</h4>
   ${guide('Generate downloads autounattend.xml to This computer. To also write the bundle to a server/NAS/network folder, browse/pick that folder below; rclone/cloud export is in OEM Builder → Export for built ISOs.')}
   <input id=pexp placeholder="Export folder on server/NAS/network (optional)" size=44>
   <button class=ghost onclick="browseDestPre()">Browse export folder</button>
   <div class=browselist id=pre-expbrowse></div>
   <button onclick="preSubmit()">Save checklist + summary</button> <button class=ghost onclick="preBundle()">Generate autounattend + boot bundle</button><pre id=pout></pre></div>`;
   updateSums('pre');srcMode('pre','server','piso')}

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
  else if(t==='oem'){const o=await api('/api/oem');window._oem=o;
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
   <label>OEM manufacturer <input id=om placeholder="(optional)"></label>
   <label>OEM model <input id=omodel placeholder="(optional)"></label>
   <label>Support URL <input id=ourl size=32 placeholder="https://…"></label>
   <label>Support phone <input id=ophone placeholder="(optional)"></label>
   <label>OEM logo path (.bmp) <input id=ologo size=36 placeholder="(optional)"></label></div>
   <div class="card seccard" id=oem-sec-build><h3>🔨 Build bootable custom ISO</h3>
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
async function copySysInfo(){const d=await api('/api/health');await navigator.clipboard.writeText('KirraDeploy v'+d.version+' '+location.origin+' '+navigator.userAgent);alert('System info copied (no secrets)')}
function login(m){m.innerHTML=`<div class=card><h2>KirraDeploy login</h2>
 <input id=u placeholder="Username"><input id=p type=password placeholder="Password"><input id=otp placeholder="2FA code (only if enabled)" inputmode=numeric>
 <button onclick="doLogin()">Login / create admin</button><p><small>First open creates admin + 10 recovery codes shown ONCE - save them. No backdoor/default password. Installed from KirraNAS, SSO signs you in instead.</small></p>
 <p><button class=ghost onclick="document.getElementById('forgot').style.display='block'">Forgot password?</button></p>
 <div id=forgot style="display:none"><h3>Reset password</h3><p><small>Recovery/backup code, 2FA code, or one-use reset file token USB/share (console-created, 15 min). KirraNAS admin can reset via SSO. Nothing set up + no physical access = no reset, by design.</small></p>
 <input id=fu placeholder="Username"><input id=fcode placeholder="Recovery / 2FA / reset token"><label><input type=checkbox id=ffile> Reset file on USB/share</label>
 <input id=fnew type=password placeholder="New password (8+)"><input id=fnew2 type=password placeholder="Confirm">
 <button onclick="forgotPw()">Reset password</button></div></div>`}
async function forgotPw(){if(fnew.value!=fnew2.value)return alert('New passwords do not match');try{const d=await api('/api/forgot-password','POST',{user:fu.value,code:fcode.value,reset_file:ffile.checked,new_password:fnew.value});alert('Password reset - sign in'+(d.recovery_codes?'\\n\\nNEW recovery codes save once:\\n'+d.recovery_codes.join('\\n'):''));location.reload()}catch(e){alert(e.message)}}
async function doLogin(){try{const d=await api('/api/login','POST',{user:u.value,password:p.value,otp:document.getElementById('otp')?otp.value:''});if(d.recovery_codes)alert('SAVE RECOVERY CODES NOW shown once:\\n\\n'+d.recovery_codes.join('\\n'));show('dashboard')}catch(e){alert(e.message)}}

async function preDetect(){show('preinstall')}
async function preName(){const r=await api('/api/preinstall','POST',{action:'naming',device:{manufacturer:pm.value,model:pmo.value,serial:ps.value},naming_format:pf.value,prefix:pp.value,manual_name:pmn.value});pname.textContent=r.computer_name;pagent.textContent=r.agent.message;pvalid.textContent=r.computer_name.length<=15?'✓ valid name ('+r.computer_name.length+'/15)':'⚠ too long';pvalid.style.color=r.computer_name.length<=15?'#2ee6a8':'#ff8080'}
async function preHash(){const r=await api('/api/preinstall','POST',{action:'hash-csv',serial:ps.value,hardware_hash:phash.value,group_tag:pgt.value});
 const a=document.createElement('a');a.href='data:text/csv;charset=utf-8,'+encodeURIComponent(r.csv);a.download='AutopilotHWID.csv';a.click()}

function genAdminPw(a,b){const cs='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$%';const r=new Uint32Array(16);crypto.getRandomValues(r);
 const pw=[...r].map(x=>cs[x%cs.length]).join('');const e1=document.getElementById(a),e2=document.getElementById(b);
 if(e1)e1.value=pw;if(e2)e2.value=pw;alert('Temporary password generated and filled in both fields (masked). Note it down for first login — it is not stored anywhere. Use Show to view it.')}
function toggleAdminPw(a,b){[a,b].forEach(id=>{const e=document.getElementById(id);if(e)e.type=e.type=='password'?'text':'password'})}
function adminPwCheck(a,b){const e1=document.getElementById(a),e2=document.getElementById(b);
 if(e1&&e1.value&&e1.value.length<8){alert('Local admin password needs 8+ characters');return false}
 if(e1&&e2&&e1.value!=e2.value){alert('Local admin password and confirm do not match');return false}return true}
function adminPwBody(){return {local_account:puser.value,local_password:document.getElementById('plocalpw').value,local_password_confirm:document.getElementById('plocalpw2').value,must_change_first_login:document.getElementById('pmustchange').checked}}
function preForm(){return {device:{manufacturer:pm.value,model:pmo.value,serial:ps.value},naming_format:pf.value,prefix:pp.value,manual_name:pmn.value,
 brand_agent:pa.checked,intune:document.querySelector('input[name=pint]:checked').value,group_tag:pgt.value,hardware_hash:phash.value,
 apps:[...document.querySelectorAll('.papp:checked')].map(x=>x.value),packs:[...document.querySelectorAll('.ppack:checked')].map(x=>x.value),
 debloat:collect('pre-debloat'),customize:collect('pre-customize'),
 language:plang.value,locale:plocale.value,timezone:ptz.value,keyboard:pkb.value,
 user_name:puser.value,must_change_first_login:document.getElementById('pmustchange').checked,oobe_hide_eula:poobe1.checked,oobe_hide_online_account:poobe2.checked,hardware_bypass:phwb.checked,
 driver_model:pdriver.value,oem_manufacturer:pbrand.value,oem_model:pbrandmodel.value,oem_support_url:pbrandurl.value,
 debloat_profile:pprof.value}}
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
 xhr.onload=()=>{try{const r=JSON.parse(xhr.responseText);if(r.ok){ip.value=r.path;alert('Uploaded to server: '+r.path)}else alert(r.error)}catch(err){alert('upload failed')}};
 xhr.send(f)}
async function addImage(){await api('/api/images','POST',{name:imgname.value,os:io.value,path:ip.value});show('images')}
async function delImage(id){await api('/api/images/delete','POST',{id});show('images')}
async function addHost(){await api('/api/hosts','POST',{name:hn.value,mac:hm.value});show('hosts')}
async function deploy(){await api('/api/jobs','POST',{host_id:dh.value,image_id:di.value});show('deploy')}
async function addProfile(){await api('/api/profiles','POST',{name:pn.value,hostname:ph.value,users:pu.value,drivers:pd.value,script:document.getElementById('ps').value});alert('profile saved')}
function oemProfile(){const extra=owinget.value.split(',').map(x=>x.trim()).filter(Boolean);
 return {name:oname.value,edition:oe.value,computer_name:oc.value,user_name:ou.value,must_change_first_login:document.getElementById('omustchange').checked,
  language:olang.value,locale:olocale.value,timezone:otz.value,keyboard:okb.value,
  oobe_hide_eula:ooobe1.checked,oobe_hide_online_account:ooobe2.checked,hardware_bypass:ohwb.checked,
  theme:collect('oem-customize').includes('theme-light')?'light':'dark',
  background:obg.value,lockscreen:olock.value,
  oem_manufacturer:om.value,oem_model:omodel.value,oem_support_url:ourl.value,oem_support_phone:ophone.value,oem_logo:ologo.value,
  apps_folder:oapps.value,driver_model:od.value,product_key:okey.value,
  debloat:collect('oem-debloat'),customize:collect('oem-customize'),
  winget_apps:collect('oem-winget').concat(extra)}}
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
   :'<div class=guide>⚠ '+esc(r.error)+'</div>'}catch(e){alert(e.message)}}
async function oemBuild(){try{
  const plan=await api('/api/oem','POST',{action:'build-plan',iso:oi.value,profile:oemProfile()});
  if(!plan.ok){alert(plan.error);return}
  if(!plan.can_build){alert(plan.tools.build_hint);oemBuildPlan();return}
  const r=await api('/api/oem','POST',{action:'build',iso:oi.value,profile:oemProfile(),
   password:opw.value,password_confirm:document.getElementById('opw2').value,must_change_first_login:document.getElementById('omustchange').checked,output_name:ooutname.value,overwrite:oover.checked?'1':''});
  if(!r.ok){alert(r.error||r.message);return}
  pollJob(r.job,'obuildprog',j=>{if(j.status=='done'){show('oem')}else alert(j.message||'build failed — see log')});
 }catch(e){alert(e.message)}}
async function oemDriverImport(){try{const r=await api('/api/oem','POST',{action:'driver-import',model:od.value,source:odsrc.value});
  alert(r.message||r.error);if(r.ok)show('oem')}catch(e){alert(e.message)}}
async function oemLinux(){const r=await api('/api/oem','POST',{action:'linux',profile:oemProfile()});oout.textContent=r.preseed+'\\n'+r.cloud_init}
async function oemSettings(){const r=await api('/api/oem','POST',{action:'settings'});oout.textContent=Object.entries(r.categories).map(([c,ss])=>c+':\\n'+ss.map(s=>' '+(s.recommended?'★':' ')+' '+s.label+' ['+s.risk+(s.reversible?'':', not reversible')+'] — '+s.technical).join('\\n')).join('\\n')+'\\nWinGet: '+r.winget.map(w=>w.name).join(', ')}
function logFilter(q){q=q.toLowerCase();document.querySelectorAll('.logrow').forEach(r=>r.style.display=r.textContent.toLowerCase().includes(q)?'':'none')}
async function rotate(){if(!confirm('Generate NEW token? Old token stops immediately.'))return;const r=await api('/api/token/rotate','POST',{});tok.textContent=r.token;tokstatus.textContent='shown once, auto-hides in 60s';setTimeout(tokHide,60000)}
function tokHide(){const e=document.getElementById('tok');if(e)e.textContent='';const st=document.getElementById('tokstatus');if(st)st.textContent='hidden'}
async function tokCopy(){const v=document.getElementById('tok').textContent;if(!v)return alert('No token shown — generate first');await navigator.clipboard.writeText(v);alert('Token copied')}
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
        if u.path == "/":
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
        if u.path == "/api/health":
            return self.send_json({"ok": True, "app": "kirradeploy", "version": VERSION, "portable": PORTABLE})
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
            st = load_state(); st["version"] = VERSION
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
    journal("kirradeploy started", f"v{VERSION} {a.host}:{a.port} portable={PORTABLE}")
    print(f"KirraDeploy v{VERSION} on http://{a.host}:{a.port} "
          f"({'portable, data beside folder: ' + str(DATA) if PORTABLE else 'server'})")
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()

if __name__ == "__main__":
    main()
