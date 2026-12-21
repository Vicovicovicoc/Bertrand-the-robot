import random
import time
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


class PrankAction(str, Enum):
    DANCE = "dance"
    STUMBLE = "stumble"
    PEEK = "peek"
    DISAPPEAR = "disappear"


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


class PrankDirector:
    _ACTIONS = (
        PrankAction.DANCE,
        PrankAction.STUMBLE,
        PrankAction.PEEK,
        PrankAction.DISAPPEAR,
    )
    _PROFILE_FACTOR = {"calm": 0.0, "normal": 0.6, "playful": 2.0}

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._last_started: float | None = None
        self._recent: deque[PrankAction] = deque(maxlen=2)

    def choose(
        self,
        profile: str,
        cooldown_seconds: float,
        frequency_percent: int = 20,
        now: float | None = None,
    ) -> PrankAction | None:
        if profile not in self._PROFILE_FACTOR:
            raise ValueError(f"Profil comportemental inconnu : {profile}")
        if not 0 <= frequency_percent <= 50:
            raise ValueError("La fréquence des bêtises doit rester entre 0 et 50 %.")
        moment = time.monotonic() if now is None else now
        if (
            self._last_started is not None
            and moment - self._last_started < cooldown_seconds
        ):
            return None
        chance = min(
            1.0,
            frequency_percent / 100 * self._PROFILE_FACTOR[profile],
        )
        if self._rng.random() >= chance:
            return None
        candidates = [action for action in self._ACTIONS if action not in self._recent]
        if not candidates:
            candidates = list(self._ACTIONS)
        action = self._rng.choice(candidates)
        self._last_started = moment
        self._recent.append(action)
        return action

    def reset(self) -> None:
        self._last_started = None
