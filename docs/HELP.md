# <img src="../assets/icon.png" width="32" alt="KirraDeploy icon"> KirraDeploy — Help & How-To Guide

KirraDeploy v0.5.0 · port 8773 · Concept, founder and project
management: **Rasel Mahmud**. Developers: Ashi and Arizrah.
MIT · KirraSyncAU@gmail.com

Deploy any OS image to any machine. Installed from KirraNAS it
auto-connects to This KirraNAS with SSO; standalone it has its own
login + agent token. **Windows ISO is never bundled** — bring your own
official ISO/image (KirraOEM Builder output belongs in the Image
Library). Top row = main menu, left column = that page's submenu
(⭐ main first), floating dock = Menu / Action / Top, bottom bar =
live job progress. Beginner guides on every tab; Advanced mode hides
them. Deep links work: `#oem/oem-sec-build`, `#pxe`, etc.
In the app: **Help** tab → this guide + tab shortcuts; version in the
header → Help → About.

Install patterns (same everywhere): KirraNAS App Store (Default
section, SSO) · native `sudo ./install.sh` → `http://<host>:8773`,
create admin first open · Docker `docker compose up -d` · LXC ·
Windows tray + local service (EXE/MSI/portable ZIP, config/data
beside folder, admin only when needed) · slim project ISO (basic NAS
+ storage + File Browser + KirraDeploy default). Update/uninstall
with keep/remove-data choice.

## 1. Dashboard
![Dashboard](screenshots/01-dashboard.png)
Gauges: images in library, hosts, active jobs, deployments done.
Recent deploy jobs as cards with progress. Start with Pre-Install for
a new machine, Image Library for a new image, or Deploy to send an
image to a host.

## 2. Pre-Install Checklist (before Windows installs)
![Pre-install checklist](screenshots/02-preinstall-checklist.png)
Device detected (brand/model/serial/TPM/MACs, editable), computer
name defaults to **BRAND-SERIAL** (live preview, NetBIOS-safe ≤15
chars), brand support agent at first boot, Intune/Autopilot hash
**Add or Skip** (enrolment happens at OOBE; hash CSV is sensitive —
never publish it). Then work down the customisation submenu; the
same sections appear in OEM Builder, so a profile is built once.

### Debloat
![Debloat](screenshots/03-preinstall-debloat.png)
Visual toggle cards, ★ Recommended pre-ticked, risk/reversible
chips, sticky summary count. Untick anything you use; removed apps
reinstall from Microsoft Store. Applied at first boot.

### Privacy / AI
![Privacy and AI](screenshots/04-preinstall-privacy-ai.png)
Telemetry, advertising ID, Copilot/AI and related toggles, each with
plain-English detail and risk/reversible chips.

### Optimize
![Optimize](screenshots/05-preinstall-optimize.png)
Performance, power and Windows Update behaviour; recommended set
pre-ticked, aggressive options flagged — pilot on one PC first.

### Customise
![Customise](screenshots/06-preinstall-customise.png)
Theme / Taskbar / Start / Explorer / Wallpaper-Lock-Logon cards.
Wallpaper and lock images are validated and resized; applied as OEM
backgrounds + lock policy at first boot.

### Region / Locale
![Region and locale](screenshots/07-preinstall-region.png)
Language, locale, timezone, keyboard into `autounattend.xml`; format
ticks at first boot.

### Accounts / OOBE
![Accounts and OOBE](screenshots/08-preinstall-accounts-oobe.png)
Local admin username + temporary password set **before** Windows
installs; *must change at first login* ON by default. Password is
never stored in profile/log/share — only into `autounattend.xml` at
Generate/Build time; keep that USB/ISO private, clear the field
after. OOBE hide-EULA / hide-online-account / hardware-bypass ticks
here. Generate button makes a strong temporary password (masked).

### Apps / WinGet
![Apps and WinGet](screenshots/09-preinstall-apps-winget.png)
First-boot winget apps + packs (defaults: PowerToys, Notepad++, PC
Manager, legacy Photo Viewer), progress/log/retry; offline at first
boot = logged and skipped, never blocks setup.

