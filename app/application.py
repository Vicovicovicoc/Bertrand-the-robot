import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from app.window import MainWindow


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Bertrand Desktop")
    app.setOrganizationName("Bertrand Corp.")

    try:
        window = MainWindow()
    except (RuntimeError, ValueError) as error:
        QMessageBox.critical(None, "Bertrand n'a pas pu démarrer", str(error))
        return 1
    window.show()
    return app.exec()
