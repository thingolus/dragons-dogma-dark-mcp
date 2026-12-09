# Map editor format research notes

Working notes for MAP_EDITOR_PLAN.md milestones. Everything here is offline
structural evidence from the local installation (build
`19facc2642f79a09d14ce55eace5f228161f2f8bab60ec67eb3c6196cc6277b8`), never
native acceptance. Each finding names its probe so it can be reproduced.

## Confirmed (M1-M2, 9 December 2026)

- **Stage census**: 66 stage IDs under `rom/stage` + `rom/dl1/stage`; every
  bootable interior is a `stageXXX.arc` + `_om` + `_nav` triplet; st100 is the
  only grid-streamed stage (1,318 cell archives, layers split/lot/split_sub/
  split_way/splitfmfore, grid ~m40-72 × n30-69). Eight master-only stage IDs
  (501, 606-609, 800-804 minus 802's bigger payload) carry no nav/om.
  See `docs/STAGE_ANATOMY.md` (generated).
- **LOT identity semantics**: record `index` fields are identities, not
  positions. Shipped st100 `n`-set layouts contain gaps (e.g. indices 1,4) —
  records were removed upstream without renumbering. Clone/remove therefore
  must not renumber; duplicate identities are reported, not repaired.
  Probe: scratchpad `lot_probe.py`, 40 entries across st100/st700/st220.
- **No LOT multi-copy duplication in st100**: 706 unique layout entry names
  across the master archive and every `lot/` tile; zero logical duplicates.
  The community claim that LOT edits must be applied to several sibling
  archives did not reproduce for st100. (It may describe `split`-layer
  geometry names, which do repeat as `_lot`/`_sub`/`_way` siblings of one
  cell, or older tooling workflows.)
- **Plain-XFS stage formats**: `.stp` (rStartPos: autosave/restart/entry
  points, f32 position sets), `.sce` (flag/door scenario logic), `.mlm`
  (landmark tables), and stage/quest `.fsm` payloads are ordinary XFS 0x109
  and already parse and patch with `inspect_game_parameters` /
  `edit_game_parameters`. `.zon` embeds XFS at offset 82 behind a `zon\0`
  header. `.sdl`, `.sap`, `.wfp`, `.wep`, `.gpl`, `.spn`, `.qct` are custom
  binary tables, not XFS wrappers.

## GPL (rLayoutGroupParamList) — partial structure, parked for Ghidra

199 payloads game-wide, all `gpl\0` + u32 0x9E + u32 0x127 (=295), then a
295-slot u32 table (observed values only 0 or 0x80000000 = slot occupied),
then a 76-byte block whose first u32 is 16 and whose last u32 is the count of
variable entries that follow at offset 1268.

Entry prefix (validated against the first entries of `st100_e` and six empty
GPLs, which are exactly 1,268 bytes):

- u32 unknown (observed 0)
- u32 bitfield — low 9 bits group id (observed 0,1,2… matching slot order),
  next 18 bits priority (observed 10)
- u32 unit count, then fixed 8-byte unit records: char[7] enemy kind name
  (`em0101`…, NUL-terminated, garbage after the NUL) + u8 flag (observed 1)
- u32 cell count, then 16-byte records {u32 weight? (100/0x64), u32 unknown,
  u32 cell m, u32 cell n} matching st100 grid coordinates

After the cell list the entry carries further fixed-size structures that do
not parse yet: scalar flags, a -1 sentinel, and shape records (`u32 kind==3` +
floats + 12 bytes of 0xCD uninitialized padding — fixed-size unions, so the
on-disk layout comes from engine structs, not counts alone). The dd-tools
`gpl2xml` field inventory (mUnitKindList, mLayoutIDArray, mAreaHitShapeList,
mLifeAreaArray, mKillAreaList; shape types 1/2/3) matches what is visible but
not the exact byte layout of the tail.

**Decision**: GPL editing is deferred until the DTI reflection pass
(MAP_EDITOR_PLAN.md M6 Ghidra work) recovers `rLayoutGroupParamList`'s struct
layout; the same pass targets `rCollision` and `rNavigationMesh`. Probes:
scratchpad `gpl_dump/gpl_walk2/gpl_anchor.py`.

## Open probes queued

- Unidentified frequent entry type `0x73850d05` in st100 cell archives
  (6,414 entries) — likely collision-adjacent; sample names needed.
- `.way` (rAIWayPoint) and `.nav` (rNavigationMesh) internals — Ghidra DTI.
- Whether `index` collisions inside one LOT are tolerated by the engine —
  needs a native trial (M5 scope).
