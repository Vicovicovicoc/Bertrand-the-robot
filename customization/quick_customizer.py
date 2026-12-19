from copy import deepcopy
from typing import Callable

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.themes import DIALOG_STYLESHEET
from character.appearance import Appearance
from customization.profiles import ProfileStore


_OPTIONS = {
    "head_shape": [("square", "Carrée"), ("soft", "Arrondie"), ("wide", "Large")],
    "eye_style": [("round", "Ronds"), ("square", "Carrés"), ("sleepy", "Endormis")],
    "mouth_style": [("smile", "Sourire"), ("flat", "Neutre"), ("open", "Ouverte")],
    "accessory": [
        ("none", "Aucun"),
        ("glasses", "Lunettes"),
        ("bow", "Nœud"),
        ("antenna", "Antenne"),
    ],
}
_COLOR_FIELDS = {
    "casing_color": "Boîtier",
    "trim_color": "Détails",
    "screen_color": "Écran",
    "eye_color": "Yeux",
    "cheek_color": "Joues",
}


class QuickCustomizerDialog(QDialog):
    def __init__(
        self,
        appearance: Appearance,
        profiles: ProfileStore,
        on_preview: Callable[[Appearance, bool], None],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Personnaliser Bertrand")
        self.setMinimumWidth(390)
        self._appearance = deepcopy(appearance)
        self._profiles = profiles
        self._on_preview = on_preview
        self._color_buttons: dict[str, QPushButton] = {}

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_input = QLineEdit(self._appearance.name, self)
        self.name_input.setMaxLength(64)
        self.name_input.textChanged.connect(self._set_name)
        form.addRow("Nom du personnage", self.name_input)

        self._combos: dict[str, QComboBox] = {}
        for field, options in _OPTIONS.items():
            combo = QComboBox(self)
            for value, label in options:
                combo.addItem(label, value)
            combo.setCurrentIndex(
                next(i for i, (value, _) in enumerate(options) if value == getattr(self._appearance, field))
            )
            combo.currentIndexChanged.connect(
                lambda _index, key=field, widget=combo: self._set_option(key, widget)
            )
            self._combos[field] = combo
            form.addRow(
                {
                    "head_shape": "Forme de la tête",
                    "eye_style": "Style des yeux",
                    "mouth_style": "Style de la bouche",
                    "accessory": "Accessoire",
                }[field],
                combo,
            )

        self.cheeks_checkbox = QCheckBox("Afficher les joues", self)
        self.cheeks_checkbox.setChecked(self._appearance.cheeks)
        self.cheeks_checkbox.toggled.connect(self._set_cheeks)
        form.addRow("Joues", self.cheeks_checkbox)

        for field, label in _COLOR_FIELDS.items():
            button = QPushButton(self)
            button.clicked.connect(lambda _checked=False, key=field: self._choose_color(key))
            self._color_buttons[field] = button
            form.addRow(label, button)
            self._refresh_color_button(field)
        layout.addLayout(form)

        profile_row = QHBoxLayout()
        self.profile_choice = QComboBox(self)
        self._refresh_profiles()
        profile_row.addWidget(self.profile_choice, 1)
        save_button = QPushButton("Enregistrer le profil", self)
        save_button.clicked.connect(self._save_profile)
        load_button = QPushButton("Charger", self)
        load_button.clicked.connect(self._load_profile)
        profile_row.addWidget(save_button)
        profile_row.addWidget(load_button)
        layout.addLayout(profile_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        self.setStyleSheet(DIALOG_STYLESHEET)

    @property
    def appearance(self) -> Appearance:
        return deepcopy(self._appearance)

    def _set_name(self, name: str) -> None:
        if name.strip():
            self._appearance.name = name.strip()
            self._notify_preview()

    def _set_option(self, field: str, combo: QComboBox) -> None:
        setattr(self._appearance, field, combo.currentData())
        self._notify_preview()

    def _set_cheeks(self, checked: bool) -> None:
        self._appearance.cheeks = checked
        self._notify_preview()

    def _choose_color(self, field: str) -> None:
        current = QColor(getattr(self._appearance, field))
        color = QColorDialog.getColor(current, self, _COLOR_FIELDS[field])
        if not color.isValid():
            return
        value = color.name().lower()
        setattr(self._appearance, field, value)
        if value not in self._appearance.palette:
            self._appearance.palette.append(value)
        self._refresh_color_button(field)
        self._notify_preview(custom_theme=True)

    def _refresh_color_button(self, field: str) -> None:
        color = getattr(self._appearance, field)
        button = self._color_buttons[field]
        button.setText(color.upper())
        button.setStyleSheet(
            f"background: {color}; color: {'#111111' if QColor(color).lightness() > 150 else '#ffffff'};"
        )

    def _refresh_profiles(self) -> None:
        current = self.profile_choice.currentText() if hasattr(self, "profile_choice") else ""
        try:
            names = self._profiles.names()
        except RuntimeError as error:
            QMessageBox.warning(self, "Profils", str(error))
            names = []
        self.profile_choice.clear()
        self.profile_choice.addItems(names)
        if current:
            index = self.profile_choice.findText(current)
            if index >= 0:
                self.profile_choice.setCurrentIndex(index)

    def _save_profile(self) -> None:
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Nom invalide", "Saisissez un nom de profil.")
            return
        self._appearance.name = name
        try:
            self._profiles.save(self._appearance)
        except (RuntimeError, ValueError) as error:
            QMessageBox.critical(self, "Enregistrement impossible", str(error))
            return
        self._refresh_profiles()
        index = self.profile_choice.findText(self._appearance.name)
        if index >= 0:
            self.profile_choice.setCurrentIndex(index)
        QMessageBox.information(self, "Profil enregistré", "Le personnage a été enregistré.")

    def _load_profile(self) -> None:
        name = self.profile_choice.currentText()
        if not name:
            QMessageBox.information(self, "Profils", "Aucun profil enregistré.")
            return
        try:
            self._appearance = self._profiles.load(name)
        except RuntimeError as error:
            QMessageBox.critical(self, "Chargement impossible", str(error))
            return
        self._sync_controls()
        self._notify_preview(custom_theme=True)

    def _sync_controls(self) -> None:
        self.name_input.blockSignals(True)
        self.name_input.setText(self._appearance.name)
        self.name_input.blockSignals(False)
        for field, combo in self._combos.items():
            combo.blockSignals(True)
            index = combo.findData(getattr(self._appearance, field))
            combo.setCurrentIndex(index)
            combo.blockSignals(False)
        self.cheeks_checkbox.blockSignals(True)
        self.cheeks_checkbox.setChecked(self._appearance.cheeks)
        self.cheeks_checkbox.blockSignals(False)
        for field in _COLOR_FIELDS:
            self._refresh_color_button(field)

    def _notify_preview(self, custom_theme: bool = False) -> None:
        self._on_preview(deepcopy(self._appearance), custom_theme)
