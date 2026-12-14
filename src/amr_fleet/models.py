"""Core domain entities: robots, missions and their lifecycles."""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from enum import Enum


class RobotState(str, Enum):
    IDLE = "IDLE"
    ASSIGNED = "ASSIGNED"
    MOVING = "MOVING"
    DOCKING = "DOCKING"
    CHARGING = "CHARGING"
    ERROR = "ERROR"


# Allowed robot state transitions. ERROR is reachable from any state and
# can only be left through an explicit reset back to IDLE.
ROBOT_TRANSITIONS: dict[RobotState, set[RobotState]] = {
    RobotState.IDLE: {RobotState.ASSIGNED, RobotState.DOCKING, RobotState.ERROR},
    RobotState.ASSIGNED: {RobotState.MOVING, RobotState.IDLE, RobotState.ERROR},
    RobotState.MOVING: {RobotState.IDLE, RobotState.DOCKING, RobotState.ERROR},
    RobotState.DOCKING: {RobotState.CHARGING, RobotState.ERROR},
    RobotState.CHARGING: {RobotState.IDLE, RobotState.ERROR},
    RobotState.ERROR: {RobotState.IDLE},
}


class InvalidTransition(Exception):
    """Raised when a robot or mission is asked to perform an illegal transition."""


class MissionStatus(str, Enum):
    PENDING = "PENDING"
    ASSIGNED = "ASSIGNED"
    TO_PICKUP = "TO_PICKUP"
    TO_DROPOFF = "TO_DROPOFF"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"

    @property
    def is_terminal(self) -> bool:
        return self in {MissionStatus.COMPLETED, MissionStatus.CANCELLED, MissionStatus.FAILED}


MISSION_TRANSITIONS: dict[MissionStatus, set[MissionStatus]] = {
    MissionStatus.PENDING: {MissionStatus.ASSIGNED, MissionStatus.CANCELLED},
    MissionStatus.ASSIGNED: {
        MissionStatus.TO_PICKUP,
        MissionStatus.CANCELLED,
        MissionStatus.FAILED,
        MissionStatus.PENDING,
    },
    MissionStatus.TO_PICKUP: {
        MissionStatus.TO_DROPOFF,
        MissionStatus.CANCELLED,
        MissionStatus.FAILED,
    },
    MissionStatus.TO_DROPOFF: {
        MissionStatus.COMPLETED,
        MissionStatus.CANCELLED,
        MissionStatus.FAILED,
    },
    MissionStatus.COMPLETED: set(),
    MissionStatus.CANCELLED: set(),
    MissionStatus.FAILED: set(),
}


@dataclass
class Robot:
    id: str
    position: str
    battery: float = 100.0
    state: RobotState = RobotState.IDLE
    mission_id: str | None = None
    path: list[str] = field(default_factory=list)
    busy_ticks: int = 0
    total_ticks: int = 0

    def transition(self, new_state: RobotState) -> None:
        if new_state == self.state:
            return
        if new_state not in ROBOT_TRANSITIONS[self.state]:
            raise InvalidTransition(f"robot {self.id}: {self.state.value} -> {new_state.value}")
        self.state = new_state

    @property
    def is_available(self) -> bool:
        return self.state == RobotState.IDLE

    @property
    def utilization(self) -> float:
        return self.busy_ticks / self.total_ticks if self.total_ticks else 0.0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "position": self.position,
            "battery": round(self.battery, 1),
            "state": self.state.value,
            "mission_id": self.mission_id,
            "path": list(self.path),
            "utilization": round(self.utilization, 3),
        }


_mission_seq = itertools.count(1)


def next_mission_id() -> str:
    return f"M{next(_mission_seq):04d}"


@dataclass
class Mission:
    pickup: str
    dropoff: str
    priority: int = 1
    deadline: float | None = None
    id: str = field(default_factory=next_mission_id)
    status: MissionStatus = MissionStatus.PENDING
    robot_id: str | None = None
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    completed_at: float | None = None

    def transition(self, new_status: MissionStatus) -> None:
        if new_status not in MISSION_TRANSITIONS[self.status]:
            raise InvalidTransition(f"mission {self.id}: {self.status.value} -> {new_status.value}")
        self.status = new_status

    @property
    def duration(self) -> float | None:
        if self.started_at is None or self.completed_at is None:
            return None
        return self.completed_at - self.started_at

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "pickup": self.pickup,
            "dropoff": self.dropoff,
            "priority": self.priority,
            "deadline": self.deadline,
            "status": self.status.value,
            "robot_id": self.robot_id,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }
