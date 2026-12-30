# KirraOEMBuilder Get-Tools — auto-install runtime tools (user scope first,
# no admin unless a package only offers machine scope).
#   7-Zip  : extract your Windows ISO          (winget 7zip.7zip)
#   rclone : fetch/export ISOs to cloud/NAS    (winget Rclone.Rclone)
#   ADK    : oscdimg rebuilds bootable ISO     (winget Microsoft.WindowsADK,
#            Microsoft download — Kirra never bundles ADK or a Windows ISO)
# After rclone installs, run `rclone config` once to connect your cloud.
# Kirra never stores your cloud credentials.
# Concept/founder: Rasel Mahmud (KirraSyncAU). Developers: Ashi, Arizrah. MIT.
$ErrorActionPreference = "Continue"
function Install-Tool($Id, $Label) {
  Write-Host ""
  Write-Host "=== $Label ($Id) ==="
  winget install -e --id $Id --scope user --accept-source-agreements --accept-package-agreements --silent --disable-interactivity
  if ($LASTEXITCODE -ne 0) {
    Write-Host "User-scope install did not complete (exit $LASTEXITCODE) - trying machine scope (may prompt for admin)..."
    winget install -e --id $Id --scope machine --accept-source-agreements --accept-package-agreements --silent --disable-interactivity
    Write-Host "Machine-scope exit code: $LASTEXITCODE"
  }
}
$Log = Join-Path $env:TEMP "kirra-get-tools.log"
Start-Transcript -Path $Log -Append | Out-Null
Write-Host "Log: $Log"
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User") }
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
  Write-Host "[0/3] winget missing - auto-installing App Installer / winget..."
  try { $ProgressPreference="SilentlyContinue"
    Invoke-WebRequest -Uri "https://aka.ms/getwinget" -OutFile "$env:TEMP\Microsoft.DesktopAppInstaller.msixbundle"
    Add-AppxPackage -Path "$env:TEMP\Microsoft.DesktopAppInstaller.msixbundle" -ForceApplicationShutdown
    Refresh-Path
    if (Test-Path "$env:LOCALAPPDATA\Microsoft\WindowsApps\winget.exe") { $env:Path = "$env:LOCALAPPDATA\Microsoft\WindowsApps;" + $env:Path }
  } catch { Write-Host "winget bootstrap failed: $_" }
}
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
  Write-Host "winget could not be auto-installed. Install 'App Installer' from the Microsoft Store, then run Get-Tools again."
  Stop-Transcript | Out-Null; Refresh-Path
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"; exit 1
}
winget source update
Write-Host "[1/3] 7-Zip  [2/3] rclone  [3/3] Windows ADK (progress below)"
Install-Tool "7zip.7zip" "7-Zip - extract Windows ISO"
Install-Tool "Rclone.Rclone" "rclone - cloud/NAS fetch and export"
Install-Tool "Microsoft.WindowsADK" "Windows ADK Deployment Tools - oscdimg bootable ISO rebuild"
Write-Host ""
Write-Host "Done. Next steps:"
Write-Host " 1. Run: rclone config   (connect OneDrive/Google Drive/S3/SMB/SFTP - your credentials stay in rclone)"
Write-Host " 2. Open KirraOEMBuilder -> OEM Builder: tool cards should show green ticks."
Write-Host " 3. If ADK did not install, download Windows ADK from Microsoft and tick 'Deployment Tools' only."
Refresh-Path
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
