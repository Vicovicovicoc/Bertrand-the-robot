from character.behavior import BehaviorAction


_MARKER = "[[BERTRAND_INTENT:"


def visible_response(text: str) -> str:
    marker_position = text.rfind(_MARKER)
    if marker_position >= 0:
        return text[:marker_position].rstrip()

    partial_marker_length = max(
        (
            length
            for length in range(1, len(_MARKER) + 1)
            if text.endswith(_MARKER[:length])
        ),
        default=0,
    )
    if partial_marker_length:
        return text[:-partial_marker_length].rstrip()
    return text


def extract_intent(text: str) -> tuple[str, BehaviorAction | None]:
    marker_position = text.rfind(_MARKER)
    if marker_position < 0:
        return text.strip(), None

    action_text = text[marker_position + len(_MARKER) :]
    if not action_text.endswith("]]"):
        return text[:marker_position].rstrip(), None
    try:
        action = BehaviorAction(action_text[:-2].strip().casefold())
    except ValueError:
        return text[:marker_position].rstrip(), None
    if action == BehaviorAction.IDLE:
        return text[:marker_position].rstrip(), None
    return text[:marker_position].rstrip(), action
