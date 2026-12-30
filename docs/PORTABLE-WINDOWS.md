# KirraOEMBuilder — Windows portable / EXE / MSI

Concept, idea and project management: **Rasel Mahmud** (KirraSyncAU).
Developers: Ashi and Arizrah. MIT. KirraSyncAU@gmail.com.
Small icon/header standard — no big logo hero. 64-bit only.

## Portable zip (no install, no admin)
`KirraOEMBuilder-<version>-portable.zip` → unzip anywhere (USB stick works)
→ double-click **KirraOEMBuilder.cmd**.

- Tray icon + local service on `http://127.0.0.1:8773` (this PC only) +
  browser opens. First open creates your admin login.
- **Config/data beside the folder** (`data\`, `config\`, `portable.flag`).
  Copy the folder = copy your profiles/built-ISO list. Delete folder =
  uninstall. Nothing is installed, no registry Run key.
- **No administrator rights for normal use.** Admin is requested only for
  tray → *Export drivers from this PC*, tray → *Start as Administrator*
  (DISM driver injection), or machine-scope tool installs.
- Python: bundled `python\` (embeddable, python.org) when Build-All could
  download it; otherwise your installed Python 3.11+ 64-bit, otherwise the
  launcher tries a user-scope winget install (no admin).

Tray menu: Open · Start local service (no admin) · Start as Administrator
(only for DISM/driver work) · Stop local service · Open config/data folder ·
Export drivers from this PC (admin prompt) · Get tools · Help → About · Exit.

## Tools — honest list, nothing Microsoft bundled
| Tool | For | Get it |
|---|---|---|
| 7-Zip | Extract your Windows ISO | Get-Tools / winget `7zip.7zip` |
| oscdimg (Windows ADK Deployment Tools) | Rebuild bootable ISO | Get-Tools / winget `Microsoft.WindowsADK`, or Microsoft ADK download, tick *Deployment Tools* only |
| rclone | Fetch/export ISOs to cloud/NAS | Get-Tools / winget `Rclone.Rclone`, then `rclone config` once |
| DISM | Driver injection into WIM (admin) | Built into Windows |

Run **Get-Tools.ps1** (or tray → Get tools): user-scope winget first, no
admin unless a package only offers machine scope. The OEM Builder tab shows
✅/❌ tool cards with purpose + install steps. Kirra never bundles a Windows
ISO, drivers, or ADK — you supply your own official ISO.

## EXE / MSI (installed)
Setup EXE (Inno Setup) / MSI (WiX) install to Program Files, data in
`%ProgramData%\KirraOEMBuilder`, tray auto-start. Same engine/profile JSON
as the NAS KirraDeploy module and the portable zip.

## Build-All (Rasel build machine)
`desktop\windows-oembuilder\Build-All.cmd` — auto-elevates, auto-installs
ALL missing build tools (winget/App Installer bootstrap, Python, Inno Setup,
.NET SDK, WiX, Git, VC++ runtime) **and runtime tools** (7-Zip, rclone, ADK
best-effort with honest warning), refreshes PATH from registry, step
progress [1/8]–[8/8], log in `downloads\build.log`, pause only at end/error.
Version is read from `VERSION`. Outputs in `downloads\`:
`KirraOEMBuilder-Setup-<version>.exe`, `KirraOEMBuilder-<version>.msi`,
`KirraOEMBuilder-<version>-portable.zip`, `SHA256SUMS-<version>.txt`.
Portable staging is audited: **no .iso may be inside the zip** or the build
refuses. Embedded Python download failure is a warning, not a failed build —
the launcher then finds/winget-installs Python on first run.

## ISO source + export (same picker in Pre-Install and OEM Builder)
Source: 🗄 Browse server/NAS · 💻 This computer picker/upload (drag-drop,
progress) · 🌐 Network share (`\\NAS\isos\Win11.iso` / mounted SMB-NFS) ·
☁ rclone/cloud fetch · ⬇ Official Microsoft https download link.
Export: 🗄 Server/NAS folder browse (SHA-256 verified copy) · 💻 This
computer save/download · 🌐 Network share folder · ☁ rclone/cloud upload.
Cloud credentials stay in your `rclone config` — Kirra stores none.
