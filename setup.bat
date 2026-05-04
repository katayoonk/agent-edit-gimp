@echo off
echo =====================================
echo  AgentEdit Setup Script (Windows)
echo =====================================
echo.

:: Get project directory (where this script lives)
set PROJECT_DIR=%~dp0
:: Remove trailing backslash
set PROJECT_DIR=%PROJECT_DIR:~0,-1%
echo Project directory: %PROJECT_DIR%

:: ---- Create .env from .env.example if missing ----
if not exist "%PROJECT_DIR%\.env" (
    if exist "%PROJECT_DIR%\.env.example" (
        copy "%PROJECT_DIR%\.env.example" "%PROJECT_DIR%\.env"
        echo Created .env from .env.example
    ) else (
        echo OPENAI_API_KEY=your-key-here > "%PROJECT_DIR%\.env"
        echo PYTHON_PATH=C:\path\to\python311\python.exe >> "%PROJECT_DIR%\.env"
        echo Created blank .env
    )
) else (
    echo .env already exists - skipping
)

:: ---- Remove PROJECT_DIR from .env (marker file handles it) ----
powershell -Command "(Get-Content '%PROJECT_DIR%\.env') | Where-Object {$_ -notmatch '^PROJECT_DIR='} | Set-Content '%PROJECT_DIR%\.env'"

:: ---- Auto-detect Python ----
set PYTHON_FOUND=
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
) do (
    if exist %%P (
        if not defined PYTHON_FOUND (
            set PYTHON_FOUND=%%~P
        )
    )
)

if not defined PYTHON_FOUND (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PYTHON_FOUND (
            set PYTHON_FOUND=%%P
        )
    )
)

if defined PYTHON_FOUND (
    echo Detected Python at: %PYTHON_FOUND%
    powershell -Command "(Get-Content '%PROJECT_DIR%\.env') -replace 'PYTHON_PATH=.*', 'PYTHON_PATH=%PYTHON_FOUND%' | Set-Content '%PROJECT_DIR%\.env'"
    echo Updated PYTHON_PATH in .env
) else (
    echo WARNING: Python not auto-detected. Set PYTHON_PATH manually in .env
)

:: ---- Create required directories ----
if not exist "%PROJECT_DIR%\results\outputs" (
    mkdir "%PROJECT_DIR%\results\outputs"
    echo Created results\outputs directory
)
if not exist "%PROJECT_DIR%\benchmark\images" (
    mkdir "%PROJECT_DIR%\benchmark\images"
    echo Created benchmark\images directory
)

:: ---- Create marker file ----
type nul > "%PROJECT_DIR%\.agentdit_root"
echo Created .agentdit_root marker file

:: ---- Set up GIMP plugin symlink ----
set GIMP_PLUGIN_DIR=%APPDATA%\GIMP\3.2\plug-ins
set LINK_TARGET=%PROJECT_DIR%\gimp-plugin\agent_edit
set LINK_NAME=%GIMP_PLUGIN_DIR%\agent_edit

echo.
echo Setting up GIMP plugin symlink...

:: Create GIMP plug-ins dir if missing
if not exist "%GIMP_PLUGIN_DIR%" (
    mkdir "%GIMP_PLUGIN_DIR%"
)

:: Remove existing link or folder
if exist "%LINK_NAME%" (
    echo Removing existing plugin folder/link...
    rmdir "%LINK_NAME%" 2>nul
    rmdir /s /q "%LINK_NAME%" 2>nul
)

:: Create symlink
mklink /D "%LINK_NAME%" "%LINK_TARGET%"
if %errorlevel% == 0 (
    echo GIMP plugin symlink created successfully!
) else (
    echo.
    echo WARNING: Symlink creation failed.
    echo Run Command Prompt as Administrator, then rerun setup.bat.
    echo Or remove any existing plugin folder/link and manually run:
    echo mklink /D "%LINK_NAME%" "%LINK_TARGET%"
)

:: ---- Install Python dependencies ----
echo.
if defined PYTHON_FOUND (
    echo Installing Python dependencies...
    "%PYTHON_FOUND%" -m pip install -r "%PROJECT_DIR%\requirements.txt"
) else (
    echo Skipping dependency install because Python was not detected.
    echo After setting PYTHON_PATH in .env, run:
    echo    python -m pip install -r "%PROJECT_DIR%\requirements.txt"
)

echo.
echo =====================================
echo  Setup complete!
echo =====================================
echo.
echo Next steps:
echo 1. Edit .env and set your OPENAI_API_KEY
echo 2. Verify PYTHON_PATH in .env is correct
echo 3. Launch GIMP from Command Prompt:
echo    "C:\path\to\GIMP 3\bin\gimp.exe"
echo 4. Open any image in GIMP
echo 5. Go to Filters -^> Agent -^> Agent Edit
echo.
pause
