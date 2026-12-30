# <img src="assets/icon.png" width="32" alt="KirraDeploy icon"> KirraDeploy

**Help & how-to (every feature, with screenshots): [docs/HELP.md](docs/HELP.md)**

Deploy any OS image to any machine. Separate server app for KirraNAS:
installed from KirraNAS it auto-connects to This KirraNAS with SSO;
standalone it has its own login and agent token. Open source, no subscription.


## Status v0.5.0 — OEM Builder + KirraOEMBuilder Windows app + Pre-Install
- Windows app: tray + local service (admin) + browser, EXE/MSI installed;
  same engine/profile as NAS module (JSON export/import sync)
- 37-setting debloat/customise catalogue with risk/reversible/technical detail
- SOP dashboard, starred submenu, floating dock, Log Viewer journal
- Image Library: add image from server/NAS path, SHA-256 on add
  (Windows ISO/image is user-supplied official only, never bundled;
  KirraDisk OEM Builder output belongs here)
- Host inventory: manual add + boot-agent auto-register with token
- PXE: proxyDHCP dnsmasq config + iPXE menu generated from Image Library,
  served at /boot/menu.ipxe; TFTP layout documented
- Rescue boot auto-discovery: mDNS _kirradeploy._tcp + /api/discover,
  manual IP + login/token fallback
- Deploy jobs: queue, progress reported by boot agent, resume state kept
- Post-deploy profiles: hostname pattern, users, driver pack, first-boot script
- ACL allow/deny, agent token panel (rotate, shown once), Help → About
- Tray app (Windows/Linux) opens the browser; slim project ISO variant:
  basic NAS + storage + File Browser default + KirraDeploy default

## Install
- KirraNAS App Store (Default section), native/Docker/LXC, Gatekeeper SSO
- Standalone: `sudo ./install.sh` → http://<host>:8773, create admin first open
- Docker: `docker compose up -d`

Concept, founder and project management: Rasel Mahmud.
Developers: Ashi and Arizrah. MIT. KirraSyncAU@gmail.com

Pre-Install Checklist: see [docs/PREINSTALL.md](docs/PREINSTALL.md) — BRAND-SERIAL naming, brand agent, Intune hash add/skip, first-boot winget apps.

Architecture focus (Rasel, 30 Dec 2026): **64-bit only** for KirraRescue/KirraDeploy/KirraCloud/OEM/Windows apps; KirraNAS 32-bit i386 is the sole exception for now. No i386 Rescue/Deploy ISO work; Rescue ISO future amd64 build on hub5 when Rasel says.

## Screenshots

![KirraDeploy dashboard](docs/screenshots/01-dashboard.png)

![Pre-Install checklist](docs/screenshots/02-preinstall-checklist.png)

![OEM Builder](docs/screenshots/16-oem-builder-iso-source.png)

Full illustrated guide: [docs/HELP.md](docs/HELP.md)

## Account recovery (forgot admin password)
![Forgot password](docs/screenshots/27-login-forgot-password.png)
Recovery codes at setup (shown once), TOTP 2FA + backup codes,
KirraNAS admin SSO reset, console/SSH reset, one-use reset file on
USB/share, first-setup only from console. No backdoor/default
password. Guide: [docs/ACCOUNT-RECOVERY.md](docs/ACCOUNT-RECOVERY.md)
· Help: [docs/HELP.md](docs/HELP.md)


## Pre-Install parity + Post-Install (0.5.6)
KirraDeploy Pre-Install and OEM Builder have the same sections as KirraRescue: Debloat, Privacy/AI, Optimize, Customize, Wallpaper/Lock/Logon (browse/drag-drop, auto-sized), Region, Accounts/OOBE, Intune hash, Apps/WinGet, Drivers, Branding, Essential Eight, KirraSecure Firewall, Windows ISO Browse, Export destination, Create custom ISO, Summary. The ⭐ Post-Install tab patches/installs/uninstalls apps on an already-installed PC (portable), Intune enrol/hash, KirraWatch policy push — preview first, restore point, progress/log.

- **Installed only — no portable Deploy:** KirraDeploy is installed on a PC/server/NAS because it stores images and deploys them (Image Library/PXE). Only KirraRescue is portable (EXE, Administrator, no login); build an OEM ISO in Rescue's OEM Builder tab, then add it to KirraDeploy's Image Library. Installed/NAS keeps own login + KirraNAS SSO.
