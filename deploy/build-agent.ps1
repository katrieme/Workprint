<#
.SYNOPSIS
  Construit WorkprintAgent.exe (un seul fichier, sans console) avec PyInstaller.
.EXAMPLE
  .\deploy\build-agent.ps1
  -> dist\WorkprintAgent.exe
#>
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv-build"

if (-not (Test-Path $venv)) { python -m venv $venv }
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install -q --upgrade pip
& $py -m pip install -q -r (Join-Path $root "agent\requirements.txt") pyinstaller

# Pré-génère le module COM UI Automation pour l'embarquer dans l'exécutable
& $py -c "import comtypes.client as c; c.GetModule('UIAutomationCore.dll')"

Push-Location $root
try {
    & $py -m PyInstaller --noconfirm --clean --onefile --noconsole `
        --name WorkprintAgent `
        --paths agent `
        --collect-submodules comtypes `
        --hidden-import pystray._win32 `
        --distpath dist --workpath build\pyinstaller --specpath build `
        agent\workprint_agent\__main__.py
} finally { Pop-Location }

$exe = Join-Path $root "dist\WorkprintAgent.exe"
Write-Host "Agent construit : $exe ($([math]::Round((Get-Item $exe).Length / 1MB, 1)) Mo)"
Write-Host "Pensez à le signer (signtool) avant un déploiement : les antivirus se méfient des exécutables non signés."
