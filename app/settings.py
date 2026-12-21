import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings, QStandardPaths

from character.appearance import Appearance
from character.expressions import Expression


def default_data_directory() -> Path:
    app_data = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation
    )
    if app_data:
        return Path(app_data)
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "BertrandDesktop"
    return Path.home() / "AppData" / "Local" / "BertrandDesktop"


@dataclass
class AppSettings:
    theme: str = "pastel"
    character_scale: int = 100
    animation_speed: int = 100
    brightness: int = 100
    application_reactions: bool = True
    autonomous_enabled: bool = True
    autonomous_walking: bool = True
    autonomous_running: bool = True
    autonomous_jumping: bool = True
    autonomous_climbing: bool = True
    interaction_interval_minutes: int = 1
    cursor_reactions: bool = True
    window_reactions: bool = True
    movement_speed: int = 70
    behavior_profile: str = "normal"
    pranks_enabled: bool = True
    prank_frequency_percent: int = 20
    prank_cooldown_minutes: int = 5
    physics_debug: bool = False
    window_pushing_enabled: bool = False
    window_push_distance: int = 12
    idle_sleep_enabled: bool = True
    idle_sleep_minutes: int = 5
    reaction_rules: dict[str, str] = field(
        default_factory=lambda: {
            "code.exe": "focused",
            "chrome.exe": "curious",
            "firefox.exe": "curious",
            "msedge.exe": "curious",
            "spotify.exe": "dance",
            "steam.exe": "gamer",
        }
    )
    ai_enabled: bool = True
    model_path: str = ""
    spontaneous_enabled: bool = True
    spontaneous_interval_minutes: int = 12
    silent: bool = False
    autostart: bool = False
    data_directory: str = ""
    appearance: Appearance = field(default_factory=Appearance)

    def __post_init__(self) -> None:
        if not self.data_directory:
            self.data_directory = str(default_data_directory())


