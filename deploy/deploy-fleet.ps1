<#
.SYNOPSIS
  Déploie (ou désinstalle) l'agent sur une liste de postes du domaine via WinRM.
.DESCRIPTION
  Pré-requis : comptes admin du domaine, WinRM actif sur les postes (Enable-PSRemoting),
  partage administratif C$ accessible. Pour un parc géré, préférez une GPO ou Intune.
.EXAMPLE
  .\deploy-fleet.ps1 -Computers (Get-Content postes.txt) -ServerUrl http://srv-audit:8765 -EnrollToken xxxx
  .\deploy-fleet.ps1 -Computers PC-01,PC-02 -Uninstall
#>
param(
    [Parameter(Mandatory)] [string[]] $Computers,
    [string] $ServerUrl,
    [string] $EnrollToken,
    [string] $AgentExe = (Join-Path $PSScriptRoot "WorkprintAgent.exe"),
    [switch] $Uninstall
)
$ErrorActionPreference = "Stop"
if (-not $Uninstall -and (-not $ServerUrl -or -not $EnrollToken)) { throw "-ServerUrl et -EnrollToken sont requis." }

$results = foreach ($pc in $Computers) {
    try {
        $remote = "\\$pc\C$\Windows\Temp\Workprint"
        New-Item -ItemType Directory -Force $remote | Out-Null
        Copy-Item (Join-Path $PSScriptRoot "install-agent.ps1"), (Join-Path $PSScriptRoot "uninstall-agent.ps1") $remote -Force
        if (-not $Uninstall) { Copy-Item $AgentExe $remote -Force }
        Invoke-Command -ComputerName $pc -ScriptBlock {
            param($url, $token, $uninstall)
            $dir = "C:\Windows\Temp\Workprint"
            if ($uninstall) { & "$dir\uninstall-agent.ps1" -PurgeUserData }
            else { & "$dir\install-agent.ps1" -ServerUrl $url -EnrollToken $token -AgentExe "$dir\WorkprintAgent.exe" }
            Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
        } -ArgumentList $ServerUrl, $EnrollToken, [bool]$Uninstall
        [pscustomobject]@{ Poste = $pc; Resultat = "OK" }
    } catch {
        [pscustomobject]@{ Poste = $pc; Resultat = "ÉCHEC : $($_.Exception.Message)" }
    }
}
$results | Format-Table -AutoSize
