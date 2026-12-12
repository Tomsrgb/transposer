[Setup]
AppId={{4763CBAF-40F8-45AA-B7C3-3FD1D02C62D4}
AppName=Score Transposer
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Score Transposer
DefaultGroupName=Score Transposer
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\ScoreTransposer.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.17763
OutputBaseFilename=ScoreTransposerSetup
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Files]
Source: "..\..\dist\ScoreTransposer.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Score Transposer"; Filename: "{app}\ScoreTransposer.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\ScoreTransposer.exe"; Description: "{cm:LaunchProgram,Score Transposer}"; Flags: nowait postinstall skipifsilent
