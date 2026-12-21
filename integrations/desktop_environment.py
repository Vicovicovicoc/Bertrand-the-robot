import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Signal


def system_idle_seconds() -> float:
    if sys.platform != "win32":
        return 0.0

    class LastInputInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LastInputInfo)]
    user32.GetLastInputInfo.restype = wintypes.BOOL
    kernel32.GetTickCount.restype = wintypes.DWORD

    info = LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    elapsed_ms = (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return elapsed_ms / 1000.0


class DesktopEnvironmentMonitor(QObject):
    cursor_moved = Signal(object)
    windows_changed = Signal(object)

    def __init__(self, interval_ms: int = 500, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self._poll)
        self._last_cursor: tuple[int, int] | None = None
        self._last_windows: tuple[tuple[int, int, int, int, int], ...] | None = None
        self._ignored_pids: set[int] = set()

    def set_ignored_process_ids(self, process_ids: set[int]) -> None:
        self._ignored_pids = set(process_ids)

    def start(self) -> None:
        self._timer.start()
        self._poll()

    def stop(self) -> None:
        self._timer.stop()

    def _poll(self) -> None:
        if sys.platform != "win32":
            return
        cursor = self._read_cursor()
        if cursor is not None and cursor != self._last_cursor:
            self._last_cursor = cursor
            self.cursor_moved.emit(QPoint(*cursor))

        windows = self._read_windows()
        if windows != self._last_windows:
            self._last_windows = windows
            self.windows_changed.emit(tuple(QRect(*item[1:]) for item in windows))

    @staticmethod
    def _read_cursor() -> tuple[int, int] | None:
        point = wintypes.POINT()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL
        if not user32.GetCursorPos(ctypes.byref(point)):
            return None
        return point.x, point.y

    def _read_windows(self) -> tuple[tuple[int, int, int, int, int], ...]:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.EnumWindows.argtypes = [
            ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
            wintypes.LPARAM,
        ]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        kernel32.GetCurrentProcessId.restype = wintypes.DWORD

        own_pid = kernel32.GetCurrentProcessId()
        results: list[tuple[int, int, int, int, int]] = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )

        def collect(hwnd: int, _parameter: int) -> bool:
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            process_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
            if process_id.value == own_pid or process_id.value in self._ignored_pids:
                return True
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            if width < 120 or height < 40:
                return True
            results.append((int(hwnd), rect.left, rect.top, width, height))
            return True

        callback = callback_type(collect)
        if not user32.EnumWindows(callback, 0):
            return ()
        return tuple(results)
