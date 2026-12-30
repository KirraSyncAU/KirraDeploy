# KirraDeploy tray (Windows): opens dashboard in browser, double-click too.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$url = if ($env:KIRRADEPLOY_URL) { $env:KIRRADEPLOY_URL } else { "http://127.0.0.1:8773" }
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Icon = [System.Drawing.SystemIcons]::Application
$icon.Text = "KirraDeploy"; $icon.Visible = $true
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$open = $menu.Items.Add("Open KirraDeploy"); $open.Add_Click({ Start-Process $url })
$about = $menu.Items.Add("Help -> About"); $about.Add_Click({ Start-Process "$url/#help" })
$exit = $menu.Items.Add("Exit tray"); $exit.Add_Click({ $icon.Dispose(); [System.Windows.Forms.Application]::Exit() })
$icon.ContextMenuStrip = $menu
$icon.Add_DoubleClick({ Start-Process $url })
[System.Windows.Forms.Application]::Run()
