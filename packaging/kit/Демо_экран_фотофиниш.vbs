' LIMIT јрена Ч запуск без чЄрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitScreen.exe --mode window --demo finish", 0, False
