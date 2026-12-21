import os
import sys
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QPoint, QRect, QSettings, QTimer, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget

from app.window import MainWindow
from app.settings import AppSettings, SettingsStore
from app.settings_dialog import SettingsDialog
from character.animations import AnimationState
from character.appearance import Appearance
from character.character import CharacterWidget
from character.expressions import Expression, expression_for_application
from character.physics import DesktopBody
from chat.input_window import CompanionInputWindow
from chat.basic_responses import BasicResponseRouter
from chat.conversation import Conversation
from chat.local_ai import ChatWorker, LocalAI
from chat.personality import FALLBACK_REMARKS
from chat.speech_bubble import SpeechBubble
from chat.spontaneous_messages import RemarkPool, SpontaneousScheduler
from customization.pixel_editor import PixelEditorDialog
from customization.profiles import ProfileStore
from customization.quick_customizer import QuickCustomizerDialog
from integrations.active_application import ActiveApplicationMonitor
from integrations.desktop_environment import DesktopEnvironmentMonitor


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_appearance_profile_round_trip_preserves_pixels(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ProfileStore(directory)
            original = Appearance(
                name="Zoé",
                accessory="glasses",
                pixels={"0,0": "#123456", "1,0": None},
            )
            path = store.save(original)
            restored = store.load("Zoé")

            self.assertEqual(path.parent, store.directory)
            self.assertEqual(restored.to_dict(), original.to_dict())

    def test_profile_slugs_do_not_collide_for_different_names(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ProfileStore(directory)
            store.save(Appearance(name="A B"))
            store.save(Appearance(name="A/B"))
            self.assertEqual(set(store.names()), {"A B", "A/B"})

    def test_profile_name_cannot_escape_profile_folder(self) -> None:
        with self.assertRaises(ValueError):
            ProfileStore._filename("..\\..\\")

    def test_pixel_overrides_draw_and_erase_exact_cells(self) -> None:
        character = CharacterWidget()
        character.set_appearance(Appearance(pixels={"0,0": "#123456"}))
        sprite = character.render_sprite()
        self.assertEqual(sprite.pixelColor(0, 0).name(), "#123456")

        character.set_appearance(Appearance(pixels={"5,8": None}))
        sprite = character.render_sprite()
        self.assertEqual(sprite.pixelColor(5, 8).alpha(), 0)
        character.close()

    def test_pixel_editor_supports_undo_and_live_preview(self) -> None:
        character = CharacterWidget()
        previews: list[Appearance] = []
        with tempfile.TemporaryDirectory() as directory:
            editor = PixelEditorDialog(
                Appearance(),
                ProfileStore(directory),
                lambda: character.render_sprite(),
                previews.append,
            )
            editor._paint_pixel(0, 0)
            self.assertIn("0,0", editor.appearance.pixels)
            self.assertEqual(len(previews), 1)

            editor._undo_change()
            self.assertNotIn("0,0", editor.appearance.pixels)
            editor._redo_change()
            self.assertIn("0,0", editor.appearance.pixels)
            editor.close()
        character.close()

    def test_animation_sleep_and_wake_are_independent_states(self) -> None:
        animation = AnimationState()
        animation.set_expression(Expression.CURIOUS)
        animation.sleep()
        animation.set_expression(Expression.HAPPY)
        self.assertEqual(animation.expression, Expression.SLEEP)
        self.assertTrue(animation.sleeping)

        animation.wake()
        self.assertEqual(animation.expression, Expression.WAKE)
        animation.finish_waking()
        self.assertEqual(animation.expression, Expression.REST)

    def test_conversation_context_is_bounded_and_clearable(self) -> None:
        conversation = Conversation(max_messages=4)
        for index in range(5):
            conversation.add("user", f"question {index}")
            conversation.add("assistant", f"answer {index}")

        messages = conversation.for_generation()
        self.assertEqual(len(messages), 5)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[-1]["content"], "answer 4")
        conversation.clear()
        self.assertFalse(conversation.is_active)

    def test_basic_questions_get_local_answers_without_a_model(self) -> None:
        router = BasicResponseRouter()
        moment = datetime(2026, 12, 19, 16, 8)
        time_reply = router.respond("Quelle heure est-il ?", now=moment)
        date_reply = router.respond("Quel jour sommes-nous ?", now=moment)
        joke_reply = router.respond("Raconte-moi une blague.", now=moment)

        self.assertIsNotNone(time_reply)
        self.assertIsNotNone(date_reply)
        self.assertIsNotNone(joke_reply)
        self.assertIn("16 h 08", time_reply.text)
        self.assertIn("samedi 19 décembre 2026", date_reply.text)
        self.assertTrue(joke_reply.text)
        self.assertIsNone(router.respond("Quelle est la capitale du Japon ?"))

    def test_spontaneous_remarks_include_questions(self) -> None:
        questions = [remark for remark in FALLBACK_REMARKS if "?" in remark]
        self.assertGreaterEqual(len(questions), 5)

    def test_settings_validate_reaction_rules(self) -> None:
        rules = SettingsDialog._parse_reaction_rules(
            "code.exe = focused\nchrome.exe = curious"
        )
        self.assertEqual(rules["code.exe"], "focused")
        with self.assertRaises(ValueError):
            SettingsDialog._parse_reaction_rules("chrome.exe = read_window_text")

    def test_settings_dialog_returns_selected_values(self) -> None:
        dialog = SettingsDialog(AppSettings())
        dialog.theme_choice.setCurrentIndex(dialog.theme_choice.findData("neon"))
        dialog.interval.setValue(15)
        dialog.ai_enabled.setChecked(False)
        dialog.behavior_profile.setCurrentIndex(
            dialog.behavior_profile.findData("playful")
        )
        dialog.movement_speed.setValue(90)
        dialog.idle_sleep_minutes.setValue(12)
        values = dialog.values()
        self.assertEqual(values.theme, "neon")
        self.assertEqual(values.spontaneous_interval_minutes, 15)
        self.assertFalse(values.ai_enabled)
        self.assertEqual(values.behavior_profile, "playful")
        self.assertEqual(values.movement_speed, 90)
        self.assertEqual(values.idle_sleep_minutes, 12)
        dialog.close()

    def test_companion_window_is_transparent_and_chat_is_separate(self) -> None:
        original_organization = self.app.organizationName()
        self.app.setOrganizationName("Bertrand Test Suite")
        with patch(
            "app.window.SettingsStore.load",
            return_value=AppSettings(application_reactions=True),
        ):
            window = MainWindow()
            try:
                self.assertIsNotNone(window.character)
                self.assertEqual(window.findChildren(QLineEdit), [])
                self.assertEqual(window.findChildren(QPushButton), [])
                self.assertTrue(
                    window.windowFlags() & Qt.WindowType.FramelessWindowHint
                )
                self.assertTrue(
                    window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
                )
                self.assertTrue(
                    window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
                )
                self.assertEqual(window.size().width(), 150)
                self.assertEqual(window.size().height(), 170)
                self.assertIsNone(window._input_window.parent())
                self.assertIsNotNone(window._input_window.message_input)

                window._on_active_application_changed("Spotify.exe")
                self.assertEqual(
                    window.character.animation.expression,
                    Expression.DANCE,
                )
            finally:
                window.close()
                self.app.setOrganizationName(original_organization)

    def test_input_window_hides_without_closing_its_owner(self) -> None:
        input_window = CompanionInputWindow()
        input_window.show()
        self.app.processEvents()
        event = QCloseEvent()
        input_window.closeEvent(event)
        self.assertFalse(event.isAccepted())
        self.assertFalse(input_window.isVisible())
        input_window.deleteLater()

    def test_desktop_physics_applies_gravity_and_lands_on_platforms(self) -> None:
        body = DesktopBody(x=50, y=75, width=20, height=20, velocity_y=300)
        platform = QRect(0, 100, 200, 10)
        body.step(0.05, QRect(0, 0, 200, 200), (platform,))
        self.assertTrue(body.grounded)
        self.assertEqual(body.y, 80)
        self.assertEqual(body.velocity_y, 0)

    def test_dragged_desktop_body_is_not_moved_by_physics(self) -> None:
        body = DesktopBody(
            x=40,
            y=30,
            width=20,
            height=20,
            velocity_y=100,
            dragging=True,
        )
        body.step(0.05, QRect(0, 0, 200, 200))
        self.assertEqual((body.x, body.y), (40, 30))
        self.assertEqual(body.velocity_y, 100)

    def test_desktop_companion_sleeps_and_wakes_on_system_activity(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=False,
            idle_sleep_enabled=True,
            idle_sleep_minutes=5,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            with patch("app.window.system_idle_seconds", return_value=301):
                window._check_system_idle()
            self.assertTrue(window.character.is_sleeping)
            with patch("app.window.system_idle_seconds", return_value=1):
                window._check_system_idle()
            self.assertFalse(window.character.is_sleeping)
        finally:
            window.close()

    def test_desktop_monitor_emits_only_position_changes(self) -> None:
        monitor = DesktopEnvironmentMonitor()
        cursors: list[QPoint] = []
        windows: list[tuple[QRect, ...]] = []
        monitor.cursor_moved.connect(cursors.append)
        monitor.windows_changed.connect(windows.append)
        with (
            patch("integrations.desktop_environment.sys.platform", "win32"),
            patch.object(monitor, "_read_cursor", return_value=(12, 24)),
            patch.object(
                monitor,
                "_read_windows",
                return_value=((1, 100, 200, 300, 400),),
            ),
        ):
            monitor._poll()
            monitor._poll()
        self.assertEqual(cursors, [QPoint(12, 24)])
        self.assertEqual(windows, [(QRect(100, 200, 300, 400),)])
        monitor.stop()

    def test_settings_are_saved_and_restored_locally(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "settings.ini")
            store = SettingsStore(QSettings(path, QSettings.Format.IniFormat))
            original = AppSettings(
                theme="neon",
                silent=True,
                autonomous_enabled=False,
                cursor_reactions=False,
                window_reactions=True,
                movement_speed=95,
                behavior_profile="playful",
                idle_sleep_enabled=False,
                idle_sleep_minutes=12,
                spontaneous_interval_minutes=15,
                reaction_rules={},
                appearance=Appearance(name="Bertie", accessory="bow"),
                data_directory=directory,
            )
            store.save(original)
            restored = store.load()

            self.assertEqual(restored.theme, "neon")
            self.assertTrue(restored.silent)
            self.assertFalse(restored.autonomous_enabled)
            self.assertFalse(restored.cursor_reactions)
            self.assertTrue(restored.window_reactions)
            self.assertEqual(restored.movement_speed, 95)
            self.assertEqual(restored.behavior_profile, "playful")
            self.assertFalse(restored.idle_sleep_enabled)
            self.assertEqual(restored.idle_sleep_minutes, 12)
            self.assertEqual(restored.spontaneous_interval_minutes, 15)
            self.assertEqual(restored.reaction_rules, {})
            self.assertEqual(restored.appearance.name, "Bertie")
            self.assertEqual(restored.appearance.accessory, "bow")

    def test_existing_settings_migrate_old_disabled_reactions_to_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "legacy-settings.ini")
            legacy = QSettings(path, QSettings.Format.IniFormat)
            legacy.setValue("application_reactions", False)
            legacy.sync()

            restored = SettingsStore(
                QSettings(path, QSettings.Format.IniFormat)
            ).load()

            self.assertTrue(restored.application_reactions)
            self.assertEqual(
                QSettings(path, QSettings.Format.IniFormat).value(
                    "application_reactions_version"
                ),
                SettingsStore.APPLICATION_REACTIONS_VERSION,
            )

    def test_application_reactions_default_on_and_monitor_ignores_bertrand(self) -> None:
        self.assertTrue(AppSettings().application_reactions)
        monitor = ActiveApplicationMonitor()
        changes: list[object] = []
        monitor.application_changed.connect(changes.append)

        with patch(
            "integrations.active_application.active_executable_name",
            side_effect=[
                "Bertrand.exe",
                "Code.exe",
                "Code.exe",
                "BertrandParametres.exe",
                "unknown.exe",
            ],
        ):
            monitor._check()
            monitor._check()
            monitor._check()
            monitor._check()
            monitor._check()

        self.assertEqual(changes, ["code.exe", "unknown.exe"])
        self.assertEqual(monitor._timer.interval(), 750)
        monitor.stop()

    def test_quick_customizer_updates_live_preview(self) -> None:
        previews: list[Appearance] = []
        with tempfile.TemporaryDirectory() as directory:
            dialog = QuickCustomizerDialog(
                Appearance(),
                ProfileStore(directory),
                lambda appearance, _custom: previews.append(appearance),
            )
            dialog._combos["head_shape"].setCurrentIndex(1)
            self.assertEqual(previews[-1].head_shape, "soft")
            dialog.close()

    def test_active_application_mapping_uses_only_executable_name(self) -> None:
        self.assertEqual(
            expression_for_application("Code.exe"),
            Expression.FOCUSED,
        )
        self.assertEqual(
            expression_for_application("PyCharm64.exe"),
            Expression.FOCUSED,
        )
        self.assertEqual(
            expression_for_application("vivaldi.exe"),
            Expression.CURIOUS,
        )
        self.assertEqual(
            expression_for_application("Spotify.exe"),
            Expression.DANCE,
        )
        self.assertEqual(
            expression_for_application("RobloxPlayerBeta.exe"),
            Expression.GAMER,
        )
        self.assertEqual(
            expression_for_application("Discord.exe"),
            Expression.CURIOUS,
        )
        self.assertEqual(
            expression_for_application("WindowsTerminal.exe"),
            Expression.FOCUSED,
        )
        self.assertEqual(
            expression_for_application("League of Legends.exe"),
            Expression.GAMER,
        )
        self.assertIsNone(expression_for_application("unknown.exe"))

    def test_saved_reaction_rules_are_normalized_to_casefolded_names(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "settings.ini")
            store = SettingsStore(QSettings(path, QSettings.Format.IniFormat))
            store.save(
                AppSettings(
                    reaction_rules={"CODE.EXE": "focused"},
                    data_directory=directory,
                )
            )
            self.assertEqual(store.load().reaction_rules, {"code.exe": "focused"})

    def test_remark_pool_does_not_repeat_until_pool_is_exhausted(self) -> None:
        pool = RemarkPool()
        remarks = {pool.next() for _ in range(8)}
        self.assertEqual(len(remarks), 8)

    def test_spontaneous_default_interval_varies_from_ten_to_fifteen_minutes(self) -> None:
        scheduler = SpontaneousScheduler()
        with patch("chat.spontaneous_messages.random.randint", return_value=15):
            scheduler.configure(True, 12)
        self.assertEqual(scheduler._timer.interval(), 15 * 60 * 1000)
        scheduler.stop()

    def test_missing_local_model_returns_install_guidance(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "Aucun modèle local"):
            next(LocalAI("").stream([]))

    def test_missing_llama_engine_explains_environment_and_rebuild(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model:
            with patch.dict(sys.modules, {"llama_cpp": None}):
                with self.assertRaisesRegex(
                    RuntimeError,
                    "requirements-ai.txt.*reconstruis Bertrand.exe",
                ):
                    next(LocalAI(model.name).stream([]))

    def test_unsupported_cpu_instruction_has_actionable_error(self) -> None:
        loader = SimpleNamespace(
            Llama=Mock(side_effect=OSError(-1073741795, "illegal instruction"))
        )
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model:
            with patch.dict(sys.modules, {"llama_cpp": loader}):
                with self.assertRaisesRegex(RuntimeError, "instructions CPU.*AVX/AVX2"):
                    next(LocalAI(model.name).stream([]))

    def test_speech_bubble_replaces_text_and_sets_reading_duration(self) -> None:
        owner = QWidget()
        character = CharacterWidget(parent=owner)
        character.resize(320, 320)
        bubble = SpeechBubble(owner)
        bubble.show_message("Bonjour !", character, streaming=True)
        self.assertEqual(bubble._label.text(), "Bonjour !")
        bubble.finish_stream()
        self.assertEqual(bubble._hide_timer.interval(), 3200)
        bubble.show_message("Une réponse plus longue.", character, streaming=True)
        self.assertEqual(bubble._label.text(), "Une réponse plus longue.")
        bubble.hide_immediately()
        bubble.close()
        owner.close()

    def test_chat_worker_reports_missing_model_asynchronously(self) -> None:
        worker = ChatWorker(LocalAI(""), [])
        errors: list[str] = []
        loop = QEventLoop()
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        worker.failed.connect(lambda message: (errors.append(message), loop.quit()))
        worker.start()
        timeout.start(5000)
        loop.exec()
        timeout.stop()
        worker.wait()

        self.assertTrue(errors)
        self.assertIn("Aucun modèle local", errors[0])


if __name__ == "__main__":
    unittest.main()
