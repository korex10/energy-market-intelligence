@echo off
rem Creates a Windows Task Scheduler task that runs scheduled_refresh.cmd every weekday at 07:30
rem (while you are signed in). Changes a system setting: run it only after the owner has approved it.
rem To remove the task later: remove_schedule.cmd
setlocal
set TASK=Energy Market Intelligence - daily refresh
schtasks /Create /TN "%TASK%" /TR "\"%~dp0scheduled_refresh.cmd\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 07:30 /F
if errorlevel 1 (echo Could not create the task.) else (echo Created "%TASK%": weekdays at 07:30. & schtasks /Query /TN "%TASK%")
pause
