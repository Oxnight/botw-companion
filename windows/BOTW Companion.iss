#define MyAppName "BOTW Companion"
#define MyAppExeName "BOTW Companion.exe"
#define MyAppVersion GetEnv("BOTW_APP_VERSION")
#define MyAppNumericVersion GetEnv("BOTW_APP_NUMERIC_VERSION")

#if MyAppVersion == ""
  #error MyAppVersion must be provided by the build script
#endif
#if MyAppNumericVersion == ""
  #error MyAppNumericVersion must be provided by the build script
#endif
#if Ver < EncodeVer(6, 7, 0)
  #error Inno Setup 6.7 or later is required for the wizard artwork
#endif

[Setup]
AppId={{CE150634-F42B-4815-BE57-F0729FC71365}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=BOTW Companion contributors
DefaultDirName={localappdata}\Programs\BOTW Companion
DefaultGroupName=BOTW Companion
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=BOTW_Companion_{#MyAppVersion}_Setup
SetupIconFile=BOTW Companion.ico
LicenseFile=..\LICENSE
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
Compression=lzma2
SolidCompression=yes
; Artwork rendered by tools/build_installer_art.cjs, one file per display scale.
; Buttons and fields deliberately keep the built-in dark style.
WizardStyle=modern dark windows11 hidebevels
WizardBackColor=#0b1115
WizardBackImageFile=installer\wizard-back-*.png
WizardImageFile=installer\wizard-side-*.png
WizardSmallImageFile=installer\wizard-small-*.png
DisableWelcomePage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes
UsePreviousTasks=yes
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
VersionInfoDescription=BOTW Companion Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[LangOptions]
; Headings of the Welcome and Finished pages, for every language.
WelcomeFontName=Georgia

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "..\dist\BOTW Companion\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\BOTW Companion"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\BOTW Companion"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent; Check: not IsAssistedUpdate

[Code]
function IsAssistedUpdate: Boolean;
begin
  Result := ExpandConstant('{param:ASSISTEDUPDATE|0}') = '1';
end;

// Gold headings of the application, drawn instead of the style colour.
procedure UseGoldHeading(Heading: TNewStaticText);
begin
  Heading.StyleElements := Heading.StyleElements - [seFont];
  Heading.Font.Color := StrToColor('#d5b765');
end;

procedure InitializeWizard;
begin
  WizardForm.PageNameLabel.Font.Name := 'Georgia';
  // High contrast and /NOSTYLE keep light system colours: leave them alone.
  if IsDarkInstallMode then
  begin
    UseGoldHeading(WizardForm.PageNameLabel);
    UseGoldHeading(WizardForm.WelcomeLabel1);
    UseGoldHeading(WizardForm.FinishedHeadingLabel);
  end;
end;

// Updates started from the application keep their previous page sequence.
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpWelcome) and IsAssistedUpdate;
end;
