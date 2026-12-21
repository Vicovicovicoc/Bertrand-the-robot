from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)


class CompanionInputWindow(QDialog):
    message_sent = Signal(str)

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowTitle("Parler à Bertrand")
        self.setMinimumWidth(340)

        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.message_input = QLineEdit(self)
        self.message_input.setPlaceholderText("Écrire à Bertrand…")
        self.message_input.returnPressed.connect(self._send)
        row.addWidget(self.message_input, 1)

        send_button = QPushButton("Envoyer", self)
        send_button.clicked.connect(self._send)
        row.addWidget(send_button)
        layout.addLayout(row)

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()

    def _send(self) -> None:
        message = self.message_input.text().strip()
        if not message:
            return
        self.message_input.clear()
        self.message_sent.emit(message)
