<#
.SYNOPSIS
  Installe Workprint sur CE PC, pour la personne connectée (pas besoin d'être administrateur).
.DESCRIPTION
  - copie Workprint.exe dans %LOCALAPPDATA%\Programs\Workprint
  - le lance à chaque ouverture de session (clé Run de l'utilisateur)
  - le démarre tout de suite : l'écran de démarrage s'ouvre dans le navigateur
  Rien n'est noté avant que la personne ait choisi son niveau et lancé l'audit.
  Les données restent dans %LOCALAPPDATA%\Workprint (ou WORKPRINT_DATA), sur ce PC.
  À lancer depuis la session de la personne qui utilise le PC : une console administrateur ouverte
  avec un AUTRE compte est refusée (Workprint serait installé pour ce compte-là).
.EXAMPLE
  .\deploy\try-on-this-pc.ps1
  .\deploy\try-on-this-pc.ps1 -Uninstall              # retire le programme, garde les données
  .\deploy\try-on-this-pc.ps1 -Uninstall -PurgeData   # retire aussi toutes les données
  .\deploy\try-on-this-pc.ps1 -RemoveV1               # retire seulement l'ancienne version 1 (administrateur)
#>
param(
    [switch] $Uninstall,
    [switch] $PurgeData,
    [switch] $RemoveV1,
    [string] $Exe = (Join-Path (Split-Path $PSScriptRoot -Parent) "dist\Workprint.exe")
)
$ErrorActionPreference = "Stop"
$programDir = Join-Path $env:LOCALAPPDATA "Programs\Workprint"
$dataDir = if ($env:WORKPRINT_DATA) { $env:WORKPRINT_DATA } else { Join-Path $env:LOCALAPPDATA "Workprint" }
$runtimeDir = Join-Path $env:LOCALAPPDATA "Workprint\runtime"  # fichiers extraits au lancement de l'exécutable
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$target = Join-Path $programDir "Workprint.exe"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
$elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

function Get-SessionUser {
    # Compte de la personne connectée : propriétaire de l'explorateur de CETTE session Windows.
    $session = (Get-Process -Id $PID).SessionId
    foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='explorer.exe'" -ErrorAction SilentlyContinue)) {
        if ($p.SessionId -ne $session) { continue }
        $owner = Invoke-CimMethod -InputObject $p -MethodName GetOwner -ErrorAction SilentlyContinue
        if ($owner -and $owner.User) { return "$($owner.Domain)\$($owner.User)" }
    }
    return $null
}

if ($elevated) {
    $sessionUser = Get-SessionUser
    if (-not $sessionUser -or $sessionUser -ne $identity.Name) {
        Write-Host " Cette console administrateur tourne avec le compte $($identity.Name)," -ForegroundColor Red
        Write-Host " alors que la session ouverte est celle de $(if ($sessionUser) { $sessionUser } else { 'quelqu''un d''autre' })." -ForegroundColor Red
        Write-Host " Workprint s'installe pour la personne qui utilise le PC : lance ce script depuis" -ForegroundColor Red
        Write-Host " une console PowerShell normale (sans « Exécuter en tant qu'administrateur »)." -ForegroundColor Red
        throw "Console administrateur d'un autre compte : installation refusée."
    }
}

function Find-OldWorkprint {
    # Restes de Workprint 1 (agent installé pour tout le PC, en administrateur).
    $found = @()
    $task = Get-ScheduledTask -TaskName "Workprint Agent" -ErrorAction SilentlyContinue
    if ($task) { $found += [pscustomobject]@{ Kind = "task"; Path = "Workprint Agent" } }
    if ($env:ProgramFiles) {
        $oldExe = Join-Path $env:ProgramFiles "Workprint\WorkprintAgent.exe"
        if (Test-Path $oldExe) { $found += [pscustomobject]@{ Kind = "program"; Path = (Split-Path $oldExe -Parent) } }
    }
    if ($env:ProgramData) {
        $oldData = Join-Path $env:ProgramData "Workprint"
        if (Test-Path $oldData) { $found += [pscustomobject]@{ Kind = "data"; Path = $oldData } }
    }
    return $found
}

function Remove-OldWorkprint([object[]] $Old) {
    if (-not $Old) { return }
    if (-not $elevated) {
        Write-Host " Une ancienne version de Workprint (v1) est encore installée :" -ForegroundColor Yellow
        foreach ($o in $Old) { Write-Host "   - $($o.Path)" -ForegroundColor Yellow }
        Write-Host " Pour la retirer, relance ce script avec -RemoveV1 dans une console administrateur" -ForegroundColor Yellow
        Write-Host " ouverte avec ton compte (ajoute -PurgeData pour effacer aussi ses données)." -ForegroundColor Yellow
        return
    }
    foreach ($o in $Old) {
        switch ($o.Kind) {
            "task" {
                Stop-ScheduledTask -TaskName "Workprint Agent" -ErrorAction SilentlyContinue
                Unregister-ScheduledTask -TaskName "Workprint Agent" -Confirm:$false
                Write-Host " Ancienne tâche planifiée « Workprint Agent » retirée." -ForegroundColor Green
            }
            "program" {
                Get-Process -Name "WorkprintAgent" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
                Start-Sleep -Milliseconds 500
                Remove-Item $o.Path -Recurse -Force
                Write-Host " Ancien programme retiré : $($o.Path)" -ForegroundColor Green
            }
            "data" {
                if ($PurgeData) {
                    Remove-Item $o.Path -Recurse -Force
                    Write-Host " Anciennes données effacées : $($o.Path)" -ForegroundColor Green
                } else {
                    Write-Host " Anciennes données gardées : $($o.Path) (-PurgeData pour les effacer)" -ForegroundColor Yellow
                }
            }
        }
    }
}

function Stop-Workprint {
    # Arrêt propre d'abord : Workprint écrit ses derniers relevés avant de se fermer.
    $running = @(Get-Process -Name "Workprint" -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $target })
    if ($running.Count -eq 0) { return }
    foreach ($candidate in @($Exe, $target)) {
        if ($candidate -and (Test-Path $candidate)) {
            try { Start-Process -FilePath $candidate -ArgumentList "--quitter" -Wait -WindowStyle Hidden } catch { }
            break
        }
    }
    foreach ($p in $running) {
        if (-not $p.WaitForExit(15000)) {
            Write-Host " Workprint ne s'est pas arrêté de lui-même : arrêt forcé." -ForegroundColor Yellow
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
            [void] $p.WaitForExit(5000)
        }
    }
    $left = @(Get-Process -Name "Workprint" -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $target })
    if ($left.Count -gt 0) {
        throw "Impossible d'arrêter Workprint (processus $($left.Id -join ', ')). Quitte-le depuis son icône puis relance ce script."
    }
}

