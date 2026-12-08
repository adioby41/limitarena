' LIMIT Арена — запуск без чёрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
' Сам находит, кто подключился: FinishLynx или FieldLynx (и какой сектор). Окна нет — Сборщик виден в Контроллере.
sh.Run "LimitCollector.exe", 0, False
