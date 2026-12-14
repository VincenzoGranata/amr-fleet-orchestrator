import pytest

from amr_fleet.api import create_app
from amr_fleet.fleet import FleetManager
from amr_fleet.simulation import SimulationLoop


@pytest.fixture
def client(corridor, clock):
    fleet = FleetManager(corridor, clock=clock)
    fleet.add_robot("R1", "A")
    fleet.add_robot("R2", "D", battery=80)
    app = create_app(fleet, SimulationLoop(fleet, interval=0.01))
    app.testing = True
    with app.test_client() as c:
        yield c


def test_health_and_map(client):
    assert client.get("/api/health").get_json()["status"] == "ok"
    data = client.get("/api/map").get_json()
    assert len(data["nodes"]) == 5 and len(data["edges"]) == 4
    kinds = {s["kind"] for s in client.get("/api/stations").get_json()}
    assert kinds == {"station", "charger"}


def test_robots_endpoints(client):
    robots = client.get("/api/robots").get_json()
    assert {r["id"] for r in robots} == {"R1", "R2"}
    assert client.get("/api/robots/R2").get_json()["battery"] == 80
    assert client.get("/api/robots/NOPE").status_code == 404


def test_create_and_complete_mission(client):
    res = client.post("/api/missions", json={"pickup": "B", "dropoff": "C", "priority": 2})
    assert res.status_code == 201
    mid = res.get_json()["id"]
    for _ in range(20):
        client.post("/api/simulation/step")
    assert client.get(f"/api/missions/{mid}").get_json()["status"] == "COMPLETED"
    assert client.get("/api/missions?status=completed").get_json()[0]["id"] == mid
    kpis = client.get("/api/kpis").get_json()
    assert kpis["missions_completed"] == 1
    events = client.get("/api/events?limit=5").get_json()
    assert len(events) == 5


@pytest.mark.parametrize(
    "payload,status",
    [
        ({"pickup": "A"}, 400),
        ({"pickup": "A", "dropoff": "A"}, 400),
        ({"pickup": "A", "dropoff": "ZZ"}, 404),
        ({"pickup": "A", "dropoff": "B", "priority": "high"}, 400),
    ],
)
def test_create_mission_validation(client, payload, status):
    assert client.post("/api/missions", json=payload).status_code == status


def test_non_json_body_rejected(client):
    assert client.post("/api/missions", data="x", content_type="text/plain").status_code == 400


def test_cancel_mission(client):
    mid = client.post("/api/missions", json={"pickup": "B", "dropoff": "C"}).get_json()["id"]
    res = client.post(f"/api/missions/{mid}/cancel")
    assert res.get_json()["status"] == "CANCELLED"
    assert client.delete(f"/api/missions/{mid}").status_code == 409
    assert client.delete("/api/missions/NOPE").status_code == 404


def test_strategy_switch(client):
    assert client.get("/api/strategy").get_json()["active"] == "nearest"
    res = client.put("/api/strategy", json={"name": "priority"})
    assert res.get_json()["active"] == "priority"
    assert client.put("/api/strategy", json={"name": "bogus"}).status_code == 400


def test_simulation_start_stop(client):
    assert client.post("/api/simulation/start").get_json()["running"] is True
    assert client.post("/api/simulation/stop").get_json()["running"] is False
    assert client.post("/api/simulation/explode").status_code == 404


def test_reset_robot_conflict(client):
    assert client.post("/api/robots/R1/reset").status_code == 200  # IDLE -> IDLE is a no-op


def test_dashboard_is_served(client):
    res = client.get("/")
    assert res.status_code == 200 and b"AMR Fleet Orchestrator" in res.data
    assert client.get("/static/app.js").status_code == 200
