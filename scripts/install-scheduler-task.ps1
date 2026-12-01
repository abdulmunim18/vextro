<#
.SYNOPSIS
Keeps the VEXTRO 12-hour scraper scheduler running with Windows Task Scheduler.

.DESCRIPTION
Registers the task "VEXTRO Scraper Scheduler" for the current user. While
this user is logged in, Windows runs scripts\start-vextro-scheduler.ps1 every
few minutes. If the scheduler is already running, nothing happens. If it is
not, for example after a restart or a crash, the script starts it.

The first check is about one minute after registration. If a crawl is due,
it then starts. A full crawl takes several hours, contacts the marketplaces
and saves prices to the configured database. The script also starts the API
if it is not running. It does not start PostgreSQL. Crawls wait until the
database is available.

Nothing is installed and no password is stored.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler-task.ps1 -WhatIf

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler-task.ps1

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\install-scheduler-task.ps1 -Remove
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    # How often Windows checks that the scheduler is running.
    [ValidateRange(5, 60)]
    [int]$CheckMinutes = 10,

    # Remove the task instead of creating it.
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

$taskName = "VEXTRO Scraper Scheduler"
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $repositoryRoot "backend\.venv\Scripts\python.exe"
$startScript = Join-Path $PSScriptRoot "start-vextro-scheduler.ps1"

if ($Remove) {
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        if ($PSCmdlet.ShouldProcess($taskName, "Remove the scheduled task")) {
            Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
            Write-Output "Removed the task '$taskName'. It will not start the scheduler again."
            Write-Output "A scheduler that is already running may continue until it is stopped or you sign out."
        }
    }
    else {
        Write-Output "There is no task named '$taskName'."
    }
    return
}

foreach ($requiredPath in @($pythonPath, $startScript)) {
    if (-not (Test-Path -LiteralPath $requiredPath)) {
        throw "A required VEXTRO file is missing: $requiredPath"
    }
}

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$startScript`" -SkipStartupDelay" `
    -WorkingDirectory $repositoryRoot

# Task Scheduler's "restart on failure" does not reliably react when a script
# exits with an error. A repeating check also covers sign-in and, unlike a
# logon trigger, does not need administrator rights.
$trigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $CheckMinutes)

# The default limit stops a task after three days. Zero means no limit.
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew

if ($PSCmdlet.ShouldProcess($taskName, "Check every $CheckMinutes minutes that the 12-hour scraper scheduler is running")) {
    Register-ScheduledTask `
        -TaskName $taskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Description "Keeps the VEXTRO 12-hour scraper scheduler running." `
        -Force | Out-Null

    Write-Output "Registered '$taskName'. Windows checks it every $CheckMinutes minutes while you are logged in."
    Write-Output "First check: $((Get-ScheduledTaskInfo -TaskName $taskName).NextRunTime)"
    Write-Output "Log: $(Join-Path $repositoryRoot '.runtime\scraper-scheduler.log')"
    Write-Output "Remove it again with: powershell -ExecutionPolicy Bypass -File scripts\install-scheduler-task.ps1 -Remove"
}
