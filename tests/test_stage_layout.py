import struct

import pytest

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.encounters import COMMON, SCHEMAS
from ddda_mcp.game_parameters import parse
from ddda_mcp.stage_layout import StageLayouts, apply_operations, overview


def pack_schema(schema, strings=()):
    """Serialize zeros for one schema string; synthetic bytes, not game data."""
    out, names = b"", iter(strings)
    for token in schema.split():
        kind, _, name = token.partition(":")
        if kind == "s":
            out += next(names, "fixture").encode() + b"\0"
        elif kind == "v":
            out += struct.pack("<3f", 0.0, 0.0, 0.0)
        elif kind == "a":
            out += struct.pack("<I", 0)
        else:
            out += struct.pack("<" + {"i": "i", "h": "h", "b": "B", "f": "f"}[kind], 0)
    return out


def light_record(index):
    body = struct.pack("<ii", index, 46) + pack_schema(SCHEMAS[46], ("light_fixture",))
    return body


def target_record(index):
    # Type 54 holds only a target reference; mpTarget=0 means absent.
    return struct.pack("<iii", index, 54, 0)


def lot(records):
    return b"lot\0\x10\0\0\0" + struct.pack("<I", len(records)) + b"".join(records)


@pytest.fixture
def layouts(development):
    return StageLayouts(Assets(development, Artifacts(development)))


def test_overview_groups_and_duplicate_identities():
    raw = lot([light_record(0), target_record(1), target_record(1)])
    result = overview(raw)
    assert [row["group"] for row in result["placements"]] == ["light", "target_only", "target_only"]
    assert result["placements"][0]["name"] == "light_fixture"
    assert result["duplicate_indexes"] == [1]


def test_clone_appends_identical_record_with_new_identity():
    raw = lot([light_record(0), target_record(1)])
    changed = apply_operations(raw, [{"op": "clone_record", "record": 0, "new_index": 7}])
    meta, fields = parse(changed)
    assert meta["records"] == 3
    clone = {f.path: f.value for f in fields if f.path.startswith("$/2/")}
    assert clone["$/2/index"] == 7
    assert clone["$/2/type"] == 46
    assert clone["$/2/mName"] == "light_fixture"
    source = {f.path.removeprefix("$/0"): f.value for f in fields if f.path.startswith("$/0/")}
    cloned = {f.path.removeprefix("$/2"): f.value for f in fields if f.path.startswith("$/2/")}
    assert {k: v for k, v in source.items() if k != "/index"} == {
        k: v for k, v in cloned.items() if k != "/index"
    }


def test_clone_refuses_identity_collision_and_remove_refuses_empty():
    raw = lot([target_record(3)])
    with pytest.raises(ToolFailure):
        apply_operations(raw, [{"op": "clone_record", "record": 0, "new_index": 3}])
    with pytest.raises(ToolFailure):
        apply_operations(raw, [{"op": "remove_record", "record": 0}])


def test_remove_preserves_remaining_identities():
    raw = lot([light_record(0), target_record(5), target_record(9)])
    changed = apply_operations(raw, [{"op": "remove_record", "record": 1}])
    meta, fields = parse(changed)
    assert meta["records"] == 2
    identities = [f.value for f in fields if f.path.endswith("/index")]
    assert identities == [0, 9]


def test_edit_chains_structural_provenance(layouts):
    raw = lot([light_record(0), target_record(1)])
    base = layouts.assets.blob(raw)
    first = layouts.edit(base["artifact_id"], [{"op": "clone_record", "record": 0, "new_index": 2}])
    second = layouts.edit(first["artifact_id"], [{"op": "remove_record", "record": 1}])
    assert second["records"] == 2
    assert [op["op"] for op in second["operations"]] == ["clone_record", "remove_record"]
    replay = apply_operations(raw, second["operations"])
    assert layouts.assets.read(second["artifact_id"], "asset_blob")[1] == replay


def test_common_schema_still_matches_fixture_builder():
    # Guard: the builder packs COMMON in schema order; a schema change must update it.
    raw = lot([target_record(0), light_record(1)])
    assert parse(raw)[0]["records"] == 2
    assert "mDrawDistance" in COMMON
