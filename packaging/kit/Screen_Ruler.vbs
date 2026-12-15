' LIMIT јрена Ч Ёкран: окно запуска, выбрана линейка
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitScreen.exe --type ruler", 1, False
