<#
.SYNOPSIS
  Construit Workprint.exe (un seul fichier, sans console) avec PyInstaller.
.DESCRIPTION
  L'exécutable contient tout : la collecte, la base locale et le tableau de bord (pages, styles,
  catalogue des logiciels). Le script vérifie, après la construction, que l'exécutable contient
  bien le catalogue et les styles du tableau de bord ; sinon il s'arrête en erreur.
  Les versions des outils sont figées dans deploy\requirements-build.txt.
.EXAMPLE
  .\deploy\build-agent.ps1
  -> dist\Workprint.exe
#>
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv-build"

function Assert-Success([string] $What) {
    if ($LASTEXITCODE) { throw "$What a échoué (code $LASTEXITCODE)." }
}

# PyInstaller écrit son journal sur stderr : avec « Stop », PowerShell 5.1 prendrait ces lignes pour
# des erreurs dès que la sortie est redirigée. Seul le code de retour compte.
function Invoke-Native([string] $What, [scriptblock] $Command) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Command } finally { $ErrorActionPreference = $previous }
    Assert-Success $What
}

if (-not (Test-Path $venv)) {
    python -m venv $venv
    Assert-Success "La création de l'environnement Python"
}
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install -q --disable-pip-version-check -r (Join-Path $PSScriptRoot "requirements-build.txt")
Assert-Success "L'installation des outils de construction"
& $py -m pip install -q --disable-pip-version-check -r (Join-Path $root "agent\requirements.txt") -r (Join-Path $root "server\requirements.txt")
Assert-Success "L'installation des dépendances"

# Pré-génère le module COM UI Automation pour l'embarquer dans l'exécutable
Invoke-Native "La préparation d'UI Automation" { & $py -c "import comtypes.client as c; c.GetModule('UIAutomationCore.dll')" }

$exe = Join-Path $root "dist\Workprint.exe"
$oldPythonPath = $env:PYTHONPATH
# Sans ça, PyInstaller ne trouve pas le paquet workprint_server au moment de collecter ses
# fichiers (« not a package ») : l'exécutable n'aurait ni pages ni catalogue.
$env:PYTHONPATH = "$root\agent;$root\server"
Push-Location $root
try {
    # --runtime-tmpdir : les fichiers extraits restent dans %LOCALAPPDATA%\Workprint\runtime, hors
    # de %TEMP% que l'Assistant stockage peut vider pendant que Workprint tourne (des jours).
    Invoke-Native "La construction de Workprint.exe" { & $py -m PyInstaller --noconfirm --clean --onefile --noconsole `
        --name Workprint `
        --paths agent --paths server `
        --runtime-tmpdir '%LOCALAPPDATA%\Workprint\runtime' `
        --collect-submodules comtypes `
        --collect-submodules uvicorn `
        --collect-data workprint_server `
        --exclude-module comtypes.test `
        --exclude-module setuptools `
        --exclude-module pkg_resources `
        --hidden-import pystray._win32 `
        --distpath dist --workpath build\pyinstaller --specpath build `
        agent\workprint_agent\__main__.py }
} finally {
    Pop-Location
    $env:PYTHONPATH = $oldPythonPath
}

# Vérifie le contenu de l'exécutable : sans catalogue ni styles, il planterait au premier lancement.
$listing = & $py -m PyInstaller.utils.cliutils.archive_viewer -l -b $exe
Assert-Success "La lecture du contenu de Workprint.exe"
$names = @($listing | ForEach-Object { "$_".Trim().Replace("/", "\") })
$required = @("workprint_server\catalog.json", "workprint_server\static\css")
foreach ($need in $required) {
    if (-not ($names | Where-Object { $_ -eq $need -or $_.StartsWith("$need\") })) {
        throw "Workprint.exe ne contient pas $need : construction refusée."
    }
}
foreach ($banned in @("comtypes\test", "setuptools")) {
    if ($names | Where-Object { $_.StartsWith("$banned\") }) {
        Write-Warning "Workprint.exe contient encore $banned."
    }
}
Write-Host "Contenu vérifié : $($required -join ', ')."

Write-Host "Workprint construit : $exe ($([math]::Round((Get-Item $exe).Length / 1MB, 1)) Mo)"
Write-Host "Pense à le signer (signtool) : les antivirus se méfient des exécutables non signés."
