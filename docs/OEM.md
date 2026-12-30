# KirraDeploy OEM Builder — custom Windows ISO

Concept, idea and project management: **Rasel Mahmud** (KirraSyncAU).
Developers: Ashi and Arizrah. Copyright contact: KirraSyncAU@gmail.com.

KirraDeploy OEM customises **your own** Windows ISO locally. KirraDeploy never
supplies or redistributes Windows media or drivers, and activation /
licensing stays yours — enter your own product key or activate during
setup as usual.

## Before you start

- Install/update KirraDeploy with `install.sh` so the OEM tools are present:
  **xorriso** (rebuild bootable ISO), **p7zip-full** (extract a real
  Windows ISO), **wimlib** (install-image tooling). The OEM Builder tab
  shows ✅/❌ for each tool.
- Have a Windows 10/11 ISO from Microsoft, and — for drivers — the driver
  pack for your exact computer model from the maker's official support
  page.

## Step by step

1. **ISO source** — Browse NAS/share (`/srv`, `/mnt`, `/home`, `/media`),
   upload the ISO, or paste the official Microsoft direct download link
   (https only; progress + SHA-256 shown). Click **Inspect ISO** to see
   size, SHA-256, contents and the Windows editions inside; click an
   edition to select it.
2. **Profile** — name, edition, language/locale/time zone/keyboard,
   computer name, user account name, OOBE/privacy choices, debloat
   toggles (each says plainly what it does), theme, desktop background
   image, logon/lock screen image, OEM manufacturer/model/support/logo,
   and a bundled apps/installers folder for offline installs.
   - The account **password is entered at build time only** and is never
     saved in a profile. It *is* written into `autounattend.xml` inside
     the built ISO, so keep that ISO private.
   - Save/load/export/import profiles as JSON for repeat builds.
   - Hardware-check bypass (TPM/Secure Boot/RAM) is optional and
     unsupported by Microsoft — use with care.
3. **Drivers** — enter the exact model, import an extracted driver
   folder or `.zip`/`.tar` pack, or paste the vendor's official direct
   link. Packs are stored per model/version in your driver library and
   installed at first logon (`pnputil`). Click **Use in build**.
4. **Build** — output name, Build. Progress %, stage and log are shown;
   cancel any time. The source ISO is never overwritten. The result is
   in **Built ISOs** with its SHA-256 — download or delete it there.
5. **Test first** — boot the built ISO in a virtual machine and complete
   a test install before using it on a real PC.

## What gets injected

- `autounattend.xml` (edition, locale, accounts, OOBE, computer name,
  time zone, OEM info, optional product key / hardware bypass).
- `sources/$OEM$` with background, lock screen, OEM logo, bundled apps
  and drivers, plus a first-logon PowerShell script applying theme,
  branding, debloat/registry choices, driver install and app installers.
  Its log lands in `C:\KirraDeploy OEM\logs\` on the installed PC.

## Honest limits (v1)

- **Boot-image (WinPE) driver injection is not done in v1.** Drivers
  install at first logon. If Setup itself cannot see the disk/network
  (some RAID/NVMe/network controllers), keep those drivers on a USB
  stick and load them in Setup, or use a driver pack the maker provides
  for deployment.
- Removing editions/apps from inside `install.wim` is not done in v1;
  debloat happens at first logon. Edition *selection* is supported.
- Update slipstreaming is not in v1.
- A real Windows ISO build must be **VM test-booted** before it is
  trusted on hardware. Inspection, profiles, answer-file generation and
  the driver library are unit-tested (including a synthetic Windows-like
  ISO); a full build needs xorriso + 7z on the server and your ISO.

## Upstream tools

See [THIRD-PARTY.md](THIRD-PARTY.md). Tools are credited and used
unmodified under their own licences.
