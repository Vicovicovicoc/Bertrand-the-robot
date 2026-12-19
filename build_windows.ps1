$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $root

try {
    $python = Join-Path $root ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        throw "Environnement Python absent. Crée d'abord .venv et installe requirements-build.txt."
    }

    & $python -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) {
        throw "L'installation des dépendances de compilation a échoué."
    }

    & $python -c "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('llama_cpp') else 1)"
    $includeAiEngine = $LASTEXITCODE -eq 0
    if (-not $includeAiEngine) {
        Write-Warning "llama-cpp-python n'est pas installé dans .venv : Bertrand.exe sera compilé sans IA locale."
    }

    $aiArguments = @()
    if ($includeAiEngine) {
        $aiArguments = @("--collect-all", "llama_cpp")
    }

    $bertrandArguments = @(
        "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onefile",
        "--name", "Bertrand", "--distpath", ".\dist\release",
        "--workpath", ".\build\BertrandRelease"
    ) + $aiArguments + @("main.py")
    & $python @bertrandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "La compilation de Bertrand.exe a échoué."
    }

    $settingsArguments = @(
        "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onefile",
        "--name", "BertrandParametres", "--distpath", ".\dist\release",
        "--workpath", ".\build\BertrandParametresRelease", "settings_main.py"
    )
    & $python @settingsArguments
    if ($LASTEXITCODE -ne 0) {
        throw "La compilation de BertrandParametres.exe a échoué."
    }

    Write-Output "Executables créés dans dist\release."
}
finally {
    Pop-Location
}
