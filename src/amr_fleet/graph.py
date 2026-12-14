"""Warehouse topology modelled as a weighted undirected graph."""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from enum import StrEnum


class NodeKind(StrEnum):
    WAYPOINT = "waypoint"
    STATION = "station"
    CHARGER = "charger"


@dataclass(frozen=True)
class Node:
    id: str
    x: float
    y: float
    kind: NodeKind = NodeKind.WAYPOINT

    def to_dict(self) -> dict:
        return {"id": self.id, "x": self.x, "y": self.y, "kind": self.kind.value}


class NoPathError(Exception):
    """Raised when two nodes are not connected."""


class WarehouseMap:
    def __init__(self) -> None:
        self._nodes: dict[str, Node] = {}
        self._adj: dict[str, dict[str, float]] = {}

    def add_node(
        self, node_id: str, x: float, y: float, kind: NodeKind = NodeKind.WAYPOINT
    ) -> Node:
        node = Node(node_id, x, y, kind)
        self._nodes[node_id] = node
        self._adj.setdefault(node_id, {})
        return node

    def add_edge(self, a: str, b: str, cost: float | None = None) -> None:
        if a not in self._nodes or b not in self._nodes:
            raise KeyError(f"unknown node in edge {a}-{b}")
        if cost is None:
            na, nb = self._nodes[a], self._nodes[b]
            cost = ((na.x - nb.x) ** 2 + (na.y - nb.y) ** 2) ** 0.5
        if cost < 0:
            raise ValueError("edge cost must be non-negative")
        self._adj[a][b] = cost
        self._adj[b][a] = cost

    def node(self, node_id: str) -> Node:
        return self._nodes[node_id]

    def __contains__(self, node_id: object) -> bool:
        return node_id in self._nodes

    @property
    def nodes(self) -> list[Node]:
        return list(self._nodes.values())

    def nodes_of_kind(self, kind: NodeKind) -> list[Node]:
        return [n for n in self._nodes.values() if n.kind == kind]

    def edges(self) -> list[tuple[str, str, float]]:
        seen: set[tuple[str, str]] = set()
        out = []
        for a, nbrs in self._adj.items():
            for b, c in nbrs.items():
                key = (min(a, b), max(a, b))
                if key not in seen:
                    seen.add(key)
                    out.append((key[0], key[1], c))
        return out

    def shortest_path(self, start: str, goal: str) -> tuple[list[str], float]:
        """Dijkstra's algorithm. Returns (path including endpoints, total cost)."""
        if start not in self._nodes or goal not in self._nodes:
            raise KeyError(f"unknown node: {start if start not in self._nodes else goal}")
        dist = {start: 0.0}
        prev: dict[str, str] = {}
        heap = [(0.0, start)]
        visited: set[str] = set()
        while heap:
            d, u = heapq.heappop(heap)
            if u in visited:
                continue
            if u == goal:
                break
            visited.add(u)
            for v, w in self._adj[u].items():
                nd = d + w
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(heap, (nd, v))
        if goal not in dist:
            raise NoPathError(f"no path from {start} to {goal}")
        path = [goal]
        while path[-1] != start:
            path.append(prev[path[-1]])
        return path[::-1], dist[goal]

    def path_cost(self, start: str, goal: str) -> float:
        return self.shortest_path(start, goal)[1]

    def nearest_of_kind(self, start: str, kind: NodeKind) -> tuple[str, float] | None:
        best: tuple[str, float] | None = None
        for node in self.nodes_of_kind(kind):
            try:
                cost = self.path_cost(start, node.id)
            except NoPathError:
                continue
            if best is None or cost < best[1]:
                best = (node.id, cost)
        return best

    def to_dict(self) -> dict:
        return {
            "nodes": [n.to_dict() for n in self._nodes.values()],
            "edges": [{"a": a, "b": b, "cost": round(c, 2)} for a, b, c in self.edges()],
        }


def demo_warehouse() -> WarehouseMap:
    """A small warehouse: a 4x3 aisle grid with stations along the edges and two chargers."""
    m = WarehouseMap()
    for row in range(3):
        for col in range(4):
            m.add_node(f"W{row}{col}", 100 + col * 150, 80 + row * 120)
    for row in range(3):
        for col in range(4):
            if col < 3:
                m.add_edge(f"W{row}{col}", f"W{row}{col + 1}")
            if row < 2:
                m.add_edge(f"W{row}{col}", f"W{row + 1}{col}")
    stations = {
        "RECEIVING": (100, 20, "W00"),
        "RACK-A": (400, 20, "W02"),
        "RACK-B": (720, 200, "W13"),
        "PACKING": (250, 380, "W21"),
        "SHIPPING": (550, 380, "W23"),
    }
    for sid, (x, y, link) in stations.items():
        m.add_node(sid, x, y, NodeKind.STATION)
        m.add_edge(sid, link)
    m.add_node("CHG-1", 30, 320, NodeKind.CHARGER)
    m.add_edge("CHG-1", "W20")
    m.add_node("CHG-2", 720, 80, NodeKind.CHARGER)
    m.add_edge("CHG-2", "W03")
    return m
