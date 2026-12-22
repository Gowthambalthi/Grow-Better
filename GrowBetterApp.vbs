Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

' 1. Start persistent auto-restarting backend supervisor if port 4000 is not already up
WshShell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""c:\Users\goutham\openalgo\scripts\py_supervisor.ps1""", 0, False

' 2. Wait up to 25 seconds for port 4000 to respond
Dim http, ready, i
ready = False
For i = 1 To 25
    On Error Resume Next
    Set http = CreateObject("MSXML2.XMLHTTP")
    http.Open "GET", "http://127.0.0.1:4000/board.html", False
    http.Send
    If Err.Number = 0 And http.Status = 200 Then
        ready = True
        Exit For
    End If
    On Error GoTo 0
    WScript.Sleep 1000
Next

' 3. Open Grow Better as a standalone Desktop App window (Edge / Chrome / Brave --app mode)
Dim url, launched, browser
url = "http://127.0.0.1:4000/board.html"
launched = False
Dim candidates(4)
candidates(0) = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
candidates(1) = "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
candidates(2) = "C:\Program Files\Google\Chrome\Application\chrome.exe"
candidates(3) = "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
candidates(4) = WshShell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\BraveSoftware\Brave-Browser\Application\brave.exe"

For Each browser In candidates
    If fso.FileExists(browser) Then
        WshShell.Run """" & browser & """ --app=" & url & " --window-size=1440,900", 1, False
        launched = True
        Exit For
    End If
Next

If Not launched Then
    WshShell.Run url, 1, False
End If
