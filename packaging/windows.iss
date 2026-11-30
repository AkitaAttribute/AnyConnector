#ifndef AppVersion
#define AppVersion "0.2.0"
#endif
[Setup]
AppId=AnyConnector
AppName=AnyConnector
AppVersion={#AppVersion}
DefaultDirName={autopf}\AnyConnector
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
OutputDir=..\packages
OutputBaseFilename=AnyConnector-windows-x64-setup
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\AnyConnector.exe
[Files]
Source: "..\dist\AnyConnector.exe"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
Root: HKA; Subkey: "Software\AnyConnector"; ValueType: string; ValueName: "InstallLocation"; ValueData: "{app}"; Flags: uninsdeletekey
