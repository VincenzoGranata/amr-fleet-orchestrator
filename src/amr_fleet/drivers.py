"""Robot driver abstraction.

The orchestrator never talks to hardware directly. Each robot is bound to a
``RobotDriver`` that translates high-level commands (follow this path, dock,
report status) into whatever the underlying platform understands.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from .graph import WarehouseMap
from .models import Robot


@dataclass
class DriverStatus:
    position: str
    x: float
    y: float
    battery: float
    arrived: bool
    fault: str | None = None


class RobotDriver(ABC):
    """Adapter interface between the fleet manager and a concrete robot platform."""

    @abstractmethod
    def send_path(self, robot: Robot, path: list[str]) -> None:
        """Command the robot to traverse ``path`` (list of node ids)."""

    @abstractmethod
    def step(self, robot: Robot) -> DriverStatus:
        """Advance or poll the robot by one control tick and report its status."""

    @abstractmethod
    def charge(self, robot: Robot) -> DriverStatus:
        """Advance a charging cycle by one tick."""

    def cancel(self, robot: Robot) -> None:  # noqa: B027 - optional hook
        """Stop the current motion. Default implementation does nothing."""


class SimulatedDriver(RobotDriver):
    """Kinematic simulator: moves robots along graph edges at constant speed."""

    def __init__(
        self,
        warehouse: WarehouseMap,
        speed: float = 40.0,
        drain_per_unit: float = 0.02,
        charge_rate: float = 5.0,
    ) -> None:
        self.map = warehouse
        self.speed = speed
        self.drain_per_unit = drain_per_unit
        self.charge_rate = charge_rate
        self._paths: dict[str, list[str]] = {}
        self._edge_progress: dict[str, float] = {}

    def send_path(self, robot: Robot, path: list[str]) -> None:
        if path and path[0] == robot.position:
            path = path[1:]
        self._paths[robot.id] = list(path)
        self._edge_progress[robot.id] = 0.0
        robot.path = list(path)

    def cancel(self, robot: Robot) -> None:
        self._paths.pop(robot.id, None)
        self._edge_progress[robot.id] = 0.0
        robot.path = []

    def _coords(self, robot: Robot) -> tuple[float, float]:
        here = self.map.node(robot.position)
        remaining = self._paths.get(robot.id)
        if not remaining:
            return here.x, here.y
        nxt = self.map.node(remaining[0])
        length = self.map.path_cost(here.id, nxt.id) or 1.0
        t = min(self._edge_progress.get(robot.id, 0.0) / length, 1.0)
        return here.x + (nxt.x - here.x) * t, here.y + (nxt.y - here.y) * t

    def coordinates(self, robot: Robot) -> tuple[float, float]:
        return self._coords(robot)

    def _status(self, robot: Robot) -> DriverStatus:
        x, y = self._coords(robot)
        arrived = not self._paths.get(robot.id)
        return DriverStatus(robot.position, x, y, robot.battery, arrived)

    def step(self, robot: Robot) -> DriverStatus:
        budget = self.speed
        remaining = self._paths.get(robot.id, [])
        while budget > 0 and remaining:
            nxt = remaining[0]
            edge = self.map.path_cost(robot.position, nxt)
            left = edge - self._edge_progress[robot.id]
            if budget >= left:
                budget -= left
                robot.battery -= left * self.drain_per_unit
                robot.position = nxt
                remaining.pop(0)
                self._edge_progress[robot.id] = 0.0
            else:
                self._edge_progress[robot.id] += budget
                robot.battery -= budget * self.drain_per_unit
                budget = 0
        robot.battery = max(robot.battery, 0.0)
        robot.path = list(remaining)
        status = self._status(robot)
        if robot.battery <= 0 and remaining:
            status.fault = "battery depleted"
        return status

    def charge(self, robot: Robot) -> DriverStatus:
        robot.battery = min(100.0, robot.battery + self.charge_rate)
        return self._status(robot)


class RestRobotDriver(RobotDriver):
    """Template adapter for a robot exposing a vendor REST API.

    A real integration typically maps the abstract commands as follows::

        send_path -> POST {base_url}/missions   body: {"waypoints": [...]}
        step      -> GET  {base_url}/status     -> position, battery, mission state
        charge    -> POST {base_url}/actions/dock, then poll GET /status
        cancel    -> DELETE {base_url}/missions/current

    Node ids from the warehouse graph must be translated into the vendor's own
    position or map identifiers (see ``node_mapping``). Authentication headers,
    retries and timeouts belong here so the scheduler stays platform agnostic.
    """

    def __init__(self, base_url: str, node_mapping: dict[str, str] | None = None,
                 token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.node_mapping = node_mapping or {}
        self.token = token

    def send_path(self, robot: Robot, path: list[str]) -> None:
        raise NotImplementedError("bind this adapter to a concrete vendor API")

    def step(self, robot: Robot) -> DriverStatus:
        raise NotImplementedError("bind this adapter to a concrete vendor API")

    def charge(self, robot: Robot) -> DriverStatus:
        raise NotImplementedError("bind this adapter to a concrete vendor API")
