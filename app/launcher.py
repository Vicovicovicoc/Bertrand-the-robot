import subprocess
import sys
from pathlib import Path


def launch_settings() -> None:
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve().with_name(
            "BertrandParametres.exe"
        )
        if not executable.is_file():
            raise FileNotFoundError(
                "Placez BertrandParametres.exe dans le même dossier que Bertrand.exe."
            )
        command = [str(executable)]
    else:
        entry_point = Path(__file__).resolve().parents[1] / "settings_main.py"
        command = [sys.executable, str(entry_point)]
    subprocess.Popen(command)
