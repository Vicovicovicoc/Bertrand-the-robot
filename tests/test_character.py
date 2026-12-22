import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QPoint, QTimer, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from character.animations import MotionState, Orientation
from character.appearance import Appearance
from character.character import CharacterWidget
from character.expressions import Expression


class CharacterWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_blink_changes_state_and_returns_to_open_eyes(self) -> None:
        character = CharacterWidget()
        self.assertFalse(character._blink)

        character.trigger_blink()
        self.assertTrue(character._blink)

        loop = QEventLoop()
        QTimer.singleShot(200, loop.quit)
        loop.exec()
        self.assertFalse(character._blink)
        character.close()

    def test_widget_renders_without_errors(self) -> None:
        character = CharacterWidget()
        character.resize(320, 320)
        character.show()
        self.app.processEvents()
        image = QImage(320, 320, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        character.render(painter, QPoint())
        painter.end()
        self.assertGreater(image.pixelColor(160, 160).alpha(), 0)
        character.close()

    def test_sleeping_sprite_shows_bertrand_in_bed_with_pixel_zs(self) -> None:
        character = CharacterWidget()
        character.sleep()

        sprite = character.render_sprite()

        self.assertEqual(
            sprite.pixelColor(3, 10).name(),
            character.appearance.trim_color,
        )
        self.assertEqual(
            sprite.pixelColor(5, 20).name(),
            character.appearance.casing_color,
        )
        self.assertEqual(
            sprite.pixelColor(19, 11).name(),
            character.appearance.eye_color,
        )
        for _ in range(15):
            character._advance_animation_frame()
        self.assertNotEqual(sprite, character.render_sprite())
        character.close()

    def test_glasses_frame_is_aligned_around_both_eyes(self) -> None:
        character = CharacterWidget(Appearance(accessory="glasses"))
        sprite = character.render_sprite()

        for x, y in ((9, 12), (9, 17), (14, 14), (16, 14), (17, 12), (22, 17)):
            self.assertEqual(
                sprite.pixelColor(x, y).name(),
                character.appearance.trim_color,
            )
        character.close()

    def test_idle_wave_animation_draws_a_pixel_hand(self) -> None:
        character = CharacterWidget()
        character._begin_idle_gesture("wave")

        sprite = character.render_sprite()

        self.assertEqual(
            sprite.pixelColor(1, 6).name(),
            character.appearance.trim_color,
        )
        character.close()

    def test_application_expressions_animate_across_frames(self) -> None:
        for expression in (
            Expression.DANCE,
            Expression.GAMER,
            Expression.FOCUSED,
        ):
            with self.subTest(expression=expression):
                character = CharacterWidget()
                character.set_expression(expression)
                before = character.render_sprite()

                for _ in range(4):
                    character._advance_animation_frame()
                after = character.render_sprite()

                self.assertNotEqual(before, after)
                character.close()

    def test_new_emotions_render_as_distinct_pixel_faces(self) -> None:
        sprites = []
        for expression in (
            Expression.CONFUSED,
            Expression.ANGRY,
            Expression.TIRED,
        ):
            character = CharacterWidget()
            character.set_expression(expression)
            sprites.append(character.render_sprite())
            character.close()
        self.assertNotEqual(sprites[0], sprites[1])
        self.assertNotEqual(sprites[1], sprites[2])
        self.assertNotEqual(sprites[0], sprites[2])

    def test_motion_and_orientation_use_separate_character_poses(self) -> None:
        character = CharacterWidget()
        character.set_motion(MotionState.CLIMBING)
        climbing = character.render_sprite()
        character.set_motion(MotionState.HANGING)
        hanging = character.render_sprite()
        character.set_orientation(Orientation.BACK)
        back = character.render_sprite()

        self.assertNotEqual(climbing, hanging)
        self.assertNotEqual(hanging, back)
        character.close()

    def test_animation_timer_targets_precise_30_fps_and_reuses_sprites(self) -> None:
        character = CharacterWidget()

        self.assertEqual(character._animation_timer.interval(), 33)
        self.assertEqual(
            character._animation_timer.timerType(),
            Qt.TimerType.PreciseTimer,
        )
        first_sprite = character.render_sprite()
        self.assertEqual(
            first_sprite.cacheKey(),
            character.render_sprite().cacheKey(),
        )
        first_sprite.setPixelColor(0, 0, Qt.GlobalColor.red)
        self.assertNotEqual(first_sprite, character.render_sprite())

        character.set_animation_speed(0.5)
        self.assertEqual(character._animation_timer.interval(), 33)
        character.set_expression(Expression.HAPPY)
        self.assertIsNot(first_sprite, character.render_sprite())
        character.close()

    def test_bumping_motion_has_its_own_pixel_pose(self) -> None:
        character = CharacterWidget()
        rest_pose = character.render_sprite()

        character.set_motion(MotionState.BUMPING)

        self.assertNotEqual(rest_pose, character.render_sprite())
        character.close()

    def test_reference_design_uses_antenna_and_opaque_collision_bounds(self) -> None:
        character = CharacterWidget()
        character.resize(120, 120)

        self.assertEqual(character.appearance.accessory, "antenna")
        self.assertTrue(character._uses_reference_sprite())
        self.assertIsNotNone(character._reference_sprite)
        sprite_pixels = character.render_sprite()
        self.assertGreater(
            sum(
                sprite_pixels.pixelColor(x, y).alpha() > 0
                for y in range(character.GRID_SIZE)
                for x in range(character.GRID_SIZE)
            ),
            700,
        )
        collision = character.collision_geometry()
        sprite = character.sprite_geometry()
        self.assertTrue(sprite.contains(collision))
        self.assertGreater(collision.height(), 0)
        character.close()

    def test_new_default_sprite_remains_visible_and_blinks(self) -> None:
        character = CharacterWidget()
        normal = character.render_sprite()

        character.trigger_blink()
        blink = character.render_sprite()

        self.assertNotEqual(normal, blink)
        self.assertGreater(
            sum(
                blink.pixelColor(x, y).alpha() > 0
                for y in range(character.GRID_SIZE)
                for x in range(character.GRID_SIZE)
            ),
            700,
        )
        character.close()

    def test_pushing_and_stumbling_have_distinct_pixel_poses(self) -> None:
        character = CharacterWidget()
        rest_pose = character.render_sprite()

        character.set_motion(MotionState.PUSHING)
        pushing = character.render_sprite()
        character.set_motion(MotionState.TRIPPING)
        tripping = character.render_sprite()

        self.assertNotEqual(rest_pose, pushing)
        self.assertNotEqual(pushing, tripping)
        character.close()


if __name__ == "__main__":
    unittest.main()