### Drivers
![Drivers](screenshots/10-preinstall-drivers.png)
Driver model/pack for the exact machine; import from server/NAS
path, this-computer upload/drag-drop, network or rclone/cloud.
First boot: `pnputil` + installers + brand agent + missing-driver
report. Vendor drivers are never bundled.

### Branding
![Branding](screenshots/11-preinstall-branding.png)
OEM manufacturer/model/support URL/phone/logo shown in System info.

### Summary → Start / Export bundle
![Summary and export](screenshots/12-preinstall-summary-export.png)
Read the summary, then **Generate autounattend + boot bundle**
(`autounattend.xml`, `KirraPreInstall/first-boot.ps1`, profile, hash
CSV if captured, README) or export to a chosen destination: server
folder browse, this-computer save/download, network, rclone/cloud —
with plan, progress and SHA-256. Launch: WinPE
`setup.exe /unattend:X:\autounattend.xml`, PXE wimboot, or manual
USB answer-file pickup. Offline works; profile syncs when network
returns.

## 3. Image Library
![Image library](screenshots/13-image-library.png)
Add an image from a server/NAS path or **drag-drop upload** from this
computer; SHA-256 is taken on add. Windows ISO/image is user-supplied
official only. Delete removes the library entry. Images here feed
Deploy jobs and the PXE iPXE menu automatically.

## 4. Hosts
![Hosts](screenshots/14-hosts.png)
Add hosts manually (name + MAC) or let the boot agent auto-register
with the agent token. Host inventory also holds Pre-Install
checklists and Intune hash CSVs (sensitive).

## 5. Deploy jobs
![Deploy jobs](screenshots/15-deploy-jobs.png)
Pick host + image, queue the job; the boot agent reports progress,
resume state is kept, and the bottom task bar shows live progress.
Post-deploy profile applies hostname pattern, users, driver pack and
first-boot script. Rescue boot auto-discovers Deploy servers
(mDNS `_kirradeploy._tcp` + `/api/discover`; manual IP + login/token
fallback).

## 6. OEM Builder — ISO source
![OEM builder ISO source](screenshots/16-oem-builder-iso-source.png)
Pick your official Windows ISO: server/NAS browse, this-computer
picker/upload drag-drop, network share, rclone/cloud, or official
download. Inspect shows size, editions (click to select), UEFI/BIOS
bootability and SHA-256. Tool cards are honest ✅/❌ with purpose +
install steps (7-Zip, xorriso/oscdimg-ADK, wimlib, DISM, rclone) —
ISO/ADK are never bundled.

### OEM customisation (Debloat → Branding)
![OEM debloat and customise](screenshots/17-oem-debloat-customise.png)
Same left-submenu sections as Pre-Install (Debloat, Privacy/AI,
Optimize, Customize, Region, Accounts/OOBE, Apps/WinGet, Drivers,
Branding) with recommended ticks and live summary, baked into the
custom ISO via autounattend + first-boot script. Profile JSON
export/import syncs with the KirraOEMBuilder Windows app.

### Build ISO
![OEM build ISO](screenshots/18-oem-build-iso.png)
Build plan first (injections, stages, warnings, can-build check),
then **Build ISO** with job progress; the result is a bootable
custom ISO with SHA-256 listed under Built ISOs. If tools are
missing, Deploy says exactly which and how to install them instead
of failing silently.

### Export
![OEM export](screenshots/19-oem-export.png)
Export the built ISO/bundle to server/NAS folder, this-computer
download, network share or rclone/cloud, with progress and checksum
to compare after saving.

## 7. PXE / iPXE
![PXE and iPXE](screenshots/20-pxe-ipxe.png)
Generated for you from the Image Library: **proxyDHCP dnsmasq config**
(your router keeps giving IPs), **iPXE menu** served at
`/boot/menu.ipxe` (Pre-Install Checklist first, then deploy), and the
**TFTP layout** (`undionly.kpxe` BIOS, `ipxe.efi` UEFI). Windows PXE
uses wimboot (`boot.wim`/`BCD`/`boot.sdi` extracted from your ISO
into `boot/`). Secure Boot: Kirra media is not Microsoft-signed yet —
disable Secure Boot or enrol MOK. (Screenshot shows a local test
instance, so addresses read 127.0.0.1 — yours show your server IP.)

