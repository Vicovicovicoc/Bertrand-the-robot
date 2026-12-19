import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer, Signal


def active_executable_name() -> str | None:
    """Return only the foreground process executable name, never its window text."""
    if sys.platform != "win32":
        return None

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    window = user32.GetForegroundWindow()
    if not window:
        return None
    process_id = wintypes.DWORD()
    if not user32.GetWindowThreadProcessId(window, ctypes.byref(process_id)):
        return None

    process = kernel32.OpenProcess(0x1000, False, process_id.value)
    if not process:
        return None
    try:
        path_buffer = ctypes.create_unicode_buffer(32768)
        path_length = wintypes.DWORD(len(path_buffer))
        if not kernel32.QueryFullProcessImageNameW(
            process,
            0,
            path_buffer,
            ctypes.byref(path_length),
        ):
            return None
        return path_buffer.value.rsplit("\\", maxsplit=1)[-1].casefold()
    finally:
        kernel32.CloseHandle(process)


class ActiveApplicationMonitor(QObject):
    application_changed = Signal(object)

    _IGNORED_EXECUTABLES = {
        "python.exe",
        "pythonw.exe",
        "bertrand.exe",
        "bertranddesktop.exe",
        "bertrandparametres.exe",
    }

    def __init__(self, interval_ms: int = 750, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._last_application: str | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self._check)

    def start(self) -> None:
        self._last_application = "\x00"
        self._timer.start()
        self._check()

    def refresh(self) -> None:
        self._last_application = "\x00"
        self._check()

    def stop(self) -> None:
        self._timer.stop()

    def _check(self) -> None:
        executable = active_executable_name()
        if executable is not None:
            executable = executable.casefold()
        if executable in self._IGNORED_EXECUTABLES:
            executable = None
        if executable != self._last_application:
            self._last_application = executable
            self.application_changed.emit(executable)