class SettingsStore:
    APPLICATION_REACTIONS_VERSION = 1

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings if settings is not None else QSettings()

    def load(self) -> AppSettings:
        self._settings.sync()
        try:
            reactions_version = int(
                self._settings.value("application_reactions_version", 0)
            )
        except (TypeError, ValueError) as error:
            raise RuntimeError(
                "Version de réglage des réactions aux applications invalide."
            ) from error
        if reactions_version < self.APPLICATION_REACTIONS_VERSION:
            self._settings.setValue("application_reactions", True)
            self._settings.setValue(
                "application_reactions_version",
                self.APPLICATION_REACTIONS_VERSION,
            )
            self._settings.sync()
            if self._settings.status() != QSettings.Status.NoError:
                raise RuntimeError(
                    "Impossible d'activer les réactions aux applications."
                )

        appearance_text = self._settings.value("appearance", "")
        appearance = Appearance()
        if appearance_text:
            try:
                appearance = Appearance.from_dict(json.loads(str(appearance_text)))
            except (json.JSONDecodeError, ValueError) as error:
                raise RuntimeError(f"Les paramètres d'apparence sont invalides : {error}") from error

        rules_text = self._settings.value("reaction_rules", "")
        try:
            reaction_rules = json.loads(str(rules_text)) if rules_text else None
        except json.JSONDecodeError as error:
            raise RuntimeError(f"Les règles de réactions sont illisibles : {error}") from error
        if reaction_rules is not None and (
            not isinstance(reaction_rules, dict)
            or any(
                not isinstance(key, str)
                or not key.casefold().endswith(".exe")
                or not isinstance(value, str)
                or value not in {expression.value for expression in Expression}
                for key, value in reaction_rules.items()
            )
        ):
            raise RuntimeError("Les règles de réactions enregistrées sont invalides.")
        if reaction_rules is not None:
            reaction_rules = {
                executable.casefold(): expression
                for executable, expression in reaction_rules.items()
            }

        defaults = AppSettings()
        theme = str(self._settings.value("theme", defaults.theme))
        if theme not in {"pastel", "monochrome", "neon", "custom"}:
            raise RuntimeError(f"Thème enregistré inconnu : {theme}")
        return AppSettings(
            theme=theme,
            character_scale=self._bounded_int("character_scale", 100, 70, 140),
            animation_speed=self._bounded_int("animation_speed", 100, 50, 200),
            brightness=self._bounded_int("brightness", 100, 30, 140),
            application_reactions=self._bool("application_reactions", True),
            autonomous_enabled=self._bool("autonomous_enabled", True),
            autonomous_walking=self._bool("autonomous_walking", True),
            autonomous_running=self._bool("autonomous_running", True),
            autonomous_jumping=self._bool("autonomous_jumping", True),
            autonomous_climbing=self._bool("autonomous_climbing", True),
            interaction_interval_minutes=self._bounded_int(
                "interaction_interval_minutes", 1, 1, 60
            ),
            cursor_reactions=self._bool("cursor_reactions", True),
            window_reactions=self._bool("window_reactions", True),
            movement_speed=self._bounded_int("movement_speed", 70, 20, 160),
            behavior_profile=self._behavior_profile(),
            pranks_enabled=self._bool("pranks_enabled", True),
            prank_frequency_percent=self._bounded_int(
                "prank_frequency_percent", 20, 0, 50
            ),
            prank_cooldown_minutes=self._bounded_int(
                "prank_cooldown_minutes", 5, 1, 60
            ),
            physics_debug=self._bool("physics_debug", False),
            window_pushing_enabled=self._bool("window_pushing_enabled", False),
            window_push_distance=self._bounded_int(
                "window_push_distance", 12, 1, 30
            ),
            idle_sleep_enabled=self._bool("idle_sleep_enabled", True),
            idle_sleep_minutes=self._bounded_int("idle_sleep_minutes", 5, 1, 120),
            reaction_rules=(
                reaction_rules if reaction_rules is not None else defaults.reaction_rules
            ),
            ai_enabled=self._bool("ai_enabled", True),
            model_path=str(self._settings.value("model_path", "")),
            spontaneous_enabled=self._bool("spontaneous_enabled", True),
            spontaneous_interval_minutes=self._bounded_int(
                "spontaneous_interval_minutes", 12, 1, 60
            ),
            silent=self._bool("silent", False),
            autostart=self._bool("autostart", False),
            data_directory=str(
                self._settings.value("data_directory", defaults.data_directory)
            ),
            appearance=appearance,
        )

    def save(self, values: AppSettings) -> None:
        if values.theme not in {"pastel", "monochrome", "neon", "custom"}:
            raise ValueError(f"Thème inconnu : {values.theme}")
        if not 20 <= values.movement_speed <= 160:
            raise ValueError("La vitesse de déplacement doit rester entre 20 et 160 px/s.")
        if not 1 <= values.interaction_interval_minutes <= 60:
            raise ValueError("L'intervalle de comportement doit rester entre 1 et 60 minutes.")
        if not 1 <= values.idle_sleep_minutes <= 120:
            raise ValueError("La veille automatique doit être comprise entre 1 et 120 minutes.")
        if not 1 <= values.prank_cooldown_minutes <= 60:
            raise ValueError("Le délai minimal entre les bêtises doit rester entre 1 et 60 minutes.")
        if not 0 <= values.prank_frequency_percent <= 50:
            raise ValueError("La fréquence des bêtises doit rester entre 0 et 50 %.")
        if not 1 <= values.window_push_distance <= 30:
            raise ValueError("La distance de poussée doit rester entre 1 et 30 pixels.")
        if values.behavior_profile not in {"calm", "normal", "playful"}:
            raise ValueError(f"Profil de comportement inconnu : {values.behavior_profile}")
        values.appearance.validate()
        supported_expressions = {expression.value for expression in Expression}
        if any(
            not isinstance(executable, str)
            or not executable.casefold().endswith(".exe")
            or not isinstance(expression, str)
            or expression not in supported_expressions
            for executable, expression in values.reaction_rules.items()
        ):
            raise ValueError("Les règles de réactions enregistrées sont invalides.")
        self._settings.setValue("theme", values.theme)
        self._settings.setValue("character_scale", values.character_scale)
        self._settings.setValue("animation_speed", values.animation_speed)
        self._settings.setValue("brightness", values.brightness)
        self._settings.setValue("application_reactions", values.application_reactions)
        self._settings.setValue("autonomous_enabled", values.autonomous_enabled)
        self._settings.setValue("autonomous_walking", values.autonomous_walking)
        self._settings.setValue("autonomous_running", values.autonomous_running)
        self._settings.setValue("autonomous_jumping", values.autonomous_jumping)
        self._settings.setValue("autonomous_climbing", values.autonomous_climbing)
        self._settings.setValue(
            "interaction_interval_minutes", values.interaction_interval_minutes
        )
        self._settings.setValue("cursor_reactions", values.cursor_reactions)
        self._settings.setValue("window_reactions", values.window_reactions)
        self._settings.setValue("movement_speed", values.movement_speed)
        self._settings.setValue("behavior_profile", values.behavior_profile)
        self._settings.setValue("pranks_enabled", values.pranks_enabled)
        self._settings.setValue(
            "prank_frequency_percent",
            values.prank_frequency_percent,
        )
        self._settings.setValue(
            "prank_cooldown_minutes",
            values.prank_cooldown_minutes,
        )
        self._settings.setValue("physics_debug", values.physics_debug)
        self._settings.setValue(
            "window_pushing_enabled",
            values.window_pushing_enabled,
        )
        self._settings.setValue(
            "window_push_distance",
            values.window_push_distance,
        )
        self._settings.setValue("idle_sleep_enabled", values.idle_sleep_enabled)
        self._settings.setValue("idle_sleep_minutes", values.idle_sleep_minutes)
        self._settings.setValue(
            "application_reactions_version",
            self.APPLICATION_REACTIONS_VERSION,
        )
        self._settings.setValue(
            "reaction_rules", json.dumps(values.reaction_rules, ensure_ascii=False)
        )
        self._settings.setValue("ai_enabled", values.ai_enabled)
        self._settings.setValue("model_path", values.model_path)
        self._settings.setValue("spontaneous_enabled", values.spontaneous_enabled)
        self._settings.setValue(
            "spontaneous_interval_minutes", values.spontaneous_interval_minutes
        )
        self._settings.setValue("silent", values.silent)
        self._settings.setValue("autostart", values.autostart)
        self._settings.setValue("data_directory", values.data_directory)
        self._settings.setValue(
            "appearance", json.dumps(values.appearance.to_dict(), ensure_ascii=False)
        )
        self._settings.sync()
        if self._settings.status() != QSettings.Status.NoError:
            raise RuntimeError("Qt n'a pas pu enregistrer les réglages.")

    def _bounded_int(self, key: str, default: int, minimum: int, maximum: int) -> int:
        try:
            value = int(self._settings.value(key, default))
        except (TypeError, ValueError) as error:
            raise RuntimeError(f"Réglage numérique invalide : {key}.") from error
        if not minimum <= value <= maximum:
            raise RuntimeError(f"Réglage hors limites : {key}.")
        return value

    def _bool(self, key: str, default: bool) -> bool:
        value: Any = self._settings.value(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.casefold()
            if normalized in {"true", "1", "yes"}:
                return True
            if normalized in {"false", "0", "no"}:
                return False
            raise RuntimeError(f"Réglage booléen invalide : {key}.")
        if isinstance(value, int):
            if value in {0, 1}:
                return value == 1
        raise RuntimeError(f"Réglage booléen invalide : {key}.")

    def _behavior_profile(self) -> str:
        profile = str(self._settings.value("behavior_profile", "normal"))
        if profile not in {"calm", "normal", "playful"}:
            raise RuntimeError(f"Profil de comportement inconnu : {profile}")
        return profile
