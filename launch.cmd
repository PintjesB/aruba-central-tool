@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

rem Use an existing supported Python installation; no install or update is performed.
set "PYTHON_EXE="
set "PYTHON_ARGS="
if exist ".venv\Scripts\python.exe" call :candidate "%CD%\.venv\Scripts\python.exe"
if not defined PYTHON_EXE call :candidate py -3
if not defined PYTHON_EXE if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" call :candidate "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYTHON_EXE call :candidate python
if not defined PYTHON_EXE (
    echo Python 3.11 or newer is required. Install Python from python.org or activate a suitable environment.
    popd
    if not defined CI pause
    exit /b 1
)

if not defined USERPROFILE (
    echo USERPROFILE is not set. Cannot locate the private workspace.
    popd
    if not defined CI pause
    exit /b 1
)
set "WORKSPACE=%USERPROFILE%\.aruba-central-tool"
if not exist "%WORKSPACE%\" mkdir "%WORKSPACE%"
if not exist "%WORKSPACE%\" (
    echo Cannot create the private workspace.
    popd
    if not defined CI pause
    exit /b 1
)

"%PYTHON_EXE%" %PYTHON_ARGS% -m aruba_central app --directory "%WORKSPACE%" %*
set "APP_EXIT=%ERRORLEVEL%"
popd
if not "%APP_EXIT%"=="0" (
    echo The application exited with code %APP_EXIT%.
    if not defined CI pause
)
exit /b %APP_EXIT%

:candidate
"%~1" %~2 -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 exit /b 0
set "PYTHON_EXE=%~1"
set "PYTHON_ARGS=%~2"
exit /b 0
