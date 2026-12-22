<#
Turns the laptop's automatic website updates on or off.

  .\laptop\schedule.ps1 on       start updating at 9:15, every 30 minutes, and 15:30, Monday to Friday
  .\laptop\schedule.ps1 off      stop
  .\laptop\schedule.ps1 status   show whether it is on, the last result and the recent log
  .\laptop\schedule.ps1 run      update once now, even if the market is closed
#>
param([ValidateSet('on', 'off', 'status', 'run')][string]$Action = 'status')

$ErrorActionPreference = 'Stop'
$taskName = 'NSE GEX website update'
$root = Split-Path $PSScriptRoot -Parent
$log = Join-Path $root 'output\site_update.log'
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue

if ($Action -eq 'on') {
    if ((Get-TimeZone).BaseUtcOffset.TotalMinutes -ne 330) {
        throw 'Windows is not set to Indian time, so the updates would run at the wrong hours.'
    }
    $python = python -c "import sys; print(sys.executable)"
    if (-not $python) { throw 'Python was not found. Install it, then run: pip install -r requirements.txt' }
    # pythonw is Python without a console window, so nothing pops up at each update.
    $pythonw = Join-Path (Split-Path $python -Parent) 'pythonw.exe'
    $arguments = 'update_site.py --push --log output\site_update.log'
    $command = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $root

    $weekdays = 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'
    $times = @(0..12 | ForEach-Object { (Get-Date '09:15').AddMinutes(30 * $_) }) + (Get-Date '15:30')
    $triggers = $times | ForEach-Object { New-ScheduledTaskTrigger -Weekly -DaysOfWeek $weekdays -At $_ }
    # StartWhenAvailable runs a missed update once the laptop is awake again.
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
    Register-ScheduledTask -TaskName $taskName -Action $command -Trigger $triggers -Settings $settings `
        -Description 'Updates the NSE GEX website during market hours.' -Force | Out-Null
    "On. Next update: $((Get-ScheduledTaskInfo -TaskName $taskName).NextRunTime)"
    'The laptop must be on, awake and signed in to Windows. NSE holidays are skipped automatically.'
}
elseif ($Action -eq 'off') {
    if ($task) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
    'Off. The website stays up and keeps showing its last levels.'
}
elseif ($Action -eq 'run') {
    Push-Location $root
    try { python update_site.py --force --push } finally { Pop-Location }
}
else {
    if ($task) {
        $info = Get-ScheduledTaskInfo -TaskName $taskName
        "On. Last run: $($info.LastRunTime) (result $($info.LastTaskResult), 0 is success). Next: $($info.NextRunTime)"
    }
    else { 'Off.' }
    if (Test-Path $log) { ''; 'Recent log:'; Get-Content $log -Tail 12 }
}
