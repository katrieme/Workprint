<#
.SYNOPSIS
  Désinstalle l'agent Workprint (à lancer en administrateur). À faire à la fin de l'audit.
.PARAMETER PurgeUserData
  Supprime aussi les données locales de chaque profil (file d'attente, journal, état).
#>
param([switch] $PurgeUserData)
$ErrorActionPreference = "Stop"

Unregister-ScheduledTask -TaskName "Workprint Agent" -Confirm:$false -ErrorAction SilentlyContinue
Get-Process WorkprintAgent -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1
Remove-Item (Join-Path $env:ProgramFiles "Workprint") -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:ProgramData "Workprint") -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Workprint - mon accord.lnk") -Force -ErrorAction SilentlyContinue

if ($PurgeUserData) {
    Get-ChildItem "$env:SystemDrive\Users" -Directory | ForEach-Object {
        $p = Join-Path $_.FullName "AppData\Local\Workprint"
        if (Test-Path $p) { Remove-Item $p -Recurse -Force; Write-Host "Données locales supprimées : $p" }
    }
}
Write-Host "Workprint désinstallé de $env:COMPUTERNAME."
