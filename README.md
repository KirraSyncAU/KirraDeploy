# <img src="assets/icon.png" width="32" alt="KirraDeploy icon"> KirraDeploy

**Help & how-to (every feature, with screenshots): [docs/HELP.md](docs/HELP.md)**

Deploy any OS image to any machine. Separate server app for KirraNAS:
installed from KirraNAS it auto-connects to This KirraNAS with SSO;
standalone it has its own login and agent token. Open source, no subscription.



<!-- kirra-e8-security -->
## 🛡 Security first — Essential Eight aligned

![Security first](https://img.shields.io/badge/Security-first-6d28d9) ![Essential Eight aligned](https://img.shields.io/badge/Essential%20Eight-aligned-0f766e) ![Password recovery](https://img.shields.io/badge/Password-recovery%20added-16a34a) ![No backdoor](https://img.shields.io/badge/No-backdoor%20%2F%20no%20default%20password-b91c1c)

**KirraDeploy is built security-first, following the Australian Cyber Security Centre (ACSC) Essential Eight.** Security is not an add-on: it is part of the KirraSyncAU Build SOP applied to every project — secure sign-in, least-privilege access, patching, backups, audit logging, and plain-English guidance for normal users. *(Essential Eight aligned/followed — this is a design and build standard, not a formal ACSC certification.)*

- **Secure sign-in by default** — password show/hide (👁) on every password field, live password-strength meter, confirm-password on setup/reset, and an Essential Eight recommendation card on the login and setup screens.
- **Password recovery added** — one-use recovery codes shown once at setup in an in-app modal (copy / download / print, with a “saved securely” tick before you continue), TOTP two-factor authentication with backup codes, KirraNAS SSO admin reset where connected, and local console/SSH or timed one-use USB/share reset-file recovery for the owner. **No backdoor and no default/master password.**
- **Account protection** — failed-login lockout, sessions cleared on reset, and every recovery attempt audit-logged in the Log Viewer / Agent Actions journal.
- **Essential Eight in practice** — application control and patching guidance, restricted admin privileges, multi-factor authentication, regular backups with restore testing, and hardening defaults are built into setup, Pre-Install/Post-Install and Help guidance across KirraSyncAU apps.

![KirraDeploy secure sign-in — password eye, strength meter, Essential Eight card and password recovery](docs/screenshots/login-essential-eight.svg)

📖 Full guide: [docs/ACCOUNT-RECOVERY.md](docs/ACCOUNT-RECOVERY.md) — recovery codes, 2FA, SSO/console reset, and what to do if you are locked out.
<!-- /kirra-e8-security -->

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
