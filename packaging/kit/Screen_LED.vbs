' LIMIT јрена Ч запуск без чЄрного окна консоли
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
g = InputBox("ќкно табло LED: X,Y,W,H" & vbCrLf & "например 1920,0,336,168 (табло справа от монитора 1920x1080)", "LIMIT Ёкран LED", "1920,0,336,168")
If g <> "" Then sh.Run "LimitScreen.exe --mode led --home led --geometry " & g, 1, False
