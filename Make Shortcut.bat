<# : This top part is for Windows. Double-click this file to make (or remake) the shortcut.
@echo off
title Make Shortcut
set "SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([System.IO.File]::ReadAllText($env:SELF))"
echo.
pause
exit /b
#>

# Makes the "Mindy's Kitchen" shortcut in your Start menu. It starts Mindy's Kitchen.py with
# its server window minimized, and the app opens in its own Chrome window. Run it again any
# time the shortcut goes missing, or after moving this folder. Keep this file in the same
# folder as Mindy's Kitchen.py.

$folder = [System.IO.Path]::GetDirectoryName($env:SELF)
$app = Join-Path $folder "Mindy's Kitchen.py"
$icon = Join-Path $folder "Mindy's Kitchen Icon.ico"

if (-not (Test-Path -LiteralPath $app)) {
  Write-Host ""
  Write-Host "  Couldn't find Mindy's Kitchen.py next to this file."
  Write-Host "  Keep Make Shortcut.bat in the same folder as Mindy's Kitchen.py, then try again."
  return
}

$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) "Mindy's Kitchen.lnk"))
$lnk.TargetPath = $app
$lnk.WorkingDirectory = $folder
$lnk.WindowStyle = 7   # start the server window minimized
if (Test-Path -LiteralPath $icon) { $lnk.IconLocation = $icon }
$lnk.Save()

Write-Host ""
Write-Host "  Done. Mindy's Kitchen is in your Start menu (under All apps, or search for it)."
Write-Host "  It opens: $app"
