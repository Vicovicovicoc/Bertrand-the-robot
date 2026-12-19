import sys

from PySide6.QtCore import QEvent, QSettings, QTimer, Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
from chat.local_ai import ChatWorker, LocalAI
from chat.personality import SPONTANEOUS_PROMPT
from chat.speech_bubble import SpeechBubble
from chat.spontaneous_messages import RemarkPool, SpontaneousScheduler
from integrations.active_application import ActiveApplicationMonitor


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

        self.setWindowTitle("Bertrand")
        self.setMinimumSize(190, 230)
        self.setMaximumSize(620, 720)
        self.resize(250, 310)
        geometry = QSettings().value("window/geometry_v2")
        if geometry is not None:
            self.restoreGeometry(geometry)

        self._build_ui()
        self.speech_bubble = SpeechBubble(self)
        self._scheduler = SpontaneousScheduler(self)
        self._scheduler.due.connect(self._on_spontaneous_due)
        self._monitor = ActiveApplicationMonitor(parent=self)
        self._monitor.application_changed.connect(self._on_active_application_changed)
        self._apply_preferences()
        self._configure_scheduler()
        self._configure_application_monitor()

    def _build_ui(self) -> None:
        container = QWidget(self)
        container.setObjectName("mainContainer")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        self.character = CharacterWidget(parent=container)
        self.character.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.character.customContextMenuRequested.connect(
            self._show_context_menu
        )
        layout.addWidget(self.character, 1)

        chat_row = QHBoxLayout()
        chat_row.setSpacing(4)
        self.message_input = QLineEdit(container)
        self.message_input.setPlaceholderText("Écrire à Bertrand… (Entrée)")
        self.message_input.returnPressed.connect(self._send_message)
        chat_row.addWidget(self.message_input, 1)
        layout.addLayout(chat_row)

        self.status_label = QLabel("Prêt", container)
        self.status_label.hide()

        self.setCentralWidget(container)

    def _apply_preferences(self) -> None:
        appearance = themed_appearance(self._settings.appearance, self._settings.theme)
        self.character.set_appearance(appearance)
        self.character.set_animation_speed(self._settings.animation_speed / 100)
        self.character.set_brightness(self._settings.brightness / 100)
        self.character.set_character_scale(self._settings.character_scale / 100)
        self.setStyleSheet(
            theme_stylesheet(self._settings.theme, self._settings.appearance)
        )
        self.setWindowTitle(self._settings.appearance.name)

    def _open_settings(self) -> None:
        try:
            launch_settings()
        except OSError as error:
            QMessageBox.critical(self, "Paramètres indisponibles", str(error))

    def _show_context_menu(self, position) -> None:
        menu = QMenu(self)
        menu.addAction(
            "Réveiller Bertrand" if self.character.is_sleeping else "Endormir Bertrand",
            self._toggle_sleep,
        )
        if self._worker is not None:
            menu.addAction("Annuler la réponse", self._cancel_generation)
        menu.addAction("Effacer le contexte", self._clear_context)
        menu.addSeparator()
        menu.addAction("Ouvrir les paramètres…", self._open_settings)
        menu.addAction("Quitter", self.close)
        menu.exec(self.character.mapToGlobal(position))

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
        else:
            self.character.sleep()
            self.speech_bubble.hide_immediately()
            self._scheduler.stop()
            if self._worker is not None:
                self._worker.requestInterruption()

    def _send_message(self) -> None:
        message = self.message_input.text().strip()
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

        self.message_input.clear()
        if self.character.is_sleeping:
            self.character.wake()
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

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
        ):
            self._reload_external_settings()

    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._closing_pending = True
            self._queued_messages.clear()
            self._scheduler.stop()
            self._monitor.stop()
            self.status_label.setText("Arrêt de Bertrand en cours…")
            self._worker.requestInterruption()
            event.ignore()
            return

        self._scheduler.stop()
        self._monitor.stop()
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
