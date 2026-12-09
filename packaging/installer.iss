; LIMIT Арена — установщик одной программы (Inno Setup 6). Собирается в CI три раза:
;   iscc /DAPPVER=1.0.x /DPART=control   installer.iss  -> LIMIT_Control_Setup
;   iscc /DAPPVER=1.0.x /DPART=screen    installer.iss  -> LIMIT_Screen_Setup
;   iscc /DAPPVER=1.0.x /DPART=collector installer.iss  -> LIMIT_Collector_Setup
; У каждой программы свой AppId: ставятся и удаляются независимо, в одну папку LIMIT Arena.
; Ярлыки в «Пуск» и на рабочий стол, правило брандмауэра. Данные пишутся рядом с программой — папке даны права.

#ifndef APPVER
  #define APPVER "1.0"
#endif
#ifndef PART
  #define PART "control"
#endif
#define SRC "..\LIMIT_Arena"

#if PART == "control"
  #define ID "{{6E1A3C52-8D7B-4C1F-9B2E-4A7D1E0C5F31}"
  #define TITLE "LIMIT Контроллер"
  #define DIR "Controller"
  #define EXE "LimitControl.exe"
  #define ZIPNAME "Control"
  #define FW "LIMIT Arena Control"
#elif PART == "screen"
  #define ID "{{2B7F0E44-1C9A-4E63-8D25-7A1C3E9B6F02}"
  #define TITLE "LIMIT Экран"
  #define DIR "Screen"
  #define EXE "LimitScreen.exe"
  #define ZIPNAME "Screen"
  #define FW "LIMIT Arena Screen"
#else
  #define ID "{{9D4C61A8-5E2B-4F17-A3C0-6B8E2D1F7A93}"
  #define TITLE "LIMIT Сборщик"
  #define DIR "Collector"
  #define EXE "LimitCollector.exe"
  #define ZIPNAME "Collector"
  #define FW "LIMIT Arena Collector"
#endif

[Setup]
AppId={#ID}
AppName={#TITLE}
AppVersion={#APPVER}
AppVerName={#TITLE} {#APPVER}
AppPublisher=Белорусская федерация лёгкой атлетики
DefaultDirName={autopf}\LIMIT Arena
DefaultGroupName=LIMIT Арена
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
PrivilegesRequired=admin
OutputDir=..\dist
OutputBaseFilename=LIMIT_{#ZIPNAME}_Setup_v{#APPVER}
SetupIconFile=icons\{#PART}.ico
UninstallDisplayIcon={app}\{#DIR}\{#EXE}
UninstallFilesDir={app}\{#DIR}\uninstall
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktop"; Description: "Ярлык на рабочем столе"
Name: "firewall"; Description: "Разрешить в брандмауэре Windows (видно в сети)"

[Dirs]
Name: "{app}\{#DIR}"; Permissions: users-modify

[Files]
Source: "{#SRC}\{#DIR}\*"; DestDir: "{app}\{#DIR}"; Flags: recursesubdirs ignoreversion
Source: "{#SRC}\Docs\*"; DestDir: "{app}\Docs"; Flags: ignoreversion sharedfile

[Icons]
#if PART == "control"
Name: "{group}\LIMIT Controller"; Filename: "{app}\Controller\LimitControl.exe"; WorkingDir: "{app}\Controller"
Name: "{autodesktop}\LIMIT Controller"; Filename: "{app}\Controller\LimitControl.exe"; WorkingDir: "{app}\Controller"; Tasks: desktop
#elif PART == "screen"
Name: "{group}\LIMIT Screen"; Filename: "{app}\Screen\LimitScreen.exe"; Parameters: "--mode full"; WorkingDir: "{app}\Screen"
Name: "{group}\LIMIT Screen Big"; Filename: "{app}\Screen\LimitScreen.exe"; Parameters: "--mode full --layout big --home big"; WorkingDir: "{app}\Screen"
Name: "{group}\LIMIT Screen LED"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\Screen\Screen_LED.vbs"""; WorkingDir: "{app}\Screen"; IconFilename: "{app}\Screen\LimitScreen.exe"
Name: "{group}\LIMIT Screen Ruler"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\Screen\Screen_Ruler.vbs"""; WorkingDir: "{app}\Screen"; IconFilename: "{app}\Screen\LimitScreen.exe"
Name: "{autodesktop}\LIMIT Screen"; Filename: "{app}\Screen\LimitScreen.exe"; Parameters: "--mode full"; WorkingDir: "{app}\Screen"; Tasks: desktop
#else
Name: "{group}\LIMIT Collector"; Filename: "{app}\Collector\LimitCollector.exe"; WorkingDir: "{app}\Collector"
Name: "{group}\LIMIT Collector ReacTime"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\Collector\Collector_ReacTime.vbs"""; WorkingDir: "{app}\Collector"; IconFilename: "{app}\Collector\LimitCollector.exe"
Name: "{autodesktop}\LIMIT Collector"; Filename: "{app}\Collector\LimitCollector.exe"; WorkingDir: "{app}\Collector"; Tasks: desktop
#endif
Name: "{group}\Docs — SETUP (как подключить Lynx)"; Filename: "{app}\Docs\SETUP.txt"
Name: "{group}\Удалить {#TITLE}"; Filename: "{uninstallexe}"

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""{#FW}"" dir=in action=allow program=""{app}\{#DIR}\{#EXE}"" enable=yes profile=any"; Flags: runhidden; Tasks: firewall
Filename: "{app}\{#DIR}\{#EXE}"; Description: "Запустить {#TITLE}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""{#FW}"""; Flags: runhidden; RunOnceId: "fw"
