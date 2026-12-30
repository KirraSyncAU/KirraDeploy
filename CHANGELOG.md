## 0.5.9 — 31 Dec 2026
- Portable = NO login (Rasel): portable zip/flag/env/--portable opens straight in, binds 127.0.0.1 only, data beside folder; optional Portable lock in Settings restores login. Installed/NAS unchanged: own login + KirraNAS SSO + ACL.

## 0.5.8 — 31 Dec 2026
- Branding pre-populated KirraSyncAU (manufacturer, GitHub support URL, KirraSyncAU@gmail.com), model/phone optional; OEM logo browse/drag-drop any image auto square 256x256 BMP in bundle/ISO/autounattend.

## 0.5.8 — 31 Dec 2026
- SOP card/list view toggle in header (▦ Cards default like Deploy Customize / ☰ List compact), persisted per browser (kirra-view); all card sections follow it.

## 0.5.6 — Pre-Install parity + Post-Install (Rasel, 31 Dec 2026)
- KirraDeploy Pre-Install + OEM Builder now match KirraRescue sections/order: Wallpaper/Lock/Logon browse/drag-drop (auto 1920x1080, screensaver lock slideshow, user icon), Essential Eight ML selector + 8 controls, KirraSecure Firewall categories/install mode/auto-update, Kirra apps (KirraWatch+KirraSecure optional ticked default), Windows ISO Browse, Export destination, Create custom ISO, Summary.
- New ⭐ Post-Install tab: portable any-PC install allowed apps, patch applications (winget pick list + schedule), uninstall pick list, Intune enrol/hash, KirraWatch policy push, preview/download script/apply with progress. API /api/postinstall (+/apps /patchable /job).
- Packaging: postinstall + preinstall_* modules in EXE/MSI/portable/install.sh (were missing — parity silently off installed).

## 0.5.5
- Password strength meter always visible on sign-in as well as setup/reset/change: empty-state hint with 12+ characters Essential Eight recommendation, live Weak-Excellent bar as you type; token/secret fields excluded. Login SOP test assertions added for the sign-in strength hint.

## 0.5.4
- Build SOP login audit: password show/hide eye on every password field, confirm + strength meter on setup/reset, Essential Eight recommendation card on login, recovery/2FA guide. All Kirra apps.

# Changelog

## 0.5.3 — 31 Dec 2026
- WiX WIX0367 fix: explicit GUIDs, one file per component (Deploy + OEMBuilder). Tray auto-starts local service and waits for health; root aliases.

## 0.5.2 — 31 Dec 2026
- account_recovery.py packaged in Deploy/OEMBuilder EXE/MSI/portable; installer versions aligned to VERSION (were stale 0.5.0). BuildKit source audit test added.

## 0.5.1 — Account recovery
- Same Kirra standard as KirraRescue 0.6.0: recovery codes, TOTP 2FA, Forgot password, SSO admin reset, console/reset-file/first-setup, lockout, audit. Docs/screenshots ACCOUNT-RECOVERY.md + HELP.md.


## 0.5.0 — Windows OEMBuilder portable + ISO source/export + Debloat/Customize submenus (Rasel)
- **Theme selector** (header, persisted): Kirra Purple/Dark/Light/Midnight/Teal. Status colours fixed green/yellow/red/blue badges in every theme.
- Windows OEMBuilder **portable zip**: tray + local service (127.0.0.1),
  config/data beside the folder (`portable.flag`), no install, **no admin
  by default** (admin only for driver export / DISM). Launcher finds
  bundled/installed Python or winget-installs user-scope. Build-All
  EXE/MSI/portable: version from VERSION, auto-installs build tools AND
  runtime tools (7-Zip, rclone, ADK/oscdimg best-effort honest warning),
  staged portable folder + embedded Python attempt, SHA256SUMS, no-ISO
  audit refuses to zip if an ISO is staged.
- **ISO source picker** in Pre-Install + OEM Builder: Browse server/NAS,
  This computer picker/upload (drag-drop, progress, SHA-256), network
  share (UNC/mounted SMB-NFS), rclone/cloud fetch, official https download.
  **Export destination picker**: server/NAS folder browse (verified copy),
  This computer save/download, network share, rclone/cloud upload — plan,
  progress, SHA-256 verify, overwrite/source refusals. Cloud credentials
  stay in the user's `rclone config`; a Windows ISO is never bundled.
- **Debloat prominent**: tick-list cards (built-in apps/capabilities,
  services) + Privacy/AI in Pre-Install step and OEM tab, ★ Recommended
  pre-ticked (17 of 34), summary count, applied via autounattend
  first-logon/first-boot and baked into the custom ISO build.
- **Windows customisation submenus** (left submenu SOP, click scrolls,
  visual toggle cards, recommended, summary) in Pre-Install AND OEM:
  Debloat, Privacy/AI, Optimize (Performance/Power/Update), Customize
  (Theme/Taskbar/Start/Explorer/Wallpaper-Lock-Logon), Region/Locale,
  Accounts/OOBE, Apps/WinGet, Drivers, Branding.
- Bootable custom Windows ISO given ISO + autounattend/debloat/drivers/
  apps/branding: build-plan preflight, extract (7-Zip), inject, rebuild
  BIOS+UEFI bootable (xorriso on Linux/NAS, oscdimg/ADK on Windows),
  progress/log/checksum, honest tool cards. Fixed latent OEM NameErrors
  (browse/build/download/jobs) and install.sh now ships all modules +
  xorriso/p7zip/wimlib/rclone.
