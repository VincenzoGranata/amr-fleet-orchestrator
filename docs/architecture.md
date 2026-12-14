# Architecture

## Class diagram

```mermaid
classDiagram
    direction LR

    class FleetManager {
        +WarehouseMap map
        +AssignmentStrategy strategy
        +EventBus bus
        +dict robots
        +dict missions
        +float charge_threshold
        +add_robot(id, position, battery, driver)
        +create_mission(pickup, dropoff, priority, deadline) Mission
        +cancel_mission(id) Mission
        +set_strategy(strategy)
        +tick()
        +kpis() dict
    }

    class WarehouseMap {
        +add_node(id, x, y, kind)
        +add_edge(a, b, cost)
        +shortest_path(start, goal) (list, float)
        +nearest_of_kind(start, kind)
    }
    class Node {
        +str id
        +float x
        +float y
        +NodeKind kind
    }

    class Robot {
        +str id
        +str position
        +float battery
        +RobotState state
        +str mission_id
        +transition(state)
    }
    class Mission {
        +str id
        +str pickup
        +str dropoff
        +int priority
        +float deadline
        +MissionStatus status
        +transition(status)
    }

    class AssignmentStrategy {
        <<abstract>>
        +assign(pending, idle, ctx) list
    }
    class NearestIdleStrategy
    class BatteryAwareStrategy
    class PriorityDeadlineStrategy
    class PlanningContext {
        +cost(src, dst) float
        +mission_energy(robot, mission) float
    }

    class RobotDriver {
        <<abstract>>
        +send_path(robot, path)
        +step(robot) DriverStatus
        +charge(robot) DriverStatus
        +cancel(robot)
    }
    class SimulatedDriver
    class RestRobotDriver

    class EventBus {
        +subscribe(type, handler)
        +publish(type, payload) Event
    }
    class EventLog {
        +recent(limit) list
    }
    class SimulationLoop {
        +start()
        +stop()
        +step()
    }

    FleetManager --> WarehouseMap
    FleetManager --> AssignmentStrategy
    FleetManager --> EventBus
    FleetManager "1" o-- "*" Robot
    FleetManager "1" o-- "*" Mission
    FleetManager --> RobotDriver : per robot
    WarehouseMap "1" *-- "*" Node
    AssignmentStrategy <|-- NearestIdleStrategy
    AssignmentStrategy <|-- BatteryAwareStrategy
    AssignmentStrategy <|-- PriorityDeadlineStrategy
    AssignmentStrategy ..> PlanningContext
    RobotDriver <|-- SimulatedDriver
    RobotDriver <|-- RestRobotDriver
    EventLog ..> EventBus : subscribes *
    SimulationLoop --> FleetManager : tick()
```

## Robot state machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> ASSIGNED : strategy assigns mission
    IDLE --> DOCKING : battery < threshold
    ASSIGNED --> MOVING : path to pickup sent
    ASSIGNED --> IDLE : mission cancelled
    MOVING --> IDLE : dropoff reached / cancelled
    MOVING --> DOCKING
    DOCKING --> CHARGING : charger reached
    CHARGING --> IDLE : battery >= target
    IDLE --> ERROR
    ASSIGNED --> ERROR
    MOVING --> ERROR : fault (e.g. battery depleted)
    DOCKING --> ERROR
    CHARGING --> ERROR
    ERROR --> IDLE : operator reset
```

## Mission lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> ASSIGNED
    ASSIGNED --> TO_PICKUP
    TO_PICKUP --> TO_DROPOFF : pickup reached
    TO_DROPOFF --> COMPLETED : dropoff reached
    PENDING --> CANCELLED
    ASSIGNED --> CANCELLED
    TO_PICKUP --> CANCELLED
    TO_DROPOFF --> CANCELLED
    ASSIGNED --> FAILED
    TO_PICKUP --> FAILED
    TO_DROPOFF --> FAILED
    COMPLETED --> [*]
    CANCELLED --> [*]
    FAILED --> [*]
```

## Tick sequence

Every call to `FleetManager.tick()` runs, under a single re-entrant lock:

1. **Advance** each robot through its driver according to its current state
   (send paths, step motion, handle arrivals, charge).
2. **Dispatch chargers**: idle robots below `charge_threshold` are routed to the
   nearest charger node.
3. **Assign**: the active strategy matches pending missions with idle robots.

Each state change is published on the `EventBus`; the `EventLog` and any
other observer (metrics exporters, MQTT bridges, ...) subscribe to it without
the scheduler knowing about them.

## Integrating a real robot

Implement `RobotDriver` for the target platform (see `RestRobotDriver` for the
expected mapping) and pass an instance to `FleetManager.add_robot(..., driver=...)`.
Simulated and real robots can coexist in the same fleet.
