#define AppName "大肥鱼"
#define AppVersion "0.7.2"
#define AppExeName "大肥鱼.exe"

[Setup]
AppId={{B7C4A10F-1D7F-4F04-8C1A-4BDA9D6E2B03}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoProductName={#AppName}
DefaultDirName={localappdata}\大肥鱼
DefaultGroupName={#AppName}
UsePreviousGroup=no
OutputDir=release
OutputBaseFilename=大肥鱼-安装包-v{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=web\dafeiyu.ico
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExeName}
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "dist\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "UPSTREAM.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "docs\*.md"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: files; Name: "{app}\WhaleTalk-Dual.exe"
Type: files; Name: "{userdesktop}\WhaleTalk Dual.lnk"
Type: files; Name: "{userprograms}\WhaleTalk Dual\WhaleTalk Dual.lnk"

[Icons]
Name: "{group}\大肥鱼"; Filename: "{app}\{#AppExeName}"
Name: "{userdesktop}\大肥鱼"; Filename: "{app}\{#AppExeName}"

[Run]
Filename: "{app}\{#AppExeName}"; Description: "启动 大肥鱼"; Flags: nowait postinstall skipifsilent
