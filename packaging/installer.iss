; LIMIT Арена — установщик (Inno Setup 6). Собирается в CI: iscc /DAPPVER=0.9.x installer.iss
; Ставит три программы (можно выбрать), ярлыки в «Пуск» и на рабочий стол, правила брандмауэра Windows
; (экраны и Сборщики сразу видны в сети). Данные и настройки пишутся рядом с программами — папке даны права.

#ifndef APPVER
  #define APPVER "0.9"
#endif
#define SRC "..\LIMIT_Arena"

[Setup]
AppId={{6E1A3C52-8D7B-4C1F-9B2E-4A7D1E0C5F31}
AppName=LIMIT Арена
AppVersion={#APPVER}
AppVerName=LIMIT Арена {#APPVER}
AppPublisher=Белорусская федерация лёгкой атлетики
DefaultDirName={autopf}\LIMIT Arena
DefaultGroupName=LIMIT Арена
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=..\dist
OutputBaseFilename=LIMIT_Arena_Setup_v{#APPVER}
SetupIconFile=icons\control.ico
UninstallDisplayIcon={app}\Контроллер\LimitControl.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Types]
Name: "full"; Description: "Всё (Контроллер, Экран, Сборщик)"
Name: "screen"; Description: "Только Экран (ноутбук табло)"
Name: "collector"; Description: "Сборщик + Экран (ноутбук Lynx)"
Name: "custom"; Description: "Выбрать"; Flags: iscustom

[Components]
Name: "control"; Description: "Контроллер — оператор"; Types: full
Name: "screen"; Description: "Экран — табло, ТВ, большой экран"; Types: full screen collector
Name: "collector"; Description: "Сборщик — рядом с FinishLynx / FieldLynx"; Types: full collector

[Tasks]
Name: "desktop"; Description: "Ярлыки на рабочем столе"
Name: "firewall"; Description: "Разрешить в брандмауэре Windows (экраны и Сборщики видны в сети)"

[Dirs]
Name: "{app}"; Permissions: users-modify

[Files]
Source: "{#SRC}\Контроллер\*"; DestDir: "{app}\Контроллер"; Components: control; Flags: recursesubdirs ignoreversion
Source: "{#SRC}\Экран\*"; DestDir: "{app}\Экран"; Components: screen; Flags: recursesubdirs ignoreversion
Source: "{#SRC}\Сборщик\*"; DestDir: "{app}\Сборщик"; Components: collector; Flags: recursesubdirs ignoreversion
Source: "{#SRC}\НАСТРОЙКА.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Контроллер"; Filename: "{app}\Контроллер\LimitControl.exe"; WorkingDir: "{app}\Контроллер"; Components: control
Name: "{group}\Экран"; Filename: "{app}\Экран\LimitScreen.exe"; Parameters: "--mode full"; WorkingDir: "{app}\Экран"; Components: screen
Name: "{group}\Экран — большой"; Filename: "{app}\Экран\LimitScreen.exe"; Parameters: "--mode full --layout big --home big"; WorkingDir: "{app}\Экран"; Components: screen
Name: "{group}\Экран — LED"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\Экран\Экран_LED.vbs"""; WorkingDir: "{app}\Экран"; IconFilename: "{app}\Экран\LimitScreen.exe"; Components: screen
Name: "{group}\Экран — линейка"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\Экран\Экран_линейка.vbs"""; WorkingDir: "{app}\Экран"; IconFilename: "{app}\Экран\LimitScreen.exe"; Components: screen
Name: "{group}\Сборщик"; Filename: "{app}\Сборщик\LimitCollector.exe"; WorkingDir: "{app}\Сборщик"; Components: collector
Name: "{group}\Настройка (как подключить Lynx)"; Filename: "{app}\НАСТРОЙКА.txt"
Name: "{group}\Удалить LIMIT Арену"; Filename: "{uninstallexe}"
Name: "{autodesktop}\LIMIT Контроллер"; Filename: "{app}\Контроллер\LimitControl.exe"; WorkingDir: "{app}\Контроллер"; Components: control; Tasks: desktop
Name: "{autodesktop}\LIMIT Экран"; Filename: "{app}\Экран\LimitScreen.exe"; Parameters: "--mode full"; WorkingDir: "{app}\Экран"; Components: screen; Tasks: desktop
Name: "{autodesktop}\LIMIT Сборщик"; Filename: "{app}\Сборщик\LimitCollector.exe"; WorkingDir: "{app}\Сборщик"; Components: collector; Tasks: desktop

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""LIMIT Arena Control"" dir=in action=allow program=""{app}\Контроллер\LimitControl.exe"" enable=yes profile=any"; Flags: runhidden; Components: control; Tasks: firewall
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""LIMIT Arena Screen"" dir=in action=allow program=""{app}\Экран\LimitScreen.exe"" enable=yes profile=any"; Flags: runhidden; Components: screen; Tasks: firewall
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""LIMIT Arena Collector"" dir=in action=allow program=""{app}\Сборщик\LimitCollector.exe"" enable=yes profile=any"; Flags: runhidden; Components: collector; Tasks: firewall
Filename: "{app}\Контроллер\LimitControl.exe"; Description: "Запустить Контроллер"; Flags: nowait postinstall skipifsilent; Components: control

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""LIMIT Arena Control"""; Flags: runhidden; RunOnceId: "fwc"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""LIMIT Arena Screen"""; Flags: runhidden; RunOnceId: "fws"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""LIMIT Arena Collector"""; Flags: runhidden; RunOnceId: "fwl"
