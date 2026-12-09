' LIMIT Арена — запуск без чёрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitCollector.exe --type finish --node ""Демо фотофиниш"" --demo", 1, False
