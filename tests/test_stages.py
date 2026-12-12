import asyncio
import struct
import zlib

import pytest

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.stages import STAGE_FORMATS, StageGraphs, classify, format_registry


def arc(entries):
    rows, payload = [], b""
    for name, kind, value in entries:
        packed = zlib.compress(value)
        rows.append(
            struct.pack(
                "<64sIIII", name.encode(), kind, len(packed), len(value), 8 + 80 * len(entries) + len(payload)
            )
        )
        payload += packed
    return b"ARC\0\x07\0" + struct.pack("<H", len(entries)) + b"".join(rows) + payload


def synthetic_game(development):
    rom = development.game / "nativePC" / "rom"
    files = {
        "stage/stage700/stage700.arc": arc(
            [
                ("scr\\st700\\etc\\st700_e00", 0x15302EF4, b"lot-bytes"),
                ("scr\\st700\\model\\st700", 0x58A15856, b"mod-bytes"),
                ("scr\\st700\\model\\st700", 0x2749C8A8, b"mrl-bytes"),
            ]
        ),
        "stage/stage700/stage700_nav.arc": arc([("scr\\st700\\etc\\st700_nav", 0x4EF19843, b"nav")]),
        "stage/stage700/stage700_om.arc": arc([("scr\\st700\\om\\om00", 0x58A15856, b"om-mod")]),
        "stage/stage100/split/m40/n30/st100_47m35n.arc": arc(
            [
                ("scr\\st100\\collision\\m40\\marge\\st100h_47m35n_mrg00", 0x51FC779F, b"sbc"),
                ("scr\\st100\\model\\m40\\st100_47m35n", 0x58A15856, b"terrain"),
            ]
        ),
        "stage/stage100/lot/m40/st100_47m35n_lot.arc": arc(
            [("scr\\st100\\etc\\st100_47m35n_e145", 0x15302EF4, b"cell-lot")]
        ),
        "dl1/stage/stage443/stage443_set.arc": arc([("scr\\st443\\etc\\set", 0x15302EF4, b"set")]),
        "map/st100/map100_0001_ID.arc": arc(
            [("id\\p_map\\map_pic\\map100\\map100_0001_ID", 0x241F5DEB, b"t")]
        ),
        "quest/f00/q0001.arc": arc([("quest\\q0001_b00", 0x66B45610, b"fsm")]),
        "quest/f00/q0003_st002.arc": arc([("quest\\q0003_st002", 0x66B45610, b"fsm2")]),
    }
    for path, raw in files.items():
        target = rom / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return rom


@pytest.fixture
def graphs(development):
    synthetic_game(development)
    return StageGraphs(Assets(development, Artifacts(development)))


def test_classify_recognizes_stage_layers_and_cells():
    assert classify("rom/stage/stage700/stage700_nav.arc")["layer"] == "nav"
    master = classify("rom/stage/stage200/stage210.arc")
    assert (master["stage"], master["layer"]) == (210, "master")
    cell = classify("rom/stage/stage100/split/m40/n30/st100_47m35n.arc")
    assert (cell["layer"], cell["cell_m"], cell["cell_n"]) == ("split", 47, 35)
    lot = classify("rom/stage/stage100/lot/m40/st100_47m35n_lot.arc")
    assert (lot["layer"], lot["stage"]) == ("lot", 100)
    dl1 = classify("rom/dl1/stage/stage443/stage443_set.arc")
    assert (dl1["domain"], dl1["layer"]) == ("dl1", "set")
    quest = classify("rom/quest/f00/q0003_st002.arc")
    assert (quest["quest"], quest["stage"], quest["layer"]) == ("0003", 2, "quest_stage")
    assert classify("rom/eq/weapon.arc") is None
    assert classify("rom/stage/notastage/x.arc") is None


def test_build_and_inspect_stage_graph(graphs):
    built = asyncio.run(graphs.build())
    assert built["summary"]["archives"] == 9
    assert built["summary"]["failed_archives"] == 0
    graph_id = built["artifact_id"]

    summary = graphs.summary(graph_id)
    assert {d["domain"] for d in summary["domains"]} == {"stage", "dl1", "map", "quest"}
    st700 = next(s for s in summary["stages"] if s["stage"] == 700)
    assert st700["nav_archives"] == 1 and st700["om_archives"] == 1

    inspected = graphs.inspect(graph_id, 700)
    layers = {(row["layer"]): row for row in inspected["layers"]}
    assert set(layers) == {"master", "nav", "om"}
    types = {row["type_hash"]: row for row in inspected["entry_types"]}
    assert types["4ef19843"]["format"]["class_name"] == "rNavigationMesh"
    assert types["15302ef4"]["format"]["write_path"] == "reviewed_fields_editable"

    cells = graphs.cells(graph_id, 100, "split")
    assert cells["total"] == 1
    assert (cells["cells"][0]["cell_m"], cells["cells"][0]["cell_n"]) == (47, 35)

    archives = graphs.archives(graph_id, 100, "lot")
    assert archives["total"] == 1
    assert archives["archives"][0]["path"].endswith("st100_47m35n_lot.arc")


def test_graph_requires_development_profile(config):
    graphs = StageGraphs(Assets(config, Artifacts(config)))
    (config.game / "nativePC" / "rom").mkdir(parents=True)
    with pytest.raises(ToolFailure) as failure:
        asyncio.run(graphs.build())
    assert failure.value.code == "profile_disabled"


def test_inspect_unknown_stage_refuses(graphs):
    graph_id = asyncio.run(graphs.build())["artifact_id"]
    with pytest.raises(ToolFailure) as failure:
        graphs.inspect(graph_id, 999)
    assert failure.value.code == "stage_not_found"


def test_graph_rejects_wrong_artifact_kind(graphs):
    blob = graphs.assets.blob(b"payload")
    with pytest.raises(ToolFailure) as failure:
        graphs.summary(blob["artifact_id"])
    assert failure.value.code == "graph_invalid"


def test_format_registry_is_unique_and_filterable():
    hashes = [f["type_hash"] for f in STAGE_FORMATS]
    assert len(hashes) == len(set(hashes))
    result = format_registry("collision")
    assert {row["extension"] for row in result["formats"]} >= {"sbc", "ocl"}
    assert all(row["name_source"] in {"gibbed_config", "observed"} for row in result["formats"])
    assert format_registry("")["total"] == len(STAGE_FORMATS)
