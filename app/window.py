import ctypes
import os
import sys
import random
import time
from ctypes import wintypes

from PySide6.QtCore import QEvent, QSettings, QTimer, Qt, QPoint, QObject
from PySide6.QtGui import QGuiApplication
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
from character.character import CharacterWidget
from character.expressions import Expression, expression_for_application
from chat.basic_responses import BasicResponseRouter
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


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings_store = SettingsStore()
        self._settings = self._settings_store.load()
        self._conversation = Conversation()
        self._basic_responses = BasicResponseRouter()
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
        self._drag_offset = QPoint()
        self._last_drag_position: QPoint | None = None
        self._drag_start_position: QPoint | None = None
        self._last_drag_time = 0.0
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
        self.setMinimumSize(150, 170)
        self.setMaximumSize(150, 170)
        self.resize(150, 170)

        self._build_ui()
        self.speech_bubble = SpeechBubble(self)
        self._scheduler = SpontaneousScheduler(self)
        self._scheduler.due.connect(self._on_spontaneous_due)
        self._monitor = ActiveApplicationMonitor(parent=self)
        self._monitor.application_changed.connect(self._on_active_application_changed)
        self._desktop_monitor = DesktopEnvironmentMonitor(parent=self)
        self._desktop_monitor.cursor_moved.connect(self._on_cursor_moved)
        self._desktop_monitor.windows_changed.connect(self._on_windows_changed)
        self._physics_timer = QTimer(self)
        self._physics_timer.setInterval(33)
        self._physics_timer.timeout.connect(self._physics_step)
        self._autonomy_timer = QTimer(self)
        self._autonomy_timer.setSingleShot(True)
        self._autonomy_timer.timeout.connect(self._autonomous_action)
        self._walk_timer = QTimer(self)
        self._walk_timer.setSingleShot(True)
        self._walk_timer.timeout.connect(self._stop_walking)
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
        self._place_at_screen_edge()
        self._body.set_position(self.x(), self.y())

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
        self.character.set_character_scale(self._settings.character_scale / 100)
        self.setStyleSheet(
            "QMainWindow, QWidget#mainContainer { background: transparent; }"
        )
        self.setWindowTitle(self._settings.appearance.name)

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

    def _configure_desktop_behaviors(self) -> None:
        if sys.platform != "win32":
            self._desktop_monitor.stop()
            self._physics_timer.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()
            return
        self._desktop_monitor.set_ignored_process_ids({os.getpid()})
        if self._settings.cursor_reactions or self._settings.window_reactions:
            self._desktop_monitor.start()
        else:
            self._desktop_monitor.stop()
        self._physics_timer.start()
        if self._settings.autonomous_enabled:
            self._schedule_autonomy()
        else:
            self._autonomy_timer.stop()

    def _on_cursor_moved(self, position: QPoint) -> None:
        if not self._settings.cursor_reactions or self._body.dragging:
            return
        local = self.character.mapFromGlobal(position)
        sprite = self.character.sprite_geometry()
        center = sprite.center()
        dx = local.x() - center.x()
        dy = local.y() - center.y()
        if dx * dx + dy * dy <= 180 * 180:
            self.character.look_towards(-1 if dx < -5 else 1 if dx > 5 else 0)
        else:
            self.character.look_towards(0)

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
            self.character.sleep()
            self.speech_bubble.hide_immediately()
            self._scheduler.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()

    def _on_windows_changed(self, rectangles: object) -> None:
        if self._settings.window_reactions and isinstance(rectangles, tuple):
            self._platforms = rectangles
        else:
            self._platforms = ()

    def _screen_bounds(self):
        screens = QGuiApplication.screens()
        if not screens:
            return self.geometry()
        bounds = screens[0].geometry()
        for screen in screens[1:]:
            bounds = bounds.united(screen.geometry())
        return bounds

    def _physics_step(self) -> None:
        now = time.monotonic()
        elapsed = now - self._physics_clock
        self._physics_clock = now
        if self.character.is_sleeping:
            return
        self._body.width = self.width()
        self._body.height = self.height()
        self._body.set_position(self.x(), self.y())
        self._body.step(elapsed, self._screen_bounds(), self._platforms)
        target = QPoint(round(self._body.x), round(self._body.y))
        if target != self.pos():
            self.move(target)

    def _schedule_autonomy(self) -> None:
        if (
            self._settings.autonomous_enabled
            and not self._settings.silent
            and not self.character.is_sleeping
            and not self._body.dragging
        ):
            profile_factor = {"calm": 2.0, "normal": 1.0, "playful": 0.55}
            delay = int(random.randint(4500, 9000) * profile_factor[self._settings.behavior_profile])
            self._autonomy_timer.start(delay)

    def _autonomous_action(self) -> None:
        if not self._settings.autonomous_enabled or self.character.is_sleeping or self._body.dragging:
            return
        if self._body.grounded and random.random() < 0.7:
            direction = random.choice((-1, 1))
            self._body.velocity_x = direction * self._settings.movement_speed
            duration = random.randint(500, 1800)
            self._walk_timer.start(duration)
            if self._settings.behavior_profile == "playful" and random.random() < 0.25:
                self._body.velocity_y = -520.0
                self._body.grounded = False
                self.character.set_expression(Expression.SURPRISED)
        elif random.random() < 0.4:
            self.character.set_expression(random.choice((Expression.CURIOUS, Expression.HAPPY)))
            QTimer.singleShot(1300, self._return_to_rest)
        self._schedule_autonomy()

    def _stop_walking(self) -> None:
        self._body.velocity_x = 0.0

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
        if self.character.is_sleeping:
            self.character.wake()
            if not self._settings.silent:
                self._show_bubble("Me revoilà ! J'ai rêvé en pixels.", streaming=False)
            self._monitor.refresh()
            self._configure_scheduler()
            self._configure_desktop_behaviors()
        else:
            self.character.sleep()
            self.speech_bubble.hide_immediately()
            self._scheduler.stop()
            self._autonomy_timer.stop()
            self._walk_timer.stop()
            if self._worker is not None:
                self._worker.requestInterruption()

    def _send_message(self, message: str) -> None:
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
            self._conversation.for_generation(),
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
        self._show_bubble(self._partial_response, streaming=True)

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
            self._conversation.add("assistant", result)
            self.speech_bubble.finish_stream()
            self.character.set_expression(self._expression_for_reply(result))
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
            messages = self._conversation.for_generation(prompt)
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

    def _reload_external_settings(self) -> None:
        try:
            updated = self._settings_store.load()
        except RuntimeError as error:
            QMessageBox.critical(self, "Réglages invalides", str(error))
            return
        if updated == self._settings:
            return

        self._settings = updated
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
                if event.button() == Qt.MouseButton.RightButton:
                    self._show_context_menu(event.globalPosition().toPoint())
                    return True
                if event.button() == Qt.MouseButton.LeftButton:
                    position = event.globalPosition().toPoint()
                    self._body.dragging = True
                    self.character.set_dragged(True)
                    self._body.velocity_x = 0.0
                    self._body.velocity_y = 0.0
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
                self._last_drag_position = position
                self._last_drag_time = time.monotonic()
                self.move(target)
                self._body.set_position(target.x(), target.y())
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
                self._body.grounded = False
                self._drag_start_position = None
                if not dragged:
                    self.character.set_expression(Expression.SURPRISED)
                    QTimer.singleShot(900, self._return_to_rest)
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
                packed = int(native_message.lParam)
                screen_point = QPoint(
                    ctypes.c_short(packed & 0xFFFF).value,
                    ctypes.c_short((packed >> 16) & 0xFFFF).value,
                )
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
