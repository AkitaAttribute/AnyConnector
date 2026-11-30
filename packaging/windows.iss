[Setup]
AppId=AnyConnector
AppName=AnyConnector
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\AnyConnector
PrivilegesRequired=lowest
OutputDir=..\packages
OutputBaseFilename=AnyConnector-windows-x64-setup
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\AnyConnector.exe
[Files]
Source: "..\dist\AnyConnector.exe"; DestDir: "{app}"; Flags: ignoreversion
