@echo off
rem Run by Windows Task Scheduler (see schedule_daily_refresh.cmd). No window input needed.
rem Refreshes the data, builds the report and, if email is set up in .env, emails it.
setlocal
cd /d "%~dp0.."
if not exist output mkdir output
if not defined EMI_DB_PATH set EMI_DB_PATH=%LOCALAPPDATA%\emi\energy.db
if not exist "%LOCALAPPDATA%\emi" mkdir "%LOCALAPPDATA%\emi"
set LOG=output\scheduled_refresh.log
>> "%LOG%" echo === scheduled_refresh %DATE% %TIME% ===
python -m emi refresh --no-llm --email >> "%LOG%" 2>&1
>> "%LOG%" echo exit=%ERRORLEVEL%
