import os
from collections.abc import Iterator
from pathlib import Path

from PySide6.QtCore import QThread, Signal


class LocalAI:
    """Lazy llama.cpp adapter; model loading and inference happen in a worker."""

    def __init__(self, model_path: str) -> None:
        self.model_path = model_path
        self._model = None

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        path = Path(self.model_path).expanduser()
        if not self.model_path or not path.is_file():
            raise RuntimeError(
                "Aucun modèle local sélectionné. Dans Réglages > Compagnon, "
                "choisis un modèle GGUF. Aucun modèle n'est téléchargé automatiquement."
            )
        if path.suffix.casefold() != ".gguf":
            raise RuntimeError("Le modèle choisi doit être au format .gguf.")
        if self._model is None:
            try:
                from llama_cpp import Llama
            except ImportError as error:
                raise RuntimeError(
                    "Le moteur llama-cpp-python n'est pas installé. "
                    "Installe-le séparément pour activer l'IA locale."
                ) from error
            self._model = Llama(
                model_path=str(path),
                n_ctx=2048,
                n_threads=max(1, min(4, os.cpu_count() or 1)),
                n_gpu_layers=0,
                verbose=False,
            )

        chunks = self._model.create_chat_completion(
            messages=messages,
            max_tokens=96,
            temperature=0.8,
            stream=True,
        )
        for chunk in chunks:
            choices = chunk.get("choices", [])
            if not choices:
                continue
            delta = choices[0].get("delta", {})
            text = delta.get("content")
            if isinstance(text, str) and text:
                yield text


class ChatWorker(QThread):
    token_received = Signal(str)
    completed = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        backend: LocalAI,
        messages: list[dict[str, str]],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._messages = messages

    def run(self) -> None:
        response: list[str] = []
        try:
            for token in self._backend.stream(self._messages):
                if self.isInterruptionRequested():
                    self.cancelled.emit()
                    return
                response.append(token)
                self.token_received.emit(token)
        except Exception as error:
            self.failed.emit(str(error))
            return

        if self.isInterruptionRequested():
            self.cancelled.emit()
        elif not "".join(response).strip():
            self.failed.emit("Le modèle local n'a généré aucune réponse.")
        else:
            self.completed.emit("".join(response).strip())
