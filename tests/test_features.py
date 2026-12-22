import ctypes
import os
import sys
import tempfile
import unittest
from ctypes import wintypes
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
from character.animations import AnimationState, MotionState
from character.behavior import (
    BehaviorAction,
    BehaviorContext,
    BehaviorEngine,
    PrankAction,
    PrankDirector,
)
from character.appearance import Appearance
from character.character import CharacterWidget
from character.debug_overlay import PhysicsDebugOverlay
from character.expressions import Expression, expression_for_application
from character.physics import DesktopBody
from chat.input_window import CompanionInputWindow
from chat.basic_responses import BasicResponseRouter
from chat.behavior_intent import extract_intent, visible_response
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
from integrations.window_interactions import WindowInteractionManager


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

    def test_personality_profile_changes_only_the_system_instruction(self) -> None:
        conversation = Conversation()
        conversation.add("user", "Salut")

        calm = conversation.for_generation(personality_profile="calm")
        playful = conversation.for_generation(personality_profile="playful")

        self.assertIn("calme et douce", calm[0]["content"])
        self.assertIn("enjouée", playful[0]["content"])
        self.assertEqual(calm[1], playful[1])
        with self.assertRaises(ValueError):
            conversation.for_generation(personality_profile="unknown")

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
        self.assertLessEqual(dialog.width(), 800)
        self.assertLessEqual(dialog.height(), 650)
        dialog.theme_choice.setCurrentIndex(dialog.theme_choice.findData("neon"))
        dialog.interval.setValue(15)
        dialog.ai_enabled.setChecked(False)
        dialog.autonomous_walking.setChecked(False)
        dialog.autonomous_jumping.setChecked(False)
        dialog.pranks.setChecked(False)
        dialog.prank_frequency.setValue(35)
        dialog.prank_cooldown.setValue(8)
        dialog.window_pushing.setChecked(True)
        dialog.window_push_distance.setValue(16)
        dialog.physics_debug.setChecked(True)
        dialog.behavior_profile.setCurrentIndex(
            dialog.behavior_profile.findData("playful")
        )
        dialog.movement_speed.setValue(90)
        dialog.interaction_interval.setValue(7)
        dialog.idle_sleep_minutes.setValue(12)
        values = dialog.values()
        self.assertEqual(values.theme, "neon")
        self.assertEqual(values.spontaneous_interval_minutes, 15)
        self.assertFalse(values.ai_enabled)
        self.assertFalse(values.autonomous_walking)
        self.assertFalse(values.autonomous_jumping)
        self.assertEqual(values.behavior_profile, "playful")
        self.assertEqual(values.movement_speed, 90)
        self.assertEqual(values.interaction_interval_minutes, 7)
        self.assertFalse(values.pranks_enabled)
        self.assertEqual(values.prank_frequency_percent, 35)
        self.assertEqual(values.prank_cooldown_minutes, 8)
        self.assertTrue(values.window_pushing_enabled)
        self.assertEqual(values.window_push_distance, 16)
        self.assertTrue(values.physics_debug)
        self.assertEqual(values.idle_sleep_minutes, 12)
        dialog.close()

    def test_prank_director_obeys_profile_cooldown_and_varies_actions(self) -> None:
        rng = Mock()
        rng.random.return_value = 0.0
        rng.choice.side_effect = [PrankAction.DANCE, PrankAction.PEEK]
        director = PrankDirector(rng)

        self.assertIn(PrankAction.WAVE, director._ACTIONS)
        self.assertNotIn("disappear", {action.value for action in director._ACTIONS})
        self.assertIsNone(director.choose("calm", 60, now=100))
        self.assertEqual(
            director.choose("playful", 300, now=100),
            PrankAction.DANCE,
        )
        self.assertIsNone(director.choose("playful", 300, now=399))
        self.assertEqual(
            director.choose("playful", 300, now=400),
            PrankAction.PEEK,
        )

    def test_prank_director_frequency_controls_chance(self) -> None:
        rng = Mock()
        rng.random.side_effect = [0.0, 0.11, 0.12]
        rng.choice.return_value = PrankAction.DANCE
        director = PrankDirector(rng)

        self.assertIsNone(
            director.choose("playful", 0, frequency_percent=0, now=100)
        )
        self.assertEqual(
            director.choose("normal", 0, frequency_percent=20, now=101),
            PrankAction.DANCE,
        )
        director.reset()
        self.assertIsNone(
            director.choose("normal", 0, frequency_percent=20, now=102)
        )

    def test_wave_prank_keeps_the_character_sprite_visible(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=False,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._body.grounded = True
            window._body.motion = MotionState.IDLE
            window._execute_prank(PrankAction.WAVE)

            sprite = window.character.render_sprite()
            opaque_pixels = sum(
                sprite.pixelColor(x, y).alpha() > 0
                for y in range(sprite.height())
                for x in range(sprite.width())
            )
            self.assertTrue(window._prank_active)
            self.assertEqual(window.character._idle_gesture, "wave")
            self.assertGreater(opaque_pixels, 700)

            window._finish_prank()
            visible_after = window.character.render_sprite()
            self.assertGreater(
                sum(
                    visible_after.pixelColor(x, y).alpha() > 0
                    for y in range(sprite.height())
                    for x in range(sprite.width())
                ),
                700,
            )
        finally:
            window.close()

    def test_window_push_clamps_axes_and_preserves_window_size(self) -> None:
        original = QRect(20, 30, 40, 30)
        work_area = QRect(0, 0, 100, 100)

        right = WindowInteractionManager.calculate_target(
            original, work_area, 50, 0, 12
        )
        up = WindowInteractionManager.calculate_target(
            original, work_area, 0, -50, 12
        )
        clipped = WindowInteractionManager.calculate_target(
            QRect(15, 20, 80, 60), work_area, 30, 0, 30
        )

        self.assertEqual(right, QRect(32, 30, 40, 30))
        self.assertEqual(up, QRect(20, 18, 40, 30))
        self.assertEqual(clipped, QRect(20, 20, 80, 60))
        self.assertTrue(work_area.contains(clipped))

    def test_physics_debug_overlay_does_not_intercept_mouse_events(self) -> None:
        owner = QWidget()
        overlay = PhysicsDebugOverlay(owner)
        owner.resize(120, 132)
        overlay.setGeometry(owner.rect())
        overlay.set_state(
            QRect(10, 20, 30, 40),
            (QRect(0, 60, 120, 8), QRect(200, 200, 50, 50)),
            QPoint(0, 0),
        )

        self.assertTrue(
            overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        )
        self.assertEqual(overlay._platforms, (QRect(0, 60, 120, 8),))
        owner.close()

    def test_debug_collision_points_cover_floor_side_and_ceiling(self) -> None:
        body = QRect(10, 20, 20, 20)
        contacts = MainWindow._collision_points(
            body,
            (
                QRect(0, 40, 100, 10),
                QRect(30, 20, 10, 20),
                QRect(10, 10, 20, 10),
            ),
        )

        self.assertIn(QPoint(19, 40), contacts)
        self.assertIn(QPoint(30, 29), contacts)
        self.assertIn(QPoint(19, 20), contacts)

    def test_character_physics_box_uses_visible_sprite_coordinates(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=False,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._reload_external_settings = Mock()
            window.show()
            self.app.processEvents()
            window._sync_body_geometry_from_widget()
            collision = window.character.collision_geometry()
            top_left = window.character.mapToGlobal(collision.topLeft())

            self.assertEqual(window._body.x, top_left.x())
            self.assertEqual(window._body.y, top_left.y())
            self.assertEqual(window._body.width, collision.width())
            self.assertEqual(window._body.height, collision.height())
            self.assertLess(window._body.height, window.height())
        finally:
            window.close()

    def test_companion_window_is_clamped_into_available_screen_area(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=False,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window.move(-500, -500)
            window._keep_window_on_screen()

            screen = self.app.primaryScreen()
            self.assertIsNotNone(screen)
            self.assertTrue(
                screen.availableGeometry().contains(window.frameGeometry())
            )
        finally:
            window.close()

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
                self.assertEqual(window.size().width(), 120)
                self.assertEqual(window.size().height(), 132)
                self.assertIsNone(window._input_window.parent())
                self.assertIsNotNone(window._input_window.message_input)

                window._on_active_application_changed("Spotify.exe")
                self.assertEqual(
                    window.character.animation.expression,
                    Expression.DANCE,
                )

                window._settings.character_scale = 140
                window._apply_preferences()
                self.assertEqual(window.size().width(), 156)
                self.assertEqual(window.size().height(), 172)
            finally:
                window.close()
                self.app.setOrganizationName(original_organization)

    def test_native_hit_test_passes_through_only_transparent_pixels(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=False,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._reload_external_settings = Mock()
            window.show()
            self.app.processEvents()
            native_message = wintypes.MSG()
            native_message.message = 0x0084

            transparent_point = window.character.mapToGlobal(QPoint(0, 0))
            with (
                patch("app.window.sys.platform", "win32"),
                patch("app.window.QCursor.pos", return_value=transparent_point),
            ):
                transparent_result = window.nativeEvent(
                    b"windows_generic_MSG",
                    ctypes.addressof(native_message),
                )
            self.assertEqual(transparent_result, (True, -1))

            opaque_point = window.character.mapToGlobal(
                window.character.sprite_geometry().center()
            )
            with (
                patch("app.window.sys.platform", "win32"),
                patch("app.window.QCursor.pos", return_value=opaque_point),
                patch("app.window.QMainWindow.nativeEvent", return_value=(False, 0)),
            ):
                opaque_result = window.nativeEvent(
                    b"windows_generic_MSG",
                    ctypes.addressof(native_message),
                )
            self.assertFalse(opaque_result[0])
        finally:
            window.close()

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

    def test_desktop_physics_recovers_character_spawned_above_screen(self) -> None:
        screen = QRect(0, 0, 200, 200)
        body = DesktopBody(x=50, y=-120, width=20, height=20)

        body.step(1 / 30, screen, screen_areas=(screen,))

        self.assertGreaterEqual(body.y, screen.top())
        self.assertLess(body.y, screen.bottom())

    def test_body_stumbles_only_when_grounded(self) -> None:
        body = DesktopBody(x=40, y=60, width=20, height=20, grounded=True)

        self.assertTrue(body.stumble(-1))
        self.assertEqual(body.motion, MotionState.TRIPPING)
        self.assertEqual(body.velocity_x, -75)
        self.assertLess(body.velocity_y, 0)
        self.assertFalse(body.stumble(1))

    def test_window_push_animation_uses_the_collision_direction(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=True,
            window_pushing_enabled=True,
            window_push_distance=7,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._body.set_position(30, 40)
            window._body.width = 20
            window._body.height = 20
            right_surface = QRect(50, 30, 30, 60)
            window._window_fragments = ((123, right_surface),)
            window._window_rects = {123: right_surface}
            with patch.object(window, "_safe_to_push", return_value=True):
                window._try_push_collided_window(600, 0)

            self.assertEqual(window._push_window_handle, 123)
            self.assertEqual(window._push_direction, (1, 0))
            self.assertEqual(window._push_remaining, 7)
            self.assertEqual(window._body.motion, MotionState.PUSHING)
            window._finish_window_push()

            contacts = (
                (QRect(50, 30, 30, 60), 80, 40, -600, 0, (-1, 0)),
                (QRect(30, 30, 60, 10), 40, 40, 0, -500, (0, -1)),
                (QRect(20, 60, 60, 30), 40, 40, 0, 500, (0, 1)),
            )
            for surface, x, y, velocity_x, velocity_y, expected in contacts:
                window._body.set_position(x, y)
                window._body.width = 20
                window._body.height = 20
                window._window_fragments = ((123, surface),)
                window._window_rects = {123: surface}
                with patch.object(window, "_safe_to_push", return_value=True):
                    window._try_push_collided_window(velocity_x, velocity_y)
                self.assertEqual(window._push_direction, expected)
                window._finish_window_push()

            clipped = QRect(50, 30, 20, 60)
            window._body.set_position(30, 40)
            window._window_fragments = ((123, clipped),)
            window._window_rects = {123: QRect(40, 30, 40, 60)}
            with patch.object(window, "_safe_to_push", return_value=True):
                window._try_push_collided_window(600, 0)
            self.assertIsNone(window._push_window_handle)
        finally:
            window._finish_window_push()
            window.close()

    def test_body_walks_jumps_lands_and_recovers(self) -> None:
        platform = QRect(0, 80, 200, 10)
        body = DesktopBody(
            x=40,
            y=60,
            width=20,
            height=20,
            grounded=True,
        )

        self.assertTrue(body.walk(1, 100))
        body.step(0.05, QRect(0, 0, 200, 200), (platform,))
        self.assertEqual(body.motion, MotionState.WALKING)
        self.assertGreater(body.x, 40)

        self.assertTrue(body.jump())
        self.assertEqual(body.motion, MotionState.JUMPING)
        states = []
        for _ in range(30):
            body.step(0.05, QRect(0, 0, 200, 200), (platform,))
            states.append(body.motion)
        self.assertTrue(body.grounded)
        self.assertIn(MotionState.LANDING, states)
        self.assertIn(MotionState.RECOVERING, states)

    def test_body_can_hang_swing_and_climb_to_a_window_edge(self) -> None:
        surface = QRect(50, 100, 100, 12)
        body = DesktopBody(x=20, y=60, width=20, height=20)

        self.assertTrue(body.hang(surface, -1))
        self.assertEqual(body.motion, MotionState.HANGING)
        self.assertTrue(body.swing())
        for _ in range(14):
            body.step(0.05, QRect(0, 0, 200, 200), (surface,))
        self.assertEqual(body.motion, MotionState.HANGING)

        self.assertTrue(body.climb())
        for _ in range(14):
            body.step(0.05, QRect(0, 0, 200, 200), (surface,))
        self.assertEqual(body.motion, MotionState.RECOVERING)
        self.assertTrue(body.grounded)
        self.assertEqual(body.y, surface.top() - body.height)

    def test_body_catches_a_window_edge_when_enabled(self) -> None:
        body = DesktopBody(x=23, y=78, width=20, height=20, velocity_y=400)
        surface = QRect(50, 100, 100, 10)

        body.step(0.05, QRect(0, 0, 200, 200), (surface,), allow_hang=True)

        self.assertEqual(body.motion, MotionState.HANGING)
        self.assertFalse(body.grounded)

    def test_body_stops_at_window_side_and_plays_bump_state(self) -> None:
        body = DesktopBody(
            x=20,
            y=40,
            width=20,
            height=20,
            velocity_x=600,
        )
        window = QRect(50, 30, 30, 60)

        body.step(0.05, QRect(0, 0, 200, 200), (window,))

        self.assertEqual(body.x, 30)
        self.assertEqual(body.velocity_x, 0)
        self.assertEqual(body.motion, MotionState.BUMPING)

    def test_body_hits_window_ceiling_and_is_displaced_from_new_window(self) -> None:
        ceiling_hit = DesktopBody(
            x=40,
            y=40,
            width=20,
            height=20,
            velocity_y=-500,
        )
        ceiling = QRect(30, 20, 50, 10)

        ceiling_hit.step(0.05, QRect(0, 0, 200, 200), (ceiling,))

        self.assertEqual(ceiling_hit.y, ceiling.bottom() + 1)
        self.assertEqual(ceiling_hit.velocity_y, 0)
        self.assertEqual(ceiling_hit.motion, MotionState.BUMPING)

        window_opened_over_body = DesktopBody(x=50, y=50, width=20, height=20)
        moved_window = QRect(45, 45, 20, 30)
        window_opened_over_body.step(
            0.01,
            QRect(0, 0, 200, 200),
            (moved_window,),
        )

        self.assertEqual(window_opened_over_body.x, 25)
        self.assertEqual(window_opened_over_body.motion, MotionState.BUMPING)

    def test_body_can_jump_between_window_platforms(self) -> None:
        body = DesktopBody(
            x=40,
            y=80,
            width=20,
            height=20,
            grounded=True,
        )
        current_window = QRect(0, 100, 100, 10)
        next_window = QRect(130, 70, 100, 10)

        self.assertTrue(body.jump(620, horizontal_speed=220))
        for _ in range(20):
            body.step(
                0.05,
                QRect(0, 0, 300, 300),
                (current_window, next_window),
            )

        self.assertTrue(body.grounded)
        self.assertEqual(body.y, next_window.top() - body.height)

    def test_autonomous_jump_targets_a_nearby_window(self) -> None:
        with patch("app.window.SettingsStore.load", return_value=AppSettings()):
            window = MainWindow()
        window._platforms = (
            QRect(0, 100, 100, 10),
            QRect(130, 70, 100, 10),
        )
        window._body = DesktopBody(
            x=40,
            y=80,
            width=20,
            height=20,
            grounded=True,
        )

        self.assertTrue(window._jump_to_adjacent_window(direction=1))
        self.assertGreater(window._body.velocity_x, 0)
        self.assertEqual(window._body.motion, MotionState.JUMPING)
        window.close()

    def test_autonomous_behavior_avoids_recent_repetition(self) -> None:
        engine = BehaviorEngine()
        enabled = {
            BehaviorAction.WALK,
            BehaviorAction.RUN,
            BehaviorAction.JUMP,
            BehaviorAction.LOOK_AROUND,
        }
        context = BehaviorContext(grounded=True)

        first = engine.choose("normal", context, enabled)
        second = engine.choose("normal", context, enabled)

        self.assertNotEqual(first, second)

    def test_autonomous_hanging_behavior_only_selects_safe_recovery(self) -> None:
        engine = BehaviorEngine()

        action = engine.choose(
            "playful",
            BehaviorContext(grounded=False, hanging=True),
            {BehaviorAction.CLIMB, BehaviorAction.SWING},
        )

        self.assertIn(action, {BehaviorAction.CLIMB, BehaviorAction.SWING})

    def test_ai_intent_marker_is_hidden_and_restricted_to_allowlisted_actions(self) -> None:
        message = "On fait un petit saut ! [[BERTRAND_INTENT:jump]]"
        self.assertEqual(visible_response(message), "On fait un petit saut !")
        self.assertEqual(
            extract_intent(message),
            ("On fait un petit saut !", BehaviorAction.JUMP),
        )
        self.assertEqual(
            extract_intent("D'accord. [[BERTRAND_INTENT:close_window]]"),
            ("D'accord.", None),
        )
        self.assertIsNone(
            BehaviorEngine().accept_suggestion(
                "jump",
                "normal",
                BehaviorContext(grounded=False),
                {BehaviorAction.JUMP},
            )
        )

    def test_ai_suggested_action_is_ignored_when_autonomy_is_disabled(self) -> None:
        settings = AppSettings(
            autonomous_enabled=False,
            application_reactions=False,
            cursor_reactions=False,
            window_reactions=False,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._body.grounded = True
            window._apply_behavior_suggestion(BehaviorAction.JUMP)
            self.assertEqual(window._body.motion, MotionState.IDLE)
        finally:
            window.close()

    def test_allowed_ai_suggestion_passes_through_the_behavior_controller(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            cursor_reactions=False,
            window_reactions=False,
            autonomous_enabled=True,
            autonomous_jumping=True,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._body.grounded = True
            window._worker_mode = "user"
            window._worker_result = (
                "Je tente un petit saut ! [[BERTRAND_INTENT:jump]]"
            )
            window._finish_worker()

            self.assertEqual(window._body.motion, MotionState.JUMPING)
            self.assertEqual(
                window._conversation.for_generation()[-1]["content"],
                "Je tente un petit saut !",
            )
        finally:
            window.close()

    def test_window_motion_near_companion_triggers_a_visual_reaction(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=True,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            target = window.frameGeometry().adjusted(-20, -20, 20, 20)
            window._on_windows_changed((target,))
            self.assertEqual(
                window.character.animation.expression,
                Expression.CURIOUS,
            )
        finally:
            window.close()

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

    def test_physics_keeps_body_position_after_manual_move(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=False,
            cursor_reactions=False,
            window_reactions=False,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._physics_timer.stop()
            window._sync_body_geometry_from_widget()
            window._body.x += 20
            expected_x = window._body.x
            window._body.motion = MotionState.HANGING
            with patch.object(window, "_keep_window_on_screen"):
                window._physics_step()
            self.assertEqual(window._body.x, expected_x)
        finally:
            window.close()

    def test_silent_mode_does_not_disable_autonomous_behaviors(self) -> None:
        settings = AppSettings(
            application_reactions=False,
            autonomous_enabled=True,
            cursor_reactions=False,
            window_reactions=False,
            silent=True,
        )
        with patch("app.window.SettingsStore.load", return_value=settings):
            window = MainWindow()
        try:
            window._autonomy_timer.stop()
            window._schedule_autonomy()
            self.assertTrue(window._autonomy_timer.isActive())
        finally:
            window.close()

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
        handles: list[tuple] = []
        monitor.cursor_moved.connect(cursors.append)
        monitor.windows_changed.connect(windows.append)
        monitor.window_handles_changed.connect(handles.append)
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
        self.assertEqual(handles, [((1, 100, 200, 300, 400),)])
        monitor.stop()

    def test_window_colliders_exclude_occluded_regions(self) -> None:
        window = QRect(0, 0, 100, 100)
        overlay = QRect(25, 25, 50, 50)

        visible = DesktopEnvironmentMonitor._visible_rectangles(
            window,
            [overlay],
        )

        self.assertEqual(len(visible), 4)
        self.assertEqual(sum(rect.width() * rect.height() for rect in visible), 7500)
        self.assertTrue(all(not rect.intersects(overlay) for rect in visible))
        self.assertEqual(
            DesktopEnvironmentMonitor._visible_rectangles(window, [QRect(window)]),
            (),
        )

    def test_settings_are_saved_and_restored_locally(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "settings.ini")
            store = SettingsStore(QSettings(path, QSettings.Format.IniFormat))
            original = AppSettings(
                theme="neon",
                silent=True,
                autonomous_enabled=False,
                autonomous_walking=False,
                autonomous_running=True,
                autonomous_jumping=False,
                autonomous_climbing=True,
                interaction_interval_minutes=7,
                cursor_reactions=False,
                window_reactions=True,
                movement_speed=95,
                behavior_profile="playful",
                pranks_enabled=False,
                prank_frequency_percent=37,
                prank_cooldown_minutes=9,
                physics_debug=True,
                window_pushing_enabled=True,
                window_push_distance=18,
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
            self.assertFalse(restored.autonomous_walking)
            self.assertTrue(restored.autonomous_running)
            self.assertFalse(restored.autonomous_jumping)
            self.assertTrue(restored.autonomous_climbing)
            self.assertEqual(restored.interaction_interval_minutes, 7)
            self.assertFalse(restored.cursor_reactions)
            self.assertTrue(restored.window_reactions)
            self.assertEqual(restored.movement_speed, 95)
            self.assertEqual(restored.behavior_profile, "playful")
            self.assertEqual(restored.prank_frequency_percent, 37)
            self.assertFalse(restored.pranks_enabled)
            self.assertEqual(restored.prank_cooldown_minutes, 9)
            self.assertTrue(restored.physics_debug)
            self.assertTrue(restored.window_pushing_enabled)
            self.assertEqual(restored.window_push_distance, 18)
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
        self.assertTrue(
            bubble.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        )
        self.assertTrue(
            bubble._fit_message("mot " * 120, 120, 40).endswith("…")
        )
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
