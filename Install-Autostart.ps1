# Run this once. It makes Verdant start (minimised) every time you sign in to Windows.
# To undo: delete the "Verdant" shortcut from the folder shown at the end.
$ErrorActionPreference = 'Stop'

$startCmd = Join-Path $PSScriptRoot 'Start.cmd'
if (-not (Test-Path -LiteralPath $startCmd)) { throw "Start.cmd was not found next to this script ($PSScriptRoot)." }

$startupFolder = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startupFolder 'Verdant.lnk'

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $startCmd
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.WindowStyle = 7   # start minimised
$shortcut.Description = 'Starts the Verdant messaging workspace'
$shortcut.Save()

Write-Host ''
Write-Host 'Done. Verdant will now start minimised when you sign in to Windows.'
Write-Host "Shortcut created: $shortcutPath"
Write-Host 'Do not close the minimised Verdant window: closing it stops Verdant.'
