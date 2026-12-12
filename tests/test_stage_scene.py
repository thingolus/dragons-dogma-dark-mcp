import struct
import zlib

import pytest
from test_stage_layout import light_record, lot, target_record

from ddda_mcp.common import ToolFailure
from ddda_mcp.stage_scene import build_scene, cell_rect, scene_summary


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


def synthetic_stage(config):
    rom = config.game / "nativePC" / "rom"
    lot_bytes = lot([light_record(0), target_record(1)])
    files = {
        "stage/stage100/split/m40/n30/st100_47m35n.arc": arc(
            [("scr\\st100\\model\\m40\\st100_47m35n", 0x58A15856, b"terrain")]
        ),
        "stage/stage100/lot/m40/st100_47m35n_lot.arc": arc(
            [("scr\\st100\\etc\\st100_47m35n_e145", 0x15302EF4, lot_bytes)]
        ),
        "stage/stage100/stage100.arc": arc(
            [
                ("scr\\st100\\etc\\st100_00m00n_e06", 0x15302EF4, lot_bytes),
                ("scr\\st100\\etc\\st100", 0x1823137D, b"not-a-lot"),
            ]
        ),
    }
    for path, raw in files.items():
        target = rom / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)


def test_cell_rect_matches_measured_calibration():
    rect = cell_rect(50, 50)
    assert (rect["x0"], rect["z0"], rect["size"]) == (0.0, 0.0, 10000.0)
    rect = cell_rect(43, 54)
    assert (rect["x0"], rect["z0"]) == (40000.0, -70000.0)


def test_build_scene_collects_placements_cells_and_sources(config):
    synthetic_stage(config)
    scene = build_scene(config, 100)
    assert scene["stage"] == 100
    assert len(scene["cells"]) == 1 and scene["cells"][0]["m"] == 47
    assert {p["group"] for p in scene["placements"]} == {"light", "target_only"}
    assert {s["archive"] for s in scene["sources"]} == {
        "nativePC/rom/stage/stage100/lot/m40/st100_47m35n_lot.arc",
        "nativePC/rom/stage/stage100/stage100.arc",
    }
    lights = [p for p in scene["placements"] if p["group"] == "light"]
    assert all(p["name"] == "light_fixture" for p in lights)
    assert all(p["record"] == 0 and p["index"] == 0 for p in lights)
    cell_set = [p["set"] for p in scene["placements"] if "47m35n" in p["entry_name"]]
    assert cell_set and all(s == "e145" for s in cell_set)
    summary = scene_summary(scene)
    assert summary["placements"] == 4 and summary["failures"] == 0


def test_build_scene_refuses_unknown_stage(config):
    synthetic_stage(config)
    with pytest.raises(ToolFailure) as failure:
        build_scene(config, 712)
    assert failure.value.code == "stage_not_found"


def test_scene_lists_start_points_by_role_with_unused_records_marked(config, monkeypatch):
    import ast

    class Field:
        def __init__(self, path, value):
            self.path, self.value = path, value

    # Stand in for the XFS reader: a start-position file is the repr of its {path: value} table.
    monkeypatch.setattr(
        "ddda_mcp.game_parameters.parse",
        lambda raw: ({}, [Field(k, v) for k, v in ast.literal_eval(raw.decode()).items()]),
    )

    def start_file(points):
        table = {"$/0:mQuality": 2}
        for record, (x, y, z, angle) in enumerate(points):
            base = f"$/1:InfoList/1:mpArray/{record}"
            table |= {
                f"{base}/0:Pos/0": x,
                f"{base}/0:Pos/1": y,
                f"{base}/0:Pos/2": z,
                f"{base}/1:Ang": angle,
            }
            table[f"{base}/2:OfsPos/0/0"] = 55.0
        return repr(table).encode()

    synthetic_stage(config)
    stp = 0x671F21DA
    rom = config.game / "nativePC" / "rom"
    master = rom / "stage/stage100/stage100.arc"
    master.write_bytes(
        arc(
            [
                ("scr\\st100\\etc\\st100_00m00n_e06", 0x15302EF4, lot([light_record(0)])),
                ("scr\\st100\\etc\\st100_autosave", stp, start_file([(0.0, 0.0, 0.0, 0.0)])),
                ("scr\\st100\\etc\\st100_HG_restart", stp, start_file([(5.0, 6.0, 7.0, 1.5)])),
                # an entry-point file in a master archive is not the one the shared archive holds
                ("scr\\st100\\etc\\st100", stp, start_file([(9.0, 9.0, 9.0, 0.0)])),
            ]
        )
    )
    (rom / "game_main.arc").write_bytes(
        arc(
            [
                ("scr\\st100\\etc\\st100", stp, start_file([(1.0, 2.0, 3.0, 0.5), (4.0, 5.0, 6.0, -0.5)])),
                ("scr\\st200\\etc\\st200", stp, start_file([(8.0, 8.0, 8.0, 0.0)])),
                ("scr\\st100\\etc\\st100_autosave", stp, start_file([(7.0, 7.0, 7.0, 0.0)])),
            ]
        )
    )
    scene = build_scene(config, 100)
    points = scene["start_points"]
    assert [(p["role"], p["record"], p["position"], p["angle"], p["used"]) for p in points] == [
        ("autosave", 0, [0.0, 0.0, 0.0], 0.0, False),
        ("restart", 0, [5.0, 6.0, 7.0], 1.5, True),
        ("entry", 0, [1.0, 2.0, 3.0], 0.5, True),
        ("entry", 1, [4.0, 5.0, 6.0], -0.5, True),
    ]
    assert (
        points[2]["archive"] == "nativePC/rom/game_main.arc"
        and points[2]["entry_name"] == "scr\\st100\\etc\\st100"
    )
    assert scene_summary(scene)["start_points"] == 3
