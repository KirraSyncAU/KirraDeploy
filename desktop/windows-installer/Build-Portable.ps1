# KirraDeploy PORTABLE zip builder. No install/admin/registry, data beside folder. Windows ISO never bundled.
# Concept/founder/project management: Rasel Mahmud. Developers: Ashi, Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
param([string]$Version="")
$ErrorActionPreference="Stop"
$Here=Split-Path $PSCommandPath -Parent; $Root=(Resolve-Path (Join-Path $Here "..\..")).Path
if(-not $Version){$Version=(Get-Content (Join-Path $Root "VERSION") -Raw).Trim()}
$Downloads=Join-Path $Root "downloads"; New-Item -ItemType Directory -Force $Downloads|Out-Null
$FolderName="KirraDeploy-Portable-$Version"; $StageRoot=Join-Path $env:TEMP "kirradeploy-portable-stage"; $Stage=Join-Path $StageRoot $FolderName
if(Test-Path $StageRoot){Remove-Item $StageRoot -Recurse -Force}
New-Item -ItemType Directory -Force (Join-Path $Stage "assets"),(Join-Path $Stage "data"),(Join-Path $Stage "config"),(Join-Path $Stage "tools")|Out-Null
foreach($f in @("app.py","account_recovery.py","oem.py","preinstall.py","debloat.py","customize.py","kirra_sources.py","postinstall.py","preinstall_images.py","preinstall_essential8.py","preinstall_kirrasecure.py","preinstall_kirraapps.py","preinstall_drivers.py","VERSION","LICENSE")){Copy-Item (Join-Path $Root $f) $Stage}
Copy-Item (Join-Path $Root "assets\icon.png") (Join-Path $Stage "assets")
Copy-Item (Join-Path $Root "desktop\windows\KirraDeploy-Tray.ps1") $Stage
Copy-Item (Join-Path $Root "desktop\windows-oembuilder\Get-Tools.ps1") $Stage
Copy-Item (Join-Path $Here "kirradeploy.ico") $Stage
Copy-Item (Join-Path $Here "portable\Start-KirraDeploy.cmd") $Stage
Copy-Item (Join-Path $Here "portable\README.txt") $Stage
Set-Content (Join-Path $Stage "portable.flag") "portable: no login, local-only 127.0.0.1, config/data beside folder (optional lock in Settings)"
if(Get-ChildItem $Stage -Recurse -Filter *.iso){throw "Portable audit: ISO must never be bundled"}
$sums=Get-ChildItem $Stage -Recurse -File|ForEach-Object{"$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.FullName.Substring($Stage.Length+1).Replace('\','/'))"}
Set-Content (Join-Path $Stage "SHA256SUMS.txt") $sums
$Zip=Join-Path $Downloads "$FolderName.zip"; if(Test-Path $Zip){Remove-Item $Zip -Force}
Compress-Archive -Path $Stage -DestinationPath $Zip -CompressionLevel Optimal
$Hash=(Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
Set-Content "$Zip.sha256" "$Hash  $FolderName.zip"; Remove-Item $StageRoot -Recurse -Force
Write-Host "PORTABLE OK: $Zip"; Write-Host "sha256: $Hash"
