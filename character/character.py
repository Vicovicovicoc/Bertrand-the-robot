import logging
import random
import sys
import time
from pathlib import Path

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from character.animations import AnimationState, MotionState, Orientation
from character.appearance import Appearance
from character.expressions import Expression


class CharacterWidget(QWidget):
    """Render a reusable pixel-art character independently from chat or AI."""

    GRID_SIZE = 32
    ANIMATION_FRAME_SECONDS = 1 / 30

    def __init__(
        self,
        appearance: Appearance | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setMinimumSize(120, 120)
        self.appearance = appearance or Appearance()
        self.animation = AnimationState()
        self._blink = False
        self._gaze = 0
        self._gaze_y = 0
        self._bob = 0
        self._bob_step = 0
        self._sleep_phase = 0
        self._antenna_sway = 0
        self._app_animation_frame = 0
        self._sleep_frame_count = 0
        self._being_dragged = False
        self._push_direction = (0, 0)
        self._facing_left = False
        self._idle_gesture: str | None = None
        self._gesture_ticks = 0
        self._gesture_duration = 0
        self._brightness = 1.0
        self._speed = 1.0
        self._size_scale = 1.0
        self._sprite_cache: dict[bool, QImage] = {}
        self._reference_sprite = self._load_reference_sprite()
        self._collision_source_bounds: QRect | None = None
        self._animation_accumulator = 0.0
        self._last_animation_time = time.monotonic()

        self._blink_timer = QTimer(self)
        self._blink_timer.setSingleShot(True)
        self._blink_timer.timeout.connect(self._start_blink)
        self._schedule_blink()

        self._animation_timer = QTimer(self)
        self._animation_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._animation_timer.timeout.connect(self._animate_idle)
        self._set_animation_interval()
        self._animation_timer.start()

        self._gesture_timer = QTimer(self)
        self._gesture_timer.setSingleShot(True)
        self._gesture_timer.timeout.connect(self._begin_random_idle_gesture)
        self._schedule_idle_gesture()

    @property
    def is_sleeping(self) -> bool:
        return self.animation.sleeping

    @property
    def _pose_frame(self) -> int:
        return (self._app_animation_frame // 4) % 4

    def set_appearance(self, appearance: Appearance) -> None:
        appearance.validate()
        self.appearance = appearance
        self._request_repaint()

    def set_brightness(self, brightness: float) -> None:
        self._brightness = min(1.4, max(0.3, brightness))
        self._request_repaint()

    def set_character_scale(self, scale: float) -> None:
        self._size_scale = min(1.4, max(0.7, scale))
        self._request_repaint()

    def set_animation_speed(self, speed: float) -> None:
        self._speed = min(2.0, max(0.5, speed))
        self._schedule_blink()

    def set_expression(self, expression: Expression) -> None:
        self.animation.set_expression(expression)
        if self.animation.expression == Expression.REST and not self.is_sleeping:
            self._schedule_idle_gesture()
        else:
            self._gesture_timer.stop()
            self._idle_gesture = None
            self._gesture_ticks = 0
        self._request_repaint()

    def look_towards(
        self,
        horizontal_direction: int,
        vertical_direction: int = 0,
    ) -> None:
        self._gaze = max(-1, min(1, horizontal_direction))
        self._gaze_y = max(-1, min(1, vertical_direction))
        self._request_repaint()

    def set_dragged(self, dragged: bool) -> None:
        self._being_dragged = dragged
        self._request_repaint()

    def set_push_direction(self, horizontal: int, vertical: int) -> None:
        direction = (
            max(-1, min(1, horizontal)),
            max(-1, min(1, vertical)),
        )
        if direction != self._push_direction:
            self._push_direction = direction
            self._request_repaint()

    def set_facing_left(self, facing_left: bool) -> None:
        self.set_orientation(
            Orientation.PROFILE_LEFT
            if facing_left
            else Orientation.PROFILE_RIGHT
        )

    def set_motion(self, motion: MotionState) -> None:
        if self.animation.motion != motion:
            self.animation.set_motion(motion)
            if motion == MotionState.IDLE:
                self._schedule_idle_gesture()
            else:
                self._gesture_timer.stop()
                self._idle_gesture = None
                self._gesture_ticks = 0
            self._request_repaint()

    def play_wave(self) -> None:
        if self.is_sleeping:
            return
        self.set_motion(MotionState.IDLE)
        self.set_expression(Expression.REST)
        self._begin_idle_gesture("wave")

    def set_orientation(self, orientation: Orientation) -> None:
        if self.animation.orientation != orientation:
            self.animation.set_orientation(orientation)
            self._facing_left = orientation == Orientation.PROFILE_LEFT
            self._request_repaint()

    def contains_character_point(self, position) -> bool:
        if not self.isVisible():
            return False
        geometry = self.sprite_geometry()
        if not geometry.contains(position):
            return False
        x = (position.x() - geometry.left()) * self.GRID_SIZE // geometry.width()
        y = (position.y() - geometry.top()) * self.GRID_SIZE // geometry.height()
        return self.render_sprite().pixelColor(x, y).alpha() > 0

    def collision_geometry(self) -> QRect:
        if self._collision_source_bounds is None:
            sprite = self.render_sprite()
            opaque_points = [
                (x, y)
                for y in range(self.GRID_SIZE)
                for x in range(self.GRID_SIZE)
                if sprite.pixelColor(x, y).alpha() > 0
            ]
            if not opaque_points:
                self._collision_source_bounds = QRect()
            else:
                left = min(point[0] for point in opaque_points)
                right = max(point[0] for point in opaque_points)
                top = min(point[1] for point in opaque_points)
                bottom = max(point[1] for point in opaque_points)
                self._collision_source_bounds = QRect(
                    left,
                    top,
                    right - left + 1,
                    bottom - top + 1,
                )
        source = self._collision_source_bounds
        if source.isEmpty():
            return QRect()
        target = self.sprite_geometry()
        scale_x = target.width() / self.GRID_SIZE
        scale_y = target.height() / self.GRID_SIZE
        return QRect(
            target.left() + round(source.left() * scale_x),
            target.top() + round(source.top() * scale_y),
            round(source.width() * scale_x),
            round(source.height() * scale_y),
        )

    def sleep(self) -> None:
        self.animation.sleep()
        self._facing_left = False
        self._gaze = 0
        self._gaze_y = 0
        self._blink_timer.stop()
        self._gesture_timer.stop()
        self._idle_gesture = None
        self._gesture_ticks = 0
        self._blink = False
        self._request_repaint()

    def wake(self) -> None:
        self.animation.wake()
        self._schedule_blink()
        self._request_repaint()
        QTimer.singleShot(1300, self._finish_waking)

    def trigger_blink(self) -> None:
        if not self.is_sleeping and not self._blink:
            self._blink_timer.stop()
            self._start_blink()

    def render_sprite(self, brightness: bool = False) -> QImage:
        cached = self._sprite_cache.get(brightness)
        if cached is not None:
            return QImage(cached)
        sprite = QImage(
            self.GRID_SIZE,
            self.GRID_SIZE,
            QImage.Format.Format_ARGB32,
        )
        sprite.fill(Qt.GlobalColor.transparent)
        painter = QPainter(sprite)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if self._uses_reference_sprite():
            self._draw_reference_robot(painter, brightness)
        else:
            self._draw_robot(painter, brightness)
        self._draw_pixel_overrides(painter, self.appearance, brightness)
        painter.end()
        if self._facing_left:
            sprite = sprite.mirrored(True, False)
        self._sprite_cache[brightness] = sprite
        return QImage(sprite)

    def sprite_geometry(self) -> QRect:
        base_scale = max(1, min(self.width() // 36, self.height() // 40))
        scale = max(1, int(base_scale * self._size_scale))
        side = self.GRID_SIZE * scale
        x = (self.width() - side) // 2
        y = (self.height() - side) // 2 + self._bob
        return QRect(x, y, side, side)

    def paintEvent(self, event) -> None:
        del event
        target = self.sprite_geometry()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target, self.render_sprite(brightness=True))
        painter.end()

    @staticmethod
    def _load_reference_sprite() -> QImage | None:
        bundle_root = getattr(sys, "_MEIPASS", None)
        project_root = (
            Path(bundle_root)
            if bundle_root
            else Path(__file__).resolve().parents[1]
        )
        sprite_path = project_root / "assets" / "bertrand-default.png"
        sprite = QImage(str(sprite_path))
        if sprite.isNull():
            logging.warning("Le sprite Bertrand est introuvable : %s", sprite_path)
            return None
        dimensions = sprite.size()
        if (
            dimensions.width() != CharacterWidget.GRID_SIZE
            or dimensions.height() != CharacterWidget.GRID_SIZE
        ):
            logging.warning("Dimensions inattendues pour le sprite Bertrand : %s", sprite_path)
            return None
        return sprite

    def _uses_reference_sprite(self) -> bool:
        appearance = self.appearance
        return (
            self._reference_sprite is not None
            and not self.is_sleeping
            and self.animation.orientation != Orientation.BACK
            and appearance.head_shape == "square"
            and appearance.eye_style == "round"
            and appearance.mouth_style == "smile"
            and appearance.accessory == "antenna"
            and appearance.cheeks
            and not appearance.pixels
            and appearance.casing_color in {"#fffaff", "#f7f4fb"}
            and appearance.trim_color in {"#9c69e8", "#a98bdb"}
            and appearance.screen_color in {"#100d18", "#17151d"}
            and appearance.eye_color in {"#dfbdff", "#d8b8ff"}
        )

    def _draw_reference_robot(
        self,
        painter: QPainter,
        apply_brightness: bool,
    ) -> None:
        reference_sprite = self._reference_sprite
        if reference_sprite is None:
            return
        sprite = QImage(reference_sprite)
        if apply_brightness and self._brightness != 1.0:
            for y in range(sprite.height()):
                for x in range(sprite.width()):
                    color = sprite.pixelColor(x, y)
                    if color.alpha() == 0:
                        continue
                    color.setRed(min(255, int(color.red() * self._brightness)))
                    color.setGreen(min(255, int(color.green() * self._brightness)))
                    color.setBlue(min(255, int(color.blue() * self._brightness)))
                    sprite.setPixelColor(x, y, color)
        painter.drawImage(0, 0, sprite)

        def block(x: int, y: int, width: int, height: int, color: str) -> None:
            painter.fillRect(
                x,
                y,
                width,
                height,
                self._color(color, apply_brightness),
            )

        appearance = self.appearance
        block(12, 8, 15, 10, appearance.screen_color)
        expression = self.animation.expression
        eye_y = 11 + self._gaze_y
        if expression == Expression.DANCE:
            eye_y += self._pose_frame % 2
            block(14, eye_y + 3, 3, 1, appearance.eye_color)
            block(22, eye_y + 3, 3, 1, appearance.eye_color)
        elif expression == Expression.HAPPY:
            block(14, eye_y + 3, 3, 1, appearance.eye_color)
            block(22, eye_y + 3, 3, 1, appearance.eye_color)
        elif expression == Expression.ANGRY:
            block(14, eye_y + 2, 3, 3, appearance.eye_color)
            block(22, eye_y + 2, 3, 3, appearance.eye_color)
            block(13, eye_y, 4, 1, appearance.trim_color)
            block(22, eye_y, 4, 1, appearance.trim_color)
        elif expression in {Expression.SAD, Expression.TIRED}:
            block(14, eye_y + 3, 3, 2, appearance.eye_color)
            block(22, eye_y + 3, 3, 2, appearance.eye_color)
            block(13, eye_y + 2, 4, 1, appearance.trim_color)
            block(22, eye_y + 2, 4, 1, appearance.trim_color)
        elif expression == Expression.CONFUSED:
            block(14, eye_y, 3, 5, appearance.eye_color)
            block(22, eye_y + 1, 3, 4, appearance.eye_color)
        elif expression == Expression.CURIOUS:
            block(14, eye_y - 1, 3, 6, appearance.eye_color)
            block(22, eye_y, 3, 5, appearance.eye_color)
        elif expression == Expression.THINKING:
            block(14 + self._gaze, eye_y, 3, 5, appearance.eye_color)
            block(22 - self._gaze, eye_y, 3, 5, appearance.eye_color)
            block(13, eye_y - 2, 4, 1, appearance.trim_color)
        elif self._blink:
            block(14, eye_y + 4, 3, 1, appearance.eye_color)
            block(22, eye_y + 4, 3, 1, appearance.eye_color)
        else:
            eye_height = 6 if expression == Expression.SURPRISED else 5
            left_eye = 14 + self._gaze
            right_eye = 22 + self._gaze
            block(left_eye, eye_y, 3, eye_height, appearance.eye_color)
            block(right_eye, eye_y, 3, eye_height, appearance.eye_color)
            block(left_eye + 1, eye_y + 1, 1, 2, "#fff8ff")
            block(right_eye + 1, eye_y + 1, 1, 2, "#fff8ff")

        if appearance.cheeks:
            block(11, 16, 2, 1, appearance.cheek_color)
            block(26, 16, 2, 1, appearance.cheek_color)
        if expression == Expression.SURPRISED:
            block(18, 16, 3, 3, appearance.eye_color)
            block(19, 17, 1, 1, appearance.screen_color)
        elif expression == Expression.SAD:
            block(18, 17, 3, 1, appearance.eye_color)
            block(18, 16, 1, 1, appearance.eye_color)
            block(20, 16, 1, 1, appearance.eye_color)
        elif expression == Expression.ANGRY:
            block(18, 16, 3, 1, appearance.eye_color)
            block(18, 17, 1, 1, appearance.eye_color)
            block(20, 17, 1, 1, appearance.eye_color)
        elif expression == Expression.CONFUSED:
            block(19, 16, 1, 2, appearance.eye_color)
        elif expression == Expression.TIRED:
            block(18, 17, 3, 1, appearance.eye_color)
        elif expression in {Expression.HAPPY, Expression.DANCE}:
            block(18, 17, 3, 1, appearance.eye_color)
            block(17, 16, 1, 1, appearance.eye_color)
            block(21, 16, 1, 1, appearance.eye_color)
        else:
            block(18, 17, 3, 1, appearance.eye_color)

        motion = self.animation.motion
        frame = self._pose_frame
        if expression == Expression.GAMER:
            block(13 + frame % 2, 20, 2, 1, appearance.trim_color)
            block(17, 20, 2, 1, appearance.eye_color)
        elif expression == Expression.FOCUSED:
            scan_x = 12 + self._app_animation_frame // 4 % 13
            block(scan_x, 18, 1, 1, appearance.eye_color)

        if self._being_dragged:
            block(1, 7 + frame % 2, 4, 5, appearance.trim_color)
            block(27, 8 + (frame + 1) % 2, 4, 5, appearance.trim_color)
        elif motion == MotionState.PUSHING:
            block(1, 13, 5, 3, appearance.trim_color)
            block(26, 11, 5, 3, appearance.trim_color)
        elif motion in {MotionState.WALKING, MotionState.RUNNING}:
            offset = (0, 1, 0, -1)[frame]
            block(8 + offset, 27, 4, 3, appearance.trim_color)
            block(21 - offset, 27, 4, 3, appearance.trim_color)
        elif motion == MotionState.TRIPPING:
            block(1, 7 + frame % 2, 5, 3, appearance.trim_color)
            block(26, 15, 5, 3, appearance.trim_color)
        elif motion == MotionState.BUMPING:
            recoil = (0, 1, 0, -1)[frame]
            block(1 + recoil, 7, 4, 3, appearance.trim_color)
            block(27 - recoil, 7, 4, 3, appearance.trim_color)
        elif motion == MotionState.JUMPING:
            block(1, 7, 4, 2, appearance.trim_color)
            block(27, 7, 4, 2, appearance.trim_color)
            block(9, 27, 3, 2, appearance.trim_color)
            block(20, 27, 3, 2, appearance.trim_color)
        elif motion == MotionState.FALLING:
            block(0, 11, 5, 2, appearance.trim_color)
            block(27, 11, 5, 2, appearance.trim_color)
        elif motion in {MotionState.LANDING, MotionState.RECOVERING}:
            block(2, 17, 4, 2, appearance.trim_color)
            block(26, 17, 4, 2, appearance.trim_color)
        elif motion == MotionState.HANGING:
            block(12, 2, 6, 5, appearance.trim_color)
            block(25, 13, 5, 3, appearance.trim_color)
        elif motion == MotionState.CLIMBING:
            block(2, 5 + frame % 2, 5, 7, appearance.trim_color)
            block(26, 4 + (frame + 1) % 2, 5, 7, appearance.trim_color)
        elif motion == MotionState.SWINGING:
            block(2, 5 + frame % 2, 5, 7, appearance.trim_color)
            block(26, 5 + (frame + 1) % 2, 5, 7, appearance.trim_color)
        elif motion == MotionState.IDLE and self._idle_gesture == "wave" and frame % 2 == 0:
            block(1, 6, 4, 2, appearance.trim_color)
            block(2, 8, 3, 2, appearance.trim_color)
            block(3, 10, 2, 2, appearance.trim_color)

    def _draw_robot(self, painter: QPainter, apply_brightness: bool) -> None:
        appearance = self.appearance

        def block(x: int, y: int, width: int, height: int, color: str) -> None:
            painter.fillRect(
                x,
                y,
                width,
                height,
                self._color(color, apply_brightness),
            )

        if self.animation.sleeping:
            self._draw_sleeping_robot(block, appearance)
            return

        if appearance.accessory == "antenna":
            sway = self._antenna_sway if not self.is_sleeping else 0
            block(13 + sway, 0, 6, 4, "#100d18")
            block(14 + sway, 1, 4, 2, appearance.trim_color)
            block(15 + sway, 1, 1, 1, appearance.eye_color)
            block(15 + sway, 4, 2, 2, "#100d18")
            block(16 + sway, 4, 1, 2, appearance.trim_color)

        if appearance.head_shape == "wide":
            block(3, 9, 26, 13, "#100d18")
            block(5, 6, 22, 4, "#100d18")
            block(7, 4, 18, 3, "#100d18")
            block(7, 20, 18, 7, "#100d18")
            block(5, 10, 22, 11, appearance.casing_color)
            block(7, 8, 18, 2, appearance.casing_color)
            block(8, 21, 16, 3, appearance.casing_color)
            block(8, 26, 4, 2, appearance.trim_color)
            block(20, 26, 4, 2, appearance.trim_color)
            block(2, 10, 4, 9, "#100d18")
            block(26, 10, 4, 9, "#100d18")
            block(3, 11, 2, 7, appearance.trim_color)
            block(27, 11, 2, 7, appearance.trim_color)
        else:
            block(5, 8, 22, 17, "#100d18")
            block(7, 5, 18, 5, "#100d18")
            block(9, 3, 14, 3, "#100d18")
            block(8, 24, 16, 5, "#100d18")
            block(7, 8, 18, 14, appearance.casing_color)
            block(9, 6, 14, 2, appearance.casing_color)
            block(9, 22, 14, 2, appearance.casing_color)
            block(9, 27, 4, 2, appearance.trim_color)
            block(19, 27, 4, 2, appearance.trim_color)
            block(2, 10, 4, 9, "#100d18")
            block(26, 10, 4, 9, "#100d18")
            block(3, 11, 2, 7, appearance.trim_color)
            block(27, 11, 2, 7, appearance.trim_color)

        if appearance.head_shape == "soft":
            block(6, 7, 20, 1, appearance.trim_color)
            block(4, 9, 1, 12, appearance.trim_color)
            block(27, 9, 1, 12, appearance.trim_color)

        block(9, 22, 14, 7, "#100d18")
        block(10, 23, 12, 5, appearance.casing_color)
        block(14, 24, 4, 2, appearance.trim_color)
        block(4, 23, 8, 6, "#100d18")
        block(5, 24, 6, 4, appearance.casing_color)
        block(20, 23, 8, 6, "#100d18")
        block(21, 24, 6, 4, appearance.casing_color)
        block(8, 27, 7, 4, "#100d18")
        block(17, 27, 7, 4, "#100d18")
        block(9, 28, 5, 2, appearance.casing_color)
        block(18, 28, 5, 2, appearance.casing_color)

        block(8, 10, 16, 11, appearance.trim_color)
        screen_color = (
            appearance.casing_color
            if self.animation.orientation == Orientation.BACK
            else appearance.screen_color
        )
        block(9, 11, 14, 9, screen_color)
        if self.animation.orientation == Orientation.BACK:
            block(11, 13, 2, 2, appearance.trim_color)
            block(19, 13, 2, 2, appearance.trim_color)
            block(14, 17, 4, 1, appearance.trim_color)
        else:
            self._draw_face(block, appearance)

        if self.animation.expression == Expression.DANCE:
            frame = self._pose_frame
            arm_height = (9, 12, 14, 11)[frame]
            block(1, arm_height, 3, 2, appearance.trim_color)
            block(28, 23 - arm_height, 3, 2, appearance.trim_color)
            note_y = (3, 2, 4, 1)[frame]
            block(3, note_y, 2, 1, appearance.cheek_color)
            block(4, note_y - 2, 1, 2, appearance.cheek_color)
            block(26, 5 - note_y % 3, 2, 1, appearance.eye_color)
            block(27, 3 - note_y % 3, 1, 2, appearance.eye_color)
        elif self.animation.expression == Expression.GAMER:
            frame = self._pose_frame
            block(12, 21, 8, 2, appearance.trim_color)
            block(13, 20, 6, 1, appearance.trim_color)
            block(14, 21, 1, 1, appearance.eye_color)
            block(17 + frame % 2, 21, 1, 1, appearance.cheek_color)
        elif self.animation.expression == Expression.FOCUSED:
            cursor_x = 10 + self._app_animation_frame // 4 % 12
            block(cursor_x, 19, 1, 1, appearance.eye_color)

        if appearance.accessory == "glasses":
            block(9, 12, 6, 1, appearance.trim_color)
            block(9, 17, 6, 1, appearance.trim_color)
            block(9, 12, 1, 6, appearance.trim_color)
            block(14, 12, 1, 6, appearance.trim_color)
            block(17, 12, 6, 1, appearance.trim_color)
            block(17, 17, 6, 1, appearance.trim_color)
            block(17, 12, 1, 6, appearance.trim_color)
            block(22, 12, 1, 6, appearance.trim_color)
            block(15, 14, 2, 1, appearance.trim_color)
            block(8, 13, 1, 1, appearance.trim_color)
            block(23, 13, 1, 1, appearance.trim_color)
        elif appearance.accessory == "bow":
            block(22, 6, 2, 2, appearance.cheek_color)
            block(25, 6, 2, 2, appearance.cheek_color)
            block(24, 6, 1, 2, appearance.trim_color)

        motion = self.animation.motion
        frame = self._pose_frame
        if self._being_dragged:
            swing = self._pose_frame
            block(1, 7 + swing % 2, 3, 5, appearance.trim_color)
            block(28, 7 + (swing + 2) % 2, 3, 5, appearance.trim_color)
            block(10, 23 + swing % 2, 2, 3, appearance.trim_color)
            block(20, 23 + (swing + 1) % 2, 2, 3, appearance.trim_color)
        elif motion == MotionState.PUSHING:
            if self._push_direction[1] < 0:
                block(10, 3, 4, 6, appearance.trim_color)
                block(18, 3, 4, 6, appearance.trim_color)
                block(9, 23, 6, 4, appearance.trim_color)
                block(17, 23, 6, 4, appearance.trim_color)
            elif self._push_direction[1] > 0:
                block(10, 20, 4, 7, appearance.trim_color)
                block(18, 20, 4, 7, appearance.trim_color)
                block(8, 23, 6, 4, appearance.trim_color)
                block(18, 23, 6, 4, appearance.trim_color)
            else:
                block(1, 12, 4, 4, appearance.trim_color)
                block(25, 10, 6, 3, appearance.trim_color)
                block(26, 13, 4, 2, appearance.casing_color)
                block(8, 24, 5, 3, appearance.trim_color)
                block(19, 25, 5, 3, appearance.trim_color)
        elif motion in {MotionState.BUMPING, MotionState.TRIPPING}:
            recoil = (0, 1, 0, -1)[frame]
            if motion == MotionState.TRIPPING:
                block(1, 5 + frame % 2, 5, 3, appearance.trim_color)
                block(25, 12, 5, 3, appearance.trim_color)
                block(8 + recoil, 25, 5, 3, appearance.trim_color)
                block(19 - recoil, 23, 5, 3, appearance.trim_color)
            else:
                block(1 + recoil, 7, 4, 3, appearance.trim_color)
                block(27 - recoil, 7, 4, 3, appearance.trim_color)
                block(10, 24 + frame % 2, 3, 3, appearance.trim_color)
                block(19, 24 + (frame + 1) % 2, 3, 3, appearance.trim_color)
        elif motion in {MotionState.WALKING, MotionState.RUNNING}:
            stride = (0, 1, 0, -1)[frame]
            arm = (0, 1, 0, -1)[frame]
            block(1, 10 + arm, 4, 2, appearance.trim_color)
            block(27, 10 - arm, 4, 2, appearance.trim_color)
            block(9 + stride, 24, 3, 3, appearance.trim_color)
            block(20 - stride, 24, 3, 3, appearance.trim_color)
        elif motion == MotionState.JUMPING:
            block(1, 7, 4, 2, appearance.trim_color)
            block(27, 7, 4, 2, appearance.trim_color)
            block(10, 24, 3, 2, appearance.trim_color)
            block(19, 24, 3, 2, appearance.trim_color)
        elif motion == MotionState.FALLING:
            block(0, 11, 5, 2, appearance.trim_color)
            block(27, 11, 5, 2, appearance.trim_color)
            block(9, 24, 3, 3, appearance.trim_color)
            block(20, 25, 3, 3, appearance.trim_color)
        elif motion in {MotionState.LANDING, MotionState.RECOVERING}:
            block(2, 17, 4, 2, appearance.trim_color)
            block(26, 17, 4, 2, appearance.trim_color)
            block(8, 24, 5, 2, appearance.trim_color)
            block(19, 24, 5, 2, appearance.trim_color)
        elif motion == MotionState.HANGING:
            block(14, 2, 5, 2, appearance.trim_color)
            block(15, 4, 3, 7, appearance.trim_color)
            block(26, 14, 4, 3, appearance.trim_color)
            block(9, 25, 3, 4, appearance.trim_color)
            block(20, 25, 3, 4, appearance.trim_color)
        elif motion == MotionState.CLIMBING:
            offset = frame % 2
            block(2, 5 + offset, 4, 7, appearance.trim_color)
            block(26, 4 + 1 - offset, 4, 7, appearance.trim_color)
            block(9 + offset, 25, 3, 3, appearance.trim_color)
            block(20 - offset, 24, 3, 3, appearance.trim_color)
        elif motion == MotionState.SWINGING:
            block(2, 5 + frame % 2, 4, 7, appearance.trim_color)
            block(26, 5 + (frame + 1) % 2, 4, 7, appearance.trim_color)
            block(9, 24 + frame % 2, 3, 4, appearance.trim_color)
            block(20, 24 + (frame + 1) % 2, 3, 4, appearance.trim_color)
        else:
            block(10, 23, 2, 1, appearance.trim_color)
            block(15, 23, 2, 1, appearance.trim_color)
            block(20, 23, 2, 1, appearance.trim_color)

        gesture_frame = (self._gesture_duration - self._gesture_ticks) // 4
        if self._idle_gesture == "sparkle" and gesture_frame % 2:
            block(3, 8, 1, 1, appearance.eye_color)
            block(27, 9, 1, 1, appearance.cheek_color)
            block(28, 7, 1, 1, appearance.eye_color)
        elif self._idle_gesture == "wave" and gesture_frame % 2 == 0:
            block(1, 6, 2, 2, appearance.trim_color)
            block(2, 8, 2, 2, appearance.trim_color)
            block(3, 10, 2, 2, appearance.trim_color)

    def _draw_sleeping_robot(self, block, appearance: Appearance) -> None:
        block(3, 10, 3, 15, appearance.trim_color)
        block(5, 20, 24, 3, appearance.casing_color)
        block(4, 23, 26, 2, appearance.trim_color)
        block(6, 25, 2, 4, appearance.trim_color)
        block(26, 25, 2, 4, appearance.trim_color)
        block(6, 17, 10, 4, appearance.casing_color)
        block(15, 16, 13, 5, appearance.trim_color)

        block(8, 10, 10, 9, appearance.casing_color)
        block(10, 12, 6, 5, appearance.screen_color)
        block(11, 14, 2, 1, appearance.eye_color)
        block(14, 14, 2, 1, appearance.eye_color)
        block(12, 16, 2, 1, appearance.eye_color)
        if appearance.cheeks:
            block(10, 16, 1, 1, appearance.cheek_color)
            block(15, 16, 1, 1, appearance.cheek_color)

        def draw_z(x: int, y: int, color: str) -> None:
            block(x, y, 4, 1, color)
            block(x + 2, y + 1, 1, 1, color)
            block(x + 1, y + 2, 1, 1, color)
            block(x, y + 3, 4, 1, color)

        phase = self._sleep_phase
        draw_z(19 + phase // 2, 11 - phase, appearance.eye_color)
        draw_z(23 + phase // 2, 6 - phase, appearance.eye_color)
        draw_z(27, 1, appearance.eye_color)

    def _draw_face(self, block, appearance: Appearance) -> None:
        expression = self.animation.expression
        if self.animation.orientation in {
            Orientation.PROFILE_LEFT,
            Orientation.PROFILE_RIGHT,
        }:
            eye_x = (
                11
                if self.animation.orientation == Orientation.PROFILE_LEFT
                else 18
            )
            block(eye_x, 13, 3, 4, appearance.eye_color)
            block(eye_x + 1, 14, 1, 2, "#fff8ff")
            if appearance.cheeks:
                cheek_x = 18 if eye_x == 11 else 11
                block(cheek_x, 17, 2, 2, appearance.cheek_color)
            block(14, 18, 3, 1, appearance.eye_color)
            if expression == Expression.SURPRISED:
                block(15, 17, 3, 3, appearance.eye_color)
            return

        if expression == Expression.SLEEP:
            block(11, 14, 4, 1, appearance.eye_color)
            block(18, 14, 4, 1, appearance.eye_color)
            block(15, 18, 2, 1, appearance.eye_color)
            return

        if expression == Expression.HAPPY:
            block(11, 14, 4, 1, appearance.eye_color)
            block(18, 14, 4, 1, appearance.eye_color)
        elif expression == Expression.THINKING:
            block(11 + self._gaze, 13 + self._gaze_y, 3, 4, appearance.eye_color)
            block(18 - self._gaze, 13 + self._gaze_y, 3, 4, appearance.eye_color)
            block(11, 11, 3, 1, appearance.trim_color)
            block(19, 12, 3, 1, appearance.trim_color)
        elif expression == Expression.DANCE:
            eye_y = 13 if self._pose_frame in {0, 3} else 14
            block(11, eye_y, 4, 2, appearance.eye_color)
            block(18, eye_y, 4, 2, appearance.eye_color)
        elif expression == Expression.CURIOUS:
            block(11, 12, 3, 5, appearance.eye_color)
            block(18, 13, 3, 4, appearance.eye_color)
            block(11, 11, 3, 1, appearance.trim_color)
        elif expression == Expression.CONFUSED:
            block(11 + self._gaze, 13, 3, 4, appearance.eye_color)
            block(18 - self._gaze, 14, 3, 3, appearance.eye_color)
            block(10, 11, 4, 1, appearance.trim_color)
            block(19, 12, 3, 1, appearance.trim_color)
        elif expression == Expression.ANGRY:
            block(11, 14, 4, 2, appearance.eye_color)
            block(18, 14, 4, 2, appearance.eye_color)
            block(10, 12, 5, 1, appearance.trim_color)
            block(18, 12, 5, 1, appearance.trim_color)
        elif expression == Expression.TIRED:
            block(11, 14, 4, 2, appearance.eye_color)
            block(18, 14, 4, 2, appearance.eye_color)
            block(10, 13, 5, 1, appearance.trim_color)
            block(18, 13, 5, 1, appearance.trim_color)
        elif self._blink:
            block(11, 14, 4, 1, appearance.eye_color)
            block(18, 14, 4, 1, appearance.eye_color)
        elif expression == Expression.SURPRISED:
            block(11, 12, 4, 5, appearance.eye_color)
            block(18, 12, 4, 5, appearance.eye_color)
            block(12, 13, 1, 2, "#fff8ff")
            block(19, 13, 1, 2, "#fff8ff")
        elif appearance.eye_style == "sleepy" or expression == Expression.SAD:
            block(11, 14, 4, 2, appearance.eye_color)
            block(18, 14, 4, 2, appearance.eye_color)
            block(10, 13, 5, 1, appearance.trim_color)
            block(18, 13, 5, 1, appearance.trim_color)
        else:
            eye_height = 3 if appearance.eye_style == "square" else 4
            eye_y = (14 if appearance.eye_style == "square" else 13) + self._gaze_y
            gaze = 0 if self.animation.sleeping else self._gaze
            block(11 + gaze, eye_y, 3, eye_height, appearance.eye_color)
            block(18 + gaze, eye_y, 3, eye_height, appearance.eye_color)
            block(12 + gaze, eye_y + 1, 1, 2, "#fff8ff")
            block(19 + gaze, eye_y + 1, 1, 2, "#fff8ff")

        if appearance.cheeks:
            block(9, 17, 2, 2, appearance.cheek_color)
            block(21, 17, 2, 2, appearance.cheek_color)

        if expression == Expression.SURPRISED or appearance.mouth_style == "open":
            block(14, 17, 4, 3, appearance.eye_color)
            block(15, 18, 2, 1, appearance.screen_color)
        elif expression == Expression.SAD:
            block(14, 19, 4, 1, appearance.eye_color)
            block(14, 18, 1, 1, appearance.eye_color)
            block(17, 18, 1, 1, appearance.eye_color)
        elif expression == Expression.ANGRY:
            block(14, 18, 4, 1, appearance.eye_color)
            block(14, 19, 1, 1, appearance.eye_color)
            block(17, 19, 1, 1, appearance.eye_color)
        elif expression in {Expression.CONFUSED, Expression.TIRED}:
            block(14, 18, 3, 1, appearance.eye_color)
            block(17, 17, 1, 1, appearance.eye_color)
        elif expression == Expression.THINKING:
            block(14, 18, 4, 1, appearance.eye_color)
            block(17, 17, 1, 1, appearance.eye_color)
        elif expression == Expression.HAPPY or appearance.mouth_style == "smile":
            block(14, 18, 4, 1, appearance.eye_color)
            block(13, 17, 1, 1, appearance.eye_color)
            block(18, 17, 1, 1, appearance.eye_color)
        else:
            block(14, 18, 4, 1, appearance.eye_color)

        if expression == Expression.FOCUSED:
            block(10, 11, 3, 1, appearance.trim_color)
            block(19, 11, 3, 1, appearance.trim_color)
        elif expression == Expression.GAMER:
            block(10, 12, 4, 1, appearance.trim_color)
            block(18, 12, 4, 1, appearance.trim_color)
        elif expression == Expression.DANCE:
            block(10, 9, 2, 1, appearance.cheek_color)
            block(21, 9, 2, 1, appearance.cheek_color)
        elif expression == Expression.WAKE:
            block(10, 11, 5, 1, appearance.trim_color)
            block(17, 11, 5, 1, appearance.trim_color)

    def _draw_pixel_overrides(
        self,
        painter: QPainter,
        appearance: Appearance,
        apply_brightness: bool,
    ) -> None:
        for coordinate, color in appearance.pixels.items():
            x_text, y_text = coordinate.split(",", maxsplit=1)
            x, y = int(x_text), int(y_text)
            if color is None:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                painter.fillRect(x, y, 1, 1, Qt.GlobalColor.transparent)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            else:
                painter.fillRect(
                    x,
                    y,
                    1,
                    1,
                    self._color(color, apply_brightness),
                )

    def _color(self, color: str, apply_brightness: bool) -> QColor:
        result = QColor(color)
        if apply_brightness:
            result.setRgb(
                min(255, int(result.red() * self._brightness)),
                min(255, int(result.green() * self._brightness)),
                min(255, int(result.blue() * self._brightness)),
                result.alpha(),
            )
        return result

    def _schedule_blink(self) -> None:
        if not self.is_sleeping:
            self._blink_timer.start(int(random.randint(2200, 4200) / self._speed))

    def _request_repaint(self) -> None:
        self._sprite_cache.clear()
        self._collision_source_bounds = None
        self.update()

    def _start_blink(self) -> None:
        if self.is_sleeping:
            return
        self._blink_timer.stop()
        self._blink = True
        self._request_repaint()
        QTimer.singleShot(int(140 / self._speed), self._finish_blink)

    def _finish_blink(self) -> None:
        self._blink = False
        self._request_repaint()
        self._schedule_blink()
        if random.random() < 0.18:
            QTimer.singleShot(170, self._start_blink)

    def _animate_idle(self) -> None:
        now = time.monotonic()
        elapsed = min(0.1, max(0.0, now - self._last_animation_time))
        self._last_animation_time = now
        self._animation_accumulator += elapsed * self._speed
        steps = min(
            6,
            int(self._animation_accumulator / self.ANIMATION_FRAME_SECONDS),
        )
        if steps:
            self._animation_accumulator -= steps * self.ANIMATION_FRAME_SECONDS
            for _ in range(steps):
                self._advance_animation_frame()
        self.update()

    def _advance_animation_frame(self) -> None:
        self._sprite_cache.clear()
        self._collision_source_bounds = None
        if self.is_sleeping:
            self._sleep_frame_count = (self._sleep_frame_count + 1) % 15
            if self._sleep_frame_count == 0:
                self._sleep_phase = (self._sleep_phase + 1) % 4
            return
        self._app_animation_frame = (self._app_animation_frame + 1) % 48
        gait_step = self._bob_step // 4
        if self.animation.motion == MotionState.RUNNING:
            run = (0, -2, 0, 1)
            self._bob = run[gait_step % len(run)]
        elif self.animation.motion == MotionState.WALKING:
            walk = (0, -1, 0, 1)
            self._bob = walk[gait_step % len(walk)]
        elif self._idle_gesture == "bounce":
            bounce = (0, -1, -2, -1, 0, 1, 0)
            self._bob = bounce[gait_step % len(bounce)]
        elif self.animation.expression == Expression.DANCE:
            dance = (0, -1, 0, 1)
            self._bob = dance[gait_step % len(dance)]
        else:
            idle = (0, 0, 1, 0, -1, 0)
            self._bob = idle[gait_step % len(idle)]
        self._bob_step = (self._bob_step + 1) % 120

        if random.random() < 0.03:
            self._gaze = random.choice((-1, 0, 1))
        if (
            self.animation.expression == Expression.DANCE
            and self._app_animation_frame % 30 == 0
        ):
            self._gaze = random.choice((-1, 1))

        if (
            self.appearance.accessory == "antenna"
            and random.random() < 0.05
        ):
            self._antenna_sway = 1 - self._antenna_sway

        if self._idle_gesture is not None:
            self._gesture_ticks -= 1
            if self._gesture_ticks <= 0:
                self._idle_gesture = None
                self._schedule_idle_gesture()

    def _begin_random_idle_gesture(self) -> None:
        if (
            self.is_sleeping
            or self.animation.motion != MotionState.IDLE
            or self.animation.expression != Expression.REST
        ):
            self._schedule_idle_gesture()
            return
        self._begin_idle_gesture(random.choice(("bounce", "sparkle", "wave")))

    def _begin_idle_gesture(self, gesture: str) -> None:
        if (
            self.is_sleeping
            or self.animation.motion != MotionState.IDLE
            or self.animation.expression != Expression.REST
        ):
            return
        self._idle_gesture = gesture
        self._gesture_duration = (7 if gesture == "bounce" else 9) * 4
        self._gesture_ticks = self._gesture_duration
        self._request_repaint()

    def _schedule_idle_gesture(self) -> None:
        if (
            not self.is_sleeping
            and self.animation.motion == MotionState.IDLE
            and self.animation.expression == Expression.REST
        ):
            self._gesture_timer.start(random.randint(7000, 13000))

    def _set_animation_interval(self) -> None:
        self._animation_timer.setInterval(33)

    def _finish_waking(self) -> None:
        self.animation.finish_waking()
        if self.animation.expression == Expression.REST:
            self._schedule_idle_gesture()
        self._request_repaint()
