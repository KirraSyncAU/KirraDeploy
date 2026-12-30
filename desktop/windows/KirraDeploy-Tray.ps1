# KirraDeploy tray (Windows): opens dashboard in browser, double-click too.
# Local mode starts app.py first and waits for /api/health before opening
# the browser, so user never lands on 404/refused (31 Dec 2026).
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$url = if ($env:KIRRADEPLOY_URL) { $env:KIRRADEPLOY_URL } else { "http://127.0.0.1:8773" }
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Icon = [System.Drawing.SystemIcons]::Application
$icon.Text = "KirraDeploy"; $icon.Visible = $true
function Test-Health {
  try { $r = Invoke-RestMethod "$url/api/health" -TimeoutSec 2; return ($r.ok -eq $true) }
  catch { return $false } }
function Open-KirraDeploy {
  if ($url -match "127\.0\.0\.1|localhost" -and -not (Test-Health)) {
    $app = Join-Path $root "app.py"
    $py = $null
    foreach ($n in @("pythonw.exe","python.exe")) {
      $c = Get-Command $n -ErrorAction SilentlyContinue
      if ($c -and $c.Source -notlike "*WindowsApps*") { $py = $c.Source; break } }
    if ((Test-Path $app) -and $py) {
      Start-Process $py -ArgumentList "`"$app`" --host 127.0.0.1 --port 8773" -WorkingDirectory $root -WindowStyle Hidden
      for ($i = 0; $i -lt 60; $i++) { if (Test-Health) { break }; Start-Sleep -Milliseconds 500 } }
    if (-not (Test-Health)) {
      $icon.BalloonTipTitle = "KirraDeploy"
      $icon.BalloonTipText = "Local service did not answer at $url yet. Python 3.12 needed for local service, or check app.py beside tray."
      $icon.ShowBalloonTip(6000); return } }
  Start-Process $url }
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$open = $menu.Items.Add("Open KirraDeploy"); $open.Add_Click({ Open-KirraDeploy })
$about = $menu.Items.Add("Help -> About"); $about.Add_Click({ Open-KirraDeploy; Start-Process "$url/#help" })
$exit = $menu.Items.Add("Exit tray"); $exit.Add_Click({ $icon.Dispose(); [System.Windows.Forms.Application]::Exit() })
$icon.ContextMenuStrip = $menu
$icon.Add_DoubleClick({ Open-KirraDeploy })
[System.Windows.Forms.Application]::Run()
