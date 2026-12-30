KirraOEMBuilder PORTABLE (Windows 64-bit) — no install, no admin
================================================================
Concept, founder and project management: Rasel Mahmud (KirraSyncAU).
Developers: Ashi and Arizrah. MIT. KirraSyncAU@gmail.com

START
  Double-click  KirraOEMBuilder.cmd
  Tray icon appears, local service starts on http://127.0.0.1:8773
  (this PC only), and your browser opens. First open: create your admin
  login. Config/data live beside this folder in  data\  — copy the whole
  folder to a USB stick and it travels with you. Delete the folder to
  uninstall; nothing is installed.

ADMIN — only when needed
  Normal use needs NO administrator rights. Admin is requested only for:
  tray -> "Export drivers from this PC", tray -> "Start as Administrator"
  (DISM driver injection), or machine-scope tool installs in Get-Tools.

TOOLS (honest list — nothing Microsoft is bundled)
  Python 3.11+ 64-bit : bundled python\ if present, else your installed
                        Python, else KirraOEMBuilder.cmd tries a
                        user-scope winget install (no admin).
  7-Zip               : extracts your Windows ISO.
  oscdimg (Windows ADK Deployment Tools) : rebuilds the bootable ISO.
  rclone              : fetch/export ISOs to your cloud/NAS remotes.
  Run Get-Tools.ps1 (or tray -> Get tools) to auto-install 7-Zip, rclone
  and ADK via winget. Then run `rclone config` once for cloud access —
  Kirra never stores your cloud credentials.

BUILD A CUSTOM WINDOWS ISO
  OEM Builder tab -> ISO source: Browse server/NAS, This computer picker/
  upload, network share (\\NAS\isos), rclone/cloud, or official Microsoft
  download link. A Windows ISO is NEVER bundled — bring your own official
  ISO. Inspect (SHA-256 + editions) -> tick Debloat / Privacy-AI /
  Optimize / Customize -> Region, Accounts/OOBE, Apps/WinGet, Drivers,
  Branding -> Check build plan -> Build (progress/log/SHA-256) ->
  Export to server/NAS folder, This computer save/download, network
  share, or rclone/cloud. Test-boot the ISO in a VM before real hardware.

PRE-INSTALL
  Pre-Install tab: device, BRAND-SERIAL name, brand agent, Intune hash
  add-or-skip, Debloat/Privacy/Optimize/Customize, Region, Accounts/OOBE,
  Apps/WinGet, Drivers, Branding, summary, autounattend/boot bundle.
