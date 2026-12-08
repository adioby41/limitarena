' LIMIT Арена — запуск без чёрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitCollector.exe --type field --node ""Демо сектор"" --demo", 0, False
