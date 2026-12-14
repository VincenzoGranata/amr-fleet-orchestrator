import pytest

from amr_fleet.models import InvalidTransition, Mission, MissionStatus, Robot, RobotState


def test_robot_happy_path_transitions():
    r = Robot("R1", "A")
    for s in (
        RobotState.ASSIGNED,
        RobotState.MOVING,
        RobotState.DOCKING,
        RobotState.CHARGING,
        RobotState.IDLE,
    ):
        r.transition(s)
    assert r.state == RobotState.IDLE


def test_robot_invalid_transition():
    r = Robot("R1", "A")
    with pytest.raises(InvalidTransition):
        r.transition(RobotState.CHARGING)


def test_error_reachable_from_any_state_and_resets_to_idle():
    for state in RobotState:
        r = Robot("R1", "A", state=state)
        r.transition(RobotState.ERROR)
        assert r.state == RobotState.ERROR
    r.transition(RobotState.IDLE)
    with pytest.raises(InvalidTransition):
        Robot("R2", "A", state=RobotState.ERROR).transition(RobotState.MOVING)


def test_mission_lifecycle_and_terminal_states():
    m = Mission("A", "B")
    assert m.id.startswith("M")
    for s in (
        MissionStatus.ASSIGNED,
        MissionStatus.TO_PICKUP,
        MissionStatus.TO_DROPOFF,
        MissionStatus.COMPLETED,
    ):
        m.transition(s)
    assert m.status.is_terminal
    with pytest.raises(InvalidTransition):
        m.transition(MissionStatus.CANCELLED)


def test_mission_duration():
    m = Mission("A", "B", started_at=10.0, completed_at=25.0)
    assert m.duration == 15.0
    assert Mission("A", "B").duration is None
