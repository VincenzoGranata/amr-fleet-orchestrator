import pytest

from amr_fleet.graph import NodeKind, NoPathError, WarehouseMap, demo_warehouse


@pytest.fixture
def line_map():
    m = WarehouseMap()
    for i, n in enumerate("ABCD"):
        m.add_node(n, i * 10, 0)
    m.add_edge("A", "B", 1)
    m.add_edge("B", "C", 1)
    m.add_edge("C", "D", 1)
    m.add_edge("A", "D", 10)
    return m


def test_shortest_path_prefers_cheaper_route(line_map):
    path, cost = line_map.shortest_path("A", "D")
    assert path == ["A", "B", "C", "D"]
    assert cost == 3


def test_path_to_self(line_map):
    assert line_map.shortest_path("B", "B") == (["B"], 0.0)


def test_no_path_raises():
    m = WarehouseMap()
    m.add_node("A", 0, 0)
    m.add_node("B", 1, 1)
    with pytest.raises(NoPathError):
        m.shortest_path("A", "B")


def test_unknown_node_raises(line_map):
    with pytest.raises(KeyError):
        line_map.shortest_path("A", "Z")


def test_default_edge_cost_is_euclidean():
    m = WarehouseMap()
    m.add_node("A", 0, 0)
    m.add_node("B", 3, 4)
    m.add_edge("A", "B")
    assert m.path_cost("A", "B") == pytest.approx(5.0)


def test_negative_cost_rejected(line_map):
    with pytest.raises(ValueError):
        line_map.add_edge("A", "C", -1)


def test_demo_warehouse_is_connected():
    m = demo_warehouse()
    ids = [n.id for n in m.nodes]
    for target in ids:
        m.shortest_path("RECEIVING", target)
    assert len(m.nodes_of_kind(NodeKind.CHARGER)) == 2


def test_nearest_charger():
    m = demo_warehouse()
    charger, _ = m.nearest_of_kind("PACKING", NodeKind.CHARGER)
    assert charger == "CHG-1"
