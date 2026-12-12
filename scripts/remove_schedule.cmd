@echo off
rem Removes the scheduled task created by schedule_daily_refresh.cmd.
schtasks /Delete /TN "Energy Market Intelligence - daily refresh" /F
pause
