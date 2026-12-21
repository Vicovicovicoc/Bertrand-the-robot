import re
from copy import deepcopy

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.settings import AppSettings
from app.themes import DIALOG_STYLESHEET, THEMES
from character.expressions import Expression


_RE_ACTION = re.compile(r"^[a-zA-Z0-9_. -]+$")


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Réglages de Bertrand")
        self.setMinimumSize(470, 560)
        self.resize(760, 600)
        self._initial = deepcopy(settings)

        layout = QVBoxLayout(self)
        tabs = QTabWidget(self)
        tabs.addTab(self._build_appearance_tab(), "Apparence")
        tabs.addTab(self._build_behavior_tab(), "Comportement")
        tabs.addTab(self._build_pranks_tab(), "Bêtises")
        tabs.addTab(self._build_ai_tab(), "Compagnon")
        tabs.addTab(self._build_system_tab(), "Système")
        layout.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setStyleSheet(DIALOG_STYLESHEET)

    def _build_appearance_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        self.theme_choice = QComboBox(tab)
        for key, theme in THEMES.items():
            self.theme_choice.addItem(theme.name, key)
        self.theme_choice.addItem("Personnalisé", "custom")
        self.theme_choice.setCurrentIndex(
            max(0, self.theme_choice.findData(self._initial.theme))
        )
        form.addRow("Thème", self.theme_choice)

        self.scale = self._spin(70, 140, self._initial.character_scale, "%")
        self.speed = self._spin(50, 200, self._initial.animation_speed, "%")
        self.brightness = self._spin(30, 140, self._initial.brightness, "%")
        form.addRow("Taille du personnage", self.scale)
        form.addRow("Vitesse des animations", self.speed)
        form.addRow("Luminosité", self.brightness)

        self.reactions = QCheckBox("Réagir à l'application active", tab)
        self.reactions.setChecked(self._initial.application_reactions)
        self.reactions.setToolTip(
            "Seul le nom de l'exécutable est consulté. "
            "Aucun titre, contenu ou frappe clavier n'est lu."
        )
        form.addRow("Réactions", self.reactions)
        self.reaction_rules = QPlainTextEdit(tab)
        self.reaction_rules.setPlainText(
            "\n".join(
                f"{executable} = {expression}"
                for executable, expression in self._initial.reaction_rules.items()
            )
        )
        self.reaction_rules.setMaximumHeight(110)
        self.reaction_rules.setPlaceholderText(
            "code.exe = focused\nchrome.exe = curious"
        )
        form.addRow("Règles de réaction", self.reaction_rules)
        return tab

    def _build_behavior_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        self.autonomous = QCheckBox("Déplacement autonome", tab)
        self.autonomous.setChecked(self._initial.autonomous_enabled)
        form.addRow("Autonomie", self.autonomous)

        self.autonomous_walking = QCheckBox("Marche", tab)
        self.autonomous_walking.setChecked(self._initial.autonomous_walking)
        form.addRow("Marche autonome", self.autonomous_walking)
        self.autonomous_running = QCheckBox("Course", tab)
        self.autonomous_running.setChecked(self._initial.autonomous_running)
        form.addRow("Course autonome", self.autonomous_running)
        self.autonomous_jumping = QCheckBox("Sauts", tab)
        self.autonomous_jumping.setChecked(self._initial.autonomous_jumping)
        form.addRow("Sauts autonomes", self.autonomous_jumping)
        self.autonomous_climbing = QCheckBox("Accrochage et escalade", tab)
        self.autonomous_climbing.setChecked(self._initial.autonomous_climbing)
        form.addRow("Accrochage autonome", self.autonomous_climbing)

        self.interaction_interval = self._spin(
            1, 60, self._initial.interaction_interval_minutes, " min"
        )
        self.interaction_interval.setToolTip(
            "Délai moyen entre deux petites initiatives de Bertrand."
        )
        form.addRow("Fréquence des comportements", self.interaction_interval)

        self.cursor_reactions = QCheckBox(
            "Regarder et réagir au curseur", tab
        )
        self.cursor_reactions.setChecked(self._initial.cursor_reactions)
        form.addRow("Curseur", self.cursor_reactions)

        self.window_reactions = QCheckBox(
            "Réactions aux fenêtres", tab
        )
        self.window_reactions.setChecked(self._initial.window_reactions)
        self.window_reactions.setToolTip(
            "Bertrand observe uniquement la position des fenêtres visibles, "
            "jamais leur titre ni leur contenu."
        )
        form.addRow("Fenêtres", self.window_reactions)

        self.movement_speed = self._spin(
            20, 160, self._initial.movement_speed, " px/s"
        )
        form.addRow("Vitesse de marche", self.movement_speed)

        self.behavior_profile = QComboBox(tab)
        for value, label in (
            ("calm", "Calme"),
            ("normal", "Normal"),
            ("playful", "Farceur"),
        ):
            self.behavior_profile.addItem(label, value)
        self.behavior_profile.setCurrentIndex(
            max(0, self.behavior_profile.findData(self._initial.behavior_profile))
        )
        form.addRow("Personnalité comportementale", self.behavior_profile)

        self.idle_sleep = QCheckBox("Sommeil après inactivité", tab)
        self.idle_sleep.setChecked(self._initial.idle_sleep_enabled)
        form.addRow("Sommeil automatique", self.idle_sleep)
        self.idle_sleep_minutes = self._spin(
            1, 120, self._initial.idle_sleep_minutes, " min"
        )
        form.addRow("Délai avant sommeil", self.idle_sleep_minutes)

        privacy = QLabel(
            "Bertrand ne lit que la position des fenêtres et ne clique, ne tape "
            "ni ne ferme rien. Les poussées limitées ne sont possibles que si tu "
            "les actives dans l'onglet Bêtises.",
            tab,
        )
        privacy.setWordWrap(True)
        privacy.setMaximumWidth(420)
        form.addRow(privacy)
        return tab

    def _build_pranks_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        self.pranks = QCheckBox("Bêtises visuelles autonomes", tab)
        self.pranks.setChecked(self._initial.pranks_enabled)
        form.addRow("Bêtises", self.pranks)

        self.prank_frequency = self._spin(
            0, 50, self._initial.prank_frequency_percent, " %"
        )
        self.prank_frequency.setToolTip(
            "Probabilité de choisir une bêtise à chaque initiative autonome."
        )
        form.addRow("Fréquence", self.prank_frequency)

        self.prank_cooldown = self._spin(
            1, 60, self._initial.prank_cooldown_minutes, " min"
        )
        self.prank_cooldown.setToolTip(
            "Délai minimal entre deux bêtises; le profil Calme les désactive."
        )
        form.addRow("Délai minimal", self.prank_cooldown)

        self.window_pushing = QCheckBox(
            "Autoriser Bertrand à pousser de petites fenêtres non actives",
            tab,
        )
        self.window_pushing.setChecked(self._initial.window_pushing_enabled)
        self.window_pushing.setToolTip(
            "Désactivé par défaut. Les fenêtres actives, maximisées et système "
            "ne sont jamais déplacées."
        )
        form.addRow("Poussées réelles", self.window_pushing)

        self.window_push_distance = self._spin(
            1, 30, self._initial.window_push_distance, " px maximum"
        )
        form.addRow("Distance maximale", self.window_push_distance)

        self.physics_debug = QCheckBox(
            "Afficher les collisions et la position physique",
            tab,
        )
        self.physics_debug.setChecked(self._initial.physics_debug)
        form.addRow("Diagnostic physique", self.physics_debug)

        note = QLabel(
            "Les bêtises sont interrompues à la première activité de l'utilisateur. "
            "Les poussées progressent d'un pixel à la fois, restent dans l'écran et "
            "ne changent jamais la taille des fenêtres. La boîte de diagnostic "
            "n'intercepte pas les clics.",
            tab,
        )
        note.setWordWrap(True)
        note.setMaximumWidth(420)
        form.addRow(note)
        return tab

    def _build_ai_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        self.ai_enabled = QCheckBox("Utiliser l'IA locale", tab)
        self.ai_enabled.setChecked(self._initial.ai_enabled)
        form.addRow("IA locale", self.ai_enabled)

        model_row = QHBoxLayout()
        self.model_path = QLineEdit(self._initial.model_path, tab)
        self.model_path.setPlaceholderText("Chemin vers un modèle .gguf")
        browse_model = QPushButton("Parcourir…", tab)
        browse_model.clicked.connect(self._browse_model)
        model_row.addWidget(self.model_path, 1)
        model_row.addWidget(browse_model)
        form.addRow("Modèle GGUF", model_row)
        note = QLabel(
            "Pour installer le moteur dans l'environnement du projet : "
            ".venv\\Scripts\\python.exe -m pip install -r requirements-ai.txt. "
            "Si tu utilises Bertrand.exe, reconstruis-le après l'installation pour "
            "y inclure le moteur. Le modèle GGUF reste un fichier local séparé.",
            tab,
        )
        note.setWordWrap(True)
        note.setMaximumWidth(420)
        form.addRow(note)

        self.spontaneous = QCheckBox("Messages spontanés", tab)
        self.spontaneous.setChecked(self._initial.spontaneous_enabled)
        form.addRow("Messages spontanés", self.spontaneous)
        self.interval = self._spin(
            1, 60, self._initial.spontaneous_interval_minutes, " min"
        )
        form.addRow("Fréquence moyenne", self.interval)
        self.silent = QCheckBox("Mode silencieux", tab)
        self.silent.setChecked(self._initial.silent)
        form.addRow("Silence", self.silent)
        return tab

    def _build_system_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        folder_row = QHBoxLayout()
        self.data_directory = QLineEdit(self._initial.data_directory, tab)
        browse_folder = QPushButton("Parcourir…", tab)
        browse_folder.clicked.connect(self._browse_folder)
        folder_row.addWidget(self.data_directory, 1)
        folder_row.addWidget(browse_folder)
        form.addRow("Dossier des personnages", folder_row)

        self.autostart = QCheckBox("Démarrer avec Windows", tab)
        self.autostart.setChecked(self._initial.autostart)
        form.addRow("Démarrage", self.autostart)
        return tab

    @staticmethod
    def _spin(minimum: int, maximum: int, value: int, suffix: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setSuffix(suffix)
        return spin

    def _browse_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choisir un modèle GGUF",
            self.model_path.text(),
            "Modèles GGUF (*.gguf);;Tous les fichiers (*.*)",
        )
        if path:
            self.model_path.setText(path)

    def _browse_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Choisir le dossier des données", self.data_directory.text()
        )
        if path:
            self.data_directory.setText(path)

    def accept(self) -> None:
        try:
            self.values()
        except ValueError as error:
            QMessageBox.warning(self, "Réglages invalides", str(error))
            return
        super().accept()

    def values(self) -> AppSettings:
        values = deepcopy(self._initial)
        values.theme = str(self.theme_choice.currentData())
        values.character_scale = self.scale.value()
        values.animation_speed = self.speed.value()
        values.brightness = self.brightness.value()
        values.application_reactions = self.reactions.isChecked()
        values.autonomous_enabled = self.autonomous.isChecked()
        values.autonomous_walking = self.autonomous_walking.isChecked()
        values.autonomous_running = self.autonomous_running.isChecked()
        values.autonomous_jumping = self.autonomous_jumping.isChecked()
        values.autonomous_climbing = self.autonomous_climbing.isChecked()
        values.interaction_interval_minutes = self.interaction_interval.value()
        values.cursor_reactions = self.cursor_reactions.isChecked()
        values.window_reactions = self.window_reactions.isChecked()
        values.movement_speed = self.movement_speed.value()
        values.behavior_profile = str(self.behavior_profile.currentData())
        values.pranks_enabled = self.pranks.isChecked()
        values.prank_frequency_percent = self.prank_frequency.value()
        values.prank_cooldown_minutes = self.prank_cooldown.value()
        values.physics_debug = self.physics_debug.isChecked()
        values.window_pushing_enabled = self.window_pushing.isChecked()
        values.window_push_distance = self.window_push_distance.value()
        values.idle_sleep_enabled = self.idle_sleep.isChecked()
        values.idle_sleep_minutes = self.idle_sleep_minutes.value()
        values.reaction_rules = self._parse_reaction_rules(
            self.reaction_rules.toPlainText()
        )
        values.ai_enabled = self.ai_enabled.isChecked()
        values.model_path = self.model_path.text().strip()
        values.spontaneous_enabled = self.spontaneous.isChecked()
        values.spontaneous_interval_minutes = self.interval.value()
        values.silent = self.silent.isChecked()
        values.autostart = self.autostart.isChecked()
        values.data_directory = self.data_directory.text().strip()
        if not values.data_directory:
            raise ValueError("Choisissez un dossier pour les profils.")
        return values

    @staticmethod
    def _parse_reaction_rules(text: str) -> dict[str, str]:
        supported = {expression.value for expression in Expression}
        rules: dict[str, str] = {}
        for line_number, line in enumerate(text.splitlines(), start=1):
            entry = line.strip()
            if not entry:
                continue
            if "=" not in entry:
                raise ValueError(f"Ligne {line_number} : utilisez « exécutable = expression ».")
            executable, expression = (part.strip().casefold() for part in entry.split("=", 1))
            if not executable.endswith(".exe") or not _RE_ACTION.fullmatch(executable):
                raise ValueError(f"Ligne {line_number} : nom d'exécutable invalide.")
            if expression not in supported:
                raise ValueError(
                    f"Ligne {line_number} : expression inconnue ({expression})."
                )
            rules[executable] = expression
        return rules
