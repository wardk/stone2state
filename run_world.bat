@echo off
setlocal
cd /d "%~dp0"
rem World generation defaults are in world.toml.
rem Command-line options and WORLD_* environment variables override them.
if not defined WORLD_VIEWER_PORT set "WORLD_VIEWER_PORT=8000"

set "PYTHON_EXE="

if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"

if not defined PYTHON_EXE for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%P"

if not defined PYTHON_EXE for /f "delims=" %%P in ('where python.exe 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%P"

if not defined PYTHON_EXE if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" set "PYTHON_EXE=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if not defined PYTHON_EXE (
    echo Python 3 could not be found.
    echo Install Python or create .venv in this project, then try again.
    exit /b 1
)

echo Using: %PYTHON_EXE%
"%PYTHON_EXE%" -c "import numpy" >nul 2>&1
if errorlevel 1 (
    echo NumPy is not available for this Python installation.
    echo Run: "%PYTHON_EXE%" -m pip install -r requirements.txt
    exit /b 1
)

echo.
echo Generating world...
"%PYTHON_EXE%" -m backend.export ^
    --config world.toml ^
    %*
if errorlevel 1 exit /b 1

echo.
echo World viewer: http://localhost:%WORLD_VIEWER_PORT%/frontend/
echo Press Ctrl+C to stop the server.
echo.
"%PYTHON_EXE%" -m backend.regional_server "%WORLD_VIEWER_PORT%"
