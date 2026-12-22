import ctypes
import logging
import math
import os
import sys
import random
import time
from ctypes import wintypes

from character.behavior import (
    BehaviorAction,
    BehaviorContext,
    BehaviorEngine,
    PrankAction,
    PrankDirector,
)
from PySide6.QtCore import (
    QEvent,
    QSettings,
    QTimer,
    Qt,
    QPoint,
    QObject,
    QRect,
    QSize,
)
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from app.launcher import launch_settings
from app.settings import SettingsStore
from app.themes import theme_stylesheet, themed_appearance
from character.animations import MotionState, Orientation
from character.character import CharacterWidget
from character.debug_overlay import PhysicsDebugOverlay
from character.expressions import Expression, expression_for_application
from chat.basic_responses import BasicResponseRouter
from chat.behavior_intent import extract_intent, visible_response
from chat.conversation import Conversation
from chat.input_window import CompanionInputWindow
from chat.local_ai import ChatWorker, LocalAI
from chat.personality import SPONTANEOUS_PROMPT
from chat.speech_bubble import SpeechBubble
from chat.spontaneous_messages import RemarkPool, SpontaneousScheduler
from integrations.active_application import ActiveApplicationMonitor
from integrations.desktop_environment import (
    DesktopEnvironmentMonitor,
    system_idle_seconds,
)
from character.physics import DesktopBody
from integrations.window_interactions import WindowInteractionManager


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings_store = SettingsStore()
        self._settings = self._settings_store.load()
        self._conversation = Conversation()
        self._basic_responses = BasicResponseRouter()
        self._behavior_engine = BehaviorEngine()
        self._prank_director = PrankDirector()
        self._backend = LocalAI(self._settings.model_path)
        self._remark_pool = RemarkPool()
        self._queued_messages: list[str] = []
        self._worker: ChatWorker | None = None
        self._worker_mode: str | None = None
        self._worker_result: str | None = None
        self._worker_error: str | None = None
        self._worker_cancelled = False
        self._partial_response = ""
        self._closing_pending = False
        self._active_executable: str | None = None
        self._platforms: tuple = ()
        self._window_fragments: tuple[tuple[int, QRect], ...] = ()
        self._window_rects: dict[int, QRect] = {}
        self._window_interactions = WindowInteractionManager()
        self._push_window_handle: int | None = None
        self._push_direction = (0, 0)
        self._push_remaining = 0
        self._prank_active = False
        self._drag_offset = QPoint()
        self._last_drag_position: QPoint | None = None
        self._drag_start_position: QPoint | None = None
        self._drag_was_grounded = False
        self._drag_previous_motion = MotionState.IDLE
        self._last_drag_time = 0.0
        self._last_window_reaction = 0.0
        self._last_walk_direction = 0
        self._body = DesktopBody(width=150, height=170)
        self._physics_clock = time.monotonic()
        self._input_window = CompanionInputWindow()
        self._input_window.message_sent.connect(self._send_message)

        self.setWindowTitle("Bertrand")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumSize(120, 132)
        self.setMaximumSize(120, 132)
        self.resize(120, 132)

        self._build_ui()
        self._debug_overlay = PhysicsDebugOverlay(self)
        self._debug_overlay.setGeometry(self.rect())
        self._debug_overlay.hide()
        self.speech_bubble = SpeechBubble(self)
        self._scheduler = SpontaneousScheduler(self)
        self._scheduler.due.connect(self._on_spontaneous_due)
        self._monitor = ActiveApplicationMonitor(parent=self)
        self._monitor.application_changed.connect(self._on_active_application_changed)
        self._desktop_monitor = DesktopEnvironmentMonitor(parent=self)
        self._desktop_monitor.cursor_moved.connect(self._on_cursor_moved)
        self._desktop_monitor.windows_changed.connect(self._on_windows_changed)
        self._desktop_monitor.window_handles_changed.connect(
            self._on_window_handles_changed
        )
        self._desktop_monitor.full_window_rects_changed.connect(
            self._on_full_window_rects_changed
        )
        self._physics_timer = QTimer(self)
        self._physics_timer.setInterval(33)
        self._physics_timer.timeout.connect(self._physics_step)
        self._autonomy_timer = QTimer(self)
        self._autonomy_timer.setSingleShot(True)
        self._autonomy_timer.timeout.connect(self._autonomous_action)
        self._walk_timer = QTimer(self)
        self._walk_timer.setSingleShot(True)
        self._walk_timer.timeout.connect(self._stop_walking)
        self._prank_timer = QTimer(self)
        self._prank_timer.setSingleShot(True)
        self._prank_timer.timeout.connect(self._advance_prank)
        self._push_timer = QTimer(self)
        self._push_timer.setInterval(40)
        self._push_timer.timeout.connect(self._push_window_step)
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(5000)
        self._idle_timer.timeout.connect(self._check_system_idle)
        self._settings_refresh_timer = QTimer(self)
        self._settings_refresh_timer.setInterval(1500)
        self._settings_refresh_timer.timeout.connect(self._reload_external_settings)
        self._apply_preferences()
        self._configure_scheduler()
        self._configure_application_monitor()
        self._configure_desktop_behaviors()
        if sys.platform == "win32":
            self._idle_timer.start()
            self._settings_refresh_timer.start()

        self.character.installEventFilter(self)
        self._restore_or_place()
        self._sync_body_geometry_from_widget()

    def _build_ui(self) -> None:
        container = QWidget(self)
        container.setObjectName("mainContainer")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        self.character = CharacterWidget(parent=container)
        self.character.setMinimumSize(0, 0)
        self.character.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.character.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        layout.addWidget(self.character, 1)

        self.status_label = QLabel("Prêt", container)
        self.status_label.hide()

        self.setCentralWidget(container)
        container.setStyleSheet("background: transparent;")

    def _apply_preferences(self) -> None:
        appearance = themed_appearance(self._settings.appearance, self._settings.theme)
        self.character.set_appearance(appearance)
        self.character.set_animation_speed(self._settings.animation_speed / 100)
        self.character.set_brightness(self._settings.brightness / 100)
        self.character.set_character_scale(1.0)
        self._resize_for_character_scale()
        self.setStyleSheet(
            "QMainWindow, QWidget#mainContainer { background: transparent; }"
        )
        self.setWindowTitle(self._settings.appearance.name)
        if self._settings.physics_debug:
            self._debug_overlay.setGeometry(self.rect())
            self._debug_overlay.show()
            self._debug_overlay.raise_()
        else:
            self._debug_overlay.hide()
        self._refresh_debug_overlay()

    def _resize_for_character_scale(self) -> None:
        pixel_scale = max(
            2,
            min(4, round(3 * self._settings.character_scale / 100)),
        )
        size = QSize(36 * pixel_scale + 12, 40 * pixel_scale + 12)
        center = self.frameGeometry().center()
        self.setMinimumSize(size)
        self.setMaximumSize(size)
        self.resize(size)
        if self.isVisible():
            self.move(center.x() - size.width() // 2, center.y() - size.height() // 2)

    def _open_settings(self) -> None:
        try:
            launch_settings()
        except OSError as error:
            QMessageBox.critical(self, "Paramètres indisponibles", str(error))

    def _show_context_menu(self, position) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            theme_stylesheet(self._settings.theme, self._settings.appearance)
        )
        menu.addAction(
            "Réveiller Bertrand" if self.character.is_sleeping else "Endormir Bertrand",
            self._toggle_sleep,
        )
        menu.addAction("Parler à Bertrand…", self._show_input_window)
        if self._prank_active:
            menu.addAction("Arrêter la bêtise", self._cancel_prank)
        if self._worker is not None:
            menu.addAction("Annuler la réponse", self._cancel_generation)
        menu.addAction("Effacer le contexte", self._clear_context)
        menu.addSeparator()
        menu.addAction("Ouvrir les paramètres…", self._open_settings)
        menu.addAction("Quitter", self.close)
        menu.exec(position)

    def _show_input_window(self) -> None:
        screen = QGuiApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            x = min(max(area.left(), self.x()), area.right() - self._input_window.width())
            y = min(self.y() + self.height() + 8, area.bottom() - self._input_window.height())
            self._input_window.move(x, y)
        self._input_window.show()
        self._input_window.raise_()
        self._input_window.message_input.setFocus()

    def _place_at_screen_edge(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.right() - self.width() + 1, area.bottom() - self.height() + 1)

    def _restore_or_place(self) -> None:
        saved = QSettings().value("window/geometry_v2")
        if not saved or not self.restoreGeometry(saved):
            self._place_at_screen_edge()
            self._keep_window_on_screen()
            return

        center = self.frameGeometry().center()
        screen = QGuiApplication.screenAt(center)
        if screen is None:
            screens = QGuiApplication.screens()
            screen = max(
                screens,
                key=lambda candidate: candidate.availableGeometry().intersected(
                    self.frameGeometry()
                ).width()
                * candidate.availableGeometry().intersected(
                    self.frameGeometry()
                ).height(),
                default=None,
            )
        if screen is None:
            self._place_at_screen_edge()
            return

        area = screen.availableGeometry()
        x = min(max(area.left(), self.x()), area.right() - self.width() + 1)
        y = min(max(area.top(), self.y()), area.bottom() - self.height() + 1)
        self.move(x, y)
        self._keep_window_on_screen()

    def _keep_window_on_screen(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        frame = self.frameGeometry()
        screen = QGuiApplication.screenAt(frame.center())
        if screen is None:
            screen = max(
                screens,
                key=lambda candidate: frame.intersected(
                    candidate.availableGeometry()
                ).width()
                * frame.intersected(candidate.availableGeometry()).height(),
            )
        area = screen.availableGeometry()
        maximum_x = max(area.left(), area.right() - frame.width() + 1)
        maximum_y = max(area.top(), area.bottom() - frame.height() + 1)
        x = min(maximum_x, max(area.left(), frame.left()))
        y = min(maximum_y, max(area.top(), frame.top()))
        if frame.topLeft() != QPoint(x, y):
            self.move(x, y)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._keep_window_on_screen()
        QTimer.singleShot(0, self._keep_window_on_screen)

    def _configure_desktop_behaviors(self) -> None:
        if sys.platform != "win32":
            self._desktop_monitor.stop()
            self._physics_timer.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()
            self._cancel_prank()
            self._finish_window_push()
            return
        self._desktop_monitor.set_ignored_process_ids({os.getpid()})
        if (
            self._settings.cursor_reactions
            or self._settings.window_reactions
            or self._settings.window_pushing_enabled
            or self._settings.pranks_enabled
        ):
            self._desktop_monitor.start()
        else:
            self._desktop_monitor.stop()
        if not (
            self._settings.window_reactions
            or self._settings.window_pushing_enabled
        ):
            self._platforms = ()
            self._window_fragments = ()
            self._window_rects = {}
        self._physics_timer.start()
        if self._settings.autonomous_enabled:
            self._schedule_autonomy()
        else:
            self._autonomy_timer.stop()
            self._walk_timer.stop()
            self._cancel_prank()
            self._body.stop()
            if self._body.motion in {MotionState.HANGING, MotionState.SWINGING}:
                self._body.release()
            self.character.set_motion(self._body.motion)
        if not self._settings.window_pushing_enabled:
            self._finish_window_push()
        if (
            not self._settings.pranks_enabled
            or self._settings.behavior_profile == "calm"
        ):
            self._cancel_prank()

    def _on_cursor_moved(self, position: QPoint) -> None:
        if (
            self._prank_active
            and not self.frameGeometry().contains(position)
        ):
            self._cancel_prank()
        if not self._settings.cursor_reactions or self._body.dragging:
            return
        local = self.character.mapFromGlobal(position)
        sprite = self.character.sprite_geometry()
        center = sprite.center()
        dx = local.x() - center.x()
        dy = local.y() - center.y()
        if dx * dx + dy * dy <= 180 * 180:
            self.character.look_towards(
                -1 if dx < -5 else 1 if dx > 5 else 0,
                -1 if dy < -5 else 1 if dy > 5 else 0,
            )
        else:
            self.character.look_towards(0, 0)

    def _check_system_idle(self) -> None:
        idle = system_idle_seconds()
        if self.character.is_sleeping:
            if idle < 5:
                self.character.wake()
                if not self._settings.silent:
                    self._show_bubble("Oh ! Tu es revenu ?", streaming=False)
                self._monitor.refresh()
                self._configure_scheduler()
                self._configure_desktop_behaviors()
        elif (
            self._settings.idle_sleep_enabled
            and idle >= self._settings.idle_sleep_minutes * 60
        ):
            self._cancel_prank()
            self._finish_window_push()
            self.character.sleep()
            self._body.velocity_x = 0.0
            self._body.velocity_y = 0.0
            self._body.grounded = False
            self._body.motion = MotionState.IDLE
            self.character.set_motion(MotionState.IDLE)
            self.speech_bubble.hide_immediately()
            self._scheduler.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()

    def _on_windows_changed(self, rectangles: object) -> None:
        if (
            self._settings.window_reactions
            or self._settings.window_pushing_enabled
        ) and isinstance(rectangles, tuple):
            previous = self._platforms
            self._platforms = rectangles
            now = time.monotonic()
            if (
                rectangles != previous
                and now - self._last_window_reaction >= 4.0
                and not self.character.is_sleeping
                and self._worker is None
                and self._window_change_is_nearby(rectangles)
            ):
                self._last_window_reaction = now
                self.character.set_expression(Expression.CURIOUS)
                QTimer.singleShot(1500, self._return_to_rest)
        else:
            self._platforms = ()
            self._window_fragments = ()
            self._window_rects = {}
        self._refresh_debug_overlay()

    def _on_window_handles_changed(self, windows: object) -> None:
        if not isinstance(windows, tuple):
            return
        fragments = []
        for item in windows:
            if (
                isinstance(item, tuple)
                and len(item) == 5
                and all(isinstance(value, int) for value in item)
                and item[0] > 0
                and item[3] > 0
                and item[4] > 0
            ):
                fragments.append((item[0], QRect(*item[1:])))
        self._window_fragments = tuple(fragments)

    def _on_full_window_rects_changed(self, windows: object) -> None:
        if not isinstance(windows, tuple):
            return
        self._window_rects = {
            item[0]: QRect(*item[1:])
            for item in windows
            if (
                isinstance(item, tuple)
                and len(item) == 5
                and all(isinstance(value, int) for value in item)
                and item[0] > 0
                and item[3] > 0
                and item[4] > 0
            )
        }

    def _window_change_is_nearby(self, rectangles: tuple) -> bool:
        character_rect = self.frameGeometry()
        for rectangle in rectangles:
            if not isinstance(rectangle, QRect):
                continue
            if rectangle.adjusted(-180, -180, 180, 180).intersects(character_rect):
                return True
        return False

    def _screen_bounds(self):
        screen_areas = self._screen_areas()
        if not screen_areas:
            return self.geometry()
        bounds = screen_areas[0]
        for area in screen_areas[1:]:
            bounds = bounds.united(area)
        return bounds

    def _screen_areas(self) -> tuple:
        return tuple(screen.availableGeometry() for screen in QGuiApplication.screens())

    def _physics_platforms(self) -> tuple:
        screen_floors = tuple(
            QRect(area.left(), area.bottom() + 1, area.width(), 1)
            for area in self._screen_areas()
        )
        return self._platforms + screen_floors

    def _sync_body_geometry_from_widget(self) -> QPoint:
        collision = self.character.collision_geometry()
        offset = self.character.mapTo(self, collision.topLeft())
        global_position = self.mapToGlobal(offset)
        self._body.width = collision.width()
        self._body.height = collision.height()
        self._body.set_position(global_position.x(), global_position.y())
        return offset

    def _move_window_to_body(self, offset: QPoint) -> None:
        target = QPoint(
            round(self._body.x) - offset.x(),
            round(self._body.y) - offset.y(),
        )
        if target != self.pos():
            self.move(target)

    def _refresh_debug_overlay(self) -> None:
        overlay = getattr(self, "_debug_overlay", None)
        if overlay is None:
            return
        overlay.setGeometry(self.rect())
        if not self._settings.physics_debug:
            return
        if self._body.width <= 0 or self._body.height <= 0:
            self._sync_body_geometry_from_widget()
        body_rect = QRect(
            round(self._body.x),
            round(self._body.y),
            self._body.width,
            self._body.height,
        )
        overlay.set_state(
            body_rect,
            self._physics_platforms(),
            self.mapToGlobal(QPoint()),
            self._collision_points(body_rect, self._physics_platforms()),
        )

    @staticmethod
    def _collision_points(
        body: QRect,
        platforms: tuple[QRect, ...],
    ) -> tuple[QPoint, ...]:
        contacts = [QPoint(body.center().x(), body.bottom() + 1)]
        for surface in platforms:
            overlap_left = max(body.left(), surface.left())
            overlap_right = min(body.right() + 1, surface.right() + 1)
            overlap_top = max(body.top(), surface.top())
            overlap_bottom = min(body.bottom() + 1, surface.bottom() + 1)
            overlaps_x = overlap_left < overlap_right
            overlaps_y = overlap_top < overlap_bottom
            contact_x = (overlap_left + overlap_right - 1) // 2
            contact_y = (overlap_top + overlap_bottom - 1) // 2
            candidates = (
                (
                    overlaps_x
                    and abs(body.bottom() + 1 - surface.top()) <= 1,
                    QPoint(contact_x, surface.top()),
                ),
                (
                    overlaps_x
                    and abs(body.top() - surface.bottom() - 1) <= 1,
                    QPoint(contact_x, body.top()),
                ),
                (
                    overlaps_y
                    and abs(body.right() + 1 - surface.left()) <= 1,
                    QPoint(body.right() + 1, contact_y),
                ),
                (
                    overlaps_y
                    and abs(body.left() - surface.right() - 1) <= 1,
                    QPoint(body.left(), contact_y),
                ),
            )
            for touching, point in candidates:
                if touching and point not in contacts:
                    contacts.append(point)
        return tuple(contacts)

    def _physics_step(self) -> None:
        now = time.monotonic()
        elapsed = now - self._physics_clock
        self._physics_clock = now
        previous_position = self.pos()
        self._keep_window_on_screen()
        if self.pos() != previous_position:
            self._sync_body_geometry_from_widget()
        if self.character.is_sleeping:
            return
        if self._body.motion == MotionState.PUSHING:
            self._refresh_debug_overlay()
            return
        previous_motion = self._body.motion
        offset = self.character.mapTo(
            self,
            self.character.collision_geometry().topLeft(),
        )
        was_grounded = self._body.grounded
        old_velocity_x = self._body.velocity_x
        old_velocity_y = self._body.velocity_y
        self._body.step(
            elapsed,
            self._screen_bounds(),
            self._physics_platforms(),
            self._screen_areas(),
            allow_hang=(
                self._settings.autonomous_enabled
                and self._settings.autonomous_climbing
            ),
        )
        self._move_window_to_body(offset)
        previous_position = self.pos()
        self._keep_window_on_screen()
        if self.pos() != previous_position:
            self._sync_body_geometry_from_widget()
        self.character.set_motion(self._body.motion)
        if (
            previous_motion != self._body.motion
            and self._body.motion == MotionState.BUMPING
        ):
            self.character.set_expression(Expression.SURPRISED)
            QTimer.singleShot(800, self._return_to_rest)
            self._try_push_collided_window(old_velocity_x, old_velocity_y)
        elif (
            not was_grounded
            and self._body.grounded
            and old_velocity_y > 0
        ):
            self._try_push_collided_window(0, old_velocity_y)
        if self._body.motion in {MotionState.WALKING, MotionState.RUNNING}:
            self.character.set_facing_left(self._body.velocity_x < 0)
        elif self._body.motion == MotionState.IDLE:
            self.character.set_orientation(Orientation.FRONT)
        if self._body.motion in {MotionState.WALKING, MotionState.RUNNING}:
            direction = -1 if self._body.velocity_x < 0 else 1
            if self._body.approaching_edge(
                self._physics_platforms(),
                direction,
            ):
                self._body.stop()
                self.character.set_expression(Expression.CURIOUS)
                self.character.look_towards(direction, 1)
                QTimer.singleShot(800, self._decide_at_edge)
        if previous_motion != self._body.motion and self._body.motion == MotionState.HANGING:
            self.character.set_expression(Expression.SURPRISED)
            self._autonomy_timer.start(900)
        self._refresh_debug_overlay()

    def _try_push_collided_window(
        self,
        velocity_x: float,
        velocity_y: float,
    ) -> None:
        if not self._settings.window_pushing_enabled or not self._safe_to_push():
            return
        body = QRect(
            round(self._body.x),
            round(self._body.y),
            self._body.width,
            self._body.height,
        )
        target: int | None = None
        target_surface: QRect | None = None
        direction = (0, 0)
        for hwnd, surface in self._window_fragments:
            full_surface = self._window_rects.get(hwnd)
            if full_surface is None:
                continue
            overlaps_y = (
                body.top() <= surface.bottom()
                and body.bottom() >= surface.top()
            )
            overlaps_x = (
                body.left() <= surface.right()
                and body.right() >= surface.left()
            )
            if (
                velocity_x > 0
                and abs(body.right() + 1 - full_surface.left()) <= 1
                and surface.left() == full_surface.left()
                and overlaps_y
            ):
                target, target_surface, direction = hwnd, full_surface, (1, 0)
                break
            if (
                velocity_x < 0
                and abs(body.left() - full_surface.right() - 1) <= 1
                and surface.right() == full_surface.right()
                and overlaps_y
            ):
                target, target_surface, direction = hwnd, full_surface, (-1, 0)
                break
            if (
                velocity_y > 0
                and abs(body.bottom() + 1 - full_surface.top()) <= 1
                and surface.top() == full_surface.top()
                and overlaps_x
            ):
                target, target_surface, direction = hwnd, full_surface, (0, 1)
                break
            if (
                velocity_y < 0
                and abs(body.top() - full_surface.bottom() - 1) <= 1
                and surface.bottom() == full_surface.bottom()
                and overlaps_x
            ):
                target, target_surface, direction = hwnd, full_surface, (0, -1)
                break
        if target is None or target_surface is None:
            return
        self._push_window_handle = target
        self._push_direction = direction
        self._push_remaining = self._settings.window_push_distance
        self.character.set_push_direction(*direction)
        self.character.set_facing_left(direction[0] < 0)
        self.character.set_expression(Expression.THINKING)
        self._body.motion = MotionState.PUSHING
        self.character.set_motion(MotionState.PUSHING)
        offset = self._sync_body_geometry_from_widget()
        if direction[0] > 0:
            self._body.x = target_surface.left() - self._body.width
        elif direction[0] < 0:
            self._body.x = target_surface.right() + 1
        elif direction[1] > 0:
            self._body.y = target_surface.top() - self._body.height
        else:
            self._body.y = target_surface.bottom() + 1
        self._move_window_to_body(offset)
        self._push_timer.start()

    def _safe_to_push(self) -> bool:
        return (
            sys.platform == "win32"
            and self._settings.window_pushing_enabled
            and not self.character.is_sleeping
            and not self._body.dragging
            and self._worker is None
            and not self._input_window.isVisible()
            and not self._window_interactions.mouse_button_down()
            and system_idle_seconds() >= 3.0
        )

    def _push_window_step(self) -> None:
        if (
            self._push_window_handle is None
            or self._push_remaining <= 0
            or not self._safe_to_push()
        ):
            self._finish_window_push()
            return
        try:
            moved_x, moved_y = self._window_interactions.move_window(
                self._push_window_handle,
                self._push_direction[0],
                self._push_direction[1],
                1,
            )
        except OSError as error:
            logging.warning("Bertrand n'a pas pu pousser la fenêtre : %s", error)
            self._finish_window_push()
            return
        if moved_x == 0 and moved_y == 0:
            self._finish_window_push()
            return
        self._body.x += moved_x
        self._body.y += moved_y
        self._push_remaining -= max(abs(moved_x), abs(moved_y))
        offset = self.character.mapTo(
            self,
            self.character.collision_geometry().topLeft(),
        )
        self._move_window_to_body(offset)
        self._refresh_debug_overlay()
        if self._push_remaining <= 0:
            self._finish_window_push()

    def _finish_window_push(self) -> None:
        self._push_timer.stop()
        self._push_window_handle = None
        self._push_remaining = 0
        self.character.set_push_direction(0, 0)
        if self._body.motion == MotionState.PUSHING:
            self._body.motion = MotionState.IDLE
            self._body.velocity_x = 0.0
            self._body.velocity_y = 0.0
            self.character.set_motion(MotionState.IDLE)
            self._return_to_rest()

    def _decide_at_edge(self) -> None:
        if self.character.is_sleeping or not self._body.grounded:
            return
        if (
            self._settings.autonomous_enabled
            and self._settings.behavior_profile == "playful"
            and random.random() < 0.4
        ):
            if not self._jump_to_adjacent_window(self._last_walk_direction, 500.0):
                self._body.jump(500.0)
        else:
            self.character.set_orientation(Orientation.THREE_QUARTER)
            QTimer.singleShot(1000, self._return_to_rest)
            self._schedule_autonomy()

    def _jump_to_adjacent_window(
        self,
        direction: int | None = None,
        impulse: float = 620.0,
    ) -> bool:
        if not self._body.grounded:
            return False
        body_left = self._body.x
        body_right = body_left + self._body.width
        body_center = (body_left + body_right) / 2
        body_bottom = self._body.y + self._body.height
        current_surfaces = [
            surface
            for surface in self._platforms
            if abs(body_bottom - surface.top()) <= 2
            and body_right > surface.left()
            and body_left < surface.right() + 1
        ]
        if not current_surfaces:
            return False
        current = min(
            current_surfaces,
            key=lambda surface: abs(body_bottom - surface.top()),
        )
        current_top = current.top()
        gravity = 1500.0
        jump_speed = max(300.0, abs(impulse))
        max_transfer_speed = self._settings.movement_speed * 2.4
        candidates: list[tuple[float, int, float]] = []
        for surface in self._platforms:
            if surface == current:
                continue
            center = (surface.left() + surface.right() + 1) / 2
            travel_direction = 1 if center > body_center else -1
            if direction in {-1, 1} and travel_direction != direction:
                continue
            vertical_delta = surface.top() - current_top
            discriminant = jump_speed * jump_speed + 2 * gravity * vertical_delta
            if discriminant < 0:
                continue
            landing_time = (
                jump_speed + math.sqrt(discriminant)
            ) / gravity
            if max_transfer_speed <= 0:
                continue
            if travel_direction > 0:
                minimum_distance = max(0, surface.left() - body_right)
                maximum_distance = surface.right() + 1 - body_left
            else:
                minimum_distance = max(0, body_left - surface.right() - 1)
                maximum_distance = body_right - surface.left()
            maximum_reachable_distance = max_transfer_speed * landing_time
            if maximum_reachable_distance < minimum_distance:
                continue
            landing_distance = min(
                max(abs(center - body_center), minimum_distance),
                maximum_distance,
                maximum_reachable_distance,
            )
            horizontal_speed = landing_distance / landing_time
            if horizontal_speed < 60:
                continue
            candidates.append(
                (abs(center - body_center), travel_direction, horizontal_speed)
            )
        if not candidates:
            return False
        _, travel_direction, horizontal_speed = min(candidates)
        if self._body.jump(
            impulse=impulse,
            horizontal_speed=travel_direction * abs(horizontal_speed),
        ):
            self.character.set_expression(Expression.SURPRISED)
            return True
        return False

    def _schedule_autonomy(self) -> None:
        if (
            self._settings.autonomous_enabled
            and not self.character.is_sleeping
            and not self._body.dragging
        ):
            profile_factor = {"calm": 1.8, "normal": 1.0, "playful": 0.55}
            mean_interval = self._settings.interaction_interval_minutes * 60_000
            variation = random.uniform(0.7, 1.3)
            delay = int(
                mean_interval
                * variation
                * profile_factor[self._settings.behavior_profile]
            )
            self._autonomy_timer.start(delay)

    def _autonomous_action(self) -> None:
        if (
            not self._settings.autonomous_enabled
            or self.character.is_sleeping
            or self._body.dragging
            or self._worker is not None
            or self._input_window.isVisible()
            or self._prank_active
            or self._push_timer.isActive()
        ):
            if self._settings.autonomous_enabled and not self.character.is_sleeping:
                self._autonomy_timer.start(10_000)
            return
        if system_idle_seconds() < 3.0:
            self._autonomy_timer.start(10_000)
            return
        if self._settings.pranks_enabled:
            prank = self._prank_director.choose(
                self._settings.behavior_profile,
                self._settings.prank_cooldown_minutes * 60,
                self._settings.prank_frequency_percent,
            )
            if prank is not None:
                self._execute_prank(prank)
                self._schedule_autonomy()
                return
        action = self._behavior_engine.choose(
            self._settings.behavior_profile,
            BehaviorContext(
                grounded=self._body.grounded,
                hanging=self._body.motion == MotionState.HANGING,
            ),
            self._enabled_behavior_actions(),
        )
        self._execute_behavior_action(action)

    def _enabled_behavior_actions(self) -> set[BehaviorAction]:
        enabled = {BehaviorAction.LOOK_AROUND}
        if self._settings.autonomous_walking:
            enabled.add(BehaviorAction.WALK)
        if self._settings.autonomous_running:
            enabled.add(BehaviorAction.RUN)
        if self._settings.autonomous_jumping:
            enabled.add(BehaviorAction.JUMP)
        if self._settings.autonomous_climbing:
            enabled.update((BehaviorAction.CLIMB, BehaviorAction.SWING))
        return enabled

    def _execute_behavior_action(self, action: BehaviorAction) -> None:
        if action in {BehaviorAction.WALK, BehaviorAction.RUN}:
            directions = (-1, 1)
            if self._last_walk_direction in directions:
                directions = (-self._last_walk_direction,)
            direction = random.choice(directions)
            self._last_walk_direction = direction
            started = (
                self._body.run(direction, self._settings.movement_speed)
                if action == BehaviorAction.RUN
                else self._body.walk(direction, self._settings.movement_speed)
            )
            if started:
                self._walk_timer.start(random.randint(650, 2000))
        elif action == BehaviorAction.JUMP:
            if not self._jump_to_adjacent_window() and self._body.jump():
                self.character.set_expression(Expression.SURPRISED)
        elif action == BehaviorAction.CLIMB:
            self._body.climb()
        elif action == BehaviorAction.SWING:
            self._body.swing()
        elif action == BehaviorAction.LOOK_AROUND:
            self.character.set_orientation(
                random.choice((Orientation.THREE_QUARTER, Orientation.BACK))
            )
            self.character.set_expression(
                random.choice((Expression.CURIOUS, Expression.HAPPY))
            )
            QTimer.singleShot(
                1300,
                self._return_to_rest,
            )
        if self._settings.autonomous_enabled:
            self._schedule_autonomy()

    def _execute_prank(self, prank: PrankAction) -> None:
        if (
            self._prank_active
            or not self._settings.pranks_enabled
            or self._settings.behavior_profile == "calm"
            or self.character.is_sleeping
            or self._body.dragging
            or not self._body.grounded
            or self._body.motion not in {MotionState.IDLE, MotionState.RECOVERING}
            or self._worker is not None
            or self._input_window.isVisible()
        ):
            return
        self._prank_active = True
        if prank == PrankAction.DANCE:
            self.character.set_expression(Expression.DANCE)
            self._prank_timer.start(2200)
        elif prank == PrankAction.STUMBLE:
            direction = self._last_walk_direction or random.choice((-1, 1))
            if not self._body.stumble(direction):
                self._prank_active = False
                return
            self.character.set_expression(Expression.SURPRISED)
            self.character.set_motion(MotionState.TRIPPING)
            self.character.set_facing_left(direction < 0)
            self._prank_timer.start(1300)
        elif prank == PrankAction.PEEK:
            self.character.set_orientation(Orientation.THREE_QUARTER)
            self.character.set_expression(Expression.CURIOUS)
            self.character.look_towards(random.choice((-1, 1)))
            self._prank_timer.start(1500)
        elif prank == PrankAction.WAVE:
            self._body.stop()
            self._body.motion = MotionState.IDLE
            self.character.play_wave()
            self._prank_timer.start(1500)

    def _advance_prank(self) -> None:
        if not self._prank_active:
            return
        self._finish_prank()

    def _finish_prank(self) -> None:
        self._prank_timer.stop()
        self._prank_active = False
        if self._body.motion == MotionState.TRIPPING and self._body.grounded:
            self._body.motion = MotionState.IDLE
        self._return_to_rest()

    def _cancel_prank(self) -> None:
        if not self._prank_active:
            return
        self._prank_timer.stop()
        self._prank_active = False
        self._return_to_rest()

    def _stop_walking(self) -> None:
        self._body.stop()
        self.character.set_motion(self._body.motion)

    def _configure_scheduler(self) -> None:
        enabled = (
            self._settings.spontaneous_enabled
            and not self._settings.silent
            and not self.character.is_sleeping
        )
        self._scheduler.configure(
            enabled,
            self._settings.spontaneous_interval_minutes,
        )

    def _configure_application_monitor(self) -> None:
        self._monitor.stop()
        if self._settings.application_reactions and sys.platform == "win32":
            self._monitor.start()
        elif not self.character.is_sleeping:
            self._active_executable = None
            self.character.set_expression(Expression.REST)

    def _on_active_application_changed(self, executable: object) -> None:
        self._active_executable = executable if isinstance(executable, str) else None
        if self.character.is_sleeping or self._worker is not None:
            return
        self.character.set_expression(self._expression_for_active_application())

    def _expression_for_active_application(self) -> Expression:
        if not self._settings.application_reactions or not self._active_executable:
            return Expression.REST
        expression_name = self._settings.reaction_rules.get(self._active_executable)
        if expression_name is not None:
            try:
                return Expression(expression_name)
            except ValueError as error:
                QMessageBox.warning(self, "Réaction ignorée", str(error))
                return Expression.REST
        return expression_for_application(self._active_executable) or Expression.REST

    def _toggle_sleep(self) -> None:
        self._cancel_prank()
        if self.character.is_sleeping:
            self.character.wake()
            if not self._settings.silent:
                self._show_bubble("Me revoilà ! J'ai rêvé en pixels.", streaming=False)
            self._monitor.refresh()
            self._configure_scheduler()
            self._configure_desktop_behaviors()
        else:
            self.character.sleep()
            self._body.velocity_x = 0.0
            self._body.velocity_y = 0.0
            self._body.grounded = False
            self._body.motion = MotionState.IDLE
            self.character.set_motion(MotionState.IDLE)
            self.speech_bubble.hide_immediately()
            self._scheduler.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()
            if self._worker is not None:
                self._worker.requestInterruption()

    def _send_message(self, message: str) -> None:
        self._cancel_prank()
        message = message.strip()
        if not message:
            return
        if len(message) > 1200:
            QMessageBox.information(
                self, "Message trop long", "Garde ton message sous 1 200 caractères."
            )
            return
        if len(self._queued_messages) >= 3 and self._worker is not None:
            self._show_bubble(
                "Je réfléchis déjà à plusieurs choses. Réessaie dans un instant !",
                streaming=False,
            )
            return

        self._input_window.message_input.clear()
        if self.character.is_sleeping:
            self.character.wake()
            self._configure_desktop_behaviors()
        self._configure_scheduler()
        if self._worker is not None:
            self._queued_messages.append(message)
            self.status_label.setText("Message en attente…")
            return
        self._process_user_message(message)

    def _process_user_message(self, message: str) -> None:
        self._conversation.add("user", message)
        reply = self._basic_responses.respond(message)
        if reply is not None:
            self._conversation.add("assistant", reply.text)
            self._show_bubble(reply.text, streaming=False)
            self.character.set_expression(reply.expression)
            QTimer.singleShot(3500, self._return_to_rest)
            self.status_label.setText("Prêt")
            self._configure_scheduler()
            self._process_queued_message()
            return

        if not self._settings.ai_enabled:
            self._conversation.discard_last("user")
            self._show_bubble(
                "Je sais répondre à quelques questions simples (heure, date, blagues…). "
                "Pour discuter d'autres sujets, active l'IA locale dans Réglages.",
                streaming=False,
            )
            self.character.set_expression(Expression.CURIOUS)
            self.status_label.setText("Prêt")
            self._configure_scheduler()
            self._process_queued_message()
            return

        self._start_worker(
            self._conversation.for_generation(
                personality_profile=self._settings.behavior_profile,
            ),
            mode="user",
        )

    def _start_worker(self, messages: list[dict[str, str]], mode: str) -> None:
        if self._worker is not None:
            return
        self._worker_mode = mode
        self._worker_result = None
        self._worker_error = None
        self._worker_cancelled = False
        self._partial_response = ""
        self.character.set_expression(Expression.THINKING)
        self.status_label.setText("Je réfléchis…" if mode == "user" else "Petite pensée…")

        worker = ChatWorker(self._backend, messages, self)
        worker.token_received.connect(self._receive_token)
        worker.completed.connect(self._receive_result)
        worker.failed.connect(self._receive_error)
        worker.cancelled.connect(self._receive_cancelled)
        worker.finished.connect(self._finish_worker)
        self._worker = worker
        worker.start()

    def _receive_token(self, token: str) -> None:
        self._partial_response += token
        self._show_bubble(visible_response(self._partial_response), streaming=True)

    def _receive_result(self, response: str) -> None:
        self._worker_result = response

    def _receive_error(self, message: str) -> None:
        self._worker_error = message

    def _receive_cancelled(self) -> None:
        self._worker_cancelled = True

    def _finish_worker(self) -> None:
        worker = self._worker
        mode = self._worker_mode
        result = self._worker_result
        error = self._worker_error
        cancelled = self._worker_cancelled
        self._worker = None
        self._worker_mode = None
        if worker is not None:
            worker.deleteLater()

        if cancelled:
            if mode == "user":
                self._conversation.discard_last("user")
            self.speech_bubble.hide_immediately()
            self._return_to_rest()
        elif result:
            response, suggested_action = extract_intent(result)
            if response:
                self._conversation.add("assistant", response)
                self._show_bubble(response, streaming=False)
                self.character.set_expression(self._expression_for_reply(response))
            else:
                self.speech_bubble.hide_immediately()
            if suggested_action is not None:
                self._apply_behavior_suggestion(suggested_action)
            QTimer.singleShot(3500, self._return_to_rest)
        elif error:
            if mode == "user":
                self._conversation.discard_last("user")
                self._show_bubble(error, streaming=False)
                self._return_to_rest()
            else:
                self._show_bubble(self._remark_pool.next(), streaming=False)
                self.character.set_expression(Expression.HAPPY)
                QTimer.singleShot(3500, self._return_to_rest)
        elif mode == "user":
            self._conversation.discard_last("user")
            self._show_bubble("Je n'ai pas pu terminer ma réponse.", streaming=False)
            self._return_to_rest()

        if self._closing_pending:
            QTimer.singleShot(0, self.close)
            return

        self.status_label.setText("Prêt")
        self._configure_scheduler()
        self._process_queued_message()

    def _apply_behavior_suggestion(self, suggestion: BehaviorAction) -> None:
        if (
            not self._settings.autonomous_enabled
            or self.character.is_sleeping
            or self._body.dragging
        ):
            return
        action = self._behavior_engine.accept_suggestion(
            suggestion,
            self._settings.behavior_profile,
            BehaviorContext(
                grounded=self._body.grounded,
                hanging=self._body.motion == MotionState.HANGING,
            ),
            self._enabled_behavior_actions(),
        )
        if action is not None:
            self._execute_behavior_action(action)

    def _process_queued_message(self) -> None:
        if self._worker is None and self._queued_messages and not self._closing_pending:
            self._process_user_message(self._queued_messages.pop(0))

    def _cancel_generation(self) -> None:
        if self._worker is not None:
            self.status_label.setText("Arrêt en cours…")
            self._worker.requestInterruption()

    def _clear_context(self) -> None:
        if self._worker is not None:
            self._worker.requestInterruption()
        self._queued_messages.clear()
        self._conversation.clear()
        self.speech_bubble.hide_immediately()
        self.status_label.setText("Contexte effacé")
        QTimer.singleShot(1800, lambda: self.status_label.setText("Prêt"))

    def _on_spontaneous_due(self) -> None:
        if (
            not self._settings.spontaneous_enabled
            or self._settings.silent
            or self.character.is_sleeping
            or self._worker is not None
            or self._queued_messages
        ):
            self._configure_scheduler()
            return

        if self._settings.ai_enabled and self._settings.model_path:
            prompt = SPONTANEOUS_PROMPT
            if self._settings.application_reactions and self._active_executable:
                prompt += (
                    "\nApplication au premier plan (nom de processus uniquement) : "
                    f"{self._active_executable}. Tu peux y faire allusion sans supposer "
                    "ce que l'utilisateur y consulte."
                )
            messages = self._conversation.for_generation(
                prompt,
                personality_profile=self._settings.behavior_profile,
            )
            self._start_worker(messages, mode="spontaneous")
            return
        self._show_bubble(self._remark_pool.next(), streaming=False)
        self.character.set_expression(Expression.CURIOUS)
        self._scheduler.reset()

    def _show_bubble(self, text: str, streaming: bool) -> None:
        self.speech_bubble.show_message(text, self.character, streaming)

    def _expression_for_reply(self, message: str) -> Expression:
        text = message.casefold()
        if "?" in message:
            return Expression.CURIOUS
        if any(word in text for word in ("désolé", "triste", "dommage")):
            return Expression.SAD
        if any(word in text for word in ("génial", "super", "haha", "excellent")):
            return Expression.HAPPY
        return Expression.REST

    def _return_to_rest(self) -> None:
        if not self.character.is_sleeping and self._worker is None:
            self.character.set_expression(self._expression_for_active_application())
            if self._body.motion not in {
                MotionState.WALKING,
                MotionState.RUNNING,
                MotionState.HANGING,
                MotionState.SWINGING,
                MotionState.CLIMBING,
            }:
                self.character.set_orientation(Orientation.FRONT)

    def _reload_external_settings(self) -> None:
        try:
            updated = self._settings_store.load()
        except RuntimeError as error:
            QMessageBox.critical(self, "Réglages invalides", str(error))
            return
        if updated == self._settings:
            return

        self._settings = updated
        if (
            (not updated.autonomous_enabled or not updated.autonomous_climbing)
            and self._body.motion in {MotionState.HANGING, MotionState.SWINGING}
            and not self._body.dragging
        ):
            self._body.release()
        self._backend = LocalAI(updated.model_path)
        if (
            self._worker is not None
            and self._worker_mode == "spontaneous"
            and (
                not updated.spontaneous_enabled
                or updated.silent
                or not updated.ai_enabled
            )
        ):
            self._worker.requestInterruption()
        self._apply_preferences()
        self._configure_scheduler()
        self._configure_application_monitor()
        self._configure_desktop_behaviors()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
        ):
            self._reload_external_settings()

    def eventFilter(self, watched: QObject, event) -> bool:
        if watched is self.character:
            if event.type() == QEvent.Type.MouseButtonPress:
                self._cancel_prank()
                if event.button() == Qt.MouseButton.RightButton:
                    self._show_context_menu(event.globalPosition().toPoint())
                    return True
                if event.button() == Qt.MouseButton.LeftButton:
                    position = event.globalPosition().toPoint()
                    self.character.grabMouse()
                    self._drag_was_grounded = self._body.grounded
                    self._drag_previous_motion = self._body.motion
                    self._body.begin_drag()
                    self.character.set_dragged(True)
                    self._drag_offset = position - self.frameGeometry().topLeft()
                    self._last_drag_position = position
                    self._drag_start_position = position
                    self._last_drag_time = time.monotonic()
                    event.accept()
                    return True

            if event.type() == QEvent.Type.MouseMove and self._body.dragging:
                position = event.globalPosition().toPoint()
                target = position - self._drag_offset
                previous = self._last_drag_position
                elapsed = max(0.001, time.monotonic() - self._last_drag_time)
                if previous is not None:
                    self._body.velocity_x = max(
                        -1000.0, min(1000.0, (position.x() - previous.x()) / elapsed)
                    )
                    self._body.velocity_y = max(
                        -1200.0, min(1200.0, (position.y() - previous.y()) / elapsed)
                    )
                    if abs(self._body.velocity_x) > 30:
                        self.character.set_facing_left(self._body.velocity_x < 0)
                    if math.hypot(self._body.velocity_x, self._body.velocity_y) > 650:
                        self.character.set_expression(Expression.SURPRISED)
                self._last_drag_position = position
                self._last_drag_time = time.monotonic()
                self.move(target)
                collision = self.character.collision_geometry()
                offset = self.character.mapTo(self, collision.topLeft())
                self._body.set_position(
                    target.x() + offset.x(),
                    target.y() + offset.y(),
                )
                event.accept()
                return True

            if event.type() == QEvent.Type.MouseButtonRelease and self._body.dragging:
                position = event.globalPosition().toPoint()
                dragged = (
                    self._drag_start_position is not None
                    and (position - self._drag_start_position).manhattanLength() > 3
                )
                self._body.dragging = False
                self.character.set_dragged(False)
                self._drag_start_position = None
                if dragged:
                    self._body.release()
                else:
                    self._body.grounded = self._drag_was_grounded
                    self._body.velocity_x = 0.0
                    self._body.velocity_y = 0.0
                    self._body.motion = self._drag_previous_motion
                    self.character.set_expression(Expression.SURPRISED)
                    QTimer.singleShot(900, self._return_to_rest)
                self.character.set_motion(self._body.motion)
                self._drag_was_grounded = False
                self.character.releaseMouse()
                QSettings().setValue("window/geometry_v2", self.saveGeometry())
                self._schedule_autonomy()
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and event_type == b"windows_generic_MSG":
            native_message = ctypes.cast(
                int(message), ctypes.POINTER(wintypes.MSG)
            ).contents
            if native_message.message == 0x0084:
                screen_point = QCursor.pos()
                local_window_point = self.mapFromGlobal(screen_point)
                local_character_point = self.character.mapFrom(self, local_window_point)
                if not self.character.contains_character_point(local_character_point):
                    return True, -1
        return super().nativeEvent(event_type, message)

    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._closing_pending = True
            self._queued_messages.clear()
            self._scheduler.stop()
            self._monitor.stop()
            self._desktop_monitor.stop()
            self._physics_timer.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()
            self._prank_timer.stop()
            self._push_timer.stop()
            self._idle_timer.stop()
            self._settings_refresh_timer.stop()
            self.status_label.setText("Arrêt de Bertrand en cours…")
            self._worker.requestInterruption()
            event.ignore()
            return

        self._scheduler.stop()
        self._monitor.stop()
        self._desktop_monitor.stop()
        self._physics_timer.stop()
        self._autonomy_timer.stop()
        self._walk_timer.stop()
        self._prank_timer.stop()
        self._push_timer.stop()
        self._idle_timer.stop()
        self._settings_refresh_timer.stop()
        self._input_window.hide()
        self.speech_bubble.hide_immediately()
        QSettings().setValue("window/geometry_v2", self.saveGeometry())
        super().closeEvent(event)
        if event.isAccepted():
            QTimer.singleShot(0, QApplication.quit)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if hasattr(self, "speech_bubble") and self.speech_bubble.isVisible():
            self.speech_bubble.reposition()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "speech_bubble") and self.speech_bubble.isVisible():
            self.speech_bubble.reposition()
