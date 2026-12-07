from pathlib import Path

import pytest

from rca.connectors.opcua import NodeMap

ROOT = Path(__file__).resolve().parents[2]


def write_map(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "nodes.yaml"
    path.write_text(body, encoding="utf-8")
    return path


def test_node_map_loads():
    m = NodeMap.load(ROOT / "config" / "opcua-nodes.sim.yaml")

    temperature = m.by_id("ns=2;i=3")
    assert temperature.tag == "temperature"
    assert temperature.unit == "degC"
    assert temperature.asset_path == "sim/plant/1/M"
    assert m.by_id("ns=2;i=19").unit is None
    assert m.node_ids == [f"ns=2;i={i}" for i in (3, 4, 5, 10, 19, 21)]


def test_node_map_unknown_id_raises():
    m = NodeMap.load(ROOT / "config" / "opcua-nodes.sim.yaml")
    with pytest.raises(ValueError, match="ns=2;i=99"):
        m.by_id("ns=2;i=99")


def test_node_map_rejects_duplicates(tmp_path):
    path = write_map(
        tmp_path,
        "nodes:\n"
        "  - {node_id: 'ns=2;i=3', asset_path: a, tag: t1}\n"
        "  - {node_id: 'ns=2;i=3', asset_path: a, tag: t2}\n",
    )
    with pytest.raises(ValueError, match="duplicate"):
        NodeMap.load(path)


def test_node_map_rejects_duplicate_tag_in_asset(tmp_path):
    path = write_map(
        tmp_path,
        "nodes:\n"
        "  - {node_id: 'ns=2;i=3', asset_path: a, tag: t}\n"
        "  - {node_id: 'ns=2;i=4', asset_path: a, tag: t}\n",
    )
    with pytest.raises(ValueError, match="duplicate"):
        NodeMap.load(path)


@pytest.mark.parametrize(
    "body",
    [
        "nodes: []\n",
        "other: 1\n",
        "nodes:\n  - {node_id: garbage, asset_path: a, tag: t}\n",
        "nodes:\n  - {asset_path: a, tag: t}\n",
        "nodes:\n  - {node_id: 'ns=2;i=3', tag: t}\n",
        "nodes:\n  - {node_id: 'ns=2;i=3', asset_path: a}\n",
    ],
)
def test_node_map_rejects_bad_files(tmp_path, body):
    with pytest.raises(ValueError):
        NodeMap.load(write_map(tmp_path, body))


def test_node_map_normalises_node_ids(tmp_path):
    path = write_map(tmp_path, "nodes:\n  - {node_id: 'ns=0;i=2259', asset_path: a, tag: t}\n")
    assert NodeMap.load(path).by_id("i=2259").tag == "t"
