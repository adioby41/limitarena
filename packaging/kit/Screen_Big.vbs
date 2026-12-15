' LIMIT јрена Ч Ёкран: окно запуска, выбран большой Full HD
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitScreen.exe --type big", 1, False
