' launch.vbs - ASCII-safe version: Chinese popups are built with ChrW so the file
' displays correctly on GitHub and still shows Chinese on Windows.
Option Explicit
Dim ws, fso, dir, scriptPath
Set ws = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
scriptPath = fso.BuildPath(dir, "mc_server_launcher.py")

' 1) Show a clear message if the launcher script is missing
If Not fso.FileExists(scriptPath) Then
    MsgBox ChrW(&H627E) & ChrW(&H4E0D) & ChrW(&H5230) & " mc_server_launcher.py, " & ChrW(&H8BF7) & ChrW(&H628A) & ChrW(&H5B83) & ChrW(&H548C) & ChrW(&H672C) & ChrW(&H811A) & ChrW(&H672C) & ChrW(&H653E) & ChrW(&H5728) & ChrW(&H540C) & ChrW(&H4E00) & ChrW(&H4E2A) & ChrW(&H6587) & ChrW(&H4EF6) & ChrW(&H5939) & ChrW(&H91CC) & ChrW(&H3002), vbExclamation, ChrW(&H542F) & ChrW(&H52A8) & ChrW(&H5931) & ChrW(&H8D25)
    WScript.Quit 1
End If

' 2) Single instance: do not open twice (two launchers would fight over port 8080 and the same server)
Dim procs, p, running
running = False
On Error Resume Next
Set procs = GetObject("winmgmts:").ExecQuery("SELECT CommandLine FROM Win32_Process WHERE Name='pythonw.exe' OR Name='pyw.exe'")
If Err.Number = 0 Then
    For Each p In procs
        If Not IsNull(p.CommandLine) Then
            If InStr(p.CommandLine, "mc_server_launcher.py") > 0 Then running = True
        End If
    Next
End If
Err.Clear
On Error GoTo 0
If running Then
    MsgBox ChrW(&H542F) & ChrW(&H52A8) & ChrW(&H5668) & ChrW(&H5DF2) & ChrW(&H7ECF) & ChrW(&H5728) & ChrW(&H8FD0) & ChrW(&H884C) & ChrW(&H4E86) & ", " & ChrW(&H4E0D) & ChrW(&H8981) & ChrW(&H91CD) & ChrW(&H590D) & ChrW(&H6253) & ChrW(&H5F00) & ChrW(&H3002), vbInformation, ChrW(&H63D0) & ChrW(&H793A)
    WScript.Quit 0
End If

' 3) Run from this script's folder so relative paths resolve there
ws.CurrentDirectory = dir

' 4) Prefer pyw -3 (official Python launcher), fall back to pythonw, report if both fail
On Error Resume Next
ws.Run "pyw -3 """ & scriptPath & """", 0, False
If Err.Number <> 0 Then
    Err.Clear
    ws.Run "pythonw """ & scriptPath & """", 0, False
    If Err.Number <> 0 Then
        MsgBox ChrW(&H542F) & ChrW(&H52A8) & ChrW(&H5931) & ChrW(&H8D25) & ": " & ChrW(&H627E) & ChrW(&H4E0D) & ChrW(&H5230) & " pyw / pythonw, " & ChrW(&H8BF7) & ChrW(&H786E) & ChrW(&H8BA4) & ChrW(&H5DF2) & ChrW(&H6B63) & ChrW(&H786E) & ChrW(&H5B89) & ChrW(&H88C5) & " Python" & ChrW(&H3002) & ChrW(&H9519) & ChrW(&H8BEF) & ": " & Err.Description, vbCritical, ChrW(&H542F) & ChrW(&H52A8) & ChrW(&H5931) & ChrW(&H8D25)
    End If
End If
