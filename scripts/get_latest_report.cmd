@echo off
rem Push-button briefing: refresh the data (EIA API, falling back to the mirror, then the sample),
rem run every data check, build the HTML report and open it. Double-click to run.
setlocal
cd /d "%~dp0.."
if not exist output mkdir output
if not defined EMI_DB_PATH set EMI_DB_PATH=%LOCALAPPDATA%\emi\energy.db
if not exist "%LOCALAPPDATA%\emi" mkdir "%LOCALAPPDATA%\emi"
set LOG=output\get_latest_report.log
echo Getting the latest energy prices and building the briefing...
> "%LOG%" echo === get_latest_report %DATE% %TIME% ===
python -m emi refresh --no-llm >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%
echo exit=%RC% >> "%LOG%"
type "%LOG%"
if %RC%==0 (
  for /f "delims=" %%F in ('dir /b /o-d output\energy_market_report_*.html') do (start "" "output\%%F" & goto opened)
)
echo.
echo No report was published. See output\get_latest_report.log for the reason.
:opened
echo.
echo Finished. This window closes in 10 seconds.
timeout /t 10 >nul
