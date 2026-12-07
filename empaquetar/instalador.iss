; Instalador de MEF Cusco. Se compila con Inno Setup 6 (ISCC.exe).
; construir.ps1 le pasa la version con /DMiVersion=...
;
; El AppId es un GUID FIJO: es lo que hace que una version nueva se instale
; ENCIMA de la anterior en vez de aparecer dos veces en "Aplicaciones
; instaladas". No cambiarlo nunca.

#ifndef MiVersion
  #define MiVersion "0.0.0"
#endif
#define MiNombre "MEF Cusco"
#define MiPublicador "Camara de Comercio del Cusco"
#define MiExe "MefCusco.exe"

[Setup]
AppId={{1A0CC8F9-5A45-4C25-817D-92AA45BD4DF6}
AppName={#MiNombre}
AppVersion={#MiVersion}
AppVerName={#MiNombre} {#MiVersion}
AppPublisher={#MiPublicador}
AppPublisherURL=https://github.com/JMihailcs/Automatizacion_MEF
AppSupportURL=https://github.com/JMihailcs/Automatizacion_MEF/issues
AppUpdatesURL=https://github.com/JMihailcs/Automatizacion_MEF/releases
AppCopyright={#MiPublicador}

; Sin estas, el propio Setup.exe sale SIN datos de version y Windows lo
; muestra como editor vacio en las propiedades del archivo. No reemplazan a
; la firma digital -eso es lo unico que quita el "Editor: Desconocido" del
; aviso de UAC- pero al menos el archivo dice de quien es.
VersionInfoVersion={#MiVersion}
VersionInfoCompany={#MiPublicador}
VersionInfoProductName={#MiNombre}
VersionInfoDescription=Instalador de {#MiNombre}
VersionInfoCopyright={#MiPublicador}
DefaultDirName={autopf}\MefCusco
DefaultGroupName={#MiNombre}
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#MiExe}
UninstallDisplayName={#MiNombre}
OutputDir=Salida
OutputBaseFilename=MefCusco-Setup-{#MiVersion}
SetupIconFile=icono.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
; si la app quedo abierta, cerrarla y volver a abrirla al terminar
CloseApplications=yes
RestartApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; \
  GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\MefCusco\*"; DestDir: "{app}"; \
  Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MiNombre}"; Filename: "{app}\{#MiExe}"
Name: "{group}\Desinstalar {#MiNombre}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MiNombre}"; Filename: "{app}\{#MiExe}"; Tasks: escritorio

[Run]
; sin skipifsilent: asi la app vuelve a abrirse tambien cuando la actualizacion
; corre en silencio desde adentro del programa
Filename: "{app}\{#MiExe}"; Description: "Abrir {#MiNombre}"; \
  Flags: nowait postinstall

[UninstallDelete]
; el .parquet en Documentos NO se toca: es del usuario
Type: filesandordirs; Name: "{localappdata}\MefCusco"
