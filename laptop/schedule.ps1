<#
Turns the laptop's automatic website updates on or off.

  .\laptop\schedule.ps1 on       start updating every 30 minutes from 9:15 to 15:45, Monday to Friday
  .\laptop\schedule.ps1 off      stop
  .\laptop\schedule.ps1 status   show whether it is on, the last result and the recent log
  .\laptop\schedule.ps1 run      update once now, even if the market is closed
  .\laptop\schedule.ps1 refresh  if it is on, leave out newly announced holidays (the updates do this themselves)
#>
param([ValidateSet('on', 'off', 'status', 'run', 'refresh')][string]$Action = 'status')

$ErrorActionPreference = 'Stop'
$taskName = 'NSE GEX website update'
$root = Split-Path $PSScriptRoot -Parent
$log = Join-Path $root 'output\site_update.log'
$skips = Join-Path $root 'output\wake_skips.txt'
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue

# Weekly triggers cannot leave out a date. So each time of day gets one trigger up to the next holiday, one from the
# day after it, and so on. The last has no end, so updates never stop if this is not refreshed.
function New-UpdateTriggers([datetime[]]$Holidays) {
    $weekdays = 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'
    $starts = @((Get-Date).Date) + @($Holidays | ForEach-Object { $_.AddDays(1) })
    for ($part = 0; $part -lt $starts.Count; $part++) {
        $end = if ($part -lt $Holidays.Count) { $Holidays[$part] } else { $null }
        if ($end -and $end -le $starts[$part]) { continue }
        foreach ($step in 0..13) {
            $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $weekdays -At $starts[$part].AddMinutes(555 + 30 * $step)
            if ($end) { $trigger.EndBoundary = $end.ToString('yyyy-MM-ddTHH:mm:ss') }
            $trigger
        }
    }
}

if ($Action -eq 'refresh' -and -not $task) { 'Off.' }
elseif ($Action -in 'on', 'refresh') {
    if ((Get-TimeZone).BaseUtcOffset.TotalMinutes -ne 330) {
        throw 'Windows is not set to Indian time, so the updates would run at the wrong hours.'
    }
    $python = python -c "import sys; print(sys.executable)"
    if (-not $python) { throw 'Python was not found. Install it, then run: pip install -r requirements.txt' }
    # pythonw is Python without a console window, so nothing pops up at each update.
    $pythonw = Join-Path (Split-Path $python -Parent) 'pythonw.exe'
    $arguments = 'update_site.py --push --scheduled --log output\site_update.log'
    $command = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $root

    Push-Location $root
    try { $found = python -m gex.laptop } finally { Pop-Location }
    if ($LASTEXITCODE) { throw 'The holiday list could not be read.' }
    $holidays = @("$found".Split(',') | Where-Object { $_ } | ForEach-Object { [datetime]$_ })
    $triggers = @(New-UpdateTriggers $holidays)
    # WakeToRun wakes the laptop from sleep. Windows allows that only as its power plan says, normally when plugged in.
    # StartWhenAvailable runs a missed update once the laptop is awake again.
    $settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
    Register-ScheduledTask -TaskName $taskName -Action $command -Trigger $triggers -Settings $settings `
        -Description 'Updates the NSE GEX website during market hours.' -Force | Out-Null
    New-Item -ItemType Directory -Force (Split-Path $skips -Parent) | Out-Null
    Set-Content $skips "$found"
    "On. Next update: $((Get-ScheduledTaskInfo -TaskName $taskName).NextRunTime). Holidays left out: $(if ($found) { $found } else { 'none known' })."
    'The laptop must be on or asleep and plugged in, and signed in to Windows.'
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
