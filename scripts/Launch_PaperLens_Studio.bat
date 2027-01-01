@echo off
chcp 65001 >nul
setlocal EnableExtensions

:: PaperLens Local Studio - Windows 1-Click Launcher (Zero CLI required)
:: Double-click this file to open PaperLens Studio in your browser.
:: Optional: drag & drop a .sqlite database file onto this .bat to open that DB directly!

set "PYTHONUTF8=1"
set "SCRIPT_DIR=%~dp0"
set "DB_PATH=%~1"

echo ============================================================
echo   PaperLens Local Studio - 100%% Local Academic Engine
echo ============================================================
echo.

:: Locate Python 3.10+
set "PY_CMD="
where py >nul 2>&1
if %ERRORLEVEL%==0 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
    if %ERRORLEVEL%==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>&1
    if %ERRORLEVEL%==0 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
        if %ERRORLEVEL%==0 set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    echo [ERROR] Python 3.10+ was not found on your PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo (Be sure to check "Add Python to PATH" during installation.)
    echo.
    pause
    exit /b 1
)

:: Decide how to invoke PaperLens (local repo src/ OR installed pip package)
set "RUN_LOCAL=0"
if exist "%SCRIPT_DIR%..\src\paperlens\cli.py" (
    set "PYTHONPATH=%SCRIPT_DIR%..\src"
    set "RUN_LOCAL=1"
) else (
    %PY_CMD% -c "import paperlens" >nul 2>&1
    if not %ERRORLEVEL%==0 (
        echo [INFO] Installing paperlens[pdf] from PyPI...
        %PY_CMD% -m pip install -U "paperlens[pdf]"
        if not %ERRORLEVEL%==0 (
            echo [WARN] Falling back to zero-dependency paperlens install...
            %PY_CMD% -m pip install -U paperlens
        )
    )
)

:: Choose default DB path if none was dragged onto the launcher
if not defined DB_PATH (
    if exist "%SCRIPT_DIR%..\data\sample_db.sqlite" (
        set "DB_PATH=%SCRIPT_DIR%..\data\sample_db.sqlite"
    ) else (
        set "DB_PATH=%USERPROFILE%\PaperLens\my_library.sqlite"
        if not exist "%USERPROFILE%\PaperLens" mkdir "%USERPROFILE%\PaperLens"
    )
)

echo [DB]   %DB_PATH%
echo [URL]  http://127.0.0.1:8765/
echo [TIP]  Keep this window open while using PaperLens Studio.
echo        Press Ctrl+C to stop the local server safely.
echo.

%PY_CMD% -m paperlens.cli serve --db "%DB_PATH%" --port 8765 --lang zh
if not %ERRORLEVEL%==0 (
    echo.
    echo [ERROR] PaperLens Studio exited with an error. See message above.
    pause
)
endlocal
