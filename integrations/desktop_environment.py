import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication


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
    window_handles_changed = Signal(object)
    full_window_rects_changed = Signal(object)

    def __init__(self, interval_ms: int = 500, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self._poll)
        self._last_cursor: tuple[int, int] | None = None
        self._last_windows: tuple[tuple[int, int, int, int, int], ...] | None = None
        self._last_full_windows: tuple[tuple[int, int, int, int, int], ...] = ()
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
            self.window_handles_changed.emit(windows)
            self.full_window_rects_changed.emit(self._last_full_windows)

    @staticmethod
    def _read_cursor() -> tuple[int, int] | None:
        point = QCursor.pos()
        return point.x(), point.y()

    def _read_windows(self) -> tuple[tuple[int, int, int, int, int], ...]:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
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
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

        own_pid = kernel32.GetCurrentProcessId()
        results: list[tuple[int, int, int, int, int]] = []
        full_results: list[tuple[int, int, int, int, int]] = []
        front_windows: list[QRect] = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )

        def collect(hwnd: int, _parameter: int) -> bool:
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            cloaked = wintypes.DWORD()
            cloak_status = dwmapi.DwmGetWindowAttribute(
                hwnd,
                14,
                ctypes.byref(cloaked),
                ctypes.sizeof(cloaked),
            )
            if cloak_status == 0 and cloaked.value:
                return True
            process_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
            if process_id.value == own_pid or process_id.value in self._ignored_pids:
                return True
            native_rect = wintypes.RECT()
            status = dwmapi.DwmGetWindowAttribute(
                hwnd,
                9,
                ctypes.byref(native_rect),
                ctypes.sizeof(native_rect),
            )
            if status != 0 and not user32.GetWindowRect(
                hwnd,
                ctypes.byref(native_rect),
            ):
                return True
            rect = self._logical_window_rect(hwnd, native_rect)
            full_results.append((int(hwnd), *rect))
            window_rect = QRect(*rect)
            visible_rectangles = self._visible_rectangles(
                window_rect,
                front_windows,
            )
            for visible_rect in visible_rectangles:
                if visible_rect.width() >= 12 and visible_rect.height() >= 12:
                    results.append(
                        (
                            int(hwnd),
                            visible_rect.left(),
                            visible_rect.top(),
                            visible_rect.width(),
                            visible_rect.height(),
                        )
                    )
            front_windows.extend(visible_rectangles)
            return True

        callback = callback_type(collect)
        if not user32.EnumWindows(callback, 0):
            self._last_full_windows = ()
            return ()
        self._last_full_windows = tuple(full_results)
        return tuple(results)

    @staticmethod
    def _visible_rectangles(
        window: QRect,
        occluders: list[QRect],
    ) -> tuple[QRect, ...]:
        fragments = [QRect(window)]
        for occluder in occluders:
            next_fragments: list[QRect] = []
            for fragment in fragments:
                overlap = fragment.intersected(occluder)
                if overlap.isEmpty():
                    next_fragments.append(fragment)
                    continue
                if overlap.top() > fragment.top():
                    next_fragments.append(
                        QRect(
                            fragment.left(),
                            fragment.top(),
                            fragment.width(),
                            overlap.top() - fragment.top(),
                        )
                    )
                if overlap.bottom() < fragment.bottom():
                    next_fragments.append(
                        QRect(
                            fragment.left(),
                            overlap.bottom() + 1,
                            fragment.width(),
                            fragment.bottom() - overlap.bottom(),
                        )
                    )
                if overlap.left() > fragment.left():
                    next_fragments.append(
                        QRect(
                            fragment.left(),
                            overlap.top(),
                            overlap.left() - fragment.left(),
                            overlap.height(),
                        )
                    )
                if overlap.right() < fragment.right():
                    next_fragments.append(
                        QRect(
                            overlap.right() + 1,
                            overlap.top(),
                            fragment.right() - overlap.right(),
                            overlap.height(),
                        )
                    )
                if len(next_fragments) > 32:
                    return ()
            fragments = next_fragments
            if not fragments:
                return ()
        return tuple(fragments)

    @staticmethod
    def _logical_window_rect(hwnd: int, native_rect: wintypes.RECT) -> tuple[int, int, int, int]:
        class MonitorInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32),
            ]

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(MonitorInfo),
        ]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        monitor = user32.MonitorFromWindow(hwnd, 2)
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        screen = None
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            device_name = info.szDevice.rstrip("\x00").casefold()
            screen = next(
                (
                    candidate
                    for candidate in QGuiApplication.screens()
                    if candidate.name().casefold() == device_name
                ),
                None,
            )
        if screen is None:
            screen = QGuiApplication.primaryScreen()

        scale = screen.devicePixelRatio() if screen is not None else 1.0
        if screen is not None and monitor and info.cbSize:
            logical_origin = screen.geometry().topLeft()
            origin_x = info.rcMonitor.left
            origin_y = info.rcMonitor.top
            left = logical_origin.x() + round((native_rect.left - origin_x) / scale)
            top = logical_origin.y() + round((native_rect.top - origin_y) / scale)
        else:
            left = round(native_rect.left / scale)
            top = round(native_rect.top / scale)
        width = round((native_rect.right - native_rect.left) / scale)
        height = round((native_rect.bottom - native_rect.top) / scale)
        return left, top, max(1, width), max(1, height)
