"""Interchangeable mission assignment strategies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass

from .graph import NodeKind, NoPathError, WarehouseMap
from .models import Mission, Robot

Assignment = tuple[Mission, Robot]


@dataclass
class PlanningContext:
    warehouse: WarehouseMap
    drain_per_unit: float = 0.02
    battery_reserve: float = 10.0

    def cost(self, src: str, dst: str) -> float:
        try:
            return self.warehouse.path_cost(src, dst)
        except NoPathError:
            return float("inf")

    def mission_energy(self, robot: Robot, mission: Mission) -> float:
        """Battery percentage needed to complete the mission and reach a charger afterwards."""
        distance = self.cost(robot.position, mission.pickup) + self.cost(
            mission.pickup, mission.dropoff
        )
        charger = self.warehouse.nearest_of_kind(mission.dropoff, NodeKind.CHARGER)
        if charger:
            distance += charger[1]
        return distance * self.drain_per_unit


class AssignmentStrategy(ABC):
    name: str = "base"

    @abstractmethod
    def assign(
        self, pending: list[Mission], idle: list[Robot], ctx: PlanningContext
    ) -> list[Assignment]:
        """Match pending missions with idle robots. Each robot is used at most once."""

    @staticmethod
    def _greedy(
        missions: list[Mission],
        robots: list[Robot],
        score: Callable[[Mission, Robot], float],
    ) -> list[Assignment]:
        free = list(robots)
        result: list[Assignment] = []
        for mission in missions:
            if not free:
                break
            scored = [(score(mission, r), r.id, r) for r in free]
            scored = [s for s in scored if s[0] != float("inf")]
            if not scored:
                continue
            _, _, best = min(scored, key=lambda s: (s[0], s[1]))
            free.remove(best)
            result.append((mission, best))
        return result


class NearestIdleStrategy(AssignmentStrategy):
    """FIFO missions, each served by the idle robot with the lowest path cost to pickup."""

    name = "nearest"

    def assign(self, pending, idle, ctx):
        ordered = sorted(pending, key=lambda m: m.created_at)
        return self._greedy(ordered, idle, lambda m, r: ctx.cost(r.position, m.pickup))


class BatteryAwareStrategy(AssignmentStrategy):
    """Skips robots that cannot finish the job and favours well charged ones.

    Score = travel cost to pickup + ``battery_weight`` * (100 - battery).
    """

    name = "battery"

    def __init__(self, battery_weight: float = 3.0) -> None:
        self.battery_weight = battery_weight

    def assign(self, pending, idle, ctx):
        def score(m: Mission, r: Robot) -> float:
            if r.battery - ctx.mission_energy(r, m) < ctx.battery_reserve:
                return float("inf")
            return ctx.cost(r.position, m.pickup) + self.battery_weight * (100 - r.battery)

        ordered = sorted(pending, key=lambda m: m.created_at)
        return self._greedy(ordered, idle, score)


class PriorityDeadlineStrategy(AssignmentStrategy):
    """Highest priority first, ties broken by earliest deadline (EDF), then age."""

    name = "priority"

    def assign(self, pending, idle, ctx):
        ordered = sorted(
            pending,
            key=lambda m: (
                -m.priority,
                m.deadline if m.deadline is not None else float("inf"),
                m.created_at,
            ),
        )
        return self._greedy(ordered, idle, lambda m, r: ctx.cost(r.position, m.pickup))


STRATEGIES: dict[str, type[AssignmentStrategy]] = {
    cls.name: cls
    for cls in (NearestIdleStrategy, BatteryAwareStrategy, PriorityDeadlineStrategy)
}


def get_strategy(name: str) -> AssignmentStrategy:
    try:
        return STRATEGIES[name]()
    except KeyError:
        raise ValueError(f"unknown strategy '{name}', choose from {sorted(STRATEGIES)}") from None
