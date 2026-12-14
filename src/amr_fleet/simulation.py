"""Background simulation loop driving the fleet manager."""

from __future__ import annotations

import logging
import random
import threading

from .fleet import FleetManager
from .graph import NodeKind

log = logging.getLogger(__name__)


class SimulationLoop:
    """Calls ``FleetManager.tick`` periodically in a daemon thread.

    When ``auto_missions`` is set, random pickup/dropoff missions between
    stations are injected with probability ``mission_rate`` per tick.
    """

    def __init__(
        self,
        fleet: FleetManager,
        interval: float = 0.5,
        auto_missions: bool = False,
        mission_rate: float = 0.15,
        seed: int | None = None,
    ) -> None:
        self.fleet = fleet
        self.interval = interval
        self.auto_missions = auto_missions
        self.mission_rate = mission_rate
        self._rng = random.Random(seed)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="fleet-sim", daemon=True)
        self._thread.start()
        self.fleet.bus.publish("simulation.started", interval=self.interval)

    def stop(self, timeout: float = 2.0) -> None:
        if not self.running:
            return
        self._stop.set()
        assert self._thread is not None
        self._thread.join(timeout)
        self._thread = None
        self.fleet.bus.publish("simulation.stopped")

    def step(self) -> None:
        if self.auto_missions and self._rng.random() < self.mission_rate:
            self._spawn_mission()
        self.fleet.tick()

    def _spawn_mission(self) -> None:
        stations = [n.id for n in self.fleet.map.nodes_of_kind(NodeKind.STATION)]
        if len(stations) < 2:
            return
        pickup, dropoff = self._rng.sample(stations, 2)
        priority = self._rng.choice([1, 1, 1, 2, 3])
        deadline = self.fleet.clock() + self._rng.uniform(30, 120)
        self.fleet.create_mission(pickup, dropoff, priority=priority, deadline=deadline)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.step()
            except Exception:
                log.exception("simulation tick failed")

    def status(self) -> dict:
        return {
            "running": self.running,
            "interval": self.interval,
            "auto_missions": self.auto_missions,
            "ticks": self.fleet.tick_count,
        }
