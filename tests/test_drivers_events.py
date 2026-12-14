import pytest

from amr_fleet.drivers import RestRobotDriver, SimulatedDriver
from amr_fleet.events import EventBus, EventLog
from amr_fleet.graph import WarehouseMap
from amr_fleet.models import Robot


@pytest.fixture
def straight():
    m = WarehouseMap()
    m.add_node("A", 0, 0)
    m.add_node("B", 100, 0)
    m.add_node("C", 200, 0)
    m.add_edge("A", "B")
    m.add_edge("B", "C")
    return m


def test_simulated_driver_advances_in_ticks(straight):
    d = SimulatedDriver(straight, speed=60, drain_per_unit=0.01)
    r = Robot("R1", "A")
    d.send_path(r, ["A", "B", "C"])
    s = d.step(r)
    assert r.position == "A" and not s.arrived and s.x == pytest.approx(60)
    d.step(r)
    assert r.position == "B"
    for _ in range(3):
        s = d.step(r)
    assert s.arrived and r.position == "C"
    assert r.battery == pytest.approx(98.0)


def test_simulated_driver_charges_up_to_full(straight):
    d = SimulatedDriver(straight, charge_rate=30)
    r = Robot("R1", "A", battery=90)
    d.charge(r)
    assert r.battery == 100


def test_battery_depletion_reports_fault(straight):
    d = SimulatedDriver(straight, speed=50, drain_per_unit=1)
    r = Robot("R1", "A", battery=10)
    d.send_path(r, ["A", "C"])
    d.send_path(r, ["A", "B", "C"])
    assert d.step(r).fault == "battery depleted"


def test_rest_driver_is_a_template():
    d = RestRobotDriver("http://robot.local/api/")
    assert d.base_url == "http://robot.local/api"
    with pytest.raises(NotImplementedError):
        d.step(Robot("R1", "A"))


def test_event_bus_and_log():
    bus = EventBus()
    received = []
    unsub = bus.subscribe("robot.moved", received.append)
    log = EventLog(bus, maxlen=2)
    bus.publish("robot.moved", robot="R1")
    unsub()
    bus.publish("robot.moved", robot="R2")
    bus.publish("mission.created", id="M1")
    assert [e.payload["robot"] for e in received] == ["R1"]
    assert len(log) == 2
    assert log.recent()[0].type == "mission.created"


def test_failing_handler_does_not_break_publish():
    bus = EventBus()
    bus.subscribe("x", lambda e: 1 / 0)
    ok = []
    bus.subscribe("x", ok.append)
    bus.publish("x")
    assert len(ok) == 1
