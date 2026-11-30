<#
.SYNOPSIS
  Register a per-user logon task that runs the PseudoCheck supervisor hidden,
  with no run-time limit, on battery too, and restarted if it ever fails.

.EXAMPLE
  powershell -NoProfile -File register-task.ps1 -StartScript D:\bot\start-pseudocheck.ps1
#>
param(
    [Parameter(Mandatory = $true)][string]$StartScript,
    [string]$TaskName = 'PseudoCheck'
)

$ErrorActionPreference = 'Stop'
$StartScript = (Resolve-Path -LiteralPath $StartScript).Path
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

# -ExecutionPolicy Bypass applies to this one process only; the machine policy
# is left unchanged.
$argument = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}"' -f $StartScript
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argument
# Logon starts it; the 5-minute repetition is a watchdog. While the supervisor
# runs, MultipleInstances=IgnoreNew (and its mutex) make the extra starts no-ops;
# if it was ever killed, the next tick brings it back.
$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$watchdogTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$trigger = @($logonTrigger, $watchdogTrigger)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settingsParams = @{
    AllowStartIfOnBatteries    = $true
    DontStopIfGoingOnBatteries = $true
    StartWhenAvailable         = $true
    ExecutionTimeLimit         = [TimeSpan]::Zero
    RestartCount               = 999
    RestartInterval            = (New-TimeSpan -Minutes 1)
    MultipleInstances          = 'IgnoreNew'
}
$settings = New-ScheduledTaskSettingsSet @settingsParams

$taskParams = @{
    TaskName    = $TaskName
    Action      = $action
    Trigger     = $trigger
    Principal   = $principal
    Settings    = $settings
    Description = 'PseudoCheck QQ bot (QwenPaw) supervisor'
    Force       = $true
}
Register-ScheduledTask @taskParams | Out-Null
Write-Output "registered task '$TaskName' for $user -> $StartScript"
