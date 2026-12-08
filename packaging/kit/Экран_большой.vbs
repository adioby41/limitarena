' LIMIT Арена — запуск без чёрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
' Большой экран стадиона Full HD: таблицы, программа, медиа.
sh.Run "LimitScreen.exe --mode full --layout big --home big", 1, False
