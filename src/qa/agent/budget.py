import time
from collections.abc import Callable
from decimal import Decimal

from qa.models import EndReason, Limits

LOOP_REPEATS = 3


class Budget:
    def __init__(self, limits: Limits, clock: Callable[[], float] = time.monotonic):
        self.limits = limits
        self.clock = clock
        self.started = clock()
        self.steps = 0
        self.cost = Decimal(0)

    def add_step(self) -> None:
        self.steps += 1

    def add_cost(self, cost: Decimal) -> None:
        self.cost += cost

    def exceeded(self) -> EndReason | None:
        if self.steps >= self.limits.max_steps:
            return EndReason.step_cap
        if self.clock() - self.started >= self.limits.max_seconds:
            return EndReason.time_cap
        if self.cost >= self.limits.max_cost_usd:
            return EndReason.cost_cap
        return None


class LoopDetector:
    """Trips when the same action lands on the same page LOOP_REPEATS times in a row."""

    def __init__(self):
        self.last: tuple[str, str] | None = None
        self.repeats = 0

    def record(self, action_key: str, snapshot_hash: str) -> bool:
        key = (action_key, snapshot_hash)
        self.repeats = self.repeats + 1 if key == self.last else 1
        self.last = key
        return self.repeats >= LOOP_REPEATS
