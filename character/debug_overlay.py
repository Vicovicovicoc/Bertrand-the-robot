from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class PhysicsDebugOverlay(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._body = QRect()
        self._contacts: tuple[QPoint, ...] = ()
        self._platforms: tuple[QRect, ...] = ()
        self._position = QPoint()

    def set_state(
        self,
        body: QRect,
        platforms: tuple[QRect, ...],
        origin: QPoint,
        contacts: tuple[QPoint, ...] = (),
    ) -> None:
        self._body = QRect(body).translated(-origin)
        self._contacts = tuple(
            QPoint(contact - origin)
            for contact in contacts
        )
        self._platforms = tuple(
            clipped
            for platform in platforms
            if not (clipped := platform.translated(-origin).intersected(self.rect())).isEmpty()
        )
        self._position = QPoint(body.topLeft())
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(QColor("#42e879"), 1, Qt.PenStyle.DashLine))
        for platform in self._platforms:
            painter.drawRect(platform)

        painter.setPen(QPen(QColor("#ff4f69"), 1))
        painter.drawRect(self._body)
        painter.setBrush(QColor("#ffe64d"))
        for contact in self._contacts:
            painter.drawEllipse(contact, 3, 3)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        painter.setPen(QColor("#ffffff"))
        painter.drawText(
            4,
            14,
            (
                f"phys=({self._position.x()},{self._position.y()}) "
                f"size={self._body.width()}x{self._body.height()} "
                f"contact=({self._position.x() + self._body.width() // 2},"
                f"{self._position.y() + self._body.height()})"
            ),
        )
        painter.end()
