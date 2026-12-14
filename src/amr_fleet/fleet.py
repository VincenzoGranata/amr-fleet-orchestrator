"""Fleet manager: owns robots and missions and runs the scheduling loop."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from .drivers import RobotDriver, SimulatedDriver
from .events import EventBus
from .graph import NodeKind, WarehouseMap
from .models import InvalidTransition, Mission, MissionStatus, Robot, RobotState
from .strategies import AssignmentStrategy, NearestIdleStrategy, PlanningContext

BUSY_STATES = {RobotState.ASSIGNED, RobotState.MOVING}


class FleetManager:
    def __init__(
        self,
        warehouse: WarehouseMap,
        strategy: AssignmentStrategy | None = None,
        bus: EventBus | None = None,
        charge_threshold: float = 25.0,
        charge_target: float = 95.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.map = warehouse
        self.strategy = strategy or NearestIdleStrategy()
        self.bus = bus or EventBus()
        self.charge_threshold = charge_threshold
        self.charge_target = charge_target
        self.clock = clock
        self.robots: dict[str, Robot] = {}
        self.missions: dict[str, Mission] = {}
        self._drivers: dict[str, RobotDriver] = {}
        self._default_driver = SimulatedDriver(warehouse)
        self.ctx = PlanningContext(warehouse, drain_per_unit=self._default_driver.drain_per_unit)
        self.started_at = clock()
        self.tick_count = 0
        self.lock = threading.RLock()

    # ------------------------------------------------------------------ setup
    def add_robot(
        self,
        robot_id: str,
        position: str,
        battery: float = 100.0,
        driver: RobotDriver | None = None,
    ) -> Robot:
        if position not in self.map:
            raise KeyError(f"unknown node {position}")
        with self.lock:
            if robot_id in self.robots:
                raise ValueError(f"robot {robot_id} already registered")
            robot = Robot(robot_id, position, battery)
            self.robots[robot_id] = robot
            self._drivers[robot_id] = driver or self._default_driver
        self.bus.publish("robot.registered", robot=robot_id, position=position)
        return robot

    def driver_for(self, robot: Robot) -> RobotDriver:
        return self._drivers[robot.id]

    def set_strategy(self, strategy: AssignmentStrategy) -> None:
        with self.lock:
            self.strategy = strategy
        self.bus.publish("scheduler.strategy_changed", strategy=strategy.name)

    # --------------------------------------------------------------- missions
    def create_mission(
        self, pickup: str, dropoff: str, priority: int = 1, deadline: float | None = None
    ) -> Mission:
        for node in (pickup, dropoff):
            if node not in self.map:
                raise KeyError(f"unknown node {node}")
        if pickup == dropoff:
            raise ValueError("pickup and dropoff must differ")
        with self.lock:
            mission = Mission(pickup, dropoff, priority, deadline, created_at=self.clock())
            self.missions[mission.id] = mission
        self.bus.publish(
            "mission.created", mission=mission.id, pickup=pickup, dropoff=dropoff, priority=priority
        )
        return mission

    def cancel_mission(self, mission_id: str) -> Mission:
        with self.lock:
            mission = self.missions[mission_id]
            if mission.status.is_terminal:
                raise InvalidTransition(f"mission {mission_id} already {mission.status.value}")
            robot = self.robots.get(mission.robot_id) if mission.robot_id else None
            mission.transition(MissionStatus.CANCELLED)
            mission.completed_at = self.clock()
            if robot:
                self.driver_for(robot).cancel(robot)
                robot.mission_id = None
                robot.transition(RobotState.IDLE)
        self.bus.publish("mission.cancelled", mission=mission_id)
        return mission

    def reset_robot(self, robot_id: str) -> Robot:
        with self.lock:
            robot = self.robots[robot_id]
            robot.transition(RobotState.IDLE)
        self.bus.publish("robot.reset", robot=robot_id)
        return robot

    # ------------------------------------------------------------------ loop
    def tick(self) -> None:
        with self.lock:
            self.tick_count += 1
            for robot in self.robots.values():
                self._advance(robot)
                robot.total_ticks += 1
                if robot.state in BUSY_STATES:
                    robot.busy_ticks += 1
            self._dispatch_chargers()
            self._assign()

    def _set_state(self, robot: Robot, state: RobotState) -> None:
        previous = robot.state
        robot.transition(state)
        if previous != state:
            self.bus.publish(
                "robot.state_changed", robot=robot.id, previous=previous.value, state=state.value
            )

    def _set_mission(self, mission: Mission, status: MissionStatus) -> None:
        mission.transition(status)
        self.bus.publish(
            "mission.status_changed",
            mission=mission.id,
            status=status.value,
            robot=mission.robot_id,
        )

    def _advance(self, robot: Robot) -> None:
        driver = self.driver_for(robot)
        mission = self.missions.get(robot.mission_id) if robot.mission_id else None

        if robot.state == RobotState.ASSIGNED and mission:
            path, _ = self.map.shortest_path(robot.position, mission.pickup)
            driver.send_path(robot, path)
            mission.started_at = self.clock()
            self._set_state(robot, RobotState.MOVING)
            self._set_mission(mission, MissionStatus.TO_PICKUP)

        elif robot.state == RobotState.MOVING:
            status = driver.step(robot)
            if status.fault:
                self._fail(robot, mission, status.fault)
            elif status.arrived and mission:
                self._on_arrival(robot, mission)

        elif robot.state == RobotState.DOCKING:
            status = driver.step(robot)
            if status.fault:
                self._fail(robot, None, status.fault)
            elif status.arrived:
                self._set_state(robot, RobotState.CHARGING)

        elif robot.state == RobotState.CHARGING:
            driver.charge(robot)
            if robot.battery >= self.charge_target:
                self._set_state(robot, RobotState.IDLE)

    def _on_arrival(self, robot: Robot, mission: Mission) -> None:
        driver = self.driver_for(robot)
        if mission.status == MissionStatus.TO_PICKUP:
            path, _ = self.map.shortest_path(robot.position, mission.dropoff)
            driver.send_path(robot, path)
            self._set_mission(mission, MissionStatus.TO_DROPOFF)
        elif mission.status == MissionStatus.TO_DROPOFF:
            mission.completed_at = self.clock()
            self._set_mission(mission, MissionStatus.COMPLETED)
            robot.mission_id = None
            self._set_state(robot, RobotState.IDLE)

    def _fail(self, robot: Robot, mission: Mission | None, reason: str) -> None:
        self.driver_for(robot).cancel(robot)
        if mission:
            mission.completed_at = self.clock()
            self._set_mission(mission, MissionStatus.FAILED)
        robot.mission_id = None
        self._set_state(robot, RobotState.ERROR)
        self.bus.publish("robot.fault", robot=robot.id, reason=reason)

    def _dispatch_chargers(self) -> None:
        for robot in self.robots.values():
            if robot.state != RobotState.IDLE or robot.battery >= self.charge_threshold:
                continue
            nearest = self.map.nearest_of_kind(robot.position, NodeKind.CHARGER)
            if nearest is None:
                continue
            path, _ = self.map.shortest_path(robot.position, nearest[0])
            self.driver_for(robot).send_path(robot, path)
            self._set_state(robot, RobotState.DOCKING)
            self.bus.publish(
                "robot.charging_requested",
                robot=robot.id,
                charger=nearest[0],
                battery=round(robot.battery, 1),
            )
            if len(path) <= 1:  # already at the charger
                self._set_state(robot, RobotState.CHARGING)

    def _assign(self) -> None:
        pending = [m for m in self.missions.values() if m.status == MissionStatus.PENDING]
        idle = [r for r in self.robots.values() if r.is_available]
        if not pending or not idle:
            return
        for mission, robot in self.strategy.assign(pending, idle, self.ctx):
            mission.robot_id = robot.id
            robot.mission_id = mission.id
            self._set_mission(mission, MissionStatus.ASSIGNED)
            self._set_state(robot, RobotState.ASSIGNED)

    # ------------------------------------------------------------------ views
    def robot_view(self, robot: Robot) -> dict:
        data = robot.to_dict()
        driver = self.driver_for(robot)
        if isinstance(driver, SimulatedDriver):
            x, y = driver.coordinates(robot)
        else:
            node = self.map.node(robot.position)
            x, y = node.x, node.y
        data.update(x=round(x, 1), y=round(y, 1))
        return data

    def kpis(self) -> dict:
        with self.lock:
            missions = list(self.missions.values())
            robots = list(self.robots.values())
            elapsed = max(self.clock() - self.started_at, 1e-9)
        completed = [m for m in missions if m.status == MissionStatus.COMPLETED]
        durations = [m.duration for m in completed if m.duration is not None]
        late = [m for m in completed if m.deadline is not None and m.completed_at > m.deadline]
        busy = sum(r.busy_ticks for r in robots)
        total = sum(r.total_ticks for r in robots)
        return {
            "missions_total": len(missions),
            "missions_completed": len(completed),
            "missions_pending": sum(m.status == MissionStatus.PENDING for m in missions),
            "missions_active": sum(
                m.status
                in {MissionStatus.ASSIGNED, MissionStatus.TO_PICKUP, MissionStatus.TO_DROPOFF}
                for m in missions
            ),
            "missions_failed": sum(m.status == MissionStatus.FAILED for m in missions),
            "missions_late": len(late),
            "throughput_per_hour": round(len(completed) / elapsed * 3600, 2),
            "avg_mission_time_s": round(sum(durations) / len(durations), 2) if durations else None,
            "fleet_utilization": round(busy / total, 3) if total else 0.0,
            "avg_battery": (
                round(sum(r.battery for r in robots) / len(robots), 1) if robots else None
            ),
            "ticks": self.tick_count,
            "strategy": self.strategy.name,
        }
