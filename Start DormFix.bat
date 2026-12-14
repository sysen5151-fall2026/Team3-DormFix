@echo off
setlocal
cd /d "%~dp0"
if exist "runtime\python.exe" (
    "runtime\python.exe" -B -X utf8 "run.py" %*
    goto done
)
py -3 -c "import sqlite3,sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if not errorlevel 1 (
    py -3 -B -X utf8 "run.py" %*
    goto done
)
python -c "import sqlite3,sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if not errorlevel 1 (
    python -B -X utf8 "run.py" %*
    goto done
)
echo Install Python 3.12 with SQLite support, then run this launcher again.
echo See README.md for setup instructions.
pause
exit /b 1
:done
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
