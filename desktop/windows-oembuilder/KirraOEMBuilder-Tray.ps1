# KirraOEMBuilder tray (Windows) - portable or installed.
# Portable: config/data beside this folder, local service on 127.0.0.1,
# NO install and NO admin by default. Admin only for actions that need it
# (export drivers, DISM). Installed: data in %ProgramData%\KirraOEMBuilder.
# Builder mode never changes this PC. Same engine as NAS KirraDeploy.
# Concept/founder: Rasel Mahmud (KirraSyncAU). Developers: Ashi, Arizrah. MIT.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$url = "http://127.0.0.1:8773"
$portable = Test-Path (Join-Path $root "portable.flag")
if ($portable) {
  $env:KIRRADEPLOY_PORTABLE = "1"
  $dataDir = Join-Path $root "data"
} else {
  $dataDir = Join-Path $env:ProgramData "KirraOEMBuilder"
}
$env:KIRRADEPLOY_DATA = $dataDir
$env:KIRRADEPLOY_HOST = "127.0.0.1"
New-Item -ItemType Directory -Force $dataDir | Out-Null
$icon = New-Object System.Windows.Forms.NotifyIcon
$icoPath = Join-Path $root "kirradeploy.ico"
if (Test-Path $icoPath) { $icon.Icon = New-Object System.Drawing.Icon($icoPath) }
else { $icon.Icon = [System.Drawing.SystemIcons]::Application }
$icon.Text = if ($portable) { "KirraOEMBuilder (portable)" } else { "KirraOEMBuilder" }
$icon.Visible = $true
function Test-Service {
  try { Invoke-RestMethod "$url/api/health" -TimeoutSec 2 | Out-Null; return $true }
  catch { return $false }
}
function Find-Python {
  $bundled = Join-Path $root "python\python.exe"
  if (Test-Path $bundled) { return $bundled }
  if (Get-Command py -ErrorAction SilentlyContinue) { return "py" }
  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) { return $python.Source }
  return $null
}
function Start-LocalService([switch]$AsAdmin) {
  if (Test-Service) { Start-Process $url; return }
  $py = Find-Python
  if (-not $py) {
    [System.Windows.Forms.MessageBox]::Show(
      "Python 3.11+ (64-bit) was not found. Run KirraOEMBuilder.cmd (user-scope winget install, no admin) or install Python from python.org.",
      "KirraOEMBuilder") | Out-Null
    return
  }
  $args = @()
  if ($py -eq "py") { $args += "-3" }
  $args += @("`"$root\app.py`"", "--host", "127.0.0.1", "--port", "8773")
  if ($AsAdmin) { Start-Process $py -ArgumentList $args -Verb RunAs -WindowStyle Hidden }
  else { Start-Process $py -ArgumentList $args -WindowStyle Hidden }
  for ($i = 0; $i -lt 60; $i++) { if (Test-Service) { break }; Start-Sleep -Milliseconds 500 }
  if (Test-Service) { Start-Process $url }
  else { [System.Windows.Forms.MessageBox]::Show(
      "Local service did not answer at $url yet. Wait a few seconds and click Open again, or check Python.",
      "KirraOEMBuilder") | Out-Null }
}
function Stop-LocalService {
  Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*app.py*8773*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$a = $menu.Items.Add("Open KirraOEMBuilder"); $a.Add_Click({ Start-LocalService })
$b = $menu.Items.Add("Start local service (no admin)"); $b.Add_Click({ Start-LocalService })
$b2 = $menu.Items.Add("Start as Administrator (only for DISM/driver work)")
$b2.Add_Click({ Start-LocalService -AsAdmin })
$s = $menu.Items.Add("Stop local service"); $s.Add_Click({ Stop-LocalService })
$f = $menu.Items.Add("Open config / data folder"); $f.Add_Click({ Start-Process $dataDir })
$c = $menu.Items.Add("Export drivers from this PC (admin prompt)")
$c.Add_Click({
  $dest = Join-Path $env:USERPROFILE "KirraDrivers"
  New-Item -ItemType Directory -Force $dest | Out-Null
  Start-Process pnputil -ArgumentList "/export-driver * `"$dest`"" -Verb RunAs })
$g = $menu.Items.Add("Get tools (7-Zip / rclone / ADK oscdimg)")
$g.Add_Click({
  $getTools = Join-Path $root "Get-Tools.ps1"
  if (Test-Path $getTools) {
    Start-Process powershell -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$getTools`""
  } })
$d = $menu.Items.Add("Help -> About"); $d.Add_Click({ Start-Process "$url/#help" })
$e = $menu.Items.Add("Exit tray"); $e.Add_Click({ $icon.Dispose(); [System.Windows.Forms.Application]::Exit() })
$icon.ContextMenuStrip = $menu
$icon.Add_DoubleClick({ Start-LocalService })
[System.Windows.Forms.Application]::Run()
