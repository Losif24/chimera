; ============================================================================
;  Chimera — instalador (Inno Setup 6)
;
;  Empaqueta dist\Chimera (un .exe por app y su carpeta runtime, el Python
;  oficial con Chimera dentro) en dist\installer\ChimeraSetup-<version>.exe.
;
;  - Por usuario, sin permisos de administrador: el launcher se actualiza solo
;    y no puede pedir UAC cada vez.
;  - AppId fijo: cada versión nueva se instala encima de la anterior.
;  - En silencio (/VERYSILENT, lo usa el actualizador) vuelve a abrir el
;    launcher al terminar.
;  - `ch`, `ch-code`, `ch-an`, `ch-db`, `ch-r` y `ch-t` en Win+R y en la terminal, y «Abrir
;    con Chimera CODE» / «Analizar con Chimera» / «Abrir con Chimera DB» / «Abrir con
;    Chimera R» en el clic derecho del Explorador (en Windows 11, dentro de «Mostrar
;    más opciones»).
;  - Dos instaladores: el completo (ChimeraSetup) lleva R en {app}\r, preparado por
;    packaging\r_runtime.py; el ligero (ChimeraUpdate, /DConR=0) no lo trae ni lo
;    toca, y es el que baja el actualizador mientras R no cambie (ver ui\updater.py).
;  - Las apps salen de `apps.py`; `pruebas/test_apps.py` comprueba que cada una
;    tenga aquí su copia con alias, su acceso en Inicio y su entrada de Win+R.
;
;  Compilar:  commands\build_installer.bat   (pasa /DMyAppVersion=x.y.z; publicar.py
;             compila las dos, la ligera con /DConR=0)
; ============================================================================

#define MyAppName "Chimera"
#define MyAppPublisher "Losif24"
#define MyAppURL "https://github.com/Losif24/chimera-releases"
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
; "1" = con R (el completo); "0" = la actualización ligera, que deja el R que haya.
; Entre comillas: lo que llega con /D es texto, y un "0" a secas contaría como verdadero.
#ifndef ConR
  #define ConR "1"
