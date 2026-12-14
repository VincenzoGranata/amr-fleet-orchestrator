import pytest

from amr_fleet.events import EventBus
from amr_fleet.fleet import FleetManager
from amr_fleet.graph import NodeKind, WarehouseMap


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float = 1.0) -> None:
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def corridor():
    """A(0) --100-- B(100) --100-- C(200) --100-- D(300), charger next to A."""
    m = WarehouseMap()
    for i, n in enumerate("ABCD"):
        m.add_node(n, i * 100, 0, NodeKind.STATION)
    m.add_node("CHG", 0, 50, NodeKind.CHARGER)
    m.add_edge("A", "B")
    m.add_edge("B", "C")
    m.add_edge("C", "D")
    m.add_edge("A", "CHG")
    return m


@pytest.fixture
def fleet(corridor, clock):
    return FleetManager(corridor, bus=EventBus(), clock=clock)


def run_until(fleet, predicate, clock=None, max_ticks=200):
    for _ in range(max_ticks):
        if predicate():
            return True
        fleet.tick()
        if clock:
            clock.advance()
    return predicate()
