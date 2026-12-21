from dataclasses import dataclass

from PySide6.QtCore import QRect


@dataclass
class DesktopBody:
    x: float = 0.0
    y: float = 0.0
    velocity_x: float = 0.0
    velocity_y: float = 0.0
    width: int = 150
    height: int = 170
    grounded: bool = False
    dragging: bool = False

    def set_position(self, x: float, y: float) -> None:
        self.x = x
        self.y = y

    def step(
        self,
        elapsed_seconds: float,
        bounds: QRect,
        platforms: tuple[QRect, ...] = (),
    ) -> None:
        if self.dragging:
            return

        dt = min(0.05, max(0.0, elapsed_seconds))
        old_x, old_y = self.x, self.y
        old_bottom = old_y + self.height
        self.velocity_y = min(1800.0, self.velocity_y + 1500.0 * dt)
        self.x += self.velocity_x * dt
        self.y += self.velocity_y * dt
        self.grounded = False

        left = bounds.left()
        right = bounds.right() + 1 - self.width
        if self.x < left:
            self.x = left
            self.velocity_x = max(0.0, self.velocity_x)
        elif self.x > right:
            self.x = right
            self.velocity_x = min(0.0, self.velocity_x)

        new_bottom = self.y + self.height
        if self.velocity_y >= 0:
            for platform in platforms:
                overlaps = self.x + self.width > platform.left() and self.x < platform.right()
                crossed_top = old_bottom <= platform.top() <= new_bottom
                if overlaps and crossed_top:
                    self.y = platform.top() - self.height
                    self.velocity_y = 0.0
                    self.grounded = True
                    break

        floor = bounds.bottom() + 1
        if self.y + self.height >= floor:
            self.y = floor - self.height
            self.velocity_y = 0.0
            self.grounded = True

        if self.grounded:
            self.velocity_x *= max(0.0, 1.0 - 8.0 * dt)