#endif
; El runtime de R de este build (lo escribe packaging\r_runtime.py). La ligera lo lleva en su
; nombre: el actualizador sólo la elige si el instalado es este mismo (ver ui\updater.py).
#define RuntimeR ReadIni(SourcePath + "..\build\r_runtime\runtime.ini", "runtime", "id", "0")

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
#if ConR == "1"
OutputBaseFilename=ChimeraSetup-{#MyAppVersion}
#else
OutputBaseFilename=ChimeraUpdate-{#MyAppVersion}_R-{#RuntimeR}
#endif
SetupIconFile=icon\Chimera.ico
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
; Dos instaladores a la vez se borraban `_internal` el uno al otro (17/10): el segundo no arranca.
SetupMutex=ChimeraSetup
; La carpeta entra en el PATH del usuario: avisa a Windows del cambio.
ChangesEnvironment=yes
ChangesAssociations=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear accesos directos en el escritorio"; GroupDescription: "Accesos directos:"
Name: "comandos"; Description: "Comandos ch, ch-code, ch-an, ch-db, ch-r y ch-t (Win+R y terminal)"; GroupDescription: "Integración con Windows:"
Name: "menucontextual"; Description: "«Abrir con Chimera CODE», «Analizar con Chimera», «Abrir con Chimera DB», «Abrir con Chimera R» y «Abrir Chimera Terminal aquí» en el clic derecho"; GroupDescription: "Integración con Windows:"

[InstallDelete]
; Una actualización no deja restos de la versión anterior (DLLs o QML que ya
; no existen): runtime se reemplaza entero.
Type: filesandordirs; Name: "{app}\runtime"
; Y el _internal de las versiones viejas (las de PyInstaller): ya no se usa.
Type: filesandordirs; Name: "{app}\_internal"
; Y los .exe: sin ellos, abrir Chimera mientras se copia _internal da «no encuentro el
; programa» y no un error de Python con la carpeta a medias. Vuelven al final.
Type: files; Name: "{app}\Chimera.exe"
Type: files; Name: "{app}\ChimeraCode.exe"
Type: files; Name: "{app}\ChimeraAnalisis.exe"
Type: files; Name: "{app}\ChimeraDB.exe"
Type: files; Name: "{app}\ChimeraR.exe"
Type: files; Name: "{app}\ChimeraTerminal.exe"
Type: files; Name: "{app}\ch.exe"
Type: files; Name: "{app}\ch-code.exe"
Type: files; Name: "{app}\ch-an.exe"
Type: files; Name: "{app}\ch-db.exe"
Type: files; Name: "{app}\ch-r.exe"
Type: files; Name: "{app}\ch-t.exe"
#if ConR == "1"
; El R nuevo entero: sin restos del anterior (paquetes de otra versión no cargan).
Type: filesandordirs; Name: "{app}\r"
#endif

[Files]
; Los .exe van después del runtime (los instala el final de esta sección).
Source: "dist\Chimera\*"; DestDir: "{app}"; Excludes: "\Chimera.exe,\ChimeraCode.exe,\ChimeraAnalisis.exe,\ChimeraDB.exe,\ChimeraR.exe,\ChimeraTerminal.exe"; Flags: ignoreversion recursesubdirs createallsubdirs
#if ConR == "1"
; R para Chimera R, fuera de _internal: la actualización ligera no lo borra ni lo trae.
Source: "build\r_runtime\R\*"; DestDir: "{app}\r"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif
Source: "dist\Chimera\ChimeraCode.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraAnalisis.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraDB.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraR.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraTerminal.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Chimera\Chimera.exe"; DestDir: "{app}"; Flags: ignoreversion
; Copias con otro nombre (el lanzador pesa poco y comparten runtime): el nombre
; del .exe decide la ventana. Así `ch-code .` funciona en cualquier terminal.
Source: "dist\Chimera\Chimera.exe"; DestDir: "{app}"; DestName: "ch.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraCode.exe"; DestDir: "{app}"; DestName: "ch-code.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraAnalisis.exe"; DestDir: "{app}"; DestName: "ch-an.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraDB.exe"; DestDir: "{app}"; DestName: "ch-db.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraR.exe"; DestDir: "{app}"; DestName: "ch-r.exe"; Flags: ignoreversion
Source: "dist\Chimera\ChimeraTerminal.exe"; DestDir: "{app}"; DestName: "ch-t.exe"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Chimera"; Filename: "{app}\Chimera.exe"; AppUserModelID: "Losif24.Chimera.Launcher"
Name: "{autoprograms}\Chimera CODE"; Filename: "{app}\ChimeraCode.exe"; AppUserModelID: "Losif24.Chimera.Code"
Name: "{autoprograms}\Chimera ANÁLISIS"; Filename: "{app}\ChimeraAnalisis.exe"; AppUserModelID: "Losif24.Chimera.Analysis"
Name: "{autoprograms}\Chimera DB"; Filename: "{app}\ChimeraDB.exe"; AppUserModelID: "Losif24.Chimera.Db"
Name: "{autoprograms}\Chimera R"; Filename: "{app}\ChimeraR.exe"; AppUserModelID: "Losif24.Chimera.R"
Name: "{autoprograms}\Chimera Terminal"; Filename: "{app}\ChimeraTerminal.exe"; AppUserModelID: "Losif24.Chimera.Terminal"
Name: "{autodesktop}\Chimera"; Filename: "{app}\Chimera.exe"; AppUserModelID: "Losif24.Chimera.Launcher"; Tasks: desktopicon

[Registry]
; Win+R busca aquí antes que en el PATH (y no hace falta reiniciar sesión).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-code.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-code.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-code.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-an.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-an.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-an.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-db.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-db.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-db.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-r.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-r.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-r.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-t.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\ch-t.exe"; Flags: uninsdeletekey; Tasks: comandos
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\ch-t.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Tasks: comandos
; «CODE listo al encender el equipo» (ajustes del launcher) escribe esta entrada; desinstalar la quita.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "ChimeraCode"; Flags: uninsdeletevalue dontcreatekey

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

; Clic derecho sobre una base de datos: se añade la orden sin cambiar el programa que la abre.
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.db\shell\ChimeraDB"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera DB"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.db\shell\ChimeraDB"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraDB.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.db\shell\ChimeraDB\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraDB.exe"" ""%1"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.sqlite\shell\ChimeraDB"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera DB"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.sqlite\shell\ChimeraDB"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraDB.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.sqlite\shell\ChimeraDB\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraDB.exe"" ""%1"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.sqlite3\shell\ChimeraDB"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera DB"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.sqlite3\shell\ChimeraDB"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraDB.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.sqlite3\shell\ChimeraDB\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraDB.exe"" ""%1"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.db3\shell\ChimeraDB"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera DB"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.db3\shell\ChimeraDB"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraDB.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.db3\shell\ChimeraDB\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraDB.exe"" ""%1"""; Tasks: menucontextual

; Clic derecho sobre un script de R (.R y .r son la misma extensión para Windows).
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.r\shell\ChimeraR"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir con Chimera R"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.r\shell\ChimeraR"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraR.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\.r\shell\ChimeraR\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraR.exe"" ""%1"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraTerminal"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir Chimera Terminal aquí"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraTerminal"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraTerminal.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\shell\ChimeraTerminal\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraTerminal.exe"" ""%V"""; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraTerminal"; ValueType: string; ValueName: "MUIVerb"; ValueData: "Abrir Chimera Terminal aquí"; Flags: uninsdeletekey; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraTerminal"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\ChimeraTerminal.exe"",0"; Tasks: menucontextual
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\ChimeraTerminal\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChimeraTerminal.exe"" ""%V"""; Tasks: menucontextual

[Run]
Filename: "{app}\Chimera.exe"; Description: "Abrir Chimera"; Flags: nowait postinstall skipifsilent
; Tras una actualización silenciosa (la del launcher), se vuelve a abrir solo.
Filename: "{app}\Chimera.exe"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\r"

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
