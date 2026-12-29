; Inno Setup: the Windows installer of MCOS Launcher (built by build.ps1 in CI).
; Installs for the person who runs it, so Windows doesn't ask for an administrator.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

#ifdef Arm64
  #define Arch "arm64"
  #define Suffix "-windows-arm64-setup"
#else
  #define Arch "x64compatible"
  #define Suffix "-windows-setup"
#endif

[Setup]
AppId={{BA0FD2D8-D9AA-59B3-958C-6320BFC24EF2}
AppName=MCOS Launcher
AppVersion={#AppVersion}
AppPublisher=MC OS
AppPublisherURL=https://github.com/MCOperatingSystem/MC-launcher
DefaultDirName={autopf}\MCOS Launcher
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=..\..\out
OutputBaseFilename=mcos-launcher-{#AppVersion}{#Suffix}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed={#Arch}
ArchitecturesInstallIn64BitMode={#Arch}
PrivilegesRequired=lowest
WizardStyle=modern
UninstallDisplayName=MCOS Launcher
CloseApplications=force
RestartApplications=no
#ifdef Sign
SignTool=mcos
#endif

[Tasks]
Name: "desktopicon"; Description: "Put MCOS Launcher on the desktop"; Flags: unchecked

[InstallDelete]
; an update must not leave the older version's files behind
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\dist\MCOS Launcher\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\MCOS Launcher"; Filename: "{app}\MCOS Launcher.exe"
Name: "{autodesktop}\MCOS Launcher"; Filename: "{app}\MCOS Launcher.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MCOS Launcher.exe"; Description: "Open MCOS Launcher"; Flags: nowait postinstall skipifsilent
