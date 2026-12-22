# Creates a Windows scheduled task that runs the room finder every 30 minutes (silently),
# for every area in config.toml. Output goes to data\run.log.
# Remove it any time with:  Unregister-ScheduledTask -TaskName "RoomFinder" -Confirm:$false
$dir = $PSScriptRoot
$action = New-ScheduledTaskAction -Execute "$dir\.venv\Scripts\pythonw.exe" -Argument "`"$dir\run.py`" --log" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "RoomFinder" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Scrapling room finder: new rooms in the areas of config.toml -> Telegram" -Force | Out-Null
Write-Host "Task created. Next run:" (Get-ScheduledTaskInfo -TaskName "RoomFinder").NextRunTime
