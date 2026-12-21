import random
from collections import deque
from dataclasses import dataclass
from enum import Enum


class BehaviorAction(str, Enum):
    IDLE = "idle"
    WALK = "walk"
    RUN = "run"
    JUMP = "jump"
    LOOK_AROUND = "look_around"
    CLIMB = "climb"
    SWING = "swing"


@dataclass(frozen=True)
class BehaviorContext:
    grounded: bool
    hanging: bool = False


class BehaviorEngine:
    _PROFILE_WEIGHTS = {
        "calm": {
            BehaviorAction.WALK: 2,
            BehaviorAction.LOOK_AROUND: 5,
            BehaviorAction.JUMP: 1,
        },
        "normal": {
            BehaviorAction.WALK: 4,
            BehaviorAction.RUN: 1,
            BehaviorAction.JUMP: 2,
            BehaviorAction.LOOK_AROUND: 3,
        },
        "playful": {
            BehaviorAction.WALK: 3,
            BehaviorAction.RUN: 2,
            BehaviorAction.JUMP: 4,
            BehaviorAction.LOOK_AROUND: 2,
        },
    }

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._recent: deque[BehaviorAction] = deque(maxlen=2)

    def choose(
        self,
        profile: str,
        context: BehaviorContext,
        enabled: set[BehaviorAction] | None = None,
    ) -> BehaviorAction:
        weights = self._PROFILE_WEIGHTS.get(profile)
        if weights is None:
            raise ValueError(f"Profil comportemental inconnu : {profile}")
        candidates = self._candidates(profile, context, enabled)

        fresh = [
            (action, weight)
            for action, weight in candidates
            if action not in self._recent
        ]
        if fresh:
            candidates = fresh
        if not candidates:
            result = BehaviorAction.IDLE
        else:
            actions, action_weights = zip(*candidates)
            result = self._rng.choices(actions, weights=action_weights, k=1)[0]
        self._recent.append(result)
        return result

    def accept_suggestion(
        self,
        suggestion: BehaviorAction | str,
        profile: str,
        context: BehaviorContext,
        enabled: set[BehaviorAction],
    ) -> BehaviorAction | None:
        action = self._coerce_action(suggestion)
        if action is None or action in self._recent:
            return None
        allowed = {candidate for candidate, _ in self._candidates(profile, context, enabled)}
        if action not in allowed or action == BehaviorAction.IDLE:
            return None
        self._recent.append(action)
        return action

    def _candidates(
        self,
        profile: str,
        context: BehaviorContext,
        enabled: set[BehaviorAction] | None,
    ) -> list[tuple[BehaviorAction, int]]:
        weights = self._PROFILE_WEIGHTS.get(profile)
        if weights is None:
            raise ValueError(f"Profil comportemental inconnu : {profile}")
        allowed = enabled if enabled is not None else set(BehaviorAction)
        if context.hanging:
            return [
                (action, weight)
                for action, weight in (
                    (BehaviorAction.CLIMB, 3),
                    (BehaviorAction.SWING, 1),
                )
                if action in allowed
            ]
        if context.grounded:
            return [
                (action, weight)
                for action, weight in weights.items()
                if action in allowed
            ]
        return [(BehaviorAction.IDLE, 1)]

    @staticmethod
    def _coerce_action(
        suggestion: BehaviorAction | str,
    ) -> BehaviorAction | None:
        if isinstance(suggestion, BehaviorAction):
            return suggestion
        try:
            return BehaviorAction(suggestion)
        except (TypeError, ValueError):
            return None
