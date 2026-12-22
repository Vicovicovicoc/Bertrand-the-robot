#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

PYTHON="${PYTHON:-python3}"
VENV="$PROJECT_ROOT/.venv-macos"
DISTPATH="$PROJECT_ROOT/dist/release-v6-macos"
BUILDPATH="$PROJECT_ROOT/build/release-v6-macos"

if [[ ! -x "$VENV/bin/python" ]]; then
    "$PYTHON" -m venv "$VENV"
fi

PYTHON="$VENV/bin/python"
"$PYTHON" -m pip install -r requirements.txt -r requirements-build.txt

if [[ "${BERTRAND_WITH_LOCAL_AI:-0}" == "1" ]]; then
    CMAKE_ARGS="${CMAKE_ARGS:-} -DGGML_METAL=on" \
        "$PYTHON" -m pip install "llama-cpp-python>=0.3.16,<0.4"
fi

AI_ARGS=()
if "$PYTHON" -c "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('llama_cpp') else 1)"; then
    AI_ARGS+=(--collect-all llama_cpp)
fi

"$PYTHON" -m PyInstaller --noconfirm --clean --windowed --onedir \
    --name Bertrand \
    --osx-bundle-identifier com.bertrand.desktop \
    --distpath "$DISTPATH" \
    --workpath "$BUILDPATH/Bertrand" \
    --add-data "assets/bertrand-default.png:assets" \
    "${AI_ARGS[@]}" main.py

"$PYTHON" -m PyInstaller --noconfirm --clean --windowed --onedir \
    --name BertrandParametres \
    --osx-bundle-identifier com.bertrand.desktop.settings \
    --distpath "$DISTPATH" \
    --workpath "$BUILDPATH/BertrandParametres" \
    --add-data "assets/bertrand-default.png:assets" \
    settings_main.py

printf 'macOS apps created in %s\n' "$DISTPATH"
