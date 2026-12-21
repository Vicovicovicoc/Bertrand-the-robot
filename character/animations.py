from dataclasses import dataclass
from enum import Enum

from character.expressions import Expression


class MotionState(str, Enum):
    IDLE = "idle"
    WALKING = "walking"
    RUNNING = "running"
    JUMPING = "jumping"
    FALLING = "falling"
    LANDING = "landing"
    RECOVERING = "recovering"
    BUMPING = "bumping"
    PUSHING = "pushing"
    TRIPPING = "tripping"
    CLIMBING = "climbing"
    HANGING = "hanging"
    SWINGING = "swinging"


class Orientation(str, Enum):
    FRONT = "front"
    PROFILE_LEFT = "profile_left"
    PROFILE_RIGHT = "profile_right"
    THREE_QUARTER = "three_quarter"
    BACK = "back"


@dataclass
class AnimationState:
    expression: Expression = Expression.REST
    motion: MotionState = MotionState.IDLE
    orientation: Orientation = Orientation.FRONT
    sleeping: bool = False

    def set_expression(self, expression: Expression) -> None:
        if not self.sleeping:
            self.expression = expression

    def set_motion(self, motion: MotionState) -> None:
        if not self.sleeping:
            self.motion = motion

    def set_orientation(self, orientation: Orientation) -> None:
        if not self.sleeping:
            self.orientation = orientation

    def sleep(self) -> None:
        self.sleeping = True
        self.expression = Expression.SLEEP
        self.motion = MotionState.IDLE
        self.orientation = Orientation.FRONT

    def wake(self) -> None:
        self.sleeping = False
        self.expression = Expression.WAKE
        self.motion = MotionState.IDLE

    def finish_waking(self) -> None:
        if not self.sleeping and self.expression == Expression.WAKE:
            self.expression = Expression.REST
