import time

from amr_fleet.api import build_demo_fleet
from amr_fleet.simulation import SimulationLoop


def test_auto_missions_are_generated_and_served():
    fleet = build_demo_fleet()
    sim = SimulationLoop(fleet, auto_missions=True, mission_rate=1.0, seed=7)
    for _ in range(120):
        sim.step()
    k = fleet.kpis()
    assert k["missions_total"] == 120
    assert k["missions_completed"] > 0


def test_background_thread_ticks():
    fleet = build_demo_fleet()
    sim = SimulationLoop(fleet, interval=0.01)
    sim.start()
    time.sleep(0.15)
    sim.stop()
    assert not sim.running
    assert fleet.tick_count > 0