function Start-Workprint {
    if ($elevated) {
        # Console administrateur (même compte) : Workprint doit tourner avec les droits normaux
        # de la personne (sinon il ne verrait pas les fenêtres comme elle). L'explorateur le lance
        # sans élévation.
        Start-Process -FilePath "explorer.exe" -ArgumentList "`"$target`""
    } else {
        Start-Process -FilePath $target
    }
}

$old = Find-OldWorkprint

if ($RemoveV1) {
    # Retire seulement Workprint 1 ; la version 2 installée pour la personne n'est pas touchée.
    if (-not $old) { Write-Host " Aucune ancienne version de Workprint trouvée." -ForegroundColor Green; return }
    if (-not $elevated) {
        throw "Retirer la version 1 demande une console administrateur ouverte avec ton compte."
    }
    Remove-OldWorkprint $old
    return
}

if ($Uninstall) {
    Stop-Workprint
    Remove-ItemProperty -Path $runKey -Name "Workprint" -ErrorAction SilentlyContinue
    if (Test-Path $programDir) { Remove-Item $programDir -Recurse -Force }
    if (Test-Path $runtimeDir) { Remove-Item $runtimeDir -Recurse -Force -ErrorAction SilentlyContinue }
    Remove-OldWorkprint $old
    if ($PurgeData) {
        if (Test-Path $dataDir) { Remove-Item $dataDir -Recurse -Force }
        Write-Host " Workprint retiré, données effacées ($dataDir)." -ForegroundColor Green
    } else {
        Write-Host " Workprint retiré. Les données restent dans $dataDir (-PurgeData pour les effacer)." -ForegroundColor Green
    }
    return
}

if (-not (Test-Path $Exe)) { throw "Workprint.exe introuvable : $Exe (lance d'abord .\deploy\build-agent.ps1)" }
if ($old) {
    Write-Host " Une ancienne version de Workprint (v1) est encore installée :" -ForegroundColor Yellow
    foreach ($o in $old) { Write-Host "   - $($o.Path)" -ForegroundColor Yellow }
    Write-Host " Retire-la avec .\deploy\try-on-this-pc.ps1 -RemoveV1 dans une console administrateur" -ForegroundColor Yellow
    Write-Host " ouverte avec ton compte : les deux versions ne doivent pas tourner en même temps." -ForegroundColor Yellow
}
if ($elevated) {
    Write-Host " Console administrateur : Workprint sera installé pour $env:USERNAME et lancé sans élévation." -ForegroundColor Yellow
}
Stop-Workprint
New-Item -ItemType Directory -Force $programDir | Out-Null
Copy-Item $Exe $target -Force
Unblock-File -Path $target  # copié depuis un téléchargement : sans ça, SmartScreen le bloque
Set-ItemProperty -Path $runKey -Name "Workprint" -Value "`"$target`""
Start-Workprint

Write-Host ""
Write-Host " Workprint est installé. L'écran de démarrage s'ouvre dans le navigateur." -ForegroundColor Cyan
Write-Host " Ensuite, l'icône près de l'horloge ouvre le tableau de bord." -ForegroundColor Cyan
Write-Host " Pour tout retirer : .\deploy\try-on-this-pc.ps1 -Uninstall -PurgeData" -ForegroundColor Cyan
