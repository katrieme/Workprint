<#
.SYNOPSIS
  Installe le serveur Workprint sur une machine Windows de la PME (à lancer en administrateur).
.DESCRIPTION
  Requiert Python 3.11+ (https://www.python.org). Crée un environnement isolé, la configuration
  (mot de passe admin et jeton d'enrôlement générés), une règle de pare-feu et une tâche
  planifiée qui démarre le serveur au boot (compte SYSTEM).
.EXAMPLE
  .\install-server.ps1 -Org "Menuiserie Durand" -InstallDir C:\Workprint -Port 8765
#>
param(
    [string] $Org = "Votre entreprise",
    [string] $InstallDir = "C:\Workprint",
    [int] $Port = 8765,
    # Essai sur un seul poste : le serveur n'écoute que sur 127.0.0.1, pas de règle de pare-feu
    [switch] $LocalOnly,
    # Active la capture des clics dès l'installation (modifiable ensuite dans le dashboard)
    [switch] $EnableClicks
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { throw "Python 3.11+ introuvable. Installez-le pour tous les utilisateurs puis relancez." }

New-Item -ItemType Directory -Force $InstallDir | Out-Null
Copy-Item (Join-Path $root "server\*") $InstallDir -Recurse -Force
& $python -m venv (Join-Path $InstallDir ".venv")
$py = Join-Path $InstallDir ".venv\Scripts\python.exe"
& $py -m pip install -q --upgrade pip
& $py -m pip install -q -r (Join-Path $InstallDir "requirements.txt")

$data = Join-Path $InstallDir "data"
$env:WORKPRINT_DATA = $data
$env:PYTHONPATH = $InstallDir
if (-not (Test-Path (Join-Path $data "server.json"))) {
    $bind = if ($LocalOnly) { "127.0.0.1" } else { "0.0.0.0" }
    $initArgs = @("-m", "workprint_server", "init", "--org", $Org, "--port", $Port, "--host", $bind)
    if ($EnableClicks) { $initArgs += "--clicks" }
    & $py @initArgs
    if ($LASTEXITCODE -ne 0) { throw "Échec de l'initialisation du serveur." }
}
# Le dossier data contient la base et les secrets : SYSTEM et administrateurs uniquement
icacls $data /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null

$runner = Join-Path $InstallDir "run-server.cmd"
@"
@echo off
set WORKPRINT_DATA=$data
set PYTHONPATH=$InstallDir
"$py" -m workprint_server run >> "$data\server.log" 2>&1
"@ | Out-File $runner -Encoding ascii

if (-not $LocalOnly) {
    New-NetFirewallRule -DisplayName "Workprint ($Port)" -Direction Inbound -Protocol TCP -LocalPort $Port `
        -Profile Domain,Private -Action Allow -ErrorAction SilentlyContinue | Out-Null
}

$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$runner`""
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 5 `
    -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "Workprint Server" -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "Workprint Server"

Write-Host ""
$hostName = if ($LocalOnly) { "localhost" } else { $env:COMPUTERNAME }
Write-Host "Serveur Workprint installé. Dashboard : http://$($hostName):$Port/" -ForegroundColor Green
Write-Host "Notez le mot de passe admin et le jeton affichés ci-dessus."
Write-Host "Pour HTTPS : renseignez ssl_certfile / ssl_keyfile dans $data\server.json puis redémarrez la tâche."
