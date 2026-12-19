from copy import deepcopy
from typing import Callable

from PySide6.QtCore import QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QColorDialog,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.themes import DIALOG_STYLESHEET
from character.appearance import Appearance
from customization.profiles import ProfileStore


class PixelGridWidget(QWidget):
    pixel_clicked = Signal(int, int)
    GRID_SIZE = 32

    def __init__(self, sprite_provider: Callable[[], QImage], parent=None) -> None:
        super().__init__(parent)
        self._sprite_provider = sprite_provider
        self.setMinimumSize(360, 360)
        self.setMouseTracking(True)

    def paintEvent(self, event) -> None:
        del event
        cell = max(1, min(self.width(), self.height()) // self.GRID_SIZE)
        side = cell * self.GRID_SIZE
        left = (self.width() - side) // 2
        top = (self.height() - side) // 2
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#17151d"))
        sprite = self._sprite_provider().scaled(
            side,
            side,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        painter.drawImage(QRect(left, top, side, side), sprite)
        painter.setPen(QPen(QColor(210, 195, 235, 70), 1))
        for index in range(self.GRID_SIZE + 1):
            position = index * cell
            painter.drawLine(left + position, top, left + position, top + side)
            painter.drawLine(left, top + position, left + side, top + position)
        painter.end()

    def mousePressEvent(self, event) -> None:
        if event.button() in {
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.RightButton,
        }:
            self._emit_pixel(event.position())
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & (
            Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton
        ):
            self._emit_pixel(event.position())
        else:
            super().mouseMoveEvent(event)

    def _emit_pixel(self, position: QPointF) -> None:
        cell = max(1, min(self.width(), self.height()) // self.GRID_SIZE)
        side = cell * self.GRID_SIZE
        left = (self.width() - side) // 2
        top = (self.height() - side) // 2
        x = int((position.x() - left) // cell)
        y = int((position.y() - top) // cell)
        if 0 <= x < self.GRID_SIZE and 0 <= y < self.GRID_SIZE:
            self.pixel_clicked.emit(x, y)


class PixelEditorDialog(QDialog):
    def __init__(
        self,
        appearance: Appearance,
        profiles: ProfileStore,
        sprite_provider: Callable[[], QImage],
        on_preview: Callable[[Appearance], None],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Éditeur pixel art — 32 × 32")
        self.resize(680, 720)
        self._draft = deepcopy(appearance)
        self._profiles = profiles
        self._on_preview = on_preview
        self._undo: list[dict[str, str | None]] = []
        self._redo: list[dict[str, str | None]] = []
        self._erasing = False

        layout = QVBoxLayout(self)
        self.grid = PixelGridWidget(sprite_provider, self)
        self.grid.pixel_clicked.connect(self._paint_pixel)
        layout.addWidget(self.grid, 1)

        controls = QHBoxLayout()
        self.color_choice = QComboBox(self)
        self._refresh_palette()
        controls.addWidget(QLabel("Couleur", self))
        controls.addWidget(self.color_choice, 1)
        color_button = QPushButton("Ajouter une couleur", self)
        color_button.clicked.connect(self._add_color)
        controls.addWidget(color_button)
        layout.addLayout(controls)

        tools = QHBoxLayout()
        self.erase_button = QPushButton("Gomme", self)
        self.erase_button.setCheckable(True)
        self.erase_button.toggled.connect(self._set_erasing)
        tools.addWidget(self.erase_button)
        self.pencil_button = QPushButton("Crayon", self)
        self.pencil_button.setCheckable(True)
        self.pencil_button.setChecked(True)
        self.pencil_button.toggled.connect(self._set_pencil)
        tools.addWidget(self.pencil_button)
        undo_button = QPushButton("Annuler", self)
        undo_button.clicked.connect(self._undo_change)
        redo_button = QPushButton("Rétablir", self)
        redo_button.clicked.connect(self._redo_change)
        tools.addWidget(undo_button)
        tools.addWidget(redo_button)
        save_button = QPushButton("Enregistrer", self)
        save_button.clicked.connect(self._save_profile)
        load_button = QPushButton("Charger", self)
        load_button.clicked.connect(self._load_profile)
        tools.addWidget(save_button)
        tools.addWidget(load_button)
        layout.addLayout(tools)
        self.setStyleSheet(DIALOG_STYLESHEET)

    @property
    def appearance(self) -> Appearance:
        return deepcopy(self._draft)

    def _refresh_palette(self, selected: str | None = None) -> None:
        if not hasattr(self, "color_choice"):
            return
        self.color_choice.clear()
        for color in self._draft.palette:
            self.color_choice.addItem(color.upper(), color)
        if selected:
            index = self.color_choice.findData(selected)
            if index >= 0:
                self.color_choice.setCurrentIndex(index)

    def _set_erasing(self, enabled: bool) -> None:
        self._erasing = enabled
        self.pencil_button.blockSignals(True)
        self.pencil_button.setChecked(not enabled)
        self.pencil_button.blockSignals(False)

    def _set_pencil(self, enabled: bool) -> None:
        if enabled:
            self.erase_button.setChecked(False)
        elif not self.erase_button.isChecked():
            self.pencil_button.blockSignals(True)
            self.pencil_button.setChecked(True)
            self.pencil_button.blockSignals(False)

    def _paint_pixel(self, x: int, y: int) -> None:
        key = f"{x},{y}"
        color = None if self._erasing else self.color_choice.currentData()
        if key in self._draft.pixels and self._draft.pixels[key] == color:
            return
        self._undo.append(dict(self._draft.pixels))
        self._redo.clear()
        self._draft.pixels[key] = color
        self._publish()

    def _undo_change(self) -> None:
        if not self._undo:
            return
        self._redo.append(dict(self._draft.pixels))
        self._draft.pixels = self._undo.pop()
        self._publish()

    def _redo_change(self) -> None:
        if not self._redo:
            return
        self._undo.append(dict(self._draft.pixels))
        self._draft.pixels = self._redo.pop()
        self._publish()

    def _add_color(self) -> None:
        color = QColorDialog.getColor(QColor("#ffffff"), self, "Ajouter une couleur")
        if not color.isValid():
            return
        value = color.name().lower()
        if value not in self._draft.palette:
            self._draft.palette.append(value)
        self._refresh_palette(value)

    def _save_profile(self) -> None:
        name, accepted = QInputDialog.getText(
            self,
            "Enregistrer le personnage",
            "Nom du profil",
            text=self._draft.name,
        )
        if not accepted:
            return
        if not name.strip():
            QMessageBox.warning(self, "Nom invalide", "Saisissez un nom de profil.")
            return
        self._draft.name = name.strip()
        try:
            self._profiles.save(self._draft)
        except (RuntimeError, ValueError) as error:
            QMessageBox.critical(self, "Enregistrement impossible", str(error))
            return
        self._publish()

    def _load_profile(self) -> None:
        try:
            names = self._profiles.names()
        except RuntimeError as error:
            QMessageBox.critical(self, "Profils", str(error))
            return
        if not names:
            QMessageBox.information(self, "Profils", "Aucun profil enregistré.")
            return
        name, accepted = QInputDialog.getItem(
            self, "Charger un personnage", "Profil", names, 0, False
        )
        if not accepted:
            return
        try:
            self._draft = self._profiles.load(name)
        except RuntimeError as error:
            QMessageBox.critical(self, "Chargement impossible", str(error))
            return
        self._undo.clear()
        self._redo.clear()
        self._refresh_palette()
        self._publish()

    def _publish(self) -> None:
        self._draft.validate()
        self._on_preview(deepcopy(self._draft))
        self.grid.update()
