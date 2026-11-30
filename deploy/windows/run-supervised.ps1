<#
.SYNOPSIS
  Keep a QwenPaw app (the PseudoCheck QQ bot) running: start it, and restart
  it with back-off whenever it exits. One instance per machine.

.EXAMPLE
  powershell -NoProfile -File run-supervised.ps1 -QwenPawExe D:\bot\env\Scripts\qwenpaw.exe -WorkDir D:\bot
#>
param(
    [Parameter(Mandatory = $true)][string]$QwenPawExe,
    [Parameter(Mandatory = $true)][string]$WorkDir,
    [string]$SecretDir = '',
    [string]$LogDir = '',
    [string]$BindHost = '127.0.0.1',
    [int]$Port = 8088,
    # Comma-separated user ids allowed to run /model, /daemon, /mission ...
    # from QQ. Empty = nobody (manage the bot from the local web console).
    [string]$CommandAdmins = ''
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $QwenPawExe)) { throw "qwenpaw not found: $QwenPawExe" }
if (-not $LogDir) { $LogDir = Join-Path $WorkDir 'logs' }
$tempDir = Join-Path $WorkDir 'tmp'
foreach ($dir in @($LogDir, $tempDir)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}

$env:TEMP = $tempDir
$env:TMP = $tempDir
$env:PYTHONIOENCODING = 'utf-8'
# An empty value would delete the variable on Windows and switch the command
# gate off, so "nobody" is spelled "none".
if ($CommandAdmins.Trim()) { $env:QWENPAW_COMMAND_ADMINS = $CommandAdmins }
else { $env:QWENPAW_COMMAND_ADMINS = 'none' }
if ($SecretDir) { $env:QWENPAW_SECRET_DIR = $SecretDir }

$mutex = New-Object System.Threading.Mutex($false, 'Local\PseudoCheckQwenPawSupervisor')
if (-not $mutex.WaitOne(0)) {
    exit 0
}

$supervisorLog = Join-Path $LogDir 'supervisor.log'
$consoleLog = Join-Path $LogDir 'qwenpaw-console.log'

function Write-Log([string]$message) {
    $line = '{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message
    Add-Content -LiteralPath $supervisorLog -Value $line -Encoding UTF8
}

function Limit-LogSize([string]$path, [long]$maxBytes) {
    if ((Test-Path -LiteralPath $path) -and (Get-Item -LiteralPath $path).Length -gt $maxBytes) {
        Move-Item -LiteralPath $path -Destination ($path + '.old') -Force
    }
}

$delaySeconds = 10
Set-Location -LiteralPath $WorkDir
try {
    while ($true) {
        Limit-LogSize $consoleLog 20MB
        Limit-LogSize $supervisorLog 5MB
        Write-Log "start (supervisor pid $PID): $QwenPawExe app --host $BindHost --port $Port"
        $started = Get-Date

        $argList = @('app', '--host', $BindHost, '--port', "$Port")
        # Native stderr must not become a terminating error in Windows PowerShell 5.1.
        $ErrorActionPreference = 'Continue'
        $script:lineCount = 0
        & $QwenPawExe @argList 2>&1 | ForEach-Object {
            Add-Content -LiteralPath $consoleLog -Value "$_" -Encoding UTF8
            $script:lineCount++
            if ($script:lineCount % 1000 -eq 0) { Limit-LogSize $consoleLog 20MB }
        }
        $exitCode = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'

        $ranFor = (Get-Date) - $started
        if ($ranFor.TotalMinutes -ge 10) { $delaySeconds = 10 }
        else { $delaySeconds = [Math]::Min($delaySeconds * 2, 300) }
        Write-Log ("exit code {0} after {1:N0} s; restarting in {2} s" -f $exitCode, $ranFor.TotalSeconds, $delaySeconds)
        Start-Sleep -Seconds $delaySeconds
    }
}
finally {
    $mutex.ReleaseMutex()
}
