Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
On Error Resume Next
sh.Run "pythonw """ & dir & "\launch.pyw""", 0, False
If Err.Number <> 0 Then
  Err.Clear
  sh.Run "pyw """ & dir & "\launch.pyw""", 0, False
End If
