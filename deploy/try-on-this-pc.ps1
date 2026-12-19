<#
.SYNOPSIS
  Essai réel de Workprint sur CE poste : serveur local + agent, en une seule fois (administrateur).
.DESCRIPTION
  - installe le serveur dans C:\Workprint, à l'écoute de 127.0.0.1 seulement (pas de pare-feu ouvert)
  - installe l'agent qui se lance à chaque ouverture de session et l'agent démarre tout de suite
  - affiche le mot de passe du dashboard : notez-le
  Pour tout retirer : .\try-on-this-pc.ps1 -Uninstall
.EXAMPLE
  .\try-on-this-pc.ps1 -Org "Mon essai" -EnableClicks
#>
param(
    [string] $Org = "Essai Workprint",
    [int] $Port = 8765,
    [switch] $EnableClicks,
    [switch] $Uninstall,
    [string] $AgentExe = (Join-Path (Split-Path $PSScriptRoot -Parent) "dist\WorkprintAgent.exe")
)
$ErrorActionPreference = "Stop"
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw "Lancez ce script dans une console PowerShell administrateur." }
$installDir = "C:\Workprint"

if ($Uninstall) {
    & (Join-Path $PSScriptRoot "uninstall-agent.ps1") -PurgeUserData
    Stop-ScheduledTask -TaskName "Workprint Server" -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName "Workprint Server" -Confirm:$false -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -like "*workprint_server*" -and $_.ExecutablePath -like "$installDir*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Start-Sleep 2
    Remove-Item $installDir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Essai Workprint entièrement retiré (serveur, agent, données)." -ForegroundColor Green
    return
}

if (-not (Test-Path $AgentExe)) { throw "Agent introuvable : $AgentExe (lancez d'abord build-agent.ps1)" }

$serverArgs = @{ Org = $Org; Port = $Port; InstallDir = $installDir; LocalOnly = $true; EnableClicks = $EnableClicks }
& (Join-Path $PSScriptRoot "install-server.ps1") @serverArgs

# Attend que le serveur réponde, puis lit le jeton (dossier réservé aux administrateurs)
$cfg = Get-Content (Join-Path $installDir "data\server.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$url = "http://127.0.0.1:$Port"
$ok = $false
foreach ($i in 1..30) {
    try { Invoke-RestMethod "$url/api/v1/policy" -Headers @{ Authorization = "Bearer $($cfg.enroll_token)" } -TimeoutSec 3 | Out-Null; $ok = $true; break }
    catch { Start-Sleep 2 }
}
if (-not $ok) { throw "Le serveur ne répond pas. Journal : $installDir\data\server.log" }

& (Join-Path $PSScriptRoot "install-agent.ps1") -ServerUrl $url -EnrollToken $cfg.enroll_token -AgentExe $AgentExe

Write-Host ""
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " Essai prêt. L'écran d'accord Workprint va s'ouvrir sur votre bureau." -ForegroundColor Cyan
Write-Host " Dashboard : http://localhost:$Port/  (utilisateur admin, mot de passe affiché plus haut)" -ForegroundColor Cyan
Write-Host " Pour tout retirer : .\deploy\try-on-this-pc.ps1 -Uninstall" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan
