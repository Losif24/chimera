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

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear accesos directos en el escritorio"; GroupDescription: "Accesos directos:"

[InstallDelete]
; Una actualización no deja restos de la versión anterior (DLLs o QML que ya
; no existen): _internal se reemplaza entero.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Chimera\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Chimera"; Filename: "{app}\Chimera.exe"; AppUserModelID: "Losif24.Chimera.Launcher"
Name: "{autoprograms}\Chimera CODE"; Filename: "{app}\ChimeraCode.exe"; AppUserModelID: "Losif24.Chimera.Code"
Name: "{autoprograms}\Chimera ANÁLISIS"; Filename: "{app}\ChimeraAnalisis.exe"; AppUserModelID: "Losif24.Chimera.Analysis"
Name: "{autodesktop}\Chimera"; Filename: "{app}\Chimera.exe"; AppUserModelID: "Losif24.Chimera.Launcher"; Tasks: desktopicon

[Run]
Filename: "{app}\Chimera.exe"; Description: "Abrir Chimera"; Flags: nowait postinstall skipifsilent
; Tras una actualización silenciosa (la del launcher), se vuelve a abrir solo.
Filename: "{app}\Chimera.exe"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
