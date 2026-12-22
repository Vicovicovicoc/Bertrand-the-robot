@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=%~dp0.venv\Scripts\python.exe"
set "DISTPATH=%~dp0dist\release-v6"
set "BUILDPATH=%~dp0build\release-v6"
if not exist "%PYTHON%" (
    echo ERROR: .venv\Scripts\python.exe is missing.
    echo Create the project environment and install requirements-build.txt first.
    exit /b 1
)

"%PYTHON%" -m pip install -r requirements-build.txt
if errorlevel 1 (
    echo ERROR: Could not install build requirements.
    exit /b 1
)

set "AI_ARGS="
"%PYTHON%" -c "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('llama_cpp') else 1)" >nul 2>nul
if errorlevel 1 (
    echo WARNING: llama-cpp-python is not installed in .venv. Bertrand.exe will not include the local AI engine.
) else (
    set "AI_ARGS=--collect-all llama_cpp"
)

"%PYTHON%" -m PyInstaller --noconfirm --windowed --onefile --name Bertrand --distpath "%DISTPATH%" --workpath "%BUILDPATH%\Bertrand" --add-data "%~dp0assets\bertrand-default.png;assets" %AI_ARGS% main.py
if errorlevel 1 (
    echo ERROR: Bertrand.exe build failed.
    exit /b 1
)

"%PYTHON%" -m PyInstaller --noconfirm --windowed --onefile --name BertrandParametres --distpath "%DISTPATH%" --workpath "%BUILDPATH%\BertrandParametres" --add-data "%~dp0assets\bertrand-default.png;assets" settings_main.py
if errorlevel 1 (
    echo ERROR: BertrandParametres.exe build failed.
    exit /b 1
)

echo Executables created in dist\release-v6.
exit /b 0
