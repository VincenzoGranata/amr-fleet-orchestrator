import pytest

from amr_fleet.models import Mission, Robot
from amr_fleet.strategies import (
    BatteryAwareStrategy,
    NearestIdleStrategy,
    PlanningContext,
    PriorityDeadlineStrategy,
    get_strategy,
)


def ids(assignments):
    return [(m.id, r.id) for m, r in assignments]


def test_nearest_picks_closest_robot(corridor):
    ctx = PlanningContext(corridor)
    m = Mission("C", "D", id="m1")
    robots = [Robot("far", "A"), Robot("near", "B")]
    assert ids(NearestIdleStrategy().assign([m], robots, ctx)) == [("m1", "near")]


def test_each_robot_used_once_and_fifo(corridor):
    ctx = PlanningContext(corridor)
    m1 = Mission("A", "B", id="m1", created_at=1)
    m2 = Mission("A", "C", id="m2", created_at=2)
    m3 = Mission("A", "D", id="m3", created_at=3)
    out = NearestIdleStrategy().assign([m3, m2, m1], [Robot("r1", "A"), Robot("r2", "D")], ctx)
    assert ids(out) == [("m1", "r1"), ("m2", "r2")]


def test_battery_aware_skips_robot_that_cannot_finish(corridor):
    ctx = PlanningContext(corridor, drain_per_unit=0.1, battery_reserve=10)
    m = Mission("C", "D", id="m1")
    # needs (100 + 100 + 300 back to charger) * 0.1 = 50% + 10% reserve
    weak = Robot("weak", "B", battery=55)
    strong = Robot("strong", "A", battery=90)
    assert ids(BatteryAwareStrategy().assign([m], [weak, strong], ctx)) == [("m1", "strong")]
    assert BatteryAwareStrategy().assign([m], [weak], ctx) == []


def test_battery_aware_prefers_charged_robot_at_equal_distance(corridor):
    ctx = PlanningContext(corridor)
    m = Mission("B", "C", id="m1")
    out = BatteryAwareStrategy().assign([m], [Robot("low", "A", 60), Robot("high", "C", 95)], ctx)
    assert ids(out) == [("m1", "high")]


def test_priority_then_earliest_deadline(corridor):
    ctx = PlanningContext(corridor)
    low = Mission("A", "B", priority=1, deadline=10, id="low", created_at=0)
    late = Mission("A", "B", priority=5, deadline=500, id="late", created_at=1)
    soon = Mission("A", "B", priority=5, deadline=100, id="soon", created_at=2)
    out = PriorityDeadlineStrategy().assign([low, late, soon], [Robot("r1", "A")], ctx)
    assert ids(out) == [("soon", "r1")]


def test_strategy_registry():
    assert get_strategy("battery").name == "battery"
    with pytest.raises(ValueError):
        get_strategy("random")
