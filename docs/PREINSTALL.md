# Pre-Install Checklist — name, brand agent, Intune hash, first-boot apps

Concept, idea and project management: **Rasel Mahmud** (KirraSyncAU).
Developers: Ashi and Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com.

Open **Pre-Install** tab (KirraDeploy, KirraOEMBuilder Windows app, or
KirraRescue boot flow) *before* installing Windows. Wizard steps:
Device → Computer name → Brand agent → Intune hash → Apps → Profile →
Summary → Start installation. Each step has guide text on screen;
screenshot each step for your own records (small icon/header standard).

## 1. Device detected
Brand/manufacturer, model, serial, SKU, UUID, TPM, MAC addresses and
target disk are read from the machine (Windows WMI/CIM; Linux/Rescue
`/sys/class/dmi` or dmidecode). Anything not detected can be typed in.

## 2. Computer name — default BRAND-SERIAL
Default script name is **brand + serial**, e.g. `HP-5DXXXXXX`,
`DELL-ABC1234`, `LENOVO-PF123…`. Formats: Brand-Serial (default),
Brand-Model-Serial, Custom prefix-Serial, Manual. Names are NetBIOS-safe
(uppercase, hyphens, max 15 chars; long serials keep the unique tail) with
live preview. The name goes into `autounattend.xml` (specialize pass) and
the first-boot script verifies/renames and logs the result.

## 3. Brand support agent (default on, toggle off)
Detected brand installs its support agent at first boot via winget:
HP Support Assistant, Dell SupportAssist, Lenovo Vantage/System Update,
Acer Care Center, MyASUS, MSI Center, Surface app, Samsung Update,
Intel Driver & Support Assistant. Unknown brand or winget id unavailable
in your region: plain message + official support page, installation
continues. Installers are never bundled/redistributed by Kirra.

## 4. Device hash + Intune — Add or Skip
- **Capture:** OOBE `Shift+F10` admin PowerShell
  `Get-WindowsAutopilotInfo.ps1 -OutputFile D:\AutopilotHWID.csv`, or
  WinPE `OA3Tool.exe` (Windows ADK Deployment Tools, your download)
  converted to CSV columns *Device Serial Number, Windows Product ID,
  Hardware Hash, Group Tag*. Save CSV to USB/NAS/Deploy host inventory.
  **The hash CSV is sensitive inventory data — never publish it.**
- **Add to Intune:** Intune admin center → Devices → Windows → Windows
  enrollment → Devices (Windows Autopilot) → Import CSV → Sync → assign
  deployment profile/Group Tag → *then* start Windows setup and connect
  at OOBE; the device enrols automatically.
- **Skip:** installation continues and finishes normally; enrol later via
  Settings → Accounts → Access work or school.
- Optional direct Microsoft Graph upload only with your own tenant admin
  sign-in at that moment; Kirra stores no credentials. Autopilot device
  preparation (v2) needs no hash but needs Entra/Intune setup first.

## 5. Additional apps at first boot (winget)
Default selected: **Microsoft PowerToys, Notepad++, Microsoft PC Manager,
Windows Photo Viewer (legacy associations)**. Pick more from the common
list or packs: Office/Productivity, Browsers, Media, IT Tools, Developer,
School, Business. First-boot script installs with progress/log/retry
(3 tries); offline at first boot = logged and skipped, never blocks setup.

## 6–8. Profile, summary, start
Attach your debloat/customise OEM profile, read the summary (device,
name, agent, Intune add/skip, apps), save — checklist + hash CSV land in
Deploy host inventory — then start installation (OEM ISO build, PXE
deploy, or KirraBoot USB). Windows ISO is always your own official ISO,
never bundled.

Architecture focus (Rasel, 30 Dec 2026): **64-bit only** for KirraRescue/KirraDeploy/KirraCloud/OEM/Windows apps; KirraNAS 32-bit i386 is the sole exception for now. No i386 Rescue/Deploy ISO work; Rescue ISO future amd64 build on hub5 when Rasel says.

## Boot ISO / USB / PXE — before Windows installation
Yes: the selection is in the boot ISO. Boot KirraRescue/KirraDeploy amd64
ISO, KirraBoot USB or PXE and the **Pre-Install wizard opens first**
(`KIRRA_BOOT_MODE=preinstall`), before Windows Setup: device detect →
name → brand agent → Intune hash add-or-skip → apps/packs → debloat
profile → summary. Summary **Generate autounattend + boot bundle** writes
`autounattend.xml` (USB root), `KirraPreInstall/first-boot.ps1`,
`preinstall-profile.json`, hash CSV if captured, and README guide.
Select the Windows ISO from KirraBoot `/ISO` or the Deploy Image Library,
or export the answer file to a USB root for manual Setup. Launch routes:
WinPE `setup.exe /unattend:X:\autounattend.xml`; PXE iPXE **wimboot**
(boot.wim/BCD/boot.sdi from your ISO); manual USB answer-file pickup.
Offline works — profile/hash stay on USB and sync to Deploy when network
returns. Secure Boot: Kirra media is not Microsoft-signed yet — disable
Secure Boot or enrol MOK if boot is refused. Windows ISO never bundled.
Screenshot each wizard step for records (small icon/header standard).

## When does Intune enrolment happen?
- **Before installation (boot wizard, option checked):** capture hash →
  Connect Intune (Graph device-code admin sign-in, no stored credentials) →
  Push hash with Group Tag → Waiting sync/profile → **Ready** → Start
  Windows installation.
- **Actual enrolment: during OOBE**, at first work-account sign-in after
  Windows installs. It cannot enrol before installation — no Windows OS
  exists yet. Pre-registering the hash makes OOBE enrolment automatic and
  the Autopilot profile applies then.
- Hash not imported before OOBE: normal install, manual enrol after
  (Settings → Accounts → Access work or school). Skip path always works.
- Computer name preview updates on every keystroke and on Tab/blur in
  manufacturer/model/serial/prefix/manual/format fields, with ✓ valid
  (n/15) validation.
