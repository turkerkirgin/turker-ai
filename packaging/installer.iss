; Inno Setup recipe: iscc /DAppVersion=1.0.0 packaging\installer.iss
; Installs for the current user, so no administrator password is needed.
[Setup]
AppId={{6E0D6B1C-5C0B-4F0E-9B0E-7A1D3C2F8E41}
AppName=Türker AI
AppVersion={#AppVersion}
AppPublisher=Türker AI contributors
AppPublisherURL=https://github.com/turkerkirgin/turker-ai
DefaultDirName={localappdata}\Programs\TurkerAI
DefaultGroupName=Türker AI
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=TurkerAI-{#AppVersion}-windows-x64-setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\TurkerAI.exe
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[CustomMessages]
en.RemoveData=Also delete your chats, settings and downloaded models?
tr.RemoveData=Sohbetlerin, ayarların ve indirdiğin modeller de silinsin mi?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\TurkerAI\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Türker AI"; Filename: "{app}\TurkerAI.exe"
Name: "{autodesktop}\Türker AI"; Filename: "{app}\TurkerAI.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\TurkerAI.exe"; Description: "{cm:LaunchProgram,Türker AI}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and not UninstallSilent then
    if MsgBox(CustomMessage('RemoveData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{localappdata}\TurkerAI'), True, True, True);
end;
