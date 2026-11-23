<# : This top part is for Windows. Double-click this file to make (or remake) the shortcut.
@echo off
title Make Shortcut
set "SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression ([System.IO.File]::ReadAllText($env:SELF))"
echo.
pause
exit /b
#>

# Makes the "MinKitchen" shortcut in your Start menu. It starts MinKitchen.pyw,
# and the app opens in its own Chrome window. Run it again any time the shortcut goes
# missing, or after moving this folder. Keep this file in the same folder as
# MinKitchen.pyw.

$folder = [System.IO.Path]::GetDirectoryName($env:SELF)
$app = Join-Path $folder "MinKitchen.pyw"
$icon = Join-Path $folder "MinKitchen Icon.ico"

if (-not (Test-Path -LiteralPath $app)) {
  Write-Host ""
  Write-Host "  Couldn't find MinKitchen.pyw next to this file."
  Write-Host "  Keep Make Shortcut.bat in the same folder as MinKitchen.pyw, then try again."
  return
}

$shell = New-Object -ComObject WScript.Shell
$old = Join-Path ([Environment]::GetFolderPath('Programs')) "Mindy's Kitchen.lnk"
if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old }   # from before the rename
$lnk = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) "MinKitchen.lnk"))
$lnk.TargetPath = $app
$lnk.WorkingDirectory = $folder
if (Test-Path -LiteralPath $icon) { $lnk.IconLocation = $icon }
$lnk.Save()

Write-Host ""
Write-Host "  Done. MinKitchen is in your Start menu (under All apps, or search for it)."
Write-Host "  It opens: $app"
