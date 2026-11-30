<#
.SYNOPSIS
  Stop the PseudoCheck supervisor and the QwenPaw processes it started.

.EXAMPLE
  powershell -NoProfile -File stop-supervised.ps1 -QwenPawExe D:\bot\env\Scripts\qwenpaw.exe
#>
param(
    [Parameter(Mandatory = $true)][string]$QwenPawExe
)

$ErrorActionPreference = 'Stop'
$envRoot = Split-Path -Parent (Split-Path -Parent (Resolve-Path -LiteralPath $QwenPawExe).Path)
if (-not $envRoot -or $envRoot.Length -lt 4) { throw "refusing to match processes under '$envRoot'" }

# 1. the supervisor loop, so it does not restart the app
$supervisors = Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe' OR Name = 'pwsh.exe'" |
    Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and
                   ($_.CommandLine -like '*run-supervised.ps1*' -or $_.CommandLine -like '*start-qwenpaw.ps1*') }
foreach ($p in $supervisors) {
    Write-Output "stopping supervisor pid $($p.ProcessId)"
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}

# 2. qwenpaw and its Python children (MCP servers) from this environment only
$apps = Get-CimInstance Win32_Process |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($envRoot, [System.StringComparison]::OrdinalIgnoreCase) }
foreach ($p in $apps) {
    Write-Output "stopping $($p.Name) pid $($p.ProcessId)"
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
if (-not $supervisors -and -not $apps) { Write-Output 'nothing running' }
