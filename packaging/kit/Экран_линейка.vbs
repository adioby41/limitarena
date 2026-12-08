' LIMIT јрена Ч запуск без чЄрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
g = InputBox("Ћинейка на весь р€д табло: X,Y,W,H" & vbCrLf & "5 табло Ч 1920,0,1680,168;  4 табло Ч 1920,0,1344,168", "LIMIT Ћинейка", "1920,0,1680,168")
If g <> "" Then sh.Run "LimitScreen.exe --mode led --layout ruler --home ruler --geometry " & g, 0, False
