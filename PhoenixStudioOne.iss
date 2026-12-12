; Phoenix Studio One · Windows 安装包（Inno Setup 6）
; 基于「大肥鱼直播室」(MIT, Copyright (c) 2026 git源宝) 二次开发，保留原版权声明。
; Installer UI languages: 简体中文 / 繁體中文 / English / 日本語 / 한국어

#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#ifndef OutBase
  #define OutBase "Phoenix-Studio-One-" + AppVersion + "-Setup-x64"
#endif
#ifndef DistDir
  #define DistDir "dist\Phoenix Studio One"
#endif
#define AppName "Phoenix Studio One"
#define AppPublisher "Phoenix Studio"
#define AppExeName "Phoenix Studio One.exe"

[Setup]
AppId={{8E31C6B4-2A47-4F1B-9F52-6F3D8C0A2027}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoProductName={#AppName}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription=Phoenix Studio One 凤凰女神虚拟主播直播室
DefaultDirName={localappdata}\Phoenix Studio One
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UsePreviousGroup=no
OutputDir=release
OutputBaseFilename={#OutBase}
SetupIconFile=web\phoenix.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LanguageDetectionMethod=none
LicenseFile=LICENSE

[Languages]
; Rewritten per build by build-multi.ps1: the build language is listed first, so it is preselected.
#include "tools\build-lang.iss"

[CustomMessages]
zhcn.CreateDesktopIcon=创建桌面快捷方式
zhcn.AdditionalIcons=附加快捷方式：
zhcn.LaunchApp=启动 Phoenix Studio One
zhcn.GuideName=使用说明
zhcn.UninstallName=卸载 Phoenix Studio One
zhtw.CreateDesktopIcon=建立桌面捷徑
zhtw.AdditionalIcons=附加捷徑：
zhtw.LaunchApp=啟動 Phoenix Studio One
zhtw.GuideName=使用說明
zhtw.UninstallName=卸載 Phoenix Studio One
en.CreateDesktopIcon=Create a desktop shortcut
en.AdditionalIcons=Additional shortcuts:
en.LaunchApp=Launch Phoenix Studio One
en.GuideName=User guide
en.UninstallName=Uninstall Phoenix Studio One
ja.CreateDesktopIcon=デスクトップにショートカットを作成
ja.AdditionalIcons=追加のショートカット：
ja.LaunchApp=Phoenix Studio One を起動
ja.GuideName=使い方
ja.UninstallName=Phoenix Studio One をアンインストール
ko.CreateDesktopIcon=바탕 화면 바로 가기 만들기
ko.AdditionalIcons=추가 바로 가기:
ko.LaunchApp=Phoenix Studio One 실행
ko.GuideName=사용 안내
ko.UninstallName=Phoenix Studio One 제거

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "docs\portable-readme.md"; DestDir: "{app}\docs"; DestName: "使用说明.md"; Flags: ignoreversion
Source: "UPSTREAM.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:GuideName}"; Filename: "{app}\docs\使用说明.md"
Name: "{group}\{cm:UninstallName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\logs"
