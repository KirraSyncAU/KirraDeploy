; Inno Setup - KirraOEMBuilder EXE (user download; BuildKit is for Rasel only)
#define MyAppName "KirraOEMBuilder"
#define MyAppVersion "0.5.9"
#define MyAppPublisher "KirraSyncAU"
[Setup]
AppId={{8D5F3B02-4E7C-4A19-A6C2-3B5D8E91F04A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/KirraSyncAU/KirraDeploy
DefaultDirName={autopf}\KirraOEMBuilder
DefaultGroupName=KirraOEMBuilder
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\downloads
OutputBaseFilename=KirraOEMBuilder-Setup-{#MyAppVersion}
SetupIconFile=kirradeploy.ico
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\kirradeploy.ico
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
[Files]
Source: "..\..\app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\account_recovery.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\oem.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\debloat.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\customize.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\kirra_sources.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\postinstall.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_images.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_essential8.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_kirrasecure.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_kirraapps.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\preinstall_drivers.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "KirraOEMBuilder.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "Get-Tools.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "README-PORTABLE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "KirraOEMBuilder-Tray.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "kirradeploy.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\assets\icon.png"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "..\..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
[Dirs]
Name: "{commonappdata}\KirraOEMBuilder"; Permissions: users-modify
[Icons]
Name: "{group}\KirraOEMBuilder"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraOEMBuilder-Tray.ps1"""; IconFilename: "{app}\kirradeploy.ico"
Name: "{commonstartup}\KirraOEMBuilder Tray"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraOEMBuilder-Tray.ps1"""; IconFilename: "{app}\kirradeploy.ico"
[Registry]
Root: HKLM; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "KirraOEMBuilder"; ValueData: "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraOEMBuilder-Tray.ps1"""; Flags: uninsdeletevalue
[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\KirraOEMBuilder-Tray.ps1"""; Description: "Start KirraOEMBuilder tray icon"; Flags: postinstall nowait skipifsilent runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{commonappdata}\KirraOEMBuilder"; Check: DeleteData
[Code]
var DeleteDataAsked: Boolean; DeleteDataAnswer: Boolean;
function DeleteData: Boolean;
begin
  if not IsUninstaller then Result := False
  else if DeleteDataAsked then Result := DeleteDataAnswer
  else begin DeleteDataAsked := True;
    DeleteDataAnswer := MsgBox('Delete KirraOEMBuilder settings/data as well?' + #13#10 + 'Yes = complete removal. No = keep for reinstall/upgrade.', mbConfirmation, MB_YESNO) = IDYES;
    Result := DeleteDataAnswer; end;
end;
