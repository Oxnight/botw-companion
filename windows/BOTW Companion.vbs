Option Explicit

Dim shell, fso, launcherDirectory, projectFile, projectRoot, pythonPath, command, exitCode
Dim missingFolder, missingPython, messagesFile
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

launcherDirectory = fso.GetParentFolderName(WScript.ScriptFullName)
projectFile = fso.BuildPath(launcherDirectory, "project-root.txt")

' This script stays ASCII. The installer writes translated messages next to it;
' English is the fallback when that file is missing.
missingFolder = "The BOTW Companion folder was not found. Run the Windows installer again from the project clone."
missingPython = "Windows Python was not found. Create the .venv environment or install the embedded runtime, then run the installer again."
messagesFile = fso.BuildPath(launcherDirectory, "messages.txt")
If fso.FileExists(messagesFile) Then
    Dim messages
    Set messages = fso.OpenTextFile(messagesFile, 1, False, -1)
    If Not messages.AtEndOfStream Then missingFolder = messages.ReadLine
    If Not messages.AtEndOfStream Then missingPython = messages.ReadLine
    messages.Close
End If

If fso.FileExists(projectFile) Then
    Dim stream
    Set stream = fso.OpenTextFile(projectFile, 1, False, -1)
    projectRoot = Trim(stream.ReadAll)
    stream.Close
Else
    projectRoot = fso.GetParentFolderName(launcherDirectory)
End If

If Not fso.FileExists(fso.BuildPath(projectRoot, "pyproject.toml")) Then
    MsgBox missingFolder, 16, "BOTW Companion"
    WScript.Quit 1
End If

pythonPath = fso.BuildPath(projectRoot, "runtime\pythonw.exe")
If Not fso.FileExists(pythonPath) Then pythonPath = fso.BuildPath(projectRoot, "python\pythonw.exe")
If Not fso.FileExists(pythonPath) Then pythonPath = fso.BuildPath(projectRoot, ".venv\Scripts\pythonw.exe")

If Not fso.FileExists(pythonPath) Then
    MsgBox missingPython, 16, "BOTW Companion"
    WScript.Quit 1
End If

shell.CurrentDirectory = projectRoot
command = Quote(pythonPath) & " -m botw_companion.windows_launcher --project " & Quote(projectRoot)
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode

Function Quote(value)
    Quote = Chr(34) & Replace(value, Chr(34), Chr(34) & Chr(34)) & Chr(34)
End Function
