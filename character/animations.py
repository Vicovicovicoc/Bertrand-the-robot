from dataclasses import dataclass

from character.expressions import Expression


@dataclass
class AnimationState:
    expression: Expression = Expression.REST
    sleeping: bool = False

    def set_expression(self, expression: Expression) -> None:
        if not self.sleeping:
            self.expression = expression

    def sleep(self) -> None:
        self.sleeping = True
        self.expression = Expression.SLEEP

    def wake(self) -> None:
        self.sleeping = False
        self.expression = Expression.WAKE

    def finish_waking(self) -> None:
        if not self.sleeping and self.expression == Expression.WAKE:
            self.expression = Expression.REST
