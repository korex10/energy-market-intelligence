@echo off
rem Live verification of the direct EIA API path. Output is redacted by the pipeline; the key is never printed.
setlocal
cd /d "%~dp0.."
if not exist output mkdir output
if not defined EMI_DB_PATH set EMI_DB_PATH=%LOCALAPPDATA%\emi\energy.db
if not exist "%LOCALAPPDATA%\emi" mkdir "%LOCALAPPDATA%\emi"
set LOG=output\verify_api.log
> "%LOG%" echo === verify_api %DATE% %TIME% ===
echo database: %EMI_DB_PATH% >> "%LOG%"
echo --- 1. discover (EIA routes, facets, frequencies) --- >> "%LOG%"
python -m emi discover >> "%LOG%" 2>&1
echo exit=%ERRORLEVEL% >> "%LOG%"
echo --- 2. refresh --source api (no fallback) --- >> "%LOG%"
python -m emi refresh --source api --no-llm >> "%LOG%" 2>&1
echo exit=%ERRORLEVEL% >> "%LOG%"
echo --- 3. second refresh (idempotency) --- >> "%LOG%"
python -m emi refresh --source api --no-llm >> "%LOG%" 2>&1
echo exit=%ERRORLEVEL% >> "%LOG%"
echo --- 4. SQL checks --- >> "%LOG%"
python -m emi query data_freshness >> "%LOG%" 2>&1
python -m emi query latest_snapshot >> "%LOG%" 2>&1
python -m emi query run_history >> "%LOG%" 2>&1
echo --- 5. tests --- >> "%LOG%"
python -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
echo exit=%ERRORLEVEL% >> "%LOG%"
echo === end === >> "%LOG%"
echo Verification finished. Results saved to output\verify_api.log. This window closes in 5 seconds.
timeout /t 5 >nul
