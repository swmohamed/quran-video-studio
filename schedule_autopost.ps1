# Registers a Windows scheduled task that runs autopost.bat every 4 hours.
# Run once in PowerShell:  powershell -ExecutionPolicy Bypass -File schedule_autopost.ps1
# Remove it later with:    Unregister-ScheduledTask -TaskName QuranAutoPost -Confirm:$false
param([int]$Hours = 4, [string]$TaskName = "QuranAutoPost")
$bat = Join-Path $PSScriptRoot "autopost.bat"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$bat`" run" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Hours $Hours)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours $Hours)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "Quran Video Studio: make and post a Quran video every $Hours hours" -Force | Out-Null
Write-Host "Scheduled '$TaskName' every $Hours hours. Logs: output\autopost.log"