- Tests: synthetic Windows ISO inspect (editions/bootable) + real build,
  export plan/execute checksum, rclone parse/list, portable audit,
  UI section markers + JS syntax. 43 tests.

## 0.4.5 — Visual standard (Rasel)
- All sections visual like KirraNAS Storage: gauges, image/host/job cards donut+partition bar+badges, favicon, starred submenu, task bar progress, Log Viewer graphics. No plain lists.

# Changelog

## 0.4.8 — Full Build SOP audit (Rasel: follow SOP by default, every build)
- Audited every tab against the Kirra Build SOP and fixed all gaps in
  one pass: top main menu, left content submenu sticky independent
  scroll, floating dock (Menu/Action/Top), task/progress bar, visual
  cards/gauges/partition bars, favicon/title/header version →
  Help→About (repo/releases/changelog/issues/copy system info),
  Log Viewer graphics + filter, beginner guide on every tab
  (Advanced mode hides), drag-drop, mobile chips, loading
  skeleton + 12s timeout + Retry, standard agent token panel
  (Agent URL, use-existing warning, Generate NEW warning,
  copy/hide auto-hide 60s). Checklist: docs/SOP-CHECKLIST.md
  with screenshots in docs/screenshots/.


## 0.4.7 — Top main menu, left submenu (Rasel 23:18)
- Top first row = main menu. Left column = submenu of the selected
  page only (starred main first, relevant sections, click scrolls).
- Left submenu sticky with independent scroll — page scroll never
  moves it. Mobile: top menu + submenu swipeable chips.
- Also fixed pre-existing page JS syntax errors (newline escapes,
  reserved id) — page JS now node --check clean, test added.

## 0.4.4 — 30 Dec 2026
- Build auto-install standard (Rasel): Build-All.cmd auto-elevates admin, bootstraps winget/App Installer if missing, auto-installs Python, Inno Setup, .NET SDK, WiX, Git, VC++ runtime, refreshes PATH from registry, step progress [1/8]-[6/8], log, pause only at end/error. No manual install step.

## 0.4.2 — 30 Dec 2026
- Windows Build-All fix: robust ISCC/Python/.NET/WiX detection (Program Files, Program Files (x86), %LOCALAPPDATA%\Programs, registry InstallLocation, PATH refresh from registry, where /r), winget machine-scope with user-scope fallback, winget exit codes shown, found tool paths echoed.

## 0.4.1 - 30 Dec 2026
Windows BuildKit fix: LICENSE included in OEMBuilder kit, valid WiX
UpgradeCode GUID, OutputDir=downloads, Build-All.cmd installs tools via
winget, pauses, echoes errors, logs to downloads\build.log.
## 0.4.0 — 30 Dec 2026
Pre-Install Checklist/Form (Deploy + KirraOEMBuilder Windows app): device
detect brand/model/serial/TPM/MAC, computer name default BRAND-SERIAL
(HP-5DXXXXXX) with format options + live preview + guide, brand support
agent default by detected brand via winget (toggle off), Autopilot
hardware hash capture (OOBE script / WinPE OA3 guide) + Intune add-or-skip
guide (skip continues and finishes installation), first-boot winget apps
defaults PowerToys/Notepad++/PC Manager/Photo Viewer + common list/packs,
wizard Device→Name→Agent→Intune→Apps→Profile→Summary→Start, checklist +
hash CSV saved to Deploy host inventory (hash sensitive, no credentials
stored). Guide: docs/PREINSTALL.md.
## 0.3.0 — 30 Dec 2026
KirraOEMBuilder Windows app (tray + browser local service admin, EXE/MSI/
portable build scripts) + NAS Deploy module, same engine/profile JSON sync.
Decided clean-room debloat/customise catalogue: 37 settings in 14 categories
(apps/Copilot/Recall/OneDrive/Edge, WinGet catalogue, privacy/telemetry/AI,
security, power, gaming, update control, notifications/sound, services/tasks
with explanation, theme/taskbar/Start/Explorer, wallpaper/lock/logon, region/
locale, OOBE/local account, OEM branding, driver export/inject, update
slipstream, WIM/ESD editions) each with risk/reversible/recommended/technical
detail. Builder mode no-change-current-PC; live apply restore point +
registry backup + history/rollback. Build ISO or write KirraBoot USB.
## 0.2.0 — 30 Dec 2026
OEM Builder integrated as core module (KirraDisk 0.3.0 OEM Builder v1):
own official Windows ISO inspect SHA-256/editions, drivers per model,
autounattend, debloat, locale/OOBE/privacy, background/lock screen, OEM
branding, bundled apps, build custom ISO progress/log/checksum, deploy via
PXE/KirraBoot. Linux preseed/cloud-init. Real Windows ISO proof pending
Rasel download to share; ISO never bundled.
## 0.1.0 — 30 Dec 2026
First KirraDeploy: dashboard/Log Viewer, image library with checksum,
host inventory + agent register, PXE proxyDHCP/iPXE menu generation,
mDNS discovery info, deploy jobs with agent progress/resume,
post-deploy profiles, token panel, ACL, Help→About, tray, slim ISO pattern.
Hardware PXE boot proof pending Rasel test.

## 0.4.4 — Pre-Install in boot ISO
Wizard default tab on Deploy/Rescue ISO + PXE preinstall-first menu + wimboot Windows route; autounattend/boot-bundle generation + USB export; offline sync payload. ISO bake now includes oem.py + preinstall.py.
