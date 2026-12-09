' LIMIT Арена — запуск без чёрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
' Табло на 2-й монитор (ТВ, проектор) во весь экран. Сборщик выбирается в Контроллере.
sh.Run "LimitScreen.exe --mode full", 1, False
