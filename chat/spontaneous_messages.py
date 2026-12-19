import random

from PySide6.QtCore import QObject, QTimer, Signal

from chat.personality import FALLBACK_REMARKS


class SpontaneousScheduler(QObject):
    due = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._interval_minutes = 12
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.due.emit)

    def configure(self, enabled: bool, interval_minutes: int) -> None:
        self._interval_minutes = min(60, max(1, interval_minutes))
        if enabled:
            self.reset()
        else:
            self._timer.stop()

    def reset(self) -> None:
        spread = max(1, round(self._interval_minutes / 6))
        minimum = max(1, self._interval_minutes - spread)
        extra_upper_minute = 1 if self._interval_minutes >= 10 else 0
        maximum = min(60, self._interval_minutes + spread + extra_upper_minute)
        delay = random.randint(minimum, maximum) * 60 * 1000
        self._timer.start(delay)

    def stop(self) -> None:
        self._timer.stop()


class RemarkPool:
    def __init__(self) -> None:
        self._used: set[str] = set()
        self._last: str | None = None

    def next(self) -> str:
        candidates = [line for line in FALLBACK_REMARKS if line not in self._used]
        if not candidates:
            self._used.clear()
            candidates = [line for line in FALLBACK_REMARKS if line != self._last]
        selected = random.choice(candidates)
        self._used.add(selected)
        self._last = selected
        return selected
