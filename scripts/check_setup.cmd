@echo off
rem Checks Python, packages and whether EIA_API_KEY is configured (presence only, never the value).
setlocal
cd /d "%~dp0.."
if not exist output mkdir output
set LOG=output\check_setup.log
> "%LOG%" echo === check_setup %DATE% %TIME% ===
echo --- python on PATH --- >> "%LOG%"
where python >> "%LOG%" 2>&1
where py >> "%LOG%" 2>&1
python --version >> "%LOG%" 2>&1
echo --- packages --- >> "%LOG%"
python -c "import pandas, numpy; print('pandas', pandas.__version__, '/ numpy', numpy.__version__)" >> "%LOG%" 2>&1
python -c "import pytest; print('pytest', pytest.__version__)" >> "%LOG%" 2>&1
python -c "import sqlite3; print('sqlite', sqlite3.sqlite_version)" >> "%LOG%" 2>&1
echo --- credential presence (value never printed) --- >> "%LOG%"
python -c "import os; print('Windows environment variable EIA_API_KEY:', 'present' if os.environ.get('EIA_API_KEY') else 'absent')" >> "%LOG%" 2>&1
python -c "import re,pathlib; p=pathlib.Path('.env'); t=p.read_text(encoding='utf-8') if p.exists() else ''; print('.env file:', 'exists' if p.exists() else 'missing', '/ EIA_API_KEY in .env:', 'present' if re.search(r'(?m)^EIA_API_KEY=\S+', t) else 'absent')" >> "%LOG%" 2>&1
echo --- network --- >> "%LOG%"
python -c "import urllib.request; r=urllib.request.urlopen('https://api.eia.gov/v2/', timeout=15); print('api.eia.gov reachable, HTTP', r.status)" >> "%LOG%" 2>&1
echo === end === >> "%LOG%"
echo Check finished. Results saved to output\check_setup.log. This window closes in 5 seconds.
timeout /t 5 >nul
