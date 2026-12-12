@echo off
rem Builds the email for the latest briefing WITHOUT sending it: writes output\latest_email.eml (open it in Outlook or Mail).
setlocal
cd /d "%~dp0.."
python -m emi email --dry-run > output\preview_email.log 2>&1
type output\preview_email.log
timeout /t 8 >nul
