"""Flask REST API and dashboard host."""

from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request

from .events import EventLog
from .fleet import FleetManager
from .graph import NodeKind, demo_warehouse
from .models import InvalidTransition
from .simulation import SimulationLoop
from .strategies import STRATEGIES, get_strategy

STATIC_DIR = Path(__file__).parent / "static"


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def build_demo_fleet(strategy: str = "nearest") -> FleetManager:
    fleet = FleetManager(demo_warehouse(), strategy=get_strategy(strategy))
    for robot_id, position, battery in [
        ("AMR-01", "CHG-1", 92.0),
        ("AMR-02", "W11", 64.0),
        ("AMR-03", "CHG-2", 38.0),
        ("AMR-04", "W02", 81.0),
    ]:
        fleet.add_robot(robot_id, position, battery)
    return fleet


def create_app(
    fleet: FleetManager | None = None,
    simulation: SimulationLoop | None = None,
    autostart: bool = False,
) -> Flask:
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    fleet = fleet or build_demo_fleet()
    sim = simulation or SimulationLoop(fleet, auto_missions=True)
    events = EventLog(fleet.bus)
    app.extensions["fleet"] = fleet
    app.extensions["simulation"] = sim

    def body() -> dict:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("request body must be a JSON object")
        return data

    @app.errorhandler(ApiError)
    def _api_error(err: ApiError):
        return jsonify(error=err.message), err.status

    @app.errorhandler(404)
    def _not_found(_err):
        return jsonify(error="not found"), 404

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", simulation=sim.running)

    @app.get("/api/map")
    def warehouse_map():
        return jsonify(fleet.map.to_dict())

    @app.get("/api/stations")
    def stations():
        nodes = [n.to_dict() for n in fleet.map.nodes if n.kind != NodeKind.WAYPOINT]
        return jsonify(nodes)

    @app.get("/api/robots")
    def robots():
        with fleet.lock:
            return jsonify([fleet.robot_view(r) for r in fleet.robots.values()])

    @app.get("/api/robots/<robot_id>")
    def robot(robot_id: str):
        with fleet.lock:
            r = fleet.robots.get(robot_id)
            if r is None:
                raise ApiError(f"robot {robot_id} not found", 404)
            return jsonify(fleet.robot_view(r))

    @app.post("/api/robots/<robot_id>/reset")
    def reset_robot(robot_id: str):
        if robot_id not in fleet.robots:
            raise ApiError(f"robot {robot_id} not found", 404)
        try:
            r = fleet.reset_robot(robot_id)
        except InvalidTransition as exc:
            raise ApiError(str(exc), 409) from exc
        return jsonify(fleet.robot_view(r))

    @app.get("/api/missions")
    def missions():
        status = request.args.get("status")
        with fleet.lock:
            items = [m.to_dict() for m in fleet.missions.values()]
        if status:
            items = [m for m in items if m["status"] == status.upper()]
        return jsonify(sorted(items, key=lambda m: m["created_at"], reverse=True))

    @app.post("/api/missions")
    def create_mission():
        data = body()
        pickup, dropoff = data.get("pickup"), data.get("dropoff")
        if not pickup or not dropoff:
            raise ApiError("'pickup' and 'dropoff' are required")
        try:
            priority = int(data.get("priority", 1))
            deadline = data.get("deadline")
            deadline = float(deadline) if deadline is not None else None
        except (TypeError, ValueError) as exc:
            raise ApiError("'priority' must be int and 'deadline' a number") from exc
        if "deadline_in" in data:
            deadline = fleet.clock() + float(data["deadline_in"])
        try:
            m = fleet.create_mission(pickup, dropoff, priority, deadline)
        except KeyError as exc:
            raise ApiError(str(exc.args[0]), 404) from exc
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        return jsonify(m.to_dict()), 201

    @app.get("/api/missions/<mission_id>")
    def mission(mission_id: str):
        m = fleet.missions.get(mission_id)
        if m is None:
            raise ApiError(f"mission {mission_id} not found", 404)
        return jsonify(m.to_dict())

    @app.route("/api/missions/<mission_id>", methods=["DELETE"])
    @app.post("/api/missions/<mission_id>/cancel")
    def cancel_mission(mission_id: str):
        if mission_id not in fleet.missions:
            raise ApiError(f"mission {mission_id} not found", 404)
        try:
            m = fleet.cancel_mission(mission_id)
        except InvalidTransition as exc:
            raise ApiError(str(exc), 409) from exc
        return jsonify(m.to_dict())

    @app.get("/api/kpis")
    def kpis():
        return jsonify(fleet.kpis())

    @app.get("/api/events")
    def recent_events():
        limit = min(request.args.get("limit", 50, type=int), 500)
        return jsonify([e.to_dict() for e in events.recent(limit)])

    @app.get("/api/strategy")
    def strategy():
        return jsonify(active=fleet.strategy.name, available=sorted(STRATEGIES))

    @app.put("/api/strategy")
    def set_strategy():
        name = body().get("name", "")
        try:
            fleet.set_strategy(get_strategy(name))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        return jsonify(active=fleet.strategy.name, available=sorted(STRATEGIES))

    @app.get("/api/simulation")
    def simulation_status():
        return jsonify(sim.status())

    @app.post("/api/simulation/<action>")
    def simulation_control(action: str):
        if action == "start":
            sim.start()
        elif action == "stop":
            sim.stop()
        elif action == "step":
            sim.step()
        else:
            raise ApiError(f"unknown action '{action}'", 404)
        return jsonify(sim.status())

    if autostart:
        sim.start()
    return app
