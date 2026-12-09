import struct
import zlib

import pytest
from test_stage_scene import synthetic_stage

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.game_parameters import GameParameters, parse
from ddda_mcp.stage_edit import build_move_candidate
from ddda_mcp.stage_scene import build_scene

LOT_ARCHIVE = "nativePC/rom/stage/stage100/lot/m40/st100_47m35n_lot.arc"


def entry_payload(raw, index):
    name, kind, packed, flags, offset = struct.unpack_from("<64sIIII", raw, 8 + index * 80)
    return zlib.decompress(raw[offset : offset + packed])


def test_moves_build_private_archive_and_leave_game_untouched(development):
    synthetic_stage(development)
    assets = Assets(development, Artifacts(development))
    original = (development.game / LOT_ARCHIVE).read_bytes()
    scene = build_scene(development, 100)
    light = next(p for p in scene["placements"] if p["archive"] == LOT_ARCHIVE and p["group"] == "light")
    result = build_move_candidate(
        assets,
        GameParameters(assets),
        [
            {
                "archive": light["archive"],
                "entry": light["entry"],
                "record": light["record"],
                "expected": light["position"],
                "position": [125.0, light["position"][1], -40.5],
            }
        ],
    )
    assert result["native_acceptance"] == "unverified"
    (archive,) = result["archives"]
    assert archive["target"] == LOT_ARCHIVE and archive["entries"][0]["field_edits"] == 2
    _, repacked = assets.read(archive["repacked_archive_id"], "asset_archive")
    values = {f.path: f.value for f in parse(entry_payload(repacked, light["entry"]))[1]}
    assert (values["$/0/mPosition/0"], values["$/0/mPosition/2"]) == (125.0, -40.5)
    assert (development.game / LOT_ARCHIVE).read_bytes() == original


def test_stale_expected_values_and_bad_moves_are_refused(development):
    synthetic_stage(development)
    assets = Assets(development, Artifacts(development))
    parameters = GameParameters(assets)
    move = {"archive": LOT_ARCHIVE, "entry": 0, "record": 0, "expected": [9.0, 9.0, 9.0], "position": [1.0, 2.0, 3.0]}
    with pytest.raises(ToolFailure) as failure:
        build_move_candidate(assets, parameters, [move])
    assert failure.value.code == "parameter_conflict"
    with pytest.raises(ToolFailure):
        build_move_candidate(assets, parameters, [])
    with pytest.raises(ToolFailure):
        build_move_candidate(assets, parameters, [{"archive": LOT_ARCHIVE, "entry": 0}])
    same = {**move, "expected": [0.0, 0.0, 0.0], "position": [0.0, 0.0, 0.0]}
    with pytest.raises(ToolFailure):
        build_move_candidate(assets, parameters, [same])
    with pytest.raises(ToolFailure):
        build_move_candidate(assets, parameters, [same, same])
