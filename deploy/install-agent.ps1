<#
.SYNOPSIS
  Installe l'agent Workprint sur un poste Windows (à lancer en administrateur).
.DESCRIPTION
  - copie WorkprintAgent.exe dans "C:\Program Files\Workprint"
  - écrit la configuration machine dans "C:\ProgramData\Workprint\agent.json"
  - crée une tâche planifiée qui lance l'agent à chaque ouverture de session,
    pour chaque utilisateur, avec ses droits normaux (pas d'élévation)
  - ajoute au menu Démarrer « Workprint - mon accord » (revoir / changer son accord)
  Au premier lancement, chaque salarié voit l'écran d'information et accepte ou refuse.
.EXAMPLE
  .\install-agent.ps1 -ServerUrl "http://srv-audit:8765" -EnrollToken "xxxx" -AgentExe .\WorkprintAgent.exe
#>
param(
    [Parameter(Mandatory)] [string] $ServerUrl,
    [Parameter(Mandatory)] [string] $EnrollToken,
    [string] $AgentExe = (Join-Path $PSScriptRoot "WorkprintAgent.exe"),
    [switch] $SkipTlsCheck,
    [switch] $NoStart
)
$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw "Lancez ce script dans une console PowerShell administrateur." }
if (-not (Test-Path $AgentExe)) { throw "Exécutable introuvable : $AgentExe" }

$installDir = Join-Path $env:ProgramFiles "Workprint"
$configDir = Join-Path $env:ProgramData "Workprint"
$exe = Join-Path $installDir "WorkprintAgent.exe"

Get-Process WorkprintAgent -ErrorAction SilentlyContinue | Stop-Process -Force
New-Item -ItemType Directory -Force $installDir, $configDir | Out-Null
Copy-Item $AgentExe $exe -Force

# Configuration machine : lisible par les utilisateurs, modifiable par les seuls administrateurs
$config = @{ server_url = $ServerUrl.TrimEnd("/"); enroll_token = $EnrollToken; verify_tls = -not $SkipTlsCheck }
$config | ConvertTo-Json | Out-File (Join-Path $configDir "agent.json") -Encoding utf8
$acl = New-Object Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true, $false)
$inherit = "ContainerInherit,ObjectInherit"
foreach ($rule in @(
    @("*S-1-5-18", "FullControl"), @("*S-1-5-32-544", "FullControl"), @("*S-1-5-32-545", "ReadAndExecute"))) {
    $sid = New-Object Security.Principal.SecurityIdentifier($rule[0].TrimStart("*"))
    $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($sid, $rule[1], $inherit, "None", "Allow")))
}
Set-Acl $configDir $acl

# Tâche planifiée : à chaque ouverture de session, pour tout membre du groupe Utilisateurs
$action = New-ScheduledTaskAction -Execute $exe
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -GroupId "S-1-5-32-545" -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -MultipleInstances Parallel
Register-ScheduledTask -TaskName "Workprint Agent" -Description "Audit des usages informatiques (Workprint)" `
    -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

# Raccourci menu Démarrer pour revoir son accord
$shortcutPath = Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Workprint - mon accord.lnk"
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($shortcutPath)
$sc.TargetPath = $exe
$sc.Arguments = "--consent"
$sc.Description = "Revoir ce que collecte l'audit Workprint et changer mon accord"
$sc.Save()

# Vérifie que le serveur répond avec ce jeton
try {
    Invoke-RestMethod -Uri "$($config.server_url)/api/v1/policy" -Headers @{ Authorization = "Bearer $EnrollToken" } -TimeoutSec 10 | Out-Null
    Write-Host "Serveur joignable : OK" -ForegroundColor Green
} catch {
    Write-Warning "Serveur injoignable ou jeton refusé ($($_.Exception.Message)). L'agent réessaiera tout seul."
}

if (-not $NoStart) { Start-ScheduledTask -TaskName "Workprint Agent" }
Write-Host "Workprint installé sur $env:COMPUTERNAME. L'agent démarre à chaque ouverture de session."
