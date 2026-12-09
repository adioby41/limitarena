' LIMIT јрена Ч —борщик дл€ ReacTime (отдельный компьютер): ReacTime шлЄт RIF на 127.0.0.1:1957
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "LimitCollector.exe --type reaction --node ReacTime --ws-port 8099", 1, False