## 8. Integrations & agent token
![Integrations and token](screenshots/21-integrations-token.png)
Agent URL filled in; ACL allow/deny for SSO users. **Use the existing
token** if agents already connect (stored hashed, cannot be shown
again). Rotating generates a NEW token and stops old-token agents
immediately; shown once, copy it, auto-hides in 60s. Each Kirra app
mints its own token.

## 9. Log Viewer
![Log viewer](screenshots/22-log-viewer.png)
Plain-English journal with gauges/chart/chips and text filter: what
happened, what was actioned, by whom. Errors surface on the floating
Action dock.

## 10. Help → About
![Help and about](screenshots/23-help-about.png)
Version, repo + KirraSyncAU org, releases/updates, changelog, issue
link, credit (Rasel Mahmud founder; Ashi + Arizrah developers), MIT,
KirraSyncAU@gmail.com, copy-system-info (no secrets), this guide and
tab shortcuts.

## 11. Mobile
![Mobile dashboard](screenshots/24-mobile-dashboard.png)
Menus become swipeable chips, cards stack, same actions by tap.

## Troubleshooting
- **Host doesn't PXE boot:** check proxyDHCP config is loaded, TFTP
  files exist, Secure Boot off/MOK enrolled, and the iPXE menu URL
  opens from another machine.
- **Rescue boot can't find Deploy:** same network/VLAN for mDNS, or
  enter the server IP manually and sign in / paste the token.
- **Build ISO unavailable:** tool cards name the missing tool;
  install it or export the bundle and use manual Setup.
- **Agent stopped connecting:** token was rotated — update the agent,
  or rotate again and update every agent.
- **First-boot app missing:** check `C:\KirraDeploy\logs\` — offline
  winget installs are logged and skipped, rerun when online.

## Forgot admin password / account recovery

Recovery codes (setup, shown once), 2FA, KirraNAS admin SSO reset, console/SSH reset, one-use reset file on USB/share, first-setup only from console. No backdoor/default password. Full guide: [ACCOUNT-RECOVERY.md](ACCOUNT-RECOVERY.md)

## Account recovery — forgot admin password
![Login and forgot password](screenshots/27-login-forgot-password.png)
![Settings account security](screenshots/28-settings-account-security.png)
First setup gives **10 recovery codes shown once** — save them in a
password manager. Forgot password: recovery/backup code, or 2FA
authenticator code, or one-use reset file on USB/share created from
the host console (15 min expiry). KirraNAS admin can reset this app
user via SSO. Physical access: console/SSH
`python3 app.py --reset-admin <user>`, reset file
`--create-reset-file <user> --reset-dir /media/usb`, first-setup
wizard `--enable-first-setup` (console only). Settings → Account
security: change password, regenerate codes, set up/disable 2FA.
Lockout after failures, every reset audit-logged.
**Nothing set up + no physical access = no reset, by design — no
backdoor, no default password.** Full guide:
[ACCOUNT-RECOVERY.md](ACCOUNT-RECOVERY.md)


## Pre-Install parity + Post-Install (0.5.6)
KirraDeploy Pre-Install and OEM Builder have the same sections as KirraRescue: Debloat, Privacy/AI, Optimize, Customize, Wallpaper/Lock/Logon (browse/drag-drop, auto-sized), Region, Accounts/OOBE, Intune hash, Apps/WinGet, Drivers, Branding, Essential Eight, KirraSecure Firewall, Windows ISO Browse, Export destination, Create custom ISO, Summary. The ⭐ Post-Install tab patches/installs/uninstalls apps on an already-installed PC (portable), Intune enrol/hash, KirraWatch policy push — preview first, restore point, progress/log.

## Card / list view

Header **▦ View** switches every section between card view
(default — the Deploy Customize style) and compact list view.
Your choice is remembered on this browser.
