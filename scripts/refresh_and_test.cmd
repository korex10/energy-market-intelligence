@echo off
rem One-click: refresh from the EIA API (no fallback), then install pytest if missing (owner-approved 28 Nov 2026) and run the tests.
setlocal
cd /d "%~dp0.."
if not exist output mkdir output
if not defined EMI_DB_PATH set EMI_DB_PATH=%LOCALAPPDATA%\emi\energy.db
if not exist "%LOCALAPPDATA%\emi" mkdir "%LOCALAPPDATA%\emi"
set LOG=output\refresh_and_test.log
> "%LOG%" echo === refresh_and_test %DATE% %TIME% ===
echo --- refresh --source api --- >> "%LOG%"
python -m emi refresh --source api --no-llm >> "%LOG%" 2>&1
echo exit=%ERRORLEVEL% >> "%LOG%"
echo --- tests --- >> "%LOG%"
python -c "import pytest" 2>nul || python -m pip install --user pytest >> "%LOG%" 2>&1
python -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
echo exit=%ERRORLEVEL% >> "%LOG%"
echo === end === >> "%LOG%"
echo Finished. Results saved to output\refresh_and_test.log. This window closes in 5 seconds.
timeout /t 5 >nul
