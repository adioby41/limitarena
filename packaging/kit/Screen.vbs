' LIMIT јрена Ч Ёкран: окно запуска (что показывать и где)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitScreen.exe", 1, False
