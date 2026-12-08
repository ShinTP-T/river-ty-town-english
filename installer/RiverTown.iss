; River-ty Town (English): Inno Setup 6 script. Design: docs/DESIGN.md.
; Built by tools/release.py:  ISCC /DAPPVER=1.0.0 /DPAYLOAD=<dir with rtsetup.exe, patch.json, payload.csv> /O<outdir> RiverTown.iss
; The player's own disc image (or disc/folder) is read by rtsetup.exe, which stages the patched game in {tmp}\stage;
; Inno then installs that folder (Flags: external), so the uninstaller knows every file. USR\ (saves) is kept on uninstall.
#ifndef APPVER
  #define APPVER "1.0.0"
#endif
#ifndef PAYLOAD
  #define PAYLOAD "..\dist"
#endif

[Setup]
AppId={{144FB958-15A9-4FB5-8ACB-9F35CE654F4D}
AppName=River-ty Town (English)
AppVersion={#APPVER}
AppVerName=River-ty Town (English) {#APPVER}
AppPublisher=River-ty Town English Edition
AppComments=Unofficial English translation. Needs your own River-ty Town disc or disc image.
VersionInfoVersion={#APPVER}
VersionInfoProductName=River-ty Town (English)
VersionInfoDescription=River-ty Town (English) Setup
DefaultDirName={autopf}\River-ty Town English
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
MinVersion=10.0
WizardStyle=modern
UninstallDisplayIcon={app}\River.exe
UninstallDisplayName=River-ty Town (English)
ExtraDiskSpaceRequired=160000000
Compression=lzma2/ultra64
SolidCompression=yes
ShowLanguageDialog=no
OutputBaseFilename=RiverTyTown-English-Setup-{#APPVER}
SetupLogging=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel2=This installs the English edition of River-ty Town.%n%nYou need the original Japanese game: the CD, or a disc image of it. Your CD or image is not changed.%n%nFor music, install from a disc image that includes the CD audio tracks (.img/.ccd or .bin/.cue). The CD itself, an .iso file or a copied folder installs fine, but without music.%n%nThis is an unofficial fan project, not made or endorsed by Artdink or the Japanese government.

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "{#PAYLOAD}\rtsetup.exe"; Flags: dontcopy
Source: "{#PAYLOAD}\patch.json"; Flags: dontcopy
Source: "{#PAYLOAD}\payload.csv"; Flags: dontcopy
Source: "{tmp}\stage\*"; DestDir: "{app}"; Flags: external recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\River-ty Town (English)"; Filename: "{app}\River.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\River-ty Town (English)"; Filename: "{app}\River.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\River.exe"; WorkingDir: "{app}"; Description: "Play River-ty Town now"; Flags: nowait postinstall skipifsilent

[Code]
var
  SourcePage: TWizardPage;
  SourceEdit: TNewEdit;
  Progress: TOutputProgressWizardPage;
  CheckPage: TOutputProgressWizardPage;
  StageError, Notes: String;

function Quote(const S: String): String;
begin
  { A trailing backslash (a drive root such as D:\) would escape the closing quote: double it. }
  if (Length(S) > 0) and (S[Length(S)] = '\') then
    Result := '"' + S + '\"'
  else
    Result := '"' + S + '"';
end;

{ The game is an ANSI program with a 128-byte file-name limit (OpenFile): its folder must be short, use only
  characters of the PC's code page, and (for the help's file:/// link) contain no # or %. '' = OK, else the reason. }
function BadAppDir(const Dir: String): String;
begin
  Result := '';
  if Length(AnsiString(Dir)) > 100 then
    Result := 'This folder path is too long for the 1997 game (' + IntToStr(Length(AnsiString(Dir))) + ' characters; at most 100). Choose a shorter one, for example C:\Games\River-ty Town English.'
  else if String(AnsiString(Dir)) <> Dir then
    Result := 'This folder path contains characters the 1997 game can''t read (they may come from your Windows user name). Choose a folder with a plain name, for example C:\Games\River-ty Town English.'
  else if (Pos('#', Dir) > 0) or (Pos('%', Dir) > 0) then
    Result := 'This folder path contains # or %, which would break the help link. Choose another folder, for example C:\Games\River-ty Town English.';
end;

procedure BrowseFile(Sender: TObject);
var
  F: String;
begin
  F := SourceEdit.Text;
  if GetOpenFileName('Choose the River-ty Town disc image', F, '',
    'Disc images (*.img;*.bin;*.cue;*.iso;*.ccd;*.mds;*.mdf;*.nrg)|*.img;*.bin;*.cue;*.iso;*.ccd;*.mds;*.mdf;*.nrg|All files (*.*)|*.*', 'img') then
    SourceEdit.Text := F;
end;

procedure BrowseFolder(Sender: TObject);
var
  D: String;
begin
  D := SourceEdit.Text;
  if BrowseForFolder('Choose the disc drive, or a folder with a copy of the disc''s files:', D, False) then
    SourceEdit.Text := D;
end;

procedure InitializeWizard;
var
  L: TNewStaticText;
  B1, B2: TNewButton;
begin
  ExtractTemporaryFile('rtsetup.exe');
  ExtractTemporaryFile('patch.json');
  ExtractTemporaryFile('payload.csv');
  SourcePage := CreateCustomPage(wpWelcome, 'Your River-ty Town disc',
    'Where should Setup read the original game from?');
  L := TNewStaticText.Create(SourcePage);
  L.Parent := SourcePage.Surface;
  L.WordWrap := True;
  L.Width := SourcePage.SurfaceWidth;
  L.Caption := 'Choose your disc image file, your CD drive, or a folder with a copy of the CD''s files. ' +
    'For music, choose an .img/.ccd or .bin/.cue image file (no need to mount it).';
  SourceEdit := TNewEdit.Create(SourcePage);
  SourceEdit.Parent := SourcePage.Surface;
  SourceEdit.Top := L.Top + L.Height + ScaleY(12);
  SourceEdit.Width := SourcePage.SurfaceWidth;
  SourceEdit.Text := ExpandConstant('{param:SOURCE|}');
  B1 := TNewButton.Create(SourcePage);
  B1.Parent := SourcePage.Surface;
  B1.Top := SourceEdit.Top + SourceEdit.Height + ScaleY(8);
  B1.Width := ScaleX(160);
  B1.Height := ScaleY(25);
  B1.Caption := 'Disc &image file...';
  B1.OnClick := @BrowseFile;
  B2 := TNewButton.Create(SourcePage);
  B2.Parent := SourcePage.Surface;
  B2.Top := B1.Top;
  B2.Left := B1.Left + B1.Width + ScaleX(8);
  B2.Width := ScaleX(160);
  B2.Height := ScaleY(25);
  B2.Caption := 'Disc &drive or folder...';
  B2.OnClick := @BrowseFolder;
  Progress := CreateOutputProgressPage('Installing River-ty Town (English)', 'Reading and translating the game from your disc.');
  CheckPage := CreateOutputProgressPage('Checking your disc', 'Setup is making sure this is the original River-ty Town disc. This can take a minute from a CD.');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Code: Integer;
  Res: TExecOutput;
  Line: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    Line := BadAppDir(WizardDirValue);
    if Line <> '' then
    begin
      MsgBox(Line, mbError, MB_OK);
      Result := False;
    end;
    Exit;
  end;
  if CurPageID <> SourcePage.ID then Exit;
  if Trim(SourceEdit.Text) = '' then
  begin
    MsgBox('Choose your River-ty Town disc image, disc drive or folder first.', mbError, MB_OK);
    Result := False;
    Exit;
  end;
  Line := '';
  CheckPage.SetText('Checking the game files...', '');
  CheckPage.Show;
  try
  if ExecAndCaptureOutput(ExpandConstant('{tmp}\rtsetup.exe'), 'probe ' + Quote(Trim(SourceEdit.Text)) + ' ' + Quote(ExpandConstant('{tmp}\patch.json')) + ' ' + Quote(ExpandConstant('{tmp}\payload.csv')),
                          '', SW_HIDE, ewWaitUntilTerminated, Code, Res) and (GetArrayLength(Res.StdOut) > 0) then
    Line := Res.StdOut[0];
  finally
    CheckPage.Hide;
  end;
  Log('probe: ' + Line);
  if Copy(Line, 1, 3) <> 'OK ' then
  begin
    if Copy(Line, 1, 6) = 'ERROR ' then Line := Copy(Line, 7, Length(Line))
    else Line := 'Setup''s helper program didn''t run (code ' + IntToStr(Code) + '). Your security software may have blocked it. Allow it there, then run Setup again.';
    MsgBox(Line, mbError, MB_OK);
    Result := False;
  end;
end;

procedure StageLog(const S: String; const Error, FirstLine: Boolean);
begin
  Log('stage: ' + S);
  if Copy(S, 1, 5) = 'STEP ' then Progress.SetText(Copy(S, 6, Length(S)), '')
  else if Copy(S, 1, 9) = 'PROGRESS ' then Progress.SetProgress(StrToIntDef(Copy(S, 10, Length(S)), 0), 100)
  else if Copy(S, 1, 5) = 'NOTE ' then Notes := Notes + Copy(S, 6, Length(S)) + #13#10#13#10
  else if Copy(S, 1, 6) = 'ERROR ' then StageError := Copy(S, 7, Length(S));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Src: String;
begin
  Result := '';
  StageError := '';
  Notes := '';
  Src := Trim(SourceEdit.Text);
  if Src = '' then
  begin
    Result := 'No disc image, drive or folder was given. Run Setup again and choose one.';
    Exit;
  end;
  Result := BadAppDir(ExpandConstant('{app}'));
  if Result <> '' then Exit;
  DelTree(ExpandConstant('{tmp}\stage'), True, True, True);
  Progress.SetProgress(0, 100);
  Progress.Show;
  try
    if not ExecAndLogOutput(ExpandConstant('{tmp}\rtsetup.exe'),
        'stage ' + Quote(Src) + ' ' + Quote(ExpandConstant('{tmp}\patch.json')) + ' ' + Quote(ExpandConstant('{tmp}\payload.csv')) + ' ' + Quote(ExpandConstant('{tmp}\stage')),
        ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, Code, @StageLog) then
      Result := 'Setup''s helper program didn''t run (' + SysErrorMessage(Code) + '). Your security software may have blocked it. Allow it there, then run Setup again.'
    else if (Code <> 0) or (StageError <> '') then
    begin
      Result := StageError;
      if Result = '' then Result := 'Setup stopped unexpectedly (code ' + IntToStr(Code) + ').';
    end;
  finally
    Progress.Hide;
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
  begin
    WizardForm.FinishedLabel.Caption := 'River-ty Town (English) is installed. Start it from the Start menu.' + #13#10#13#10 + Notes +
      'Your saved towns go in the USR folder inside the game folder. Uninstalling removes the game''s files but keeps your saved towns.';
    WizardForm.FinishedLabel.AdjustHeight;
  end;
end;
