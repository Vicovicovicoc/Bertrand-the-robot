import sys
from pathlib import Path


APP_NAME = "BertrandDesktop"


def set_startup_enabled(enabled: bool) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Le lancement automatique est disponible uniquement sous Windows.")

    try:
        import winreg
    except ImportError as error:
        raise RuntimeError("Le registre Windows n'est pas accessible.") from error

    registry_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            registry_path,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                executable = Path(sys.executable).resolve()
                if getattr(sys, "frozen", False):
                    if executable.name.casefold() == "bertrandparametres.exe":
                        executable = executable.with_name("Bertrand.exe")
                    command = f'"{executable}"'
                else:
                    script = Path(__file__).resolve().parents[1] / "main.py"
                    command = f'"{executable}" "{script}"'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
    except OSError as error:
        raise RuntimeError(f"Impossible de modifier le lancement automatique : {error}") from error
