from PySide6.QtCore import QPoint, QPropertyAnimation, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter, QPolygon
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
)


class SpeechBubble(QFrame):
    def __init__(self, owner) -> None:
        super().__init__(
            owner,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(300)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        self._label.setStyleSheet("color: #211d2b; font-size: 13px;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 15)
        layout.addWidget(self._label)

        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity)
        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.finished.connect(self._fade_finished)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._anchor = None

    def show_message(self, text: str, anchor, streaming: bool = False) -> None:
        message = text.strip()[:500]
        if not message:
            return
        screen = QGuiApplication.screenAt(anchor.frameGeometry().center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            maximum_width = max(1, min(300, available.width() - 16))
            maximum_height = max(1, min(400, available.height() - 16))
            self.setMaximumSize(maximum_width, maximum_height)
            self._label.setMaximumWidth(maximum_width - 24)
            self._label.setMaximumHeight(maximum_height - 24)
            message = self._fit_message(
                message,
                maximum_width - 24,
                maximum_height - 24,
            )
        was_visible = self.isVisible()
        self._hide_timer.stop()
        self._fade.stop()
        self._opacity.setOpacity(1.0 if was_visible else 0.0)
        self._label.setText(message)
        self._anchor = anchor
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        if not was_visible:
            self._fade.setDuration(180)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        if not streaming:
            self.finish_stream()

    def _fit_message(self, text: str, width: int, height: int) -> str:
        metrics = QFontMetrics(self._label.font())
        bounds = QRect(0, 0, max(1, width), max(1, height))
        if metrics.boundingRect(
            bounds,
            int(Qt.TextFlag.TextWordWrap),
            text,
        ).height() <= height:
            return text

        words = text.split()
        while words and metrics.boundingRect(
            bounds,
            int(Qt.TextFlag.TextWordWrap),
            " ".join(words) + "…",
        ).height() > height:
            words.pop()
        return " ".join(words).rstrip() + "…"

    def finish_stream(self) -> None:
        if not self.isVisible():
            return
        display_ms = min(16000, max(3200, len(self._label.text()) * 55))
        self._hide_timer.start(display_ms)

    def hide_immediately(self) -> None:
        self._hide_timer.stop()
        self._fade.stop()
        self.hide()

    def reposition(self) -> None:
        self._position()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QColor("#a98bdb"))
        painter.setBrush(QColor("#fffdfd"))
        body = self.rect().adjusted(1, 1, -2, -11)
        painter.drawRoundedRect(body, 11, 11)
        tail = QPolygon(
            [
                QPoint(self.width() // 2 - 9, self.height() - 13),
                QPoint(self.width() // 2, self.height() - 2),
                QPoint(self.width() // 2 + 9, self.height() - 13),
            ]
        )
        painter.drawPolygon(tail)
        painter.end()

    def _position(self) -> None:
        if self._anchor is None:
            return
        sprite = self._anchor.sprite_geometry()
        center = self._anchor.mapToGlobal(
            QPoint(sprite.center().x(), sprite.top())
        )
        x = center.x() - self.width() // 2
        y = center.y() - self.height() - 8
        screen = QGuiApplication.screenAt(center)
        if screen is None:
            screen = self._anchor.screen()
        if screen is not None:
            available = screen.availableGeometry()
            if y < available.top():
                y = center.y() + sprite.height() + 8
            x = max(available.left(), min(x, available.right() - self.width()))
            y = max(
                available.top(),
                min(y, available.bottom() - self.height() + 1),
            )
        self.move(x, y)

    def _fade_out(self) -> None:
        self._fade.stop()
        self._fade.setDuration(650)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _fade_finished(self) -> None:
        if self._opacity.opacity() <= 0.0:
            self.hide()
