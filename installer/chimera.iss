; ============================================================================
;  Chimera — instalador (Inno Setup 6)
;
;  Empaqueta dist\Chimera (los tres .exe y su _internal) en
;  dist\installer\ChimeraSetup-<version>.exe.
;
;  - Por usuario, sin permisos de administrador: el launcher se actualiza solo
;    y no puede pedir UAC cada vez.
;  - AppId fijo: cada versión nueva se instala encima de la anterior.
;  - En silencio (/VERYSILENT, lo usa el actualizador) vuelve a abrir el
;    launcher al terminar.
;  - `ch`, `ch-code` y `ch-an` en Win+R y en la terminal, y «Abrir con Chimera
;    CODE» / «Analizar con Chimera» en el clic derecho del Explorador (en
;    Windows 11, dentro de «Mostrar más opciones»).
;
;  Compilar:  commands\build_installer.bat   (pasa /DMyAppVersion=x.y.z)
; ============================================================================

#define MyAppName "Chimera"
#define MyAppPublisher "Losif24"
#define MyAppURL "https://github.com/Losif24/chimera-releases"
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

[Setup]
AppId={{1DDC44E4-1196-4A41-A303-B960042C1F7F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\Chimera.exe
UninstallDisplayName={#MyAppName} {#MyAppVersion}
SourceDir=..
OutputDir=dist\installer
OutputBaseFilename=ChimeraSetup-{#MyAppVersion}
SetupIconFile=icon\Chimera.ico
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
; La carpeta entra en el PATH del usuario: avisa a Windows del cambio.
ChangesEnvironment=yes
ChangesAssociations=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear accesos directos en el escritorio"; GroupDescription: "Accesos directos:"
Name: "comandos"; Description: "Comandos ch, ch-code y ch-an (Win+R y terminal)"; GroupDescription: "Integración con Windows:"
Name: "menucontextual"; Description: "«Abrir con Chimera CODE» y «Analizar con Chimera» en el clic derecho"; GroupDescription: "Integración con Windows:"

[InstallDelete]
; Una actualización no deja restos de la versión anterior (DLLs o QML que ya
; no existen): _internal se reemplaza entero.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Chimera\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Copias con otro nombre (3 MB cada una, comparten _internal): el nombre del
; .exe decide la ventana. Así `ch-code .` funciona en cualquier terminal.
Source: "dist\Chimera\Chimera.exe"; DestDir: "{app}"; DestName: "ch.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraCode.exe"; DestDir: "{app}"; DestName: "ch-code.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraAnalisis.exe"; DestDir: "{app}"; DestName: "ch-an.exe"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Chimera"; Filename: "{app}\Chimera.exe"; AppUserModelID: "Losif24.Chimera.Launcher"
Name: "{autoprograms}\Chimera CODE"; Filename: "{app}\ChimeraCode.exe"; AppUserModelID: "Losif24.Chimera.Code"
Name: "{autoprograms}\Chimera ANÁLISIS"; Filename: "{app}\ChimeraAnalisis.exe"; AppUserModelID: "Losif24.Chimera.Analysis"
Name: "{autodesktop}\Chimera"; Filename: "{app}\Chimera.exe"; AppUserModelID: "Losif24.Chimera.Launcher"; Tasks: desktopicon

[Registry]
; Win+R busca aquí antes que en el PATH (y no hace falta reiniciar sesión).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-code.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-code.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-code.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-an.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-an.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-an.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos

; Clic derecho sobre una carpeta, sobre el fondo de una carpeta y sobre un archivo.
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraCode"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera CODE"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraCode"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraCode.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraCode\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraCode.exe"" ""%V"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraCode"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera CODE"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraCode"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraCode.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraCode\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraCode.exe"" ""%V"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\*\shell\ChimeraCode"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera CODE"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\*\shell\ChimeraCode"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraCode.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\*\shell\ChimeraCode\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraCode.exe"" ""%1"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraAnalisis"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Analizar con Chimera"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraAnalisis"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraAnalisis.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraAnalisis\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraAnalisis.exe"" ""%V"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraAnalisis"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Analizar con Chimera"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraAnalisis"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraAnalisis.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraAnalisis\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraAnalisis.exe"" ""%V"""; Tasks: menucontextual

[Run]
Filename: "{app}\Chimera.exe"; Description: "Abrir Chimera"; Flags: nowait postinstall skipifsilent
; Tras una actualización silenciosa (la del launcher), se vuelve a abrir solo.
Filename: "{app}\Chimera.exe"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Code]
// La carpeta de Chimera en el PATH del usuario (para `ch-code .` en la
// terminal); se quita al desinstalar o si se desmarca la tarea.
const
  ClaveEntorno = 'Environment';

function ConCarpeta(const Ruta, Carpeta: string): Boolean;
begin
  Result := Pos(';' + Uppercase(Carpeta) + ';', ';' + Uppercase(Ruta) + ';') > 0;
end;

procedure PonerEnPath(const Carpeta: string);
var
  Ruta: string;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, ClaveEntorno, 'Path', Ruta) then
    Ruta := '';
  if ConCarpeta(Ruta, Carpeta) then
    exit;
  if (Ruta <> '') and (Copy(Ruta, Length(Ruta), 1) <> ';') then
    Ruta := Ruta + ';';
  RegWriteExpandStringValue(HKEY_CURRENT_USER, ClaveEntorno, 'Path', Ruta + Carpeta);
end;

procedure QuitarDePath(const Carpeta: string);
var
  Ruta: string;
  P: Integer;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, ClaveEntorno, 'Path', Ruta) then
    exit;
  Ruta := ';' + Ruta + ';';
  P := Pos(';' + Uppercase(Carpeta) + ';', Uppercase(Ruta));
  if P = 0 then
    exit;
  Delete(Ruta, P, Length(Carpeta) + 1);
  Ruta := Copy(Ruta, 2, Length(Ruta) - 2);
  RegWriteExpandStringValue(HKEY_CURRENT_USER, ClaveEntorno, 'Path', Ruta);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    if WizardIsTaskSelected('comandos') then
      PonerEnPath(ExpandConstant('{app}'))
    else
      QuitarDePath(ExpandConstant('{app}'));
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    QuitarDePath(ExpandConstant('{app}'));
end;
