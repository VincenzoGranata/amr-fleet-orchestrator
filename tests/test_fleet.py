import pytest
from conftest import run_until

from amr_fleet.events import EventLog
from amr_fleet.models import InvalidTransition, MissionStatus, RobotState


def test_mission_runs_to_completion(fleet, clock):
    log = EventLog(fleet.bus)
    fleet.add_robot("R1", "A")
    m = fleet.create_mission("B", "D")
    assert run_until(fleet, lambda: m.status == MissionStatus.COMPLETED, clock)
    r = fleet.robots["R1"]
    assert r.position == "D" and r.state == RobotState.IDLE and r.mission_id is None
    assert m.duration > 0
    types = {e.type for e in log.recent(500)}
    assert {"mission.created", "mission.status_changed", "robot.state_changed"} <= types
    k = fleet.kpis()
    assert k["missions_completed"] == 1 and k["avg_mission_time_s"] > 0
    assert 0 < k["fleet_utilization"] <= 1


def test_low_battery_robot_goes_charging(fleet, clock):
    fleet.add_robot("R1", "B", battery=10)
    fleet.tick()
    r = fleet.robots["R1"]
    assert r.state == RobotState.DOCKING
    assert run_until(fleet, lambda: r.state == RobotState.CHARGING, clock)
    assert r.position == "CHG"
    assert run_until(fleet, lambda: r.state == RobotState.IDLE, clock)
    assert r.battery >= fleet.charge_target


def test_low_battery_robot_not_assigned(fleet):
    fleet.add_robot("R1", "A", battery=5)
    m = fleet.create_mission("B", "C")
    fleet.tick()
    assert m.status == MissionStatus.PENDING


def test_cancel_active_mission_frees_robot(fleet, clock):
    fleet.add_robot("R1", "A")
    m = fleet.create_mission("C", "D")
    fleet.tick()
    fleet.tick()
    assert fleet.robots["R1"].state == RobotState.MOVING
    fleet.cancel_mission(m.id)
    assert m.status == MissionStatus.CANCELLED
    assert fleet.robots["R1"].state == RobotState.IDLE
    with pytest.raises(InvalidTransition):
        fleet.cancel_mission(m.id)


def test_battery_depletion_fails_mission(corridor, clock):
    from amr_fleet.drivers import SimulatedDriver
    from amr_fleet.fleet import FleetManager

    fleet = FleetManager(corridor, clock=clock, charge_threshold=0)
    fleet.add_robot("R1", "A", battery=1, driver=SimulatedDriver(corridor, drain_per_unit=0.5))
    m = fleet.create_mission("C", "D")
    assert run_until(fleet, lambda: m.status.is_terminal, clock)
    assert m.status == MissionStatus.FAILED
    assert fleet.robots["R1"].state == RobotState.ERROR
    fleet.reset_robot("R1")
    assert fleet.robots["R1"].state == RobotState.IDLE


def test_validation(fleet):
    fleet.add_robot("R1", "A")
    with pytest.raises(ValueError):
        fleet.add_robot("R1", "B")
    with pytest.raises(KeyError):
        fleet.add_robot("R2", "NOPE")
    with pytest.raises(ValueError):
        fleet.create_mission("A", "A")
    with pytest.raises(KeyError):
        fleet.create_mission("A", "NOPE")
