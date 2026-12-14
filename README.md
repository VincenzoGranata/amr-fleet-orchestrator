# AMR Fleet Orchestrator

[![CI](https://github.com/VincenzoGranata/amr-fleet-orchestrator/actions/workflows/ci.yml/badge.svg)](https://github.com/VincenzoGranata/amr-fleet-orchestrator/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![Flask](https://img.shields.io/badge/flask-3.x-lightgrey)
[![Ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A lightweight fleet manager for **Autonomous Mobile Robots** in intralogistics.
It models the warehouse as a graph, schedules transport missions across a
heterogeneous fleet with pluggable assignment strategies, sends robots to charge
automatically and exposes everything through a REST API and a live web dashboard.

The project ships with a kinematic simulator so it runs out of the box, while
the driver layer is designed to plug in real robots through their vendor API.

![dashboard](docs/dashboard.png)

## Features

- **Warehouse topology** as a weighted graph of waypoints, stations and chargers,
  with Dijkstra shortest paths.
- **Robot state machine** (`IDLE`, `ASSIGNED`, `MOVING`, `DOCKING`, `CHARGING`, `ERROR`)
  with enforced transitions and battery tracking.
- **Missions** with pickup, dropoff, priority, deadline and a full status lifecycle.
- **Interchangeable scheduling strategies** (Strategy pattern): nearest idle robot,
  battery aware, priority / earliest deadline first. Switchable at runtime.
- **Automatic charging** below a configurable battery threshold.
- **Driver abstraction** (Adapter pattern): simulated driver included, REST adapter
  template for real robots.
- **Event bus** (Observer pattern) with an in-memory event log.
- **Background simulation loop** with optional random mission generation.
- **REST API** for robots, missions, stations, KPIs, events and simulation control.
- **Dashboard** in plain HTML/CSS/JS: SVG map with live robot positions and planned
  paths, mission queue, KPIs and event stream.

## Architecture

```mermaid
flowchart LR
    subgraph Client
        UI[Web dashboard<br/>vanilla JS]
        EXT[External systems<br/>WMS / MES]
    end

    subgraph Server[Flask application]
        API[REST API]
        SIM[SimulationLoop<br/>background thread]
        FM[FleetManager]
        STR{{AssignmentStrategy}}
        MAP[(WarehouseMap<br/>Dijkstra)]
        BUS((EventBus))
        LOG[EventLog]
    end

    subgraph Robots
        SD[SimulatedDriver]
        RD[RestRobotDriver]
        HW[Physical AMR]
    end

    UI -- polling --> API
    EXT --> API
    API --> FM
    SIM -- tick --> FM
    FM --> STR
    FM --> MAP
    FM -- publish --> BUS
    BUS --> LOG
    LOG --> API
    FM --> SD
    FM --> RD
    RD -. HTTP .-> HW
```

More detail, including the full UML class diagram, is in [docs/architecture.md](docs/architecture.md).

### Robot state machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> ASSIGNED : mission assigned
    IDLE --> DOCKING : battery low
    ASSIGNED --> MOVING : path sent
    ASSIGNED --> IDLE : cancelled
    MOVING --> IDLE : delivered / cancelled
    MOVING --> DOCKING
    DOCKING --> CHARGING : at charger
    CHARGING --> IDLE : charged
    MOVING --> ERROR : fault
    ERROR --> IDLE : reset
```

`ERROR` is reachable from every state; leaving it requires an explicit reset.

## Quickstart

```bash
git clone https://github.com/VincenzoGranata/amr-fleet-orchestrator.git
cd amr-fleet-orchestrator
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

amr-fleet --strategy battery          # or: python -m amr_fleet
```

Open <http://127.0.0.1:5000>. A demo warehouse with four robots is loaded and
random missions are generated; dispatch your own from the dashboard or the API.

| Option | Default | Description |
|---|---|---|
| `--host` / `--port` | `127.0.0.1` / `5000` | Bind address |
| `--strategy` | `nearest` | `nearest`, `battery` or `priority` |
| `--tick` | `0.5` | Simulation tick in seconds |
| `--no-auto-missions` | off | Disable random mission generation |

### Docker

```bash
docker build -t amr-fleet-orchestrator .
docker run --rm -p 5000:5000 amr-fleet-orchestrator
```

## REST API

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Liveness and simulation state |
| `GET` | `/api/map` | Nodes and edges of the warehouse graph |
| `GET` | `/api/stations` | Stations and chargers |
| `GET` | `/api/robots` | All robots with state, battery, position and path |
| `GET` | `/api/robots/{id}` | Single robot |
| `POST` | `/api/robots/{id}/reset` | Clear an `ERROR` state |
| `GET` | `/api/missions?status=` | Missions, optionally filtered by status |
| `POST` | `/api/missions` | Create a mission |
| `GET` | `/api/missions/{id}` | Single mission |
| `POST` / `DELETE` | `/api/missions/{id}/cancel` / `/api/missions/{id}` | Cancel a mission |
| `GET` | `/api/kpis` | Throughput, average mission time, utilization, ... |
| `GET` | `/api/events?limit=` | Most recent events, newest first |
| `GET` / `PUT` | `/api/strategy` | Read or switch the assignment strategy |
| `GET` | `/api/simulation` | Simulation loop status |
| `POST` | `/api/simulation/{start,stop,step}` | Control the simulation loop |

Create a mission:

```bash
curl -X POST http://127.0.0.1:5000/api/missions \
  -H "Content-Type: application/json" \
  -d '{"pickup": "RECEIVING", "dropoff": "SHIPPING", "priority": 3, "deadline_in": 60}'
```

`deadline` accepts an absolute epoch timestamp, `deadline_in` a number of seconds from now.
Errors are returned as `{"error": "..."}` with `400`, `404` or `409` status codes.

## Assignment strategies

Strategies receive the pending missions, the idle robots and a planning context
(graph costs, energy model) and return mission/robot pairs. Each robot is used at
most once per tick.

| Strategy | Mission order | Robot selection |
|---|---|---|
| `nearest` | FIFO by creation time | Lowest Dijkstra path cost from robot to pickup |
| `battery` | FIFO by creation time | Excludes robots that would not finish the mission and still reach a charger with the reserve margin; scores `path cost + w * (100 - battery)` |
| `priority` | Highest priority, then earliest deadline (EDF), then age | Lowest path cost to pickup |

Adding a strategy means subclassing `AssignmentStrategy`, implementing `assign()`
and registering it in `STRATEGIES`.

### Charging policy

After each tick, idle robots with `battery < charge_threshold` (default 25%) are
sent to the nearest charger (`DOCKING`), charge (`CHARGING`) until `charge_target`
(default 95%) and then return to `IDLE`. Robots below the threshold are never
offered to the strategies.

## KPIs

| KPI | Definition |
|---|---|
| `throughput_per_hour` | Completed missions per hour since start |
| `avg_mission_time_s` | Mean time from dispatch to delivery |
| `fleet_utilization` | Share of robot ticks spent `ASSIGNED` or `MOVING` |
| `missions_late` | Completed after their deadline |

## Testing

```bash
pytest                          # full suite
pytest --cov=amr_fleet          # with coverage
ruff check . && ruff format --check .
```

The suite covers pathfinding, state machine transitions, each strategy, the
simulated driver, the event bus, end-to-end mission execution and every API
endpoint through the Flask test client. Time is injected through a fake clock so
tests are deterministic.

## Project layout

```
src/amr_fleet/
  graph.py        warehouse graph and Dijkstra
  models.py       Robot, Mission and their state machines
  strategies.py   assignment strategies
  drivers.py      RobotDriver adapter, simulator, REST template
  events.py       EventBus and EventLog
  fleet.py        FleetManager (scheduler core)
  simulation.py   background loop and mission generator
  api.py          Flask application factory
  static/         dashboard
tests/            pytest suite
docs/             architecture and diagrams
```

## Roadmap

- [ ] Traffic management: node/edge reservations to avoid deadlocks at intersections
- [ ] Multi-stop missions and mission chaining
- [ ] Persistent storage (SQLite / PostgreSQL) for missions and history
- [ ] MQTT bridge for events and VDA 5050 style robot communication
- [ ] Map import from YAML / JSON and a map editor in the dashboard
- [ ] Server-sent events instead of polling
- [ ] Prometheus metrics endpoint
- [ ] Authentication for the write endpoints

## License

Released under the [MIT License](LICENSE).
