import ctypes
import math
import sys
from ctypes import wintypes

from PySide6.QtCore import QRect
from PySide6.QtGui import QGuiApplication


_SYSTEM_PROCESSES = {
    "backgroundtaskhost.exe",
    "applicationframehost.exe",
    "control.exe",
    "csrss.exe",
    "dwm.exe",
    "eventvwr.exe",
    "explorer.exe",
    "lockapp.exe",
    "logonui.exe",
    "mmc.exe",
    "regedit.exe",
    "runtimebroker.exe",
    "searchapp.exe",
    "searchhost.exe",
    "services.exe",
    "sihost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "system",
    "systemsettings.exe",
    "taskmgr.exe",
    "taskhostw.exe",
    "textinputhost.exe",
    "widgets.exe",
    "winlogon.exe",
}


class WindowInteractionManager:
    @staticmethod
    def mouse_button_down() -> bool:
        if sys.platform != "win32":
            return False
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = ctypes.c_short
        return any(
            user32.GetAsyncKeyState(button) & 0x8000
            for button in (0x01, 0x02, 0x04)
        )

    @staticmethod
    def calculate_target(
        window: QRect,
        work_area: QRect,
        delta_x: int,
        delta_y: int,
        maximum_distance: int,
    ) -> QRect:
        if maximum_distance < 1:
            raise ValueError("La distance maximale doit être positive.")
        if window.isEmpty() or work_area.isEmpty():
            return QRect(window)

        magnitude = math.hypot(delta_x, delta_y)
        if magnitude > maximum_distance:
            original_x, original_y = delta_x, delta_y
            scale = maximum_distance / magnitude
            delta_x = round(delta_x * scale)
            delta_y = round(delta_y * scale)
            if delta_x == 0 and delta_y == 0:
                if abs(original_x) >= abs(original_y):
                    delta_x = 1 if original_x > 0 else -1
                else:
                    delta_y = 1 if original_y > 0 else -1

        minimum_x = work_area.left()
        maximum_x = work_area.right() + 1 - window.width()
        minimum_y = work_area.top()
        maximum_y = work_area.bottom() + 1 - window.height()
        if maximum_x < minimum_x or maximum_y < minimum_y:
            return QRect(window)

        x = min(maximum_x, max(minimum_x, window.left() + delta_x))
        y = min(maximum_y, max(minimum_y, window.top() + delta_y))
        return QRect(x, y, window.width(), window.height())

    def move_window(
        self,
        hwnd: int,
        delta_x: int,
        delta_y: int,
        maximum_distance: int,
    ) -> tuple[int, int]:
        if sys.platform != "win32":
            raise OSError("Le déplacement natif des fenêtres nécessite Windows.")
        if delta_x == 0 and delta_y == 0:
            return 0, 0

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.IsZoomed.restype = wintypes.BOOL
        get_window_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        get_window_style.argtypes = [wintypes.HWND, ctypes.c_int]
        get_window_style.restype = ctypes.c_ssize_t
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowRect.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.RECT),
        ]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HANDLE

        class MonitorInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32),
            ]

        user32.GetMonitorInfoW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(MonitorInfo),
        ]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL

        handle = wintypes.HWND(hwnd)
        if not user32.IsWindow(handle) or not user32.IsWindowVisible(handle):
            return 0, 0
        if user32.IsIconic(handle) or user32.IsZoomed(handle):
            return 0, 0
        extended_style = get_window_style(handle, -20)
        if extended_style & (0x00000008 | 0x00000080):
            return 0, 0
        if user32.GetForegroundWindow() == handle:
            return 0, 0

        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(process_id))
        process_name = self._process_name(kernel32, process_id.value)
        if process_name is None or process_name.casefold() in _SYSTEM_PROCESSES:
            return 0, 0

        native_window = wintypes.RECT()
        if not user32.GetWindowRect(handle, ctypes.byref(native_window)):
            self._raise_last_error("GetWindowRect")
        monitor = user32.MonitorFromWindow(handle, 2)
        monitor_info = MonitorInfo()
        monitor_info.cbSize = ctypes.sizeof(monitor_info)
        if not monitor or not user32.GetMonitorInfoW(
            monitor,
            ctypes.byref(monitor_info),
        ):
            self._raise_last_error("GetMonitorInfoW")

        current = QRect(
            native_window.left,
            native_window.top,
            native_window.right - native_window.left,
            native_window.bottom - native_window.top,
        )
        work_area = QRect(
            monitor_info.rcWork.left,
            monitor_info.rcWork.top,
            monitor_info.rcWork.right - monitor_info.rcWork.left,
            monitor_info.rcWork.bottom - monitor_info.rcWork.top,
        )
        device_name = monitor_info.szDevice.rstrip("\x00").casefold()
        screen = next(
            (
                candidate
                for candidate in QGuiApplication.screens()
                if candidate.name().casefold() == device_name
            ),
            None,
        )
        scale = screen.devicePixelRatio() if screen is not None else 1.0
        physical_x = round(delta_x * scale)
        physical_y = round(delta_y * scale)
        target = self.calculate_target(
            current,
            work_area,
            physical_x,
            physical_y,
            round(maximum_distance * scale),
        )
        actual_x = target.left() - current.left()
        actual_y = target.top() - current.top()
        if actual_x == 0 and actual_y == 0:
            return 0, 0

        ctypes.set_last_error(0)
        moved = user32.SetWindowPos(
            handle,
            wintypes.HWND(0),
            target.left(),
            target.top(),
            0,
            0,
            0x0001 | 0x0004 | 0x0010,
        )
        if not moved:
            self._raise_last_error("SetWindowPos")
        return (
            self._logical_delta(actual_x, scale, delta_x),
            self._logical_delta(actual_y, scale, delta_y),
        )

    @staticmethod
    def _logical_delta(physical_delta: int, scale: float, requested: int) -> int:
        if physical_delta == 0:
            return 0
        logical_delta = max(1, round(abs(physical_delta) / scale))
        return (1 if physical_delta > 0 else -1) * min(
            abs(requested),
            logical_delta,
        )

    @staticmethod
    def _process_name(kernel32, process_id: int) -> str | None:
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
        kernel32.CloseHandle.restype = wintypes.BOOL
        process = kernel32.OpenProcess(0x1000, False, process_id)
        if not process:
            return None
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            length = wintypes.DWORD(len(buffer))
            if not kernel32.QueryFullProcessImageNameW(
                process,
                0,
                buffer,
                ctypes.byref(length),
            ):
                return None
            return buffer.value.rsplit("\\", maxsplit=1)[-1]
        finally:
            kernel32.CloseHandle(process)

    @staticmethod
    def _raise_last_error(operation: str) -> None:
        error = ctypes.get_last_error()
        if error:
            raise ctypes.WinError(error)
        raise OSError(f"{operation} a échoué sans code d'erreur Windows.")
