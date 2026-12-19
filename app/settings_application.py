import sys

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.settings import SettingsStore
from app.settings_dialog import SettingsDialog
from app.startup import set_startup_enabled
from app.themes import theme_stylesheet, themed_appearance
from character.character import CharacterWidget
from customization.pixel_editor import PixelEditorDialog
from customization.profiles import ProfileStore
from customization.quick_customizer import QuickCustomizerDialog


class SettingsWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings_store = SettingsStore()
        self._settings = self._settings_store.load()
        self._profiles = ProfileStore(self._settings.data_directory)

        self.setWindowTitle("Paramètres de Bertrand")
        self.setMinimumSize(540, 360)
        self.resize(620, 420)

        container = QWidget(self)
        container.setObjectName("mainContainer")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title = QLabel("BERTRAND  /  PARAMÈTRES", container)
        title.setObjectName("settingsTitle")
        layout.addWidget(title)

        content = QHBoxLayout()
        actions = QVBoxLayout()
        self.settings_button = QPushButton("Réglages", container)
        self.settings_button.clicked.connect(self._open_preferences)
        actions.addWidget(self.settings_button)

        self.appearance_button = QPushButton("Apparence et profils", container)
        self.appearance_button.clicked.connect(self._open_customizer)
        actions.addWidget(self.appearance_button)

        self.pixel_editor_button = QPushButton("Éditeur pixel art", container)
        self.pixel_editor_button.clicked.connect(self._open_pixel_editor)
        actions.addWidget(self.pixel_editor_button)
        actions.addStretch(1)

        self.status_label = QLabel("Les changements sont enregistrés localement.", container)
        self.status_label.setWordWrap(True)
        actions.addWidget(self.status_label)
        content.addLayout(actions, 1)

        self.preview = CharacterWidget(parent=container)
        self.preview.setMinimumSize(200, 200)
        content.addWidget(self.preview, 1)
        layout.addLayout(content, 1)

        close_button = QPushButton("Fermer", container)
        close_button.clicked.connect(self.close)
        layout.addWidget(close_button)
        self.setCentralWidget(container)
        self._apply_preferences()

    def _apply_preferences(self) -> None:
        appearance = themed_appearance(
            self._settings.appearance,
            self._settings.theme,
        )
        self.preview.set_appearance(appearance)
        self.preview.set_animation_speed(self._settings.animation_speed / 100)
        self.preview.set_brightness(self._settings.brightness / 100)
        self.preview.set_character_scale(self._settings.character_scale / 100)
        self.setStyleSheet(
            theme_stylesheet(self._settings.theme, self._settings.appearance)
        )

    def _preview_appearance(self, appearance, custom_theme: bool = False) -> None:
        self._settings.appearance = appearance
        if custom_theme:
            self._settings.theme = "custom"
        self._apply_preferences()

    def _open_preferences(self) -> None:
        dialog = SettingsDialog(self._settings, self)
        if not dialog.exec():
            return

        startup_changed = False
        try:
            updated = dialog.values()
            if updated.autostart != self._settings.autostart:
                set_startup_enabled(updated.autostart)
                startup_changed = True
            self._settings_store.save(updated)
        except (RuntimeError, ValueError, OSError) as error:
            message = str(error)
            if startup_changed:
                try:
                    set_startup_enabled(self._settings.autostart)
                except RuntimeError as rollback_error:
                    message += (
                        "\nLe lancement automatique n'a pas pu être restauré : "
                        f"{rollback_error}"
                    )
            QMessageBox.critical(self, "Réglages non enregistrés", message)
            return

        self._settings = updated
        self._profiles = ProfileStore(updated.data_directory)
        self._apply_preferences()
        self.status_label.setText("Réglages enregistrés.")

    def _open_customizer(self) -> None:
        dialog = QuickCustomizerDialog(
            self._settings.appearance,
            self._profiles,
            self._preview_appearance,
            self,
        )
        dialog.exec()
        self._settings.appearance = dialog.appearance
        self._save_current_settings()

    def _open_pixel_editor(self) -> None:
        dialog = PixelEditorDialog(
            self._settings.appearance,
            self._profiles,
            lambda: self.preview.render_sprite(brightness=False),
            lambda appearance: self._preview_appearance(
                appearance,
                custom_theme=True,
            ),
            self,
        )
        dialog.exec()
        self._settings.appearance = dialog.appearance
        self._save_current_settings()

    def _save_current_settings(self) -> None:
        try:
            self._settings_store.save(self._settings)
        except (RuntimeError, ValueError, OSError) as error:
            QMessageBox.critical(self, "Sauvegarde impossible", str(error))
            return
        self._apply_preferences()
        self.status_label.setText("Apparence enregistrée.")


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Bertrand Desktop")
    app.setOrganizationName("Bertrand Corp.")

    try:
        window = SettingsWindow()
    except (RuntimeError, ValueError) as error:
        QMessageBox.critical(None, "Paramètres indisponibles", str(error))
        return 1
    window.show()
    return app.exec()
