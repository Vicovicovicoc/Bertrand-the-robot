import math
from dataclasses import dataclass, field

from PySide6.QtCore import QRect

from character.animations import MotionState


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
    motion: MotionState = MotionState.IDLE
    hang_surface: QRect | None = None
    hang_side: int = 0
    _air_time: float = field(default=0.0, init=False, repr=False)
    _state_time: float = field(default=0.0, init=False, repr=False)
    _hang_x: float = field(default=0.0, init=False, repr=False)
    _hang_y: float = field(default=0.0, init=False, repr=False)
    _climb_start: tuple[float, float] = field(
        default=(0.0, 0.0), init=False, repr=False
    )
    _climb_target: tuple[float, float] = field(
        default=(0.0, 0.0), init=False, repr=False
    )

    def set_position(self, x: float, y: float) -> None:
        self.x = x
        self.y = y

    def walk(self, direction: int, speed: float) -> bool:
        if direction not in {-1, 1} or not self.grounded or self.dragging:
            return False
        self.velocity_x = direction * abs(speed)
        self.motion = MotionState.WALKING
        self._state_time = 0.0
        return True

    def run(self, direction: int, speed: float) -> bool:
        if not self.walk(direction, speed * 1.8):
            return False
        self.motion = MotionState.RUNNING
        return True

    def stop(self) -> None:
        self.velocity_x = 0.0
        if self.grounded and self.motion in {
            MotionState.WALKING,
            MotionState.RUNNING,
        }:
            self.motion = MotionState.IDLE

    def jump(
        self,
        impulse: float = 620.0,
        horizontal_speed: float = 0.0,
    ) -> bool:
        if not self.grounded or self.dragging:
            return False
        self.grounded = False
        self.velocity_y = -max(300.0, abs(impulse))
        if horizontal_speed:
            self.velocity_x = horizontal_speed
        self.motion = MotionState.JUMPING
        self._air_time = 0.0
        return True

    def stumble(self, direction: int = 1) -> bool:
        if direction not in {-1, 1} or not self.grounded or self.dragging:
            return False
        self.grounded = False
        self.velocity_x = direction * 75.0
        self.velocity_y = -260.0
        self.motion = MotionState.TRIPPING
        self._air_time = 0.0
        self._state_time = 0.0
        return True

    def begin_drag(self) -> None:
        self.dragging = True
        self.grounded = False
        self.hang_surface = None
        self.hang_side = 0
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.motion = MotionState.SWINGING

    def release(self) -> None:
        self.dragging = False
        self.grounded = False
        self.hang_surface = None
        self.hang_side = 0
        self.motion = MotionState.FALLING
        self._air_time = 0.0

    def hang(self, surface: QRect, side: int) -> bool:
        if side not in {-1, 1} or self.dragging:
            return False
        self.hang_surface = QRect(surface)
        self.hang_side = side
        self._hang_x = (
            float(surface.left() - self.width + 2)
            if side == -1
            else float(surface.right() - 1)
        )
        self._hang_y = float(surface.top() - self.height + 12)
        self.set_position(self._hang_x, self._hang_y)
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.grounded = False
        self.motion = MotionState.HANGING
        self._state_time = 0.0
        return True

    def swing(self) -> bool:
        if self.motion != MotionState.HANGING or self.hang_surface is None:
            return False
        self.motion = MotionState.SWINGING
        self._state_time = 0.0
        return True

    def climb(self) -> bool:
        if self.motion != MotionState.HANGING or self.hang_surface is None:
            return False
        surface = self.hang_surface
        target_x = (
            surface.left() + 8
            if self.hang_side == -1
            else surface.right() - self.width - 8
        )
        self._climb_start = (self.x, self.y)
        self._climb_target = (
            float(target_x),
            float(surface.top() - self.height),
        )
        self.motion = MotionState.CLIMBING
        self._state_time = 0.0
        return True

    def approaching_edge(
        self,
        platforms: tuple[QRect, ...],
        direction: int,
        margin: int = 12,
    ) -> bool:
        if not self.grounded or direction not in {-1, 1}:
            return False
        bottom = self.y + self.height
        for surface in platforms:
            if abs(bottom - surface.top()) > 2:
                continue
            overlaps = self.x + self.width > surface.left() and self.x < surface.right() + 1
            if not overlaps:
                continue
            if direction < 0 and self.x <= surface.left() + margin:
                return True
            if direction > 0 and self.x + self.width >= surface.right() + 1 - margin:
                return True
        return False

    def step(
        self,
        elapsed_seconds: float,
        bounds: QRect,
        platforms: tuple[QRect, ...] = (),
        screen_areas: tuple[QRect, ...] = (),
        allow_hang: bool = True,
    ) -> None:
        if self.dragging:
            return

        dt = min(0.05, max(0.0, elapsed_seconds))
        self._state_time += dt
        if self.motion == MotionState.HANGING:
            return
        if self.motion == MotionState.SWINGING and self.hang_surface is not None:
            self._step_hang_swing()
            return
        if self.motion == MotionState.CLIMBING:
            self._step_climb()
            return

        was_grounded = self.grounded
        bumped = self._separate_embedded_windows(platforms)
        old_x, old_y = self.x, self.y
        old_bottom = old_y + self.height
        self.velocity_y = min(1800.0, self.velocity_y + 1500.0 * dt)
        next_x = old_x + self.velocity_x * dt
        next_y = old_y + self.velocity_y * dt
        resolved_x, hit_side = self._resolve_horizontal_motion(
            old_x,
            old_y,
            next_x,
            next_y,
            platforms,
        )
        self.x = resolved_x
        if hit_side:
            self.velocity_x = 0.0
            bumped = True
        if self.velocity_y < 0:
            ceiling = self._find_ceiling_surface(
                old_x,
                old_y,
                next_y,
                platforms,
            )
            if ceiling is not None:
                self.y = float(ceiling.bottom() + 1)
                self.velocity_y = 0.0
                bumped = True
            else:
                self.y = next_y
        else:
            self.y = next_y
        self.grounded = False

        self._constrain_to_screens(bounds, screen_areas)
        if self.velocity_y >= 0:
            new_bottom = self.y + self.height
            landed_on = self._find_landing_surface(
                old_x, old_bottom, new_bottom, platforms
            )
            if landed_on is not None:
                self.y = float(landed_on.top() - self.height)
                self.velocity_y = 0.0
                self.grounded = True
            elif allow_hang and self._try_catch_ledge(
                old_bottom,
                new_bottom,
                platforms,
            ):
                return
        if bumped:
            self.motion = MotionState.BUMPING
            self._state_time = 0.0

        if not self.grounded:
            self._air_time += dt
            if (
                self.motion not in {MotionState.BUMPING, MotionState.TRIPPING}
                or self._state_time >= 0.2
            ):
                self.motion = (
                    MotionState.JUMPING
                    if self.velocity_y < 0
                    else MotionState.FALLING
                )

        floors = [
            area.bottom() + 1
            for area in screen_areas
            if self.x + self.width > area.left() and self.x < area.right() + 1
        ]
        floor = min(floors, default=bounds.bottom() + 1)
        if self.y + self.height >= floor and self.velocity_y >= 0:
            self.y = float(floor - self.height)
            self.velocity_y = 0.0
            self.grounded = True

        if self.grounded:
            if self.motion not in {MotionState.WALKING, MotionState.RUNNING}:
                self.velocity_x *= max(0.0, 1.0 - 8.0 * dt)
            if self.motion == MotionState.BUMPING:
                if self._state_time >= 0.2:
                    self.motion = MotionState.IDLE
                    self._state_time = 0.0
            elif not was_grounded and self._air_time >= 0.12:
                self.motion = MotionState.LANDING
                self._state_time = 0.0
            elif self.motion == MotionState.LANDING and self._state_time >= 0.16:
                self.motion = MotionState.RECOVERING
                self._state_time = 0.0
            elif self.motion == MotionState.RECOVERING and self._state_time >= 0.28:
                self.motion = MotionState.IDLE
                self._state_time = 0.0
                self._air_time = 0.0
            elif self.motion not in {
                MotionState.LANDING,
                MotionState.RECOVERING,
                MotionState.WALKING,
                MotionState.RUNNING,
            }:
                self.motion = MotionState.IDLE

    def _separate_embedded_windows(self, platforms: tuple[QRect, ...]) -> bool:
        bumped = False
        for _ in range(2):
            moved = False
            for surface in platforms:
                left = float(surface.left())
                top = float(surface.top())
                right = float(surface.right() + 1)
                bottom = float(surface.bottom() + 1)
                overlap_x = min(self.x + self.width, right) - max(self.x, left)
                overlap_y = min(self.y + self.height, bottom) - max(self.y, top)
                if overlap_x <= 0 or overlap_y <= 0:
                    continue
                translations = (
                    (overlap_x, "left", left - self.width),
                    (overlap_x, "right", right),
                    (overlap_y, "up", top - self.height),
                    (overlap_y, "down", bottom),
                )
                _, direction, target = min(translations, key=lambda item: item[0])
                if direction in {"left", "right"}:
                    self.x = target
                    self.velocity_x = 0.0
                else:
                    self.y = target
                    self.velocity_y = 0.0
                    self.grounded = direction == "up"
                moved = True
                bumped = True
            if not moved:
                break
        return bumped

    def _resolve_horizontal_motion(
        self,
        old_x: float,
        old_y: float,
        next_x: float,
        next_y: float,
        platforms: tuple[QRect, ...],
    ) -> tuple[float, bool]:
        movement = next_x - old_x
        if movement == 0:
            return next_x, False
        collisions: list[float] = []
        for surface in platforms:
            left = float(surface.left())
            right = float(surface.right() + 1)
            if movement > 0:
                if old_x + self.width <= left < next_x + self.width:
                    fraction = (left - old_x - self.width) / movement
                    y_at_impact = old_y + (next_y - old_y) * fraction
                    if (
                        y_at_impact + self.height > surface.top()
                        and y_at_impact < surface.bottom() + 1
                    ):
                        collisions.append(left - self.width)
            elif next_x < right <= old_x:
                fraction = (old_x - right) / -movement
                y_at_impact = old_y + (next_y - old_y) * fraction
                if (
                    y_at_impact + self.height > surface.top()
                    and y_at_impact < surface.bottom() + 1
                ):
                    collisions.append(right)
        if not collisions:
            return next_x, False
        return (min(collisions) if movement > 0 else max(collisions)), True

    def _find_ceiling_surface(
        self,
        old_x: float,
        old_y: float,
        new_y: float,
        platforms: tuple[QRect, ...],
    ) -> QRect | None:
        if new_y >= old_y:
            return None
        candidates: list[tuple[float, QRect]] = []
        for surface in platforms:
            underside = surface.bottom() + 1
            if not new_y <= underside <= old_y:
                continue
            fraction = (old_y - underside) / (old_y - new_y)
            x_at_impact = old_x + (self.x - old_x) * fraction
            if (
                x_at_impact + self.width > surface.left()
                and x_at_impact < surface.right() + 1
            ):
                candidates.append((underside, surface))
        if not candidates:
            return None
        return max(candidates, key=lambda candidate: candidate[0])[1]

    def _constrain_to_screens(
        self,
        bounds: QRect,
        screen_areas: tuple[QRect, ...],
    ) -> None:
        left = bounds.left()
        right = bounds.right() + 1 - self.width
        top = bounds.top()
        if screen_areas:
            body_rect = QRect(
                round(self.x),
                round(self.y),
                self.width,
                self.height,
            )
            if not any(body_rect.intersects(area) for area in screen_areas):
                nearest = min(
                    screen_areas,
                    key=lambda area: self._distance_to_rect(body_rect, area),
                )
                left = nearest.left()
                right = nearest.right() + 1 - self.width
                top = nearest.top()

        if self.x < left:
            self.x = float(left)
            self.velocity_x = max(0.0, self.velocity_x)
        elif self.x > right:
            self.x = float(right)
            self.velocity_x = min(0.0, self.velocity_x)
        if self.y < top:
            self.y = float(top)
            self.velocity_y = max(0.0, self.velocity_y)

    @staticmethod
    def _distance_to_rect(first: QRect, second: QRect) -> int:
        dx = max(second.left() - first.right(), 0, first.left() - second.right())
        dy = max(second.top() - first.bottom(), 0, first.top() - second.bottom())
        return dx * dx + dy * dy

    def _find_landing_surface(
        self,
        old_x: float,
        old_bottom: float,
        new_bottom: float,
        platforms: tuple[QRect, ...],
    ) -> QRect | None:
        if new_bottom <= old_bottom:
            return None
        candidates: list[tuple[float, QRect]] = []
        for surface in platforms:
            if not old_bottom <= surface.top() <= new_bottom:
                continue
            fraction = (surface.top() - old_bottom) / (new_bottom - old_bottom)
            x_at_impact = old_x + (self.x - old_x) * fraction
            if (
                x_at_impact + self.width > surface.left()
                and x_at_impact < surface.right() + 1
            ):
                candidates.append((surface.top(), surface))
        if not candidates:
            return None
        return min(candidates, key=lambda candidate: candidate[0])[1]

    def _try_catch_ledge(
        self,
        old_bottom: float,
        new_bottom: float,
        platforms: tuple[QRect, ...],
    ) -> bool:
        if self.velocity_y < 280:
            return False
        reach = max(16, self.width // 6)
        for surface in platforms:
            if not old_bottom <= surface.top() <= new_bottom:
                continue
            left_distance = surface.left() - (self.x + self.width)
            right_distance = self.x - (surface.right() + 1)
            if 0 <= left_distance <= reach:
                return self.hang(surface, -1)
            if 0 <= right_distance <= reach:
                return self.hang(surface, 1)
        return False

    def _step_hang_swing(self) -> None:
        swing_angle = min(math.pi / 2, self._state_time * 2.8)
        self.x = self._hang_x + self.hang_side * 12 * math.sin(swing_angle)
        self.y = self._hang_y + 6 * (1 - math.cos(swing_angle))
        if self._state_time >= 0.65:
            self.motion = MotionState.HANGING
            self.set_position(self._hang_x, self._hang_y + 6)
            self._state_time = 0.0

    def _step_climb(self) -> None:
        progress = min(1.0, self._state_time / 0.65)
        eased = progress * progress * (3 - 2 * progress)
        start_x, start_y = self._climb_start
        target_x, target_y = self._climb_target
        self.x = start_x + (target_x - start_x) * eased
        self.y = start_y + (target_y - start_y) * eased
        if progress >= 1.0:
            self.set_position(target_x, target_y)
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            self.grounded = True
            self.hang_surface = None
            self.hang_side = 0
            self.motion = MotionState.RECOVERING
            self._state_time = 0.0
