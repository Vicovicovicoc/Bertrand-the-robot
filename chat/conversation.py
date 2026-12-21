from collections import deque

from chat.personality import PROFILE_PROMPTS, SYSTEM_PROMPT


class Conversation:
    """Small in-memory context; it is never written to disk."""

    def __init__(self, max_messages: int = 8) -> None:
        self._messages: deque[dict[str, str]] = deque(maxlen=max_messages)

    @property
    def is_active(self) -> bool:
        return bool(self._messages)

    def add(self, role: str, content: str) -> None:
        if role not in {"user", "assistant"}:
            raise ValueError(f"Rôle de conversation invalide : {role}")
        trimmed = content.strip()
        if trimmed:
            self._messages.append({"role": role, "content": trimmed[:1200]})

    def for_generation(
        self,
        extra_user_message: str | None = None,
        personality_profile: str = "normal",
    ) -> list[dict[str, str]]:
        profile_prompt = PROFILE_PROMPTS.get(personality_profile)
        if profile_prompt is None:
            raise ValueError(f"Profil de personnalité inconnu : {personality_profile}")
        system_prompt = SYSTEM_PROMPT
        if profile_prompt:
            system_prompt += "\n" + profile_prompt
        result = [{"role": "system", "content": system_prompt}]
        result.extend(dict(message) for message in self._messages)
        if extra_user_message:
            result.append({"role": "user", "content": extra_user_message[:500]})
        return result

    def clear(self) -> None:
        self._messages.clear()

    def discard_last(self, role: str) -> None:
        if self._messages and self._messages[-1]["role"] == role:
            self._messages.pop()
