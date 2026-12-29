"""The screen saver: one line that wanders about, with where it has just been
left standing behind it.  White on black, one dot thick, on any screen."""

from __future__ import annotations

import random

import pygame

LINES = 34  # that show at once
STEP = 1 / 15  # seconds from one to the next
_SLOW, _FAST = 0.012, 0.024  # of the longer side of the screen, in a step


class TrailingLine:
    def __init__(self, size: tuple[int, int], chance: random.Random | None = None) -> None:
        self.size = size
        self.chance = chance or random.Random()
        # Each end goes straight on until it meets an edge: x, y, x, y.
        self.at = [self.chance.uniform(0, size[i % 2] - 1) for i in range(4)]
        self.by = [self._speed() * self.chance.choice((-1, 1)) for _ in range(4)]
        self.trail: list[tuple[float, ...]] = [tuple(self.at)]

    def _speed(self) -> float:
        return self.chance.uniform(_SLOW, _FAST) * max(self.size)

    def step(self) -> None:
        for i in range(4):
            far = self.size[i % 2] - 1
            self.at[i] += self.by[i]
            # back in, at another speed, so that no two rounds are alike
            if not 0 <= self.at[i] <= far:
                self.at[i] = min(max(0.0, self.at[i]), far)
                self.by[i] = self._speed() if self.by[i] < 0 else -self._speed()
        self.trail = [*self.trail[1 - LINES :], tuple(self.at)]

    def draw(self, surface: pygame.Surface) -> None:
        surface.fill((0, 0, 0))
        for x1, y1, x2, y2 in self.trail:
            pygame.draw.line(
                surface, (255, 255, 255), (round(x1), round(y1)), (round(x2), round(y2))
            )
