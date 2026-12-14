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

## GPL (rLayoutGroupParamList) — decoded

Parser: `src/ddda_mcp/gpl.py`. **197 of 197** shipped files walk exactly to
their last byte (3,919 groups, 2,678 unit kinds, 2,896 shapes). Field order
was reconciled against the read order of dd-tools `gpl2xml` (that repository
has no license, so nothing was copied; the parser is independent).

The format is byte-packed and strictly sequential, with no offset tables:

- `gpl\0`, s32 version 158, `mGroupList` (s32 count 295 + s32 each; nonzero
  = group present), `mSetBit` (count 16 + s32 each), s32 `mDLCNo`, s32 group
  count, then the groups.
- Group: s32 `mGroupClass`; u32 bits (group id 9 bits, priority 18, disable
  split 1, DLC 4); unit list (count + NUL-terminated kind name + u8
  `isBelong`); layout ids (count + {layout/stage id, set number, split x,
  split z}); 25 scalars (92 bytes: load/appear/set conditions, set hours);
  `mAreaHitShapeList`; 15 scalars (60 bytes: `mSetCountMax`, delete and
  respawn conditions); `mLifeAreaArray` (count + per area count + shapes);
  s32 `mKillAreaType`; `mKillAreaList`; 10 trailing bytes (two share flags
  and group numbers).
- Shape: NUL-terminated name, three floats, two flag bytes, s32 type, f32
  decay, one flag byte, then type 1 (height, bottom, four vertices, concave
  cross position, flag, status — 93 bytes), type 2 (one vector whose w is a
  radius — 16 bytes) or type 3 (two points, radius, 12 pad bytes — 48 bytes).

Observations: a layout id's second field equals the group's own number in
interior stages, which ties a group to a LOT set file (`…_e31`); the
`-1` seen in most groups is `mSetCountMax`; `mAppearBgn`/`mAppearEnd` look
like quest-progress windows (e.g. 7200-7600). What any of these does in the
engine is unverified.

Editing: reviewed numeric fields through `edit_game_parameters`; unit kinds
through `edit_layout_group_units` (set/add/remove with re-splice and exact
reparse). Whether a stage can actually spawn a kind added this way (model
residency) needs a native trial.
## MOD v212 geometry (M4, decoded)

All stage/om models are MOD version 212. Verified layout (byte arithmetic
checks on shipped files; parser `src/ddda_mcp/mod_mesh.py`):

- Header: magic, u16 version 212, u16 mesh/material counts at 0x08, totals
  (vertices, strip indices, edges, vertex-buffer bytes) at 0x0C, group count
  0x20, section offsets at 0x28 (groups, 128-byte material names, 48-byte
  mesh entries, vertex buffer, u16 index buffer, end), bounding sphere 0x40,
  bbox min/max 0x50/0x60.
- Mesh entry (48 B): flags, vertex count, one 32-bit word holding the
  group id (bits 0-11), material index (bits 12-23) and LOD mask (bits
  24-31, 0xFF = all), u8 stride + u8 mode, first vertex (equal to the
  minimum strip index), vertex byte offset, vertex-declaration hash, strip
  start, strip length, vertex base (vertices to skip, see "Sculpting in
  place"), min/max strip-index values. The reader first split that word as a 16-bit
  group and an 8-bit material, which reported material 0 for nearly every
  mesh; corrected on 9 December 2026. Evidence (`mesh_bits.py`, 5,194
  models, 39,272 meshes): with the 12/12/8 split every material of every
  model is used by some mesh (2,148 of 2,148 models with several materials,
  against 0 of 2,148 before) and every group id is present in the model's
  group table. Vertex bytes of index i live at
  vertex_offset + (vertex_base + i)*stride in the shared buffer (every
  envelope of all 12,450 measured models then equals its mesh's box); strips use degenerate stitching, not restart indices.
- Position encodings, decided by a dual-hypothesis bbox survey over 3,146
  models / ~650k sampled vertices where every format scored 100% on exactly
  one hypothesis: f32 x,y,z at offset 0 for hashes 5e7f202c, a7d7d036,
  d8297028, 207d6037, 49b4f029, 747d1031, 9399c033, 926fd02e, afa6302d;
  s16 x,y,z,w normalized by 32767 and dequantized with the model bbox for
  14d40020, 0cb68015, bb424024, a320c016, 77d87022 (skinned/prop formats;
  `_br` breakable pieces carry piece-local coordinates). Normals, UVs,
  skinning weights and the remaining attribute bytes are not yet decoded.
- Interior master-archive models sit in world coordinates that align with
  LOT placements (verified visually in the stage viewer for st700);
  st100 split-cell terrain is cell-local with the lot-grid calibration.

## MOD v212 static writer (M4 write path, file side)

- **Vertex format 0x5e7f202c (28 bytes)**: f32 position; normal as three
  bytes `(b - 127) / 127` (regression against geometric normals on 1,918
  area-model vertices: correlations 0.93/0.86/0.94 per axis, exact to three
  decimals on flat-shaded vertices); a fourth byte of unknown meaning;
  three tangent bytes + 0xFE; two identical half-float UV pairs.
- **Layout facts used by the writer**, each true on 242 of 242 split-cell
  models: header is 0x84 bytes; groups 32 bytes; material names 128 bytes;
  one 48-byte mesh entry plus one 144-byte envelope per mesh (bone word
  0xFF, bounding sphere, AABB, OBB axes/centre/half-extents); 4 trailing
  bytes; header 0x14 equals the number of non-degenerate triangles; header
  0x80 equals the mesh count; header 0x70/0x74/0x78 are 1000/3000/1.
- Writer: `src/ddda_mcp/mod_write.py` builds one mesh into a donor's
  structure (keeps its materials, groups and unexplained entry words) with
  a degenerate-stitched strip; `import_model_gltf` feeds it from a
  hash-checked .gltf/.glb. Check: 14 shipped single-mesh cells rebuilt from
  their own vertex records and triangles keep identical vertex buffers,
  materials and mesh-entry words; differences are the strip encoding and
  bounding-volume fitting (shipped spheres/OBBs are tighter).
- Not native evidence: whether the engine renders a written model is
  untested. Multi-mesh output, LODs, vertex formats other than the three
  below and MRL material authoring are not implemented.
- **Two more writable formats** (`vertex_format_uv.py`,
  `vertex_format_roundtrip.py`; every sixth stage archive, up to 40,000
  vertices per format). Decoding each 4-byte slot after the normal (and
  tangent, where there is one) as two half floats: the slot right after is
  finite and moderate on 91% to 100% of vertices in all nine float formats
  and changes smoothly along 100% of triangle edges, so it is the UV pair
  (+20 with a tangent, +16 without). 5e7f202c, 926fd02e and 9399c033
  repeat the pair in the next slot (equal on 99.9% to 100%); afa6302d and
  747d1031 hold a second, different UV pair there on 28% and 14% of
  vertices; the last four bytes of 49b4f029, 926fd02e, 9399c033 and
  207d6037 are not UVs (three equal bytes plus 0 or 255, probably a
  colour). d8297028 (24 bytes) is therefore position, normal, tangent, one
  UV pair, and a7d7d036 (20 bytes) is position, normal, one UV pair; the
  writer now emits both besides 5e7f202c. Re-encoding shipped vertices
  from their decoded values reproduces the record byte for byte on 47%
  (5e7f202c), 56% (d8297028) and 68% (a7d7d036) of about 200,000 vertices
  each; a further 27% to 32% differ by at most two steps in normal or
  tangent bytes because the stored vector is not exactly unit length and
  the writer normalizes; the rest differ in the tangent's fourth byte,
  which is 0 on 7% to 17% of shipped vertices (the writer always writes
  254; the byte is taken to be the side the bitangent is on), sometimes
  together with a rounding step. No other bytes differ.
- **How shipped models lay out their buffers** (`mod_buffer_tiling.py`,
  `remove_mesh_real.py`; every fourth and fifth stage archive, 772 and 717
  models in the static layout). Each mesh's vertices are one run and the
  runs tile the vertex buffer exactly, in mesh order, with no gap or
  overlap (772 of 772). Consecutive meshes of one format share a block:
  the same vertex byte offset at +16, with entry +12 and the index range
  at +40 counting on from the previous mesh. The index buffer is one long
  strip: after each mesh's strip its last index is repeated (twice after an
  odd-length strip, so every strip starts on an even slot) and then comes
  the first index of the next strip, or zero at the end. Rebuilding the
  index buffer from the meshes' strips by that rule reproduces it byte for
  byte in 717 of 717 models. Entry byte 38 numbers the meshes 1 to n in an
  order that differs from the mesh order in a fifth of models; the
  144-byte bounds record k belongs to mesh k by position, not by that
  number (759 of 759 boxes match by position, 187 by number).
- The writers now join strips the same way (they wrote zeros between and
  after strips before; no mesh draws those slots, so this is fidelity, not
  a known fix). `remove_static_mesh` takes one mesh out: its entry, bounds
  record, vertex run and strip; later meshes of the same block are
  re-indexed, later blocks move down, byte 38 stays a numbering without a
  hole, and the header's vertex, index and triangle counts follow. Model
  bounds are left alone because quantized formats decode through them.
  Check on shipped models, in memory: 1,483 removals (first, last and two
  middle meshes of each model) keep every other mesh's vertex bytes,
  triangles, material, group and LOD; appending a triangle and removing it
  again gives back the original file apart from the header bounds (393 of
  393). Models with a nonzero vertex base (blocks over 65,536 vertices, 14
  of 772) are refused.
- A written or appended mesh takes its material and its vertex format from
  a template mesh of the donor (`template_mesh`, which must be in a
  writable format; default the first mesh in 5e7f202c, then d8297028, then
  a7d7d036). `build_static_mod` refits the bounding sphere of the
  template's group; before the bit-split correction it looked the group up
  with the wrong id and left the donor's sphere in place whenever the
  material index was not a multiple of 16.

## MRL v32 materials (read only)

Probe: `mrl_probe.py`, `mrl_probe2.py`, `mrl_validate.py` (scratch).
Reader: `src/ddda_mcp/mrl.py`, tool `inspect_materials`.

- Header: `MRL\0`, u32 version 32, material count, texture count, a hash,
  texture table offset (28), material table offset.
- Texture entry, 76 bytes: resource type hash, 8 bytes, 64-byte path
  without extension.
- Material record, 60 bytes: type hash, name hash, block size, three state
  hashes, a packed word whose low 12 bits count the commands in the block,
  and at +52 the block's offset.
- The name hash is the bitwise complement of CRC-32 over the material name
  stored in the model. That joins the two files: all 67,469 material names
  of the models that sit next to a material file have a record in it.
- Block: 12-byte commands {info, value, object hash}; the low nibble of
  info is a kind, and kind 3 binds texture `value` (1-based table index, 0
  for none) to the slot named by the object hash. Constants follow.
- Coverage: 28,152 of 28,152 material files in 8,460 archives parse
  (73,066 materials, 179,409 texture bindings, 525 of them empty). 26,728
  files end exactly at the last block; the rest carry trailing bytes that
  are not interpreted.
- Slot hashes are not named, but the texture suffixes they receive are
  consistent: `cd06f347` gets `_BM`/`_NUKI` (71,109 bindings, base colour;
  NUKI textures are the cut-out ones), `2266034a` gets `_NM`/`_HQ` (45,071,
  normal maps), `0ed1b35a` gets `_CMM`/`_MM` (22,128), `64c43356` gets
  `_CM` (17,734, cube maps).
- Not decoded: render states, constants, the other command kinds. Nothing
  writes MRL files, so a custom mesh can only reuse a material the donor
  model already has.

## Open-world terrain cells and the heightfield generator

Probe: `terrain_survey.py`, `cell_anatomy.py`, `terrain_real.py` (scratch).

- A cell archive (`split/mXX/nXX/st100_<m>m<n>n.arc`, 66 entries for
  49m47n) holds the terrain model and its MRL, shared textures, two SBC
  files (`st100h_..._mrg00`, kind 0, and `st100e_..._mrg00`, kind 3, with a
  near-identical footprint), effect lists, sound banks and zones, and often
  water models that span several cells in other coordinates.
- 36 cell terrain models are a single mesh in the terrain format
  0x5e7f202c (coarse outer cells with 6-60 vertices); 323 more are
  multi-mesh models that include that format alongside up to four others;
  at least 55 do not use it at all (the survey printout was cut off before
  the last category, so that count is a lower bound).
- Triangle facing: on 238,792 terrain-format triangles the cross product
  (b - a) x (c - a) agrees with the stored vertex normal on 238,488 (99.9%).
  The generator emits that facing.
- Terrain-format UVs are not a planar function of x/z (least-squares slope
  near zero, large residual), so they index something else, probably a
  texture layout per material. The generator writes planar UVs; how that
  looks with a shipped terrain material is unknown until it is rendered.
- On the coarse outer cells the decoded normal bytes are far from unit
  length (around 0.2), unlike the area models the byte rule was fitted on,
  so that rule may not hold for every terrain mesh.
- `terrain.py`: heightfield → single-mesh model (`generate_terrain_model`),
  and model → heightmap (`export_terrain_heightmap`). Cell 49m47n exported
  at 65x65 and regenerated: median height difference 0, p90 8, p99 44,
  max 203 units on a 129x129 comparison grid; the regenerated surface is
  within a median 9.5 units of the shipped `h` collision's top surface.
  `build_static_mod` now takes material and entry words from the donor's
  first terrain-format mesh rather than its first mesh.
- Cell 49m47n has nine meshes with nine materials (rock, grass and grave
  base textures, four with normal maps); only three meshes are in the
  writable format, all rock. A regenerated cell is therefore one rock
  texture throughout until other vertex formats can be written.

## Sculpting in place (models, collision, waypoints, placements)

Probes: `sbc_refit_survey.py`, `mod_bounds_survey.py`,
`cell_geometry_names.py`, `sculpt_stage_e2e.py` (scratch). Code:
`sbc.refit_collision` / `deform_collision`, `mod_write.deform_heights`,
`way.shift_waypoints`, `terrain.sculpt_archive` / `sculpt_stage`, tool
`sculpt_terrain`.

Instead of regenerating a cell, the existing vertices are moved and only
what depends on them is rewritten. A change that reaches nothing returns
the input bytes.

- **Collision box rules**, measured by rewriting every box of all 7,362
  shipped SBC entries from the rules and comparing bytes:
  - leaf slot = box of the face's one or two triangles, a zero-extent axis
    widened by one unit each way: 3,144,477 of 3,144,599 slots identical;
  - inner slot = union of the child node's used slots: 1,522,319 of
    1,522,354;
  - chunk header box = the tree's root box, padding included: 32,425 of
    32,425 parts (it equals the part's vertex box on only 23,456);
  - part box = box of the part's vertices: 32,305 of 32,425;
  - file box and the header of the tree over parts = union of part boxes:
    7,326 of 7,362;
  - recomputed unit normals are within 0.001 of the stored ones on
    3,280,801 of 3,280,803 triangles.
  7,282 files (98.9%) come back byte-identical from a full rewrite, and a
  refit that moves nothing is the identity on all 7,362. `build_sbc` and
  `append_collision_part` used to put the vertex box in the chunk header;
  they now store the root box like shipped files.
- **Model bounds**, measured on all 16,711 stage models after the vertex
  base correction below: 12,468 use the static layout (one 144-byte
  envelope per mesh) and 12,450 of those store only float positions (none
  is quantized). On those, envelope i's box equals mesh i's vertex box on
  60,738 of 60,738 meshes and its sphere contains every vertex of the
  mesh; the model box equals the vertex box on 12,450 of 12,450 models;
  every group sphere contains the vertex boxes of its meshes (25,633 of
  25,633). The model sphere is tighter than the box (it contains the box
  corners on only 799 models), so the deformer keeps a sphere unless a
  vertex leaves it.
- **Vertex base** (reader correction found by this survey): strip indices
  are 16-bit, so a model with more than 65,536 vertices restarts them at
  zero and stores the number of vertices to skip in the mesh entry's u32
  at +32. A vertex is at `vertex_offset + (vertex_base + index) * stride`.
  52 stage models (1,863 meshes) use a non-zero base. The reader ignored
  it until 9 December 2026 and read the wrong vertices for those meshes;
  on the 1-in-8 sample that showed as 351 of 7,521 envelopes not matching
  their mesh, all in 7 large models, and as 0 mismatches once corrected.
  The writers always store a base of zero. No prepared trial candidate
  uses an affected model.
- **Normals**: for a height change d(x, z) the surface shears, so a normal
  becomes (nx - gx*ny, ny, nz - gz*ny) and a tangent (tx, ty + gx*tx +
  gz*tz, tz) with gx, gz the slopes of d, keeping each vector's stored
  length. Where d also depends on height (level brushes) the horizontal
  normal components and the tangent's height are first scaled by 1 + dd/dy.
- **Normal and tangent bytes in all nine float formats**
  (`vertex_format_normals.py`, `vertex_format_tangents.py`; 1,237 distinct
  stage models, 22,476 meshes, 18,956,065 vertices, up to 60,000 vertices
  tested per format): three bytes at +12 decode as (b - 127) / 127 to a
  vector within 37 degrees of the smooth normal computed from the mesh's
  own triangles on 87% to 100% of tested vertices in every format, and no
  other offset exceeds 22%. Seven formats (5e7f202c, d8297028, 49b4f029,
  afa6302d, 9399c033, 926fd02e, 747d1031) hold a second vector of the same
  encoding at +16 whose fourth byte is 254 or 0 on every tested vertex (a
  tangent with a side flag); it has unit length about as often as the
  normal does. a7d7d036 (20 bytes) and 207d6037 (24 bytes) have UV data
  there instead and their byte 15 is always 255. Shares of stage vertices:
  5e7f202c 59%, a7d7d036 32%, d8297028 8%, the rest 1% together. A sculpt
  now adjusts normals in all nine and tangents in the seven; before, only
  5e7f202c was handled and about 39% of moved vertices kept old normals.
  The meaning of byte 15 in the tangent formats is not known and it is
  left as it is.
- **Check of the adjusted normals** (`normal_agreement_any.py`, in memory):
  every stage model of the stage 200, 220 and 320 master archives was
  deformed by four steep hills sized to the model, and the stored normal
  of each moved vertex compared with the smooth normal of the deformed
  triangles. Share within 37 degrees before the edit / after it / had the
  bytes been left alone: 5e7f202c 95.5% / 95.4% / 72.5% (1,456,972
  vertices), a7d7d036 99.2% / 98.0% / 77.8% (782,096), d8297028 98.7% /
  98.1% / 72.4% (104,563), 926fd02e 98.0% / 97.5% / 24.0%, 747d1031 97.2% /
  96.7% / 38.1%, 49b4f029 98.9% / 96.2% / 43.3%, 207d6037 100% / 97.8% /
  22.1%, 9399c033 100% / 100% / 4.5%, afa6302d 91.0% / 91.0% / 43.7%. The
  adjustment keeps the normals as good as they were in every format.
- **Coordinate spaces** seen in cell 49m47n's archives: the cell-named
  model and both collision files are cell-local; the water models in the
  same archive have extents of tens of thousands of units in other places
  (shared resources); `split_sub` object models are object-local; the
  open-world master holds `st100_all00` (extent about -1.49M to 1.45M) and
  the sea in other spaces. Only cell-named geometry is edited in the open
  world; in a stage without cells the master's `scr\stNNN\model` and
  `\collision` entries are taken as world coordinates.
- **Run on cell 49m47n** (brush at world (-25000, -5000), radius 3000,
  height 400): 75 archives considered in 7 s, 4 changed. Model: 302 of
  1,297 vertices moved in 7 of 9 meshes, 164 normals sheared, 138 moved
  vertices in formats whose normals stay as stored. Collision `h`: 186 of
  825 vertices; collision `e`: 1,094 of 2,723. 14 placements in 5 layouts
  and 48 waypoint nodes in 2 tiles moved. Every archive validates clean
  with no entry changing size or structure.
- **Level brushes and zero-area triangles**: a brush can pull ground
  toward an absolute height instead of adding to it. Pulling all the way
  turns every vertical collision face into a triangle without area. A
  1-in-6 sample of all archives (1,732 collision files, 502,814 triangles)
  holds no zero-area triangle and only 10 slivers, so the collision editor
  refuses to write one and level brushes keep 2% of the relief by default.
  On cell 49m47n a full-strength level brush (radius 2,000, flat to 1,000)
  was refused for the walkable collision file while the model and the
  other collision file moved; the result is now flagged as inconsistent.
  At the default strength all four geometry entries of the two cells move
  and every archive validates clean.
- **Placements follow the ground**: waypoint nodes and LOT placements move
  by the change at the collision height nearest to them, not at their own
  height, so a height limit on a brush cannot separate a prop from the
  floor it stands on.
- **Quest layouts are stage layouts** (`quest_lot_probe.py`): all 7,524 LOT
  entries of the game are in stage archives (master 3,187, `split_sub`
  3,151, `lot` 657, `split` 523) plus 6 in the two DLC set archives. The
  279 archives under `rom/quest` hold none; they hold text, AI stage action
  tables (`sap`), quest control (`qct`), state machines (`fsm`) and types
  not yet named. So a sculpt reaches every placement set of a stage,
  including sets a quest switches on. Positions written inside those
  script and AI files are not read or moved.
- **Enemy group areas have room to spare** (`gpl_shape_probe.py`): the
  shipped group files hold 2,902 area shapes: 1,605 kill-area and 1,076 life-area
  capsules, and 221 area-hit shapes (140 spheres, 47 capsules, 34 prisms
  whose four vertices all sit at `mBottom`). Measured on stages 100, 220
  and 320 against the collision under each shape's centre: all 391 life
  areas and 495 of 498 kill areas contain a ground height, and the ground
  is less than 1,000 units below the top of the shape in only 18 life and
  16 kill areas (less than 400 units in 8 and 6). A sculpt leaves these
  shapes where they are; a rise of a few hundred units stays inside almost
  all of them. Their coordinates are editable fields of
  `edit_game_parameters` when a larger change needs them moved.
- **Start positions** (`stp_probe.py`, `stp_e2e.py`): 126 rStartPos files
  hold 506 records, each a `Pos` (x, y, z, 0), an angle and three party
  offsets (`OfsPos`, relative). 68 files named `stNNN` (entry points) are
  in the shared `game_main.arc`; 35 `stNNN_autosave` and 23
  `stNNN_HG_restart` files are in stage master archives. 41 records sit at
  the origin (unused). Of 457 records with collision under them, 414 are
  within 10 units of a collision surface and 446 within 50, so they stand
  on the ground and must follow it. A sculpt moves `Pos` heights under a
  brush; for the entry points it edits the one `stNNN` entry in
  `game_main.arc` and returns a changed copy of that archive only then. On
  stage 220 a brush under one entry point and one restart point changed 1
  of 2,320 entries of `game_main.arc` and both archives pass the offline
  check. `edit_start_points` moves a record's position and angle the same
  way (`start_edit_e2e.py`: one entry and one restart point of stage 220,
  one entry of each archive changed, both archives pass the offline check).
  In stages 100, 200, 210, 220 and 320, 114 of the 185 used records over collision are within
  one unit of a collision surface and 162 within 10, so snapping a new
  position to the collision height matches shipped data.
- **Stress check** (`sculpt_stress.py`): every model, collision file,
  waypoint tile and layout of all 1,543 stage archives was deformed in
  memory by a height change that is non-zero almost everywhere and sloped
  in both directions, and the result verified. Models: 12,450 deformed
  (34,617,199 vertices; 4,261 refused as outside the static float layout);
  each vertex is at its old height plus the change, strips and everything
  after the vertex buffer are byte-identical, every mesh envelope equals
  its vertex box, every group and model bound contains its vertices and
  the validator reports nothing new. Collision: 6,808 files (2,162,073
  vertices, 3,221,595 triangles); indices, attributes, faces and tree
  shape unchanged, stored normals match their triangles, and every result
  is a fixed point of a full box rewrite. Waypoints: 309 files (98,381
  nodes) rebuild to themselves. Layouts: 7,518 files (48,164 placements)
  with every other field unchanged. No problem found.
- **Far terrain** (`far_terrain_probe.py`, `fmfore_probe.py`): the ten
  `splitfmfore/fNN_fore.arc` archives hold 194 distinct cell-named models
  (`fmfore_MMmNNn`, cell-local, 4 to 168 vertices, format a7d7d036) with an
  `SWM` companion each (type 257d2f7c, undecoded); the same model is
  repeated byte for byte in up to eight archives. They are sparse
  foreground pieces (cell 49m47n's is one vertical quad), not a low-detail
  copy of the cell. The `fm/fm_indexNN_high|low.arc` pairs hold landmark
  models in local coordinates whose placement is not known, and the master
  archive holds `st100_all00` (extent about -1.49M to 1.45M). None of these
  is classified by the stage atlas or moved by a sculpt, so a reshaped
  cell may look unchanged from far away.
- **Limit**: only existing vertices move. The same brush on the Gran Soren
  inn floor moved one vertex, because that floor is a few large polygons.

## SBC collision (M6 read path, decoded)

Derived from data files only, starting from the collision of a 10-vertex
terrain patch whose geometry was already decoded. Reader:
`src/ddda_mcp/sbc.py`. Validation: **3,532 of 3,532** collision resources
under `rom/stage` parse with exact extent accounting (3,041,653 triangles,
2,057,012 vertices); sampled triangle vertices always fall inside their
part bounds, confirming part-relative vertex indices.

- Header: `SBC\xff`; 0x10 u16 part count, u16 group count; 0x14 u32 face
  count, triangle count, vertex count; 0x20 u32 kind (observed 0, 1, 3 —
  st100 ships `h`=0 and `e`=1 variants of the same cell with identical
  geometry); 0x30/0x40 bounds; 0x50 u32 total BVH node bytes. Several words
  are serialized pointer residue.
- Part table at 0x54, 80 bytes each: bounds, then at +0x2C face
  start/count, triangle start/count, vertex start/count, group id (the same
  id space as the MOD group id of the matching terrain cell).
- `parts + 1` `BVHC` chunks: 0x40 header (bounds, node count at +0x30) and
  112-byte nodes of a 4-way tree (4 child type bytes, 4 u16 child indices,
  then six 4-float arrays: min x/y/z and max x/y/z per child).
- Triangles: 32 bytes — f32 normal, three u16 part-relative vertex indices,
  four attribute bytes. Vertices: 16 bytes (xyz + pad). Then 32-byte group
  records and 10-byte per-face records.
- st100 cell collision is cell-local like the terrain; interiors are in
  world coordinates.

Further decoded for the writer (validated game-wide unless noted):

- **BVH nodes**: the node type byte (repeated four times) is two slot
  masks — low nibble = slots referencing child nodes, high nibble = slots
  referencing leaves. Masks never overlap, child nodes always follow their
  parent, and unmasked slots hold stale values. In per-part trees a leaf is
  a part-relative *face* index; every part's leaves cover its faces exactly
  once (25,647 of 25,647 parts). The last chunk is a tree over parts. Leaf
  boxes equal the face bounds, widened by one unit on a zero-extent axis.
- **Faces** (10 bytes): one triangle `(tri, ffff, ffff, ffff, group)` or a
  two-triangle quad `(triA, triB, 2, shared-edge word, group)`; the last
  word indexes the 32-byte group records, whose first u32 is a flag word
  (observed 1, 2, 0x2050, 0x2080, 0x12090 …; meaning unknown).
- **What the flag words go with** (every `h` collision file of the stage
  master archives, triangles by facing): `0x1` is on 144,016 floor
  triangles, 15,918 wall and 3,772 ceiling triangles; `0x2000` on 182,298
  wall, 28,622 ceiling and 1,506 floor triangles; `0x2080` 12,666 wall and
  247 floor; `0x2` 10,941 wall and 2,096 floor; `0x200` 3,751 floor and
  one other. So `0x1` is the ordinary walkable surface and `0x2000` the
  ordinary wall. This is a count, not an explanation of the bits.
  `inspect_collision` now lists each group with its flag word and these
  three counts.
- **The second collision file** (`st<N>e_...`): in stages 220, 320, 615 and
  cell 49m47n it has two to four times the triangles of the `h` file, and
  its groups all carry flag word `0x1` but differ in the later bytes of
  the group record (for example `00000010` against `00010000` at offset
  4), which looks like a surface type per group. Its surface is within a
  median 0.4 units of the `h` surface in stage 220 and 0.0 in cell 49m47n,
  so it follows the visible ground in more detail; stage 402 is an
  exception (thousands of units apart). What the engine uses it for is
  not known.
- **Against the visible surface** (`e_vs_render.py`: 3,000 random points per
  stage near `e` vertices, collision height minus the nearest visible model
  height): in stages 220, 320, 420 and 701 both files follow the visible
  surface (median 0, 72 to 96% of points within 5 units), `e` slightly
  more closely. The Rift differs, and its numbers are telling: visible
  floor y -4.9, `h` floor (flag 0x1) y 0 with the entry point at y 0.1,
  `h` flag-0x20 floor y 63.1, and `e` floor y 31.4, while `e` alone holds
  the rocks in visible detail. So in the Rift the player walks on `h`; `e`
  is a raised floor plus detailed obstacles, which fits camera collision
  (keeping the camera above the floor and out of the rocks). This is an
  inference from geometry only. For new ground it means the walkable part
  belongs in `h`; adding it to `e` as well (R2, R3) keeps the camera out of
  new hills, at the visible height rather than raised.
- **Edge bytes** (three per triangle, fourth always 0), correlated with
  welded adjacency on 15,637 triangles: 0 for every boundary and
  non-manifold edge, 1 only on coplanar quad diagonals, 4 only on concave
  neighbors, 2 on convex/flat neighbors. Thresholds are not known exactly.

Writer: `build_sbc` (single part, single-triangle faces, zeroed residue
words) and `collision_from_model` (welds a MOD's reviewed meshes). Checks:
74 shipped single-part files rebuilt from their own triangles reproduce
vertices, triangles and normals, with 96.8% edge-byte agreement and header
differences only in residue words, node bytes and group counts; and the
collision generated from the `st100_47m35n` terrain model alone has the
same triangle set, vertex count and byte size as the shipped file.
**None of this is native evidence**: whether the engine accepts generated
collision, and what the group flag words do, needs the walk-on-it trial.

Taking collision out (`remove_collision_part`, `cut_collision`, tool
`remove_collision_triangles`; probe `cut_collision_real.py`): parts are
stored one after another in every section, so a part is removed by
dropping its record, tree, triangles, vertices and faces and moving the
start offsets of later parts down; the tree over parts and the file
bounds are written fresh (the file bounds equal the union of the part
bounds in 302 of 302 sampled files). A cut removes chosen triangles: each
part that loses some is written again from the triangles it keeps, with
their surface groups and its part group id, as a new part at the end, and
the old part is removed; untouched parts keep their bytes. Checked in
memory on 302 shipped collision files: 204 part removals leave every
other part's triangles, positions and groups as they were; appending a
part and removing it again gives back the part table, trees, triangles,
vertices, groups and faces byte for byte in 302 of 302; and 115 cylinder
cuts (60,056 triangles removed) leave exactly the other triangles with
their flag words and part group ids. A rebuilt part has the same
limitations as a generated one: single-triangle faces (quads are split),
generated edge bytes and a generated tree. Not native evidence.

### Anatomy of a small stage: the Rift (stage 615)

Probes: `stage615_survey.py`, `stage615_detail.py`, `rift_e2e.py`. The
stage is identified as the Rift by its scripts (`chu_mes_RIM`,
`etc\rim\enter_rim`, `leave_rim`; "Rim" is the game's own name for it) and
its riftstone object.

- `stage615.arc` (8 MB, 121 entries): one stage model `st615_md00` with 23
  meshes and 12 materials; collision `st615h_mrg00` (422 triangles) and
  `st615e_mrg00` (5,061); two placement files, one group file, five
  scripts. `stage615_nav.arc` holds one navmesh (2,582 nodes, flat at
  y 9, out to radius 22,000) and `stage615_om.arc` the riftstone.
- The model is mostly sky: 21 meshes are domes, cloud layers and fog
  planes out to 135,000 units. Mesh 12 is the arena floor (3.9 million
  square units of flat triangles at y 0) and mesh 11 the rock ring around
  it (to y 671); both use vertex format a7d7d036, which the writer could
  not produce before this probe.
- The physics collision is far simpler than the picture: a flat disc of
  128 triangles at y 0 with flag `0x1` out to radius 22,000, the same disc
  again at y 63 with flag `0x20`, a wall ring at radius 872 to 1,421
  (flag `0x4000`, and again under `0x20`), an outer wall (`0x2000`) and
  the riftstone as its own part (part group id 101, flag `0x2080`). The
  rocks themselves are only in the `e` file, whose floor is at y 31.
- One entry point, at (13, 0, -514), in `game_main.arc`; the riftstone
  stands at (0, 0, -1000).
- The dry run of a replacement: the new heightfield (65 by 65 over 3,400
  units, floor material, flat around the entry point and the riftstone)
  is added with `terrain_model(..., keep_meshes=True)`, meshes 12 and 11
  are removed, the other 21 meshes read back unchanged, and the new mesh
  is added as a part to both collision files in their `0x1` group. The
  archive validates clean and the ground under the entry point is still
  at y 0. Nothing here has been seen in the game.
- The floor of the physics collision inside the arena is six large
  triangles that reach from the centre past radius 3,000; the other 122
  floor triangles lie wholly outside. The `e` file has 4,710 triangles
  wholly within radius 1,700 (the rocks) and the same six-plus-122 disc at
  y 31. A third candidate cuts those six (touching radius 900) and those
  4,710 before adding the new ground, which rebuilds the first part of
  both files (422 to 416 and 5,061 to 351 triangles before the new part).

## NAV interior navmesh (M7 read path, partly decoded)

Derived from data files only. Reader: `src/ddda_mcp/nav.py`. All 53 shipped
navmeshes (156,245 polygon nodes) parse; neighbor links are symmetric apart
from a single link game-wide.

- Header: `NAV\0`, u32 version 33, u32 0, u32 total, u32 name length, name
  (`new Navigation`) + NUL, u32 vertex count, u32 node count, u32 0, u8 1.
  The total satisfies `total = 4*nodes + 6*links` exactly on every file.
- Vertices: 15 bytes — f32 x,y,z + three zero bytes (byte-packed stream,
  not 4-aligned).
- Nodes, variable length: u32 sequential id, u32 kind (observed 1), 12
  attribute bytes (nonzero on ~7% of nodes), u8, f32 weight (observed 1.0),
  u32, u8, u32 corner count (always 3 in shipped data), u32 vertex indices,
  u32 link count, then 24-byte links {u32 target node, u32, u32 edge, f32
  cost, u32, u32}.
- **Links**: `edge` is the local index of the shared edge (6,910 of 6,910
  edge links in stage 700) and `cost` is exactly the centroid distance
  divided by 100. Links between triangles that share no edge (about 4,000
  game-wide) are off-mesh connections and cannot be inferred from geometry.
- **Spatial tree** after the nodes (byte-packed): u32 1, name (`root`), a
  bounding box, node/link/corner totals, u8 levels (always 7), u32 cell
  count (always 5,461 = 1+4+…+4096), padded bounds, then one bucket per
  cell: u32 count + count x {u32 node, u32 0}. It is a complete quadtree
  stored breadth-first; only the 64 x 64 leaf level holds nodes, and leaves
  are ordered by Morton code with x in the even bits and z in the odd bits.
  A bounding-box overlap rule reproduces 216,959 of 217,088 shipped leaf
  buckets exactly, order included (368 extra / 8 missing entries of
  652,711, at cell boundaries).

Writer: `build_nav` (triangle nodes, shared-edge links, header total,
quadtree) and `navigation_from_collision` (upward-facing collision
triangles, welded). Check on all 53 shipped navmeshes: every link the
generator produces from the shipped triangles exists in the shipped file
(169,362 links, none extra); what it cannot produce are the off-mesh
links, the node attribute bytes (nonzero on ~7% of nodes) and the shipped
bounds padding. **Not native evidence**: engine pathfinding on a generated
navmesh is untested.

Distance from walls (`nav_inset_probe.py`): for the 67,641 border edges of
the 51 shipped navmeshes whose stage master archive has collision walls
(|normal y| < 0.3) within reach, the horizontal distance from the edge
midpoint to the nearest wall reaching from 30 below to 200 above it is
p10 6.8, p25 15, median 29, p75 59, p90 114 units. Per stage the median
runs from 13 (stage 405) to 118 (stage 502); the Rift's border lies on its
outer wall (0). The margin is authored, not a fixed agent radius.
`navigation_from_collision(wall_inset=d)` moves every border vertex whose
gap is below d straight away from the nearest wall point (or along its
border's inward normal when it touches the wall), by at most half its
shortest border edge, and undoes moves that would fold a triangle in plan
view. On stage 220's floor with d = 30 it moves 4,090 of 4,861 border
vertices and undoes 162; on stage 420 1,566 of 1,965 and 8.

## WAY open-world waypoint graphs (decoded, read path)

Reader: `src/ddda_mcp/way.py`. **309 of 309** st100 waypoint files (in the
`split_way` cell archives next to the minimap tiles) parse to their last
byte: 98,381 nodes and 550,876 edges.

- Header: `WAY\0`, u32 version 38, u32 0, u32 total (= nodes + edges +
  refs), then node, edge, node, edge and reference counts.
- Node: u16 sequential id, f32 position, u16 kind (always 1), u16 edge
  count, u16 flags, u16 0, then 19-byte edges {u16 target, three small
  words, f32 cost, 8 zero bytes}, a byte, a u8 reference count and
  references {u16 index, u16 tag}.
- Edges are symmetric in every file and cost is distance / 100 (stored
  values differ from a recomputation by at most 14 float steps in a
  120-archive sample, so a writer keeps stored costs for untouched links).
- The three small edge words are the constants 1, 0, 0 on all 550,876
  edges, and the byte before the reference count is always 0.
- Tile rectangle: tile m, n spans x from 87500/9 (n - 50) - 50000/9 and z
  from 320000/33 (m - 50) - 100000/33, one step each. All 309 shipped
  files store exactly this rectangle (111) or one that contains it (198).
  Tile 48m48n covers x -25000 to -15278 and z -22424 to -12727. The
  terrain cell of the same name covers x and z -20000 to -10000.
- Cross-tile references are mirrored: 40,622 of 40,623 have a matching
  reference back.
- Each waypoint archive also holds the minimap texture of the terrain
  cell with the same name, `id\minimap\st100\mm100_<100 (m - 40) + n - 29>_ID`
  (every shipped tile fits). It is a 256 by 256 DXT1 mask in five levels:
  black, white and three greys. Compared with the collision under it
  (row 0 at the south edge), white marks gentle ground (median slope
  0.19) and black marks steep ground and places with no ground (median
  0.69). The greys are also gentle, probably paths. A two-level drawing
  from slope agrees with four shipped tiles on 50-86% of pixels.
- Near the new land north of NC2, the shipped network stops 4,000 to
  6,000 units short of the old edge (lowest nodes at z -4,400 to -8,100),
  on ground rising at about 0.85.
- A reference links to node `index` in a neighbouring cell's file; the tag
  is `(dm + 1) * 3 + (dn + 1)`. All 14,922 sampled references resolve to an
  existing node about one node spacing away (median 549 units).
- Trailer: u8 tree levels (3 or 4), f32 max and min bounds, then a
  breadth-first quadtree of buckets (u32 count + {u16 node, u32 0}); every
  node is in exactly one leaf bucket and inner cells are empty.

- The tree has 3 levels below 100 nodes and 4 from 100 in every file. A
  node's leaf is found from its x/z position inside the stored bounds
  (x on the even Morton bits, as in NAV), with entries in ascending id.
- Bounds are y 0..300000 and an x/z rectangle on the waypoint tile grid
  (the `h` cell names): x step 87500/9 ≈ 9722.2, z step 320000/33 ≈ 9697.0,
  which is not the 10000-unit terrain grid. 111 files store exactly the
  tile rectangle; the other 198 store a rectangle that differs from it, in
  the three examples looked at by growing to cover nodes beyond the tile
  edge. The writer therefore keeps a file's stored bounds.

- Coordinates are world coordinates, and nodes stand on the terrain `h`
  collision: for three tiles (742 nodes) compared with the collision of the
  terrain cell under each node (cell-local + 10000 * (n - 50, m - 50)),
  node height minus surface height has median 0.0 and 62-75% of nodes are
  within 5 units; outliers reach a few hundred units. A waypoint tile
  overlaps up to four terrain cells because the two grids differ.
  `drape_waypoints` uses this to re-seat nodes after a terrain edit.

Writer: `build_way` rebuilds **309 of 309** shipped files byte for byte from
their parsed form. `edit_waypoints` (MCP tool of the same name) moves or adds
nodes, sets flags and adds or removes symmetric links inside one tile; ids
stay stable because neighbouring tiles reference nodes by index, so nodes
cannot be removed and cross-tile references are not edited. Engine
pathfinding on an edited tile is untested.

Not interpreted: node flag bits (0x20/0x40/4/2/1 on about 8% of nodes).

Also identified: the frequent entry type `0x73850d05` (9,578 entries, in
`split_sub`, `_om` and a few master archives) is a 16-40 byte `ARCS`
record named after an object archive (`rom\om\f04\om2117`) — a reference
to another archive rather than data of its own. Its fields are not decoded.

## Text tables with labels, and the place-name list (M8)

Probes: `gmd_survey.py`, `gmd_real.py`, `stage_names_survey*.py`.

- Of 7,954 distinct GMD v0x10201 tables in the game, 6,123 have no labels
  and 1,824 do; seven (Japanese NPC talk tables) fit neither layout and
  stay refused.
- Labelled layout: the 40-byte header and table name are followed by one
  8-byte record per label (string index, pointer word), the label names
  as NUL-terminated ASCII, then the strings. The pointer word is a load
  address plus the label's offset in the name block (1,824 of 1,824; the
  load address differs per table). There can be fewer labels than strings
  (404 tables) and the indices need not be in order (356 tables).
- `gmd_layout` reads both layouts; `edit_asset_text` rewrites only the
  string block and the text-size word, so labels and pointer words stay
  byte for byte. Checked on all 1,824 labelled tables: an edit keeps the
  labels and every other string, and undoing it restores the file.
- Place names: `id\DDN\message\common\map_placelist_<language>` (seven
  languages, 277 strings, labels `map_list_area<N>`), present in
  `bbs_rpg.arc` and `bbsrpg_core.arc` and in no other archive as whole
  strings. It mixes area names (25 Cassardis, 27 Gran Soren, 10 Beyond
  the Rift, 243 onwards Bitterblack Isle), room and shop names, and map
  legend words (Gate, Door, Lever). `gui\GUIuGUIMap.arc` has a separate
  small `pause_map` table for the map screen's own captions.
- Place areas (`rStagePlaceName`, extension `spn`; probes
  `spn_survey.py`, `spn_real.py`): one file `scr\stNNN\etc\stNNN` in the
  master archive of 23 stages (100, 200-240, 300-330, 370, 380, 400, 405,
  406, 600, 601, 700-706), 208 records in all; none in the Rift. Layout:
  `spn\0`, version 0x30, record count, then 30-byte records of
  `x, y, z, radius` (floats), name index, a second word, a third word (u16
  each), and two floats. Every name index is inside the 277-entry list.
  The second word is 0xFFFF in 185 records; 165 marks the fifteen Chamber
  records of stage 601, 168 the two Portcrystal records, 680-684 five
  records in stages 210 and 220. The third word is the name index plus
  681 for 139 of 145 names that use one value, and 0xFFFF on some
  records; a few names use other offsets (698 for the shops 17-23, 688 for
  54-59). The first float lies in -180..180 and the second in 90..360,
  which reads as a facing and an arc in degrees, but this is a guess.
  Radii run from 100 to 26,000. All 23 files rebuild byte for byte from
  their parsed records. `inspect_place_areas` / `edit_place_areas` type
  position, radius, name and both floats and keep the two words (a name
  change keeps the name + 681 relation where a record has it).
- Not known: whether these areas are what puts a name on screen, what
  names a stage that has no area file (the Rift's "Beyond the Rift",
  entry 10, is not referenced by any area), and which of the two archives
  holding the name list is read. Candidate G marks entries 10 and 27 in
  every language in both archives to find out where the names surface.

Blank place names: slots 221-242 of the 277-entry list are a single
space in English, and no place area of any stage uses them. Of the
rest, 120 names are used by no place area; many of those are stage or
floor names shown elsewhere. Stage 100's region areas (Deos Hills,
Verda Woodlands and others) are circles of radius 7,500-26,000. Their
second word is name + 681. Small sites inside them (Windbluff Tower,
radius 300) mostly do not follow that pattern.

## Interior maps (M8, read-only survey)

Probe `map_survey.py`. Interior stage maps are textures in their own
archives under `nativePC\rom\map\st<N>\` (52 stage folders plus
`mmap_BKmap_ID.arc`): `map<N>_<RRCC>_ID.arc` for the map screen and
`mm<N>_<RRCC>_ID.arc` for the minimap, one rTexture each (32,788 bytes
decompressed in the files sampled). RRCC reads as a row and column of a
tile grid (stage 220 runs 0001 to 0506); `d<NN>` variants exist for some
tiles (perhaps door or discovery states). The Rift (stage 615) has no map
folder at all. How a tile maps to world coordinates is not decoded, so
maps cannot yet be redrawn for new ground; the TEX round trip
(`export_texture` / `import_texture_dds`) can already exchange a tile image.

Further checks (`map_tex.py`, `map_png.py`, `mlm_peek.py`): map-screen
tiles are 512 by 512 BC1, minimap tiles 256 by 256; stitched by RR (rows,
top to bottom) and CC (columns, left to right) the 32 tiles of stage 220
form the Gran Soren map. Landmark files (`rMapLndMarkPos`, `.mlm`, plain
XFS; for example `scr\st100\etc\st100` in `gui\GUIuGUIMap.arc` and the stage
archive) hold world positions with a place-name index (`NameID`, into
`map_placelist`), a target stage, an icon and a floor, but no map-pixel
calibration, and neither the stage 220 archives nor `game_main.arc` hold a
per-stage map parameter file. The tile-to-world mapping is presumably in
the executable, which is outside this work; it could instead be fitted by
aligning a stage's collision walls with its map image. A first attempt
(`map_fit.py`: wall-triangle centres of stage 220 against the darkest 20%
of map pixels, searched over scale, offset, flips and an axis swap) did
not converge: the best score, 54% of wall points on dark pixels, put the
walls in the most densely drawn corner rather than along the city's
outline.

A second attempt worked for Gran Soren (`map_fit2.py` to `map_fit5.py`,
`map_tile_render.py`, all scratch probes):

1. A two-way chamfer distance between the map's strong edges and the wall
   collision (bottom edges of triangles with |normal y| < 0.3), searched
   at 1/12 resolution over scale, offset, flips and an axis swap, finds
   the overall placement: no swap, no flips, the walls trace the city
   outline. Scoring only wall-to-edge distance is biased toward shrinking
   the walls into the densely drawn middle; the reverse term must cover
   every map edge, not just those inside the projected walls' box.
2. That fit is about 1,000 units off at tile level, and at higher
   resolution the score is nearly flat in scale, so it cannot settle the
   rest. A landmark does: the octagonal fountain collision lies at the
   centre of the place area "Fountain Square" (x 4310, z -2369), and the
   drawn fountain sits at stitched map pixel (1886, 1851). With that point
   fixed, scanning the scale puts the octagon, the boxes beside it and
   the building outlines on their drawings, and a tile 1,100 px away
   (0102) shows the city wall within 10 to 20 px of its drawing.

Result for stage 220: x = -17568 + 11.6 * px, z = -23841 + 11.6 * py,
where px, py are map-screen pixels counted from tile column 0, row 0,
512 px per tile (`map220_<RRCC>`). Rows follow +z, columns +x; no
rotation. The scale is good to about 1 to 2%; a second landmark would
pin it. A shortcut does not work: with the scale fixed at 11.6, searching
only the offset by the same edge score (`map_fit6.py`) ends 900 units off
in x and 1,900 in z for Gran Soren, because the dense line art offers
many false minima. Each stage needs a landmark (a feature whose world
position is known from collision or a place area, and its drawing on
the map) before its tiles can be redrawn.

Cassardis (stage 200) by the same method: the round well, a ring of wall
collision of radius 174 centred at x -762, z -698, is drawn at stitched
map pixel (1229, 1484). With it pinned the scale scan has an interior
optimum at 12.2; the well, the houses beside it and, three tiles away
(0404), the cliff edges all lie on their drawings. Result: x = -15756 +
12.2 px, z = -18803 + 12.2 py. So the scale is set per map (12.2 here,
11.6 for Gran Soren), not shared. Both are in
`map_tiles.KNOWN_CALIBRATIONS`.

The Encampment (stage 210): its square building on the knoll (wall
collision x -1971 to -1730, z -2454 to -2279) is drawn at stitched map
pixel (1361, 839); the scan settles at 11.46, and building corners and the
cliff ring on other tiles lie on their drawings: x = -17447 + 11.46 px,
z = -11981 + 11.46 py. Stage 230, Gran Soren after the dragon (the
fountain square a crater), shares stage 220's map frame exactly; stage 240
does not (its collision falls on drawn water) and is still to be measured.

The minimap (`mm<N>_<RRCC>_ID`, 256 by 256) is drawn in grey silhouettes
on its own grid (Cassardis: tiles 0002 to 0304 against the map screen's
0004 to 0505); the map screen's calibration at twice the scale does not
fit it, so the minimap stays uncalibrated and is not redrawn.

Tile suffixes are map floors: Gran Soren's `map220_0303d01` is blank parchment
except for one building's lower level with its stairs (13% of its pixels
drawn), and stage 240 has `u01` to `u03` and `d01a` tiles at many
positions. Surface ground is drawn on the plain tiles only.

### The open world's map

The open world's map (`map\st100`) is 8 by 8 tiles of 512 pixels: rows 00-07,
columns 01-08, and two `a` variants. Matching its edges against wall
collision found no placement (best two-way score 40.9, against 7 to 15 for
the interiors).

What does match is the picture itself. The map's pale clearings and paths
correspond to the minimaps' walkable (white) areas. A world mask was built
from every minimap tile, each over its terrain cell with row 0 at the south
edge. An FFT cross-correlation against the map's pale pixels was run over
eight orientations and scales of 40-140 units per pixel. Every threshold
gave the same answer:

- rows run along +z and columns along +x;
- about 116-118 units per full-resolution pixel;
- one offset.

A direct search around that (every 300 units, every half unit of scale)
peaks at 117.0-117.5 with the map's corner at about x -260,000,
z -140,000. That fits round numbers: 480,000 units over 4,096 pixels is
117.1875 per pixel, with the corner at exactly (-260,000, -140,000). An
overlay of the walkable mask at those values sits on the pale areas
everywhere the minimaps reach. In the code's convention (x at tile column 0,
with columns named from 01) the calibration is (117.1875, -320000,
-140000).

The map shows south at the top in these terms: smaller z is higher on the
image. Probes: scratch `worldmap_masks.py`, `worldfit/fit.py`,
`worldfit/refine.py`, `worldfit/overlay.py`.

The coarse fit of Cassardis (stage 200) gives a similar scale
(11.2 at 1/12, where Gran Soren gave 11.0), so the scale may be shared,
but each stage's offset differs and has to be found per stage. With a
calibration a map tile can be redrawn for new ground (`redraw_map_tiles`,
which has its own BC1 encoder); the open world's tiles now can be too.

## Zones (`.zon`)

Probes `zon_survey.py`, `zon_dump.py` and a class count over all archives.
An earlier version of this note said every zone file is an ambient-sound
zone; that came from looking at the first files only and was wrong.

Every distinct `rZone` file (523) starts with `zon\0`, the word
`0x77DF25C4`, a small number (0, 1 or 2 by class), the length of a class
name and the name itself; the body is not decoded and the reviewed XFS
reader refuses it (some bodies embed XFS further in). By class:

| Class | Files | Where |
| --- | --- | --- |
| OM | 102 | `scr\st<N>\etc\st<N>_om<NN>` in stage master archives (st100 to st706) |
| SoundTrigger | 84 | `sound\se\stage\st<N>\...\tri_bg_*` |
| SoundOcclusion | 80 | `sound\se\stage\st<N>\...\occ_*` |
| SoundGenerator | 78 | `sound\se\stage\st<N>\...\seg_bg_*` |
| Effect | 61 | `effect\zon\b_st<N>_00` |
| EffectWind | 54 | `effect\zon\k_st<N>_00` |
| EffectControl | 30 | `effect\zon\c_st<N>_00` |
| LightAndFog | 17 | |
| Character | 16 | |
| StrongWind | 1 | |

So zones also carry object (`OM`), lighting and fog, character and
effect regions, not just sound.

`OM` files, as far as read (48 in the stage master archives, all the same
shape): after the class name come the word `0x16A7FD63`, the 16-bit words
`0x97FF` and `1`, a zone count (10 in stage 210, 48 in stage 100, 100 in
stage 220), one small number per zone (1 to 6; perhaps a shape kind or a
number of shapes), 28 further bytes, and then an embedded XFS block whose
field names include `mZoneContentsArray`, `mGroupID`, `mFlgNativeData`,
`mZoneType` and `mInDoors`, followed by data with box-like float ranges.
Read as zones that group objects, with an indoor flag; the body after the
XFS header is not decoded. The Rift has sound and effect zones but no
`OM`, `LightAndFog` or `Character` zone. A place built inside an existing
stage keeps all of its zones as they are until the body is decoded.

## Music (M8, read-only survey)

Probe `bgm_survey.py`. `sound\stream\bgm\bgm` in `bbs_rpg.arc` (type
`0x167DBBFF`, magic `SRQR`, 32 KB) lists 125 music streams
(`bgm\wave\No_001` and so on, with variants such as `No_055_Intro`);
each event archive has a smaller `event_bgm` list of the same type. Stage
scripts choose tracks: stage 100 has FSMs called `bgm_call`,
`q0018_BGMrequest` and `...BgmChange`. The Rift's five scripts mention no
music, and no stage-to-track table was found in the archives, so what
plays in a stage by default is not established. A place built inside an
existing stage keeps that stage's music.

## New cells (registered but empty grid cells)

Read from the executable's strings (a read-only scan, no code analysis): it
holds 5,280 open-world archive paths. There are 1,320 for each of
`split`, `lot`, `split_sub` and `split_way`, so every cell of the full grid
m 40-72 by n 30-69 is named, for all four kinds. On disk the terrain
folder has 418 of those cells, and no file outside the grid. That leaves
902 cells that are registered and empty. 130 of them border land, and most
of those sit along the coast or in gaps inside the map: 48m48n has land to
its north (49m48n) and east (48m49n).

Of the shipped cells, 201 have all four archives, 110 lack only the layout
archive and 56 have the terrain archive alone, so terrain without a layout
or waypoints is an ordinary combination. The nearest edges of 49m48n and
48m49n towards 48m48n have no walls in their walked-on collision.

Shared pieces a new cell relies on:

- Terrain base-colour textures are not in the cell archives. They sit in
  `area_index03/04/05_high.arc`, the backdrop archives that cover the play
  area. The cell archive carries only the normal maps.
  In-game, 10 December 2026 (build 2364871, no co-op runtime): with NC1's cell
  deployed and Gran Soren's exits moved inside 48m48n, leaving the town stopped
  the game with a fatal "Failed open file ...\scr\st100\model\textures\Highest\
  f05_rock15_BM.tex". It stayed the same with the five base colours copied
  into the cell archive, and with them renamed to High and the material
  retargeted: the game asks for the Highest base colour itself and finds it
  only in an area pack, and arriving inside the new cell left none of them
  loaded. Arriving in shipped 49m48n loaded without error; the walk into the
  new cell from there is still untested.
- A changed `game_main.arc` with its edited entry appended at the end (as
  `repack` writes it) stopped the game while loading a save; the same entry
  written back in place (`repack(..., in_place=True)`, same size and layout)
  loaded.
- At runtime the Arisen's position is relative to a floating origin that moves
  in 10,000-unit steps: just outside Gran Soren's west gate, world = runtime +
  (-20000, 0, -10000), fitted to collision heights within 4 units.
- Far-distance terrain (`fm/fm_index00-14_*`) is in local coordinates of its
  own, one model per region, so a new cell has no far model.
- `splitfmfore` holds far versions of foreground objects, also per cell
  (`fmfore_50m42n`).

The layout archives (`lot`) of the open world hold only enemy groups
(523 entries named `st100_<cell>_e<number>`) and NPCs (134 named
`..._n<number>`). There are 2,281 enemy records and 559 NPC records. Record
identities are small numbers that count within each file: 30 of the 32
values in use appear in more than one file. The set numbers behave
differently: 279 distinct `e` numbers (0-291) over 523 entries, with the
same number in neighbouring cells. So a number probably names one
encounter set that spans cells. No such entry name appears among the
executable's strings. A record's only world position is `mPosition`, in
world coordinates.

Far models, read from data and the executable's strings only:

- `splitfmfore/f00-f09_fore.arc` hold per-cell far models named
  `fmfore_<m>m<n>n` in cell-local coordinates. Each has a material file
  and one more entry of type 0x257d2f7c. There is one archive per region
  the player is in, listing the cells visible from there: 174 of 194
  cells appear in several.
- Their vertices stand a median 1,215 units above the ground (10% below
  -346, 10% above 3,872). They are distant trees and objects, not
  terrain, so bare new land needs none.
- The executable builds the names `fmfore_%02dm%02dn` and
  `fmhill_%02dm%02dn`. No `fmhill_` model ships at all, so per-cell far
  resources are looked up by name and missing ones are tolerated.
- Far terrain is in the 15 `fm_index` region models, each in local
  coordinates of its own; where the game places them is not known. New
  land therefore has no far terrain and appears once its cell loads.

Detail archives (`split_sub`, 333 cells) hold a cell's objects: object
layouts named `st100_<cell>_<letter><number>` with `p` placeables (1,221
entries, 4,437 records), `t` target-only (1,017, 3,418), `s` lights (256,
13,234), and copies of the cell's `e` and `n` layouts. They also hold
every object model, material, collision file, sound and effect those
use, `ARCS` references to object archives, and a grass file `PGRS`
(type 0x11c35522, not decoded) named after the cell. All 20,511 object
positions lie inside their own cell, in world coordinates.

Grass (`PGRS`, type 0x11c35522, one file per cell in its detail archive,
330 files), partly read:

- Header: `PGRS`, u32 0x03050009, 0, 1, -1. Then seven floats (4.0,
  1000.0, 0.2, 1.0, 0.3, 1.0, 1.0; perhaps density, draw distance and
  scales), a u32 0, and the cell's box: min x, y, z and max x, y, z,
  cell-local in x and z with world heights.
- At offset 76 a chunk count (0-9; 96 files have none and are 191 bytes).
  The file ends with three length-prefixed grass model paths
  (`scr\st100\model\grass\...`); every file names exactly three.
- After the count come 16 bytes that look like a hash, a root box, and
  for each chunk two identical runs of 25 nodes of 48 bytes. Between the
  runs is a 28-byte header: a total, two type totals, the third type's
  count, then 0, 1, 3.
- A node is a box (min x, y, z, max x, y, z; empty nodes store an
  inverted FLT_MAX box) and three (start, count) pairs, one per grass
  model, into the chunk's instance block. Starts accumulate within a
  type, and each type's starts begin after the previous type's total.
- The instance block that follows (about 7 bytes per instance) is not
  decoded. Its 8-byte groups look like texture-compressed blocks rather
  than positions, so grass cannot be moved or generated yet. New cells
  get none.

How the game decides which cells to load is not known: it might open each
registered path and skip missing files, or keep a separate record of the
cells that exist. Candidate NC1 tells these apart. If the new land appears,
the grid's 902 empty cells are space for new land without touching the
executable.

## Stage registration (M5b) — status

The executable keeps archive paths in a data table of `{path, id}` records
(13,061 entries covering every game archive, stage archives included) that is
reached through a global rather than by direct code references. Stage-internal
resource names are additionally built from format strings such as
`scr\st%03d\etc\st%03d%s`. Work on registering a new stage ID stopped at this
point on 9 December 2026 and needs the owner's direction before it continues;
no hook or patch was written. M5a (replacing the payloads of an already
registered stage) does not depend on it.

## Offline validator base rates (9 December 2026)

`stage_check.scan_archive` over all 1,543 archives under `rom/stage`
(593 s; repeated with material files included): 16,711 MOD, 16,711 MRL, 7,518 LOT, 6,808 SBC, 3,250 MLM, 2,646 FSM, 309 WAY,
216 SCE, 197 GPL, 58 STP and 53 NAV entries checked, **0 refused**. Findings:
one layout with a repeated record identity (`st100_66m46n_t09`, identity
86), one navmesh with a single one-way link (`st200_nav`). No model has
float-position vertices outside its bounding box, every collision part's
tree covers its faces exactly once, and every waypoint link has a return
link, and no model names a material that its material file lacks. (Open-world cell archives also report placements outside the
collision footprint, because their collision is cell-local; the tool skips
that comparison for cell archives.)

All seven prepared stage-220 candidates validate clean against the
original archive, each differing only in its intended entries.

## Native trial candidates (prepared; no in-game observation yet)

The owner's current save is the Gran Soren inn save: stage 220, player at
about (5836.7, 550.1, -2837.5) per the registered checkpoint trace.

- **A — layout (M2/M5a)**: `stage220.arc`, layout
  `scr\st220\etc\st220_00m00n_p02`: the placeable 344 units from the spawn
  (`om8530`, record 2) cloned three times with identities 9000-9002 at
  x = spawn + 120/240/360, z = spawn + 150, same floor height. Built with
  `edit_stage_layout` + `edit_game_parameters` + `repack_asset_archive`.
- **B — collision (M6)**: `scr\st220\collision\st220h_mrg00` (168 parts,
  20,828 triangles, 16 groups) regenerated by `build_sbc` from its own
  triangles as a single part with the group flags preserved. Collapsing the
  parts drops the per-part group ids, so a failure here would not by itself
  condemn the writer; a part-preserving writer would be the follow-up.

- **C — custom geometry with collision (M4 + M6)**: a ramp (rising 120
  over 250 units) and a 250 x 250 platform on a clear strip about 340 units
  from the spawn, found with an occupancy grid over the decoded collision.
  The mesh is appended to `scr\st220\model\st220_md35` (59 -> 60 meshes,
  existing meshes unchanged, both windings emitted) by `append_static_mesh`;
  the structure's triangles are added to the regenerated collision with the
  floor's surface group. The new mesh copies mesh 56, the stone floor under
  the spawn: material `XfB_N_0__m00_89` (`st220_stone27` base and normal
  textures), group 0, all LODs, and it lies inside that group's bounding
  sphere. The first build copied mesh 3 instead, a roof-tile material with a
  cut-out texture (the note here that named `XfB_0__m00_1204` came from the
  wrong bit split); C, D and C2 were rebuilt on 9 December 2026.
- **D — custom geometry, mesh only**: the same model change without
  touching collision, to separate rendering from collision acceptance.

A cross-check between file-side decoding and native evidence: the decoded
collision triangle under the spawn is at height 550.0 with normal +y, and
the natively recorded player height at that checkpoint is 550.11.

- **E — appended collision part only**: the ramp/platform triangles added
  to the shipped collision as part 169 by `append_collision_part`; the 168
  existing parts, their trees, triangles, vertices and faces are copied
  byte for byte, and only the header totals, the new part and the top-level
  tree are written fresh. An invisible but walkable ramp if accepted.
- **C2 — custom mesh + appended collision part**: D and E together. This
  is the conservative form of C and should be tried before B and C.

- **D2 — existing mesh moved in place**: mesh 42 of `st220_md35` (713
  vertices, about 1,040 units from the spawn, LOD 1 only) raised 120 units
  by `offset_mesh`. No structure changes at all, only vertex positions and
  bounds — the fallback that separates "any geometry edit works" from "a
  new mesh works" if D does not render. It may be out of sight from the
  spawn. Its material is `XfB_0__m00_1160` (`st220_etc07` cut-out texture).
- **T - open-world terrain cell**: cell 49m47n regenerated from a 65 x 65
  heightmap with a 400-unit mound, collision regenerated with the shipped
  dominant surface, and three waypoint tiles draped with a 500-unit shift
  limit (11 nodes held). Rebuilt on 9 December 2026 so that the model's
  group sphere is refitted. Four archives; details in
  `private/native-trial/open_world_terrain_candidate.json`.

- **S - open-world cell sculpted in place**: `sculpt_terrain` with one
  brush (world (-25000, -5000), radius 3000, height 400) on stage 100: the
  cell archive (model and both collision files), its `split_sub` layouts
  and two waypoint tiles. No entry changes size or structure. Recorded in
  `private/native-trial/sculpt_S.json`.

B, C, E, C2 and T were rebuilt once more on 9 December 2026 after the
collision builders were changed to store the tree root box in chunk
headers.

S was rebuilt later the same day with placements following the ground,
and **L1** was added: one level brush at the same spot (radius 1,500,
flat within 800, level 38,500, default strength), recorded in
`private/native-trial/sculpt_L1.json`.

C, D, C2 and T were rebuilt a third time that day so their index buffers
join strips the way shipped models do, and **R1**, **R2** and **N** were
added for the Rift (stage 615; see "Anatomy of a small stage"), recorded in
`private/native-trial/candidate_R1.json`, `candidate_R2.json` and
`candidate_N.json`; **R3** (R2 with the old collision cut out first,
`candidate_R3.json`) followed with the collision cutter, and **G**
(`candidate_G.json`) marks two place names. With T2 (below), all sixteen pass
`scripts/stage_profile.py check`.

Checking every candidate's geometry against the installed stage in the
3D preview data (`candidate_diff3d.py`, without decimation) confirmed each
does what it says: the stage 220 ramp adds 12 triangles in the expected
box to the model, the collision or both; D2 lifts 742 triangles by 120; A
and B change no triangle positions; S and L1 move vertices only; R1 to R3
add their 512 or 8,192 triangles where intended. It also showed that T's
collision, generated from the terrain alone, drops all 773 non-floor
triangles of the cell's walked-on collision (0x2000 walls, 75 0x102090
walls and six 0x2050 walls reaching y 80,000). **T2** keeps them: the
installed collision with its 592 floor (0x1) triangles cut and T's terrain
added as a part, recorded in `private/native-trial/candidate_T2.json`.

**DM** (D plus the map tile redrawn with its ramp) and **P** (a PNG-imported
red tint of the stone texture `st220_stone27_BM`) test the map redraw and
the PNG encoder; recorded as `candidate_DM.json` and `candidate_P.json`.

Suggested trial order: A, D2, D, DM, P, E, C2, B, C, then R1, R2, R3 and N
(a riftstone is enough to reach them), then S, L1, T2, T, W1 (two cells rebuilt
together, `candidate_W1.json`).

Procedure: `scripts/native_stage_trial.py --target <archive> --asset <id>`
backs up saves, applies a journaled profile, launches the owned offline
game, publishes copied world state, and on stop always closes the game,
restores the profile and restores the save. Runs on 9 December 2026 applied
candidate A, reached the title screen three times (twice owned, once via
Steam) and restored cleanly with the save hash unchanged. **No stage load
was observed**: menu navigation needs the game window, which requires an
approval given at the desktop app.

## Open probes queued

- Resolved since first written: entry type `0x73850d05` is an `ARCS`
  archive reference, and WAY and NAV are decoded (sections above).
- Fields of the `ARCS` reference records; `.zon` beyond its XFS wrapper
  (all 471 files use XFS types or trailing data the reviewed reader
  refuses); `.sdl`, `.sap`, `.qct`, `.spn`, `.wfp`; node flag bits in WAY;
  surface group flag bits in SBC; the fourth normal byte and the UV
  convention of terrain-format vertices.
- Whether `index` collisions inside one LOT are tolerated by the engine —
  needs a native trial (M5 scope).

## In-game results, 10-11 December 2026 (build 2364871, no co-op runtime)

Method: the Gran Soren west gate exit (entry 7 in `game_main.arc`) moved to
shipped entry 9's position inside cell 49m47n, so leaving the town arrives on
the cell under test. Control with no other change: the player stands at
height 36453. A cell whose collision is not accepted shows as a load that
never finishes. Every run restored the installation and the save.

Accepted by the game (load finishes, the player stands in 49m47n):

- An in-place sculpt of the cell (model and both collision files rewritten by
  `refit_collision`, placements and waypoints following).
- The walked-on collision with every box rewritten (`rewrite_all`).
- The same file with a part appended, and with its main part rebuilt by
  `cut_collision` after one triangle was cut (fresh tree, single-triangle
  faces, generated edge bytes).
- T2's terrain model in place of the shipped one.

Two writer faults found and fixed on the way:

- Archive layout. A replaced stream appended at the end of a cell archive
  hung the load or lost the collision later in the table (the same fault
  stopped the game with an appended `game_main.arc`). Shipped archives are
  contiguous in table order; `repack` and `build_archive` now write that.
- Collision constants. A tree chunk with zeros at `BVHC` +0x04 and node
  +0x0c hung the load; with the shipped values (`247bb177`, `cdcdcdcd`) it
  loaded. The file header's +0x04 (`1421df77`) is written too. Slot
  arrangement inside nodes did not matter (two entries in slots 0 and 1
  loaded, although shipped trees always use 0 and 2).

New cells:

- NC1's terrain in registered-but-empty 48m48n loads and renders when
  entered from a shipped neighbour. Arriving inside it stops the game on a
  Highest base-colour texture (see the note on shared pieces above).
- The player has no ground there, before and after both fixes. That result
  comes from moving the player by writing the position, which does not make
  the game load collision at the destination by itself, so it is weaker
  than the 49m47n results; the mountainside between the nearest arrival
  point and 48m48n is too steep to walk.
- Lead, not decoded: `stage100.arc` entry `scr\st100\etc\st100h_` (type
  `6ee70eff`, magic `BBS`). Header: version 5, 36 by 33, n 30-66, m 40-73,
  1,188 entries, origin (-200000, -100000), the name pattern
  `scr\st100\etc\st100h_<m>m<n>n_mrg00`, then 1,188 u16 values in rows of
  m. Non-zero values follow the map of cells with walked-on collision
  closely but not one to one (361 of 418). If the game takes the set of
  cells with collision from this table, a new cell needs an entry here.

## New land works in game (11 December 2026)

Candidates NC14 and NC15: new land in empty cell 51m60n, the Gran Soren west
gate exit moved inside it. The party arrives, stands and walks across it,
over a generated hill, with the player's height within a few units of the
generated ground at every sample.

What it took, each step found by an in-game test:

- The game never reads a new cell's collision files. A valid one gives no
  ground, and an invalid one (which hangs a shipped cell's load) does not
  even stall. No data file lists cells with collision (`stage100.arc` and
  `game_main.arc` were searched), so the list is in the executable.
- Collision is cell-local without bounds, and an appended part is accepted.
  The new cell's triangles appended to the shipped neighbour's two
  collision files, offset by one cell, hold the player (`host_collision`).
  The same generated heightfield (8,192 triangles in one part) also held
  the player when placed in shipped 49m47n. Hosting from two or more cells
  away is not tested.
- Arriving inside a new cell stopped the game on a neighbour's Highest
  base-colour texture. The game falls back to a loose file under
  `nativePC\<resource path>.tex`; the 73 textures of the six area packs
  supplied that way (`area_texture_files`) let it arrive and run.
- Waypoint tiles on the new land make no difference to standing on it.

Not working yet on new land: the minimap stays blank and the place name does
not show. The world-map drawing is visible once the player has been there
(see the section on candidates NC41-NC44).

Other facts from these runs:

- `scr\st100\etc\st100h_` in `stage100.arc` (magic `BBS`) indexes the
  waypoint tiles, not collision: a 36 by 33 grid on the waypoint tile
  geometry (origin -200000, -100000; 9,722 by 9,697 units), one u16 per
  tile, smaller than the tile's node count.
- No empty cell borders detailed playable ground: every one lies behind
  backdrop terrain or sea, whose collision is a few dozen large triangles.
  New land is reached by arriving on it (a start point), not by walking in.
- Writing the player's position moves the player, but a destination far
  from loaded ground does not get its collision loaded, and leaving valid
  ground puts the player back at the last one. Position writes are a
  debugging aid, not a test of collision.

More from 11 December 2026 (candidates NC16-NC21):

- Arriving more than one cell from shipped land does not work: with the
  arrival two cells (NC16) or three (NC17) from the host the load never
  finishes (first read as "held with no ground"; NC49 shows the loading
  screen staying up). Walking there does work: see the section on
  candidates NC47-NC49. The builder lists such cells as `deep_cells`.
- `stage100.arc` holds `st100_all00`, a coarse model of the whole world
  that stays drawn under the detailed cells and runs through the empty
  ones. New ground lower than it was hidden under a dark surface. The
  builder now lowers the far vertices of every triangle over the block to
  just under the new ground (`lower_far_terrain`); raising them drew huge
  slabs, so it only lowers.
- Shipped playable terrain repeats its texture about 8 times per cell
  (backdrop cells once); the default for new land is now 8.
- A backdrop neighbour's visible model does not match its collision
  exactly, so new land fitted to the collision can show a step or gap at
  that border.

Objects and enemies on new land (candidates NC18, NC22-NC24, 11 December
2026): not working yet.

- Object layouts (detail archive) and an enemy group (layout archive)
  copied to new cell 51m60n do not appear in game; the player stood within
  a few hundred units of several records.
- A group in `st100_e/n/p/t` lists the layouts it loads as {stage, set
  number, split x, split z}, the last two being a cell's n and m (group 104
  of `st100_e` lists 100/104/49/50 for `st100_50m49n_e104`). A set file for
  a cell its group does not list has no reason to load. `gpl.add_layout_ids`
  appends ids; adding 51m60n to the groups of its sets (the enemy group
  keeping its shipped number) made nothing appear (NC23).
- The same layouts and their resources added to the shipped neighbour's
  detail archive under its name, with that cell listed in the groups, made
  nothing appear either (NC24).
- Not tried: the groups' area shapes (`mAreaHitShapeList`, life and kill
  areas) are world-space and still lie at the donor's location; a group
  cloned under a free number (292-294 in `st100_e`, 282-294 in `st100_p`)
  with its shapes moved to the new land is the next test.
- Two-material new ground (grass and rock) rendered with dark gentle
  ground and gaps in these runs; the one-material build (NC21) looked
  right. Not yet understood.

Objects on new land work (candidates NC25-NC27, 11 December 2026):

- The new cell's `s00` records (lights and the large static objects: trees,
  boulders, bushes) appended to the shipped neighbour's own `s00` layout
  appear on the new land. `s` layouts have no group in the GPL lists; the
  game loads `st100_<cell>_s00` for cells it shipped with.
- `host_objects` does this for every layout of a new cell's detail archive
  (merging into the host's layout of the same name, or adding it and
  listing the host cell in the set's group) and adds the resources;
  `new_land` runs it for `props` and no longer deploys the new cell's own
  detail archive. NC27 is built by `new_land` alone and shows the trees.
- The earlier "nothing appears" runs were confounded: the copied `p10` set
  loads only with progress flag 177, and enemy group 104 spawns only from
  20:00 to 04:00 and has a life area around its original place. Enemy
  groups on new land are still untested: 291 of 292 have conditions or
  life areas that must be cloned and moved.

Enemies on new land (candidate NC28, 11 December 2026): not working yet.
`gpl.clone_group` copies a group to a free number with its area shapes
moved. Group 104 of `st100_e` cloned as 292 (life and kill areas moved onto
51m60n, time-of-day condition cleared, layout id 100/292/60/50) loads
without a fault, and the copied layout was added to the neighbour's detail
archive as `st100_50m60n_e292`; no enemy appeared within 170 units of the
first record. Open: whether enemy layouts are read from a detail archive at
all (shipped ones sit in `lot` archives, and 50m60n has none), and whether
the game uses a group slot it shipped empty.

Also seen in NC28: with the ground shaped from another cell (`shape_from`)
and one material, the copied trees and rocks partly hang over places where
no ground is drawn, so part of the new cell's model is missing or culled at
some distance. Not yet understood; the hill-only build (NC21) drew whole.

A new cell's model is not drawn either (candidates NC29-NC35, 11 December
2026). This corrects the notes above that say the game draws it.

- With the new ground at 47,000, well above everything else, the player
  stood on the hosted collision with nothing drawn under them (NC31). What
  had looked like new ground in earlier runs was the far model
  `st100_all00`, lowered to 150 under it: blurry, dark, in large straight
  slabs. "Ground missing under the trees" and "dark two-material ground"
  were this too.
- The same heightfield added as one more mesh to the shipped neighbour's
  terrain model (50m60n, offset by one cell, in that model's own ground
  material, bounds refitted) is drawn, sharp and lit, with object shadows
  on it (NC32, NC35). `host_collision` now adds this mesh with the
  collision part.
- The new cell's own archive is not needed: without it the land loads,
  draws and holds the player the same (NC34). The game never reads it.
  `new_land` still writes it as the editor's record of the cell (heights,
  later edits, the cell showing as taken).
- The loose area textures are still needed: without them the load into the
  empty cell does not finish (NC33).
- Not the cause, but changed on the way: strips are now written with two
  indices per grid quad instead of six per triangle (8,448 instead of
  49,152 for a cell), and new ground takes the template mesh's usual
  fourth normal byte (51-63 on shipped ground, meaning unknown) instead of
  255.
- Height for scale: the sea is at y 30,000 (its models are in world
  coordinates); ground around Gran Soren is at 35,700 and up.
- Test pitfall: holding the player in the air with position writes while
  the engine re-bases its origin moves them by whole cells; the hover has
  to follow the read-back jumps. Landing after a long hold kills the
  character.

## Enemies on new land do not appear (candidates NC36-NC39, C0, C1; 11 December 2026)

Asset facts: all 523 shipped enemy layouts (`e`) and 134 NPC layouts (`n`) sit in the cell's layout
archive (`lot/m<M>/st100_<cell>_lot.arc`, 201 archives), byte-identical to a second copy in the detail
archive; enemy layouts have a third copy in the terrain archive, listed right after the collision
files. `st100_e` has 295 group slots and 292 groups: slots 292-294 are free, so at most three new
enemy sets fit. 77 groups are out at all hours with mTime 0 and hours 0-23.

In game, with the co-op mod off, same save (daytime):

- C0 (control): arriving at (115000, 1000) in 50m61n, the party is in combat within seconds.
- C1 (control): set `e147` of 50m61n shifted by (-1500, +1500) on shipped ground in all three
  archives, group untouched: combat at the new spot. Moved placements work on shipped ground.
- NC36, NC37: flat new land 51m60n; set `e104` of 50m49n copied as set 292 into 50m61n's layout,
  detail and terrain archives, group 104 cloned to 292 with its areas moved and listing 50m61n
  (NC37 also with hours 0-23): no enemy at the placement.
- NC38: the working set `e147` of 50m61n moved onto the new land (104600, 15000), group 147's kill
  area widened to 25,000: no enemy.
- NC39: the same set at the corner of the new land nearest its own cell (109000, 10400): no enemy.

So an enemy placed over a cell the game did not ship with is not set, whichever shipped cell's
archives hold its layout. Objects (`s`, `p`, `t`) hosted the same way do appear. Not tried: a
layout archive created for a shipped neighbour that has none (50m60n); NPC sets.

## Materials brought into a host model (candidate NC40, 11 December 2026)

MRL facts from 301 cell material files (1,867 materials): blocks are 16-aligned and in table order;
kind-1 command values are offsets inside the material's own block (3,999 of 3,999), kinds 0 and 2
carry other values, kind 3 binds a texture index; the record word at +56 is 0 or the offset of a
data area after the blocks (616 materials); the header word at +16 is 0xB46006D5 in every file.
So a record and its block can be copied to another file when the +56 word is 0.

NC40: new land 51m60n hosted by 50m60n, whose model has one rock material. The donor 50m46n's
grass material (`XfB__m00_1919`, format 0xD8297028, binds `f03_grass00_BM`) and rock material
(`XfB_N_0__m00_173`, format 0x5E7F202C) were added to the host's material list and material file,
and the hosted ground written as two meshes with the donor meshes' entry words and vertex formats.
In game: sharp lit grass, a rock hill, shadows of the party. The grass base colour is not in the
donor's archive; it arrived through the area textures new_land deploys as loose files.

## Minimap, place name and world map on new land (candidates NC41-NC44, C0; 11 December 2026)

- World map: works. On new land 51m60n the map screen's fog opens around the player as on shipped
  land, and the redrawn tile (`map100_0207_ID`) shows under it (NC43: a patch at arrival, a larger
  one after walking). Nothing shows before the player has been there, as everywhere else.
- Minimap: stays blank on new land in three forms: the tile in the new cell's own waypoint archive
  (earlier trials), the tile `mm100_1131_ID` added to the host cell's waypoint archive (NC41), and
  the same texture as a loose file `nativePC\id\minimap\st100\mm100_1131_ID.tex` (NC42). On
  shipped backdrop cells with an empty waypoint file (50m61n) the minimap does draw.
- Place name: the map screen kept showing "Pastona Cavern" while the player stood inside the new
  place area ("The New Hills", slot 221, radius 5,500): after arriving inside it (NC43) and after
  being moved in from outside its radius (NC44). The control says this is not about new land:
  arriving on shipped ground inside Cutlass Cape's area (C0) also left "Pastona Cavern". So the
  label is a state that an arrival or a position write does not update; what updates it (walking
  across a boundary, a banner event) is not established, and no trial so far tests the new name
  under that condition.
- The pause menu is driven with W/S and Return; the map is its middle entry. A key left held by a
  stopped helper pins the selection and makes the title menu automation time out.

## Doors and a real entrance to new land (candidates D1, NC45, NC46; 11 December 2026)

- **Where doors are.** A stage's doors are the records of the scenario file `stNNN_door` in its
  master archive (XFS, class array `mArray/mpArray`). Each record has `Param` (task and boot type,
  `mGsfNo`, `mStatus`), `Shape` (a name, facing checks, an area `mpZone`: a prism of `mVertex`
  corners with `mBottom` and `mHeight`, or a box or cylinder, and `mZoneBoundingBox`) and `Arg`:
  `mStageNo`, `mPosNo`, `mFadeType`, `mTouchType`, `mFlagNo`. `mStageNo` and `mPosNo` are the
  destination stage and the record number in that stage's entry file (`stNNN` in `game_main.arc`):
  Gran Soren's (stage 220 and 230) record 0 leads to stage 100 entry 7, the west-gate exit used in
  all earlier trials. The open world has 27 door records, 57 entry points.
- **Touch types seen:** 27, 28, 29, 31 and 33. Records with 33 have no facing check
  (`AngleFlag` false) and `mBootType` 4; one of them (record 5, to stage 300 entry 0) is a large
  area. Used here as the walk-in kind.
- **Appending records works.** `xfs_array.append_element` copies one element of an object array,
  gives its objects the next instance numbers (the header's count is the number of objects, numbered
  in file order), and grows the array count and the enclosing lengths. D1: door record 27 added to
  `st100_door` (a copy of record 5 with a 800 by 800 area on the west-gate arrival point) leading to
  stage 100 entry 57, a new record appended to `st100` at shipped entry 9's position. In game the
  party arrived outside the gate, the screen loaded at once, and the party stood at the new entry
  point (local 9365, 36453, 8376: the control position of GATE9). So a longer door array, a longer
  entry array and a door to the same stage are all accepted.
- **Onto new land and back.** NC45: the same door, entry 57 on new land in 51m60n at
  (104000, 38405, 14000): the party arrived on the new land with both pawns
  (`private/native-trial/NC45_door_arrival.jpg`). NC46 adds door record 28, an area on the new land
  1,500 units north of the arrival, leading to shipped entry 9: stepping into it loaded and put the
  party at entry 9. A door area on new land therefore works like one on shipped ground.
- **Debug note.** The local `tp` helper pins the position for four seconds; the fall speed builds
  up meanwhile and the player drops through the ground afterwards. `jump` (one write) does not.
- Not tried: a door with a prompt (touch 29) and facing check, door models, doors from other
  stages onto new land (the file side is the same), entry numbers above 57 in other stages.

## New land more than one cell deep (candidates NC47-NC49; 11 December 2026)

- **Walking in works.** NC47: a strip 51m59n + 52m59n (52m59n has no shipped cell among its eight
  neighbours; both cells' collision and ground mesh hosted in 50m59n). The party arrived on 51m59n
  through a door, crossed into 52m59n and stood and walked to its far edge, y within 0.1 of the
  generated ground at 23 samples 500 units apart, grass drawn, pawns following
  (`private/native-trial/NC47_two_cells_deep.jpg`). NC48: four cells, 51m59n to 54m59n (the last two
  hosted in 52m61n, two cells away diagonally): standing at 31 samples 1,000 units apart to the far
  end of 54m59n, and walking there (`NC48_four_cells_deep.jpg`). So a host stays loaded, or its
  collision and model stay in use, well beyond the neighbouring cell once the player is in the area.
- **Starting there does not.** NC49: the same strip with the entry point on 52m59n: the loading
  screen stays up (over a minute), the player's position stays the raw world position of the entry
  point. A save made on 53m59n (pause menu, save and return to title, load game) does the same: the
  load never finishes. A save made on 51m59n, next to shipped land, loads normally and the party
  stands on the new ground.
- **What the tool does with it:** cells more than one from shipped land are built and hosted as
  before and listed as `deep_cells` with a warning; an entrance refuses an arrival on one.
- Open: whether anything loaded stage-wide (the master archive's `st100_00m00n_p01` object layout,
  whose record type has `mIsOnSplitAreaIgnore`) can give a deep arrival ground to load on.
- NC50 (the product path end to end): built by the viewer's New land request alone, saved as a
  named candidate: 51m60n with grass and rock, the 161 objects of 50m46n, a door on the west-gate
  arrival, entry 57 on the land, a door back to entry 9. In game the party arrived among the trees
  (`private/native-trial/NC50_viewer_built_land.jpg`) and the way back worked.
- Place name, one more try (NC51): a 2,000-radius area "The New Hills" on new land 51m59n, the
  party arriving 800 outside it. Crossing its edge in 175-unit position steps showed no banner. A
  walked crossing was not achieved (the scripted walk left the land twice), so the name is still
  unseen and still not excluded.

## Stage-wide enemy sets and new land (candidates NC52-NC56, 11 December 2026)

Asset facts: the stage master archive `stage100.arc` holds 13 enemy layouts named for cell 00m00n
(`st100_00m00n_e<group>`), whose groups list layout id (100, 0, 0). They are placed anywhere in the
world. Records have a flag `mIsOnSplitAreaIgnore`; it is 1 in 10 of the 34 stage-wide enemy records
and in none of 773 cell enemy records sampled.

In game, co-op mod off, daytime, set 25 (16 goblins, out at all hours) copied as
`st100_00m00n_e292` with group 25 cloned into free slot 292 and its areas moved:

- NC53 (control): placed on shipped ground by the west gate of Gran Soren: goblins at once. So a
  new group in a slot the game shipped empty, with a new stage-wide layout, works.
- NC52: placed on new land 51m60n, 1,200-5,000 from the arrival: no enemy.
- NC54: placed within 700 of the arrival on new land, with waypoint tiles built and linked: no enemy.
- NC55: as NC54 without waypoints, `mIsOnSplitAreaIgnore` set to 1 on all 16 records: no enemy.
- NC56: placed on the shipped neighbour 50m60n (a cell with no layout archive), 400-1,000 from the
  border of the new land, heights from the shipped ground: goblins are there and the party fights
  them at the border (seen twice). Whether they walk far onto new land was not seen; both fights
  ended within seconds.

So the enemy is not set when its own place is over a cell the game did not ship with, whatever
archive or layout kind holds it; a place just across the border on shipped land works and needs no
cell layout archive. With three free group slots, up to three such sets can guard the edge of new
land.

- NC57: the same set on new land 51m59n, one of the empty cells that ship a waypoint archive of
  their own, within 700 of the arrival: no enemy. A shipped waypoint archive does not make a cell
  count for enemies.
- NC58: built by `new_land` alone with `entrance` and `guards` (set 25 at (104000, 9300), any hour):
  arriving 700 inside the new land and stepping to its edge, goblins attack the party there.
- NC59: the example spec of `scripts/new_land.py` (hill, name, door in, door back, guards) built with
  the script: the party arrives through the door, and walking into the door 2,000 further in
  takes it back to shipped ground.

NPC sets (candidates NC60, NC61, 11 December 2026): the master archive has 35 stage-wide NPC layouts
(`st100_00m00n_n##`) under groups of `st100_n` (295 slots, 127 groups); nearly all load on a flag.
Sets 4 and 37 were copied to free number 8 beside Gran Soren's west gate with the load flag,
scenario window and script set-condition cleared: no extra NPC stood there either time. A copied
NPC set does not appear the way a copied enemy set does; not followed further (an NPC is probably
tied to its own id and schedule).

- NC62 (stage-wide enemy sets, continued): set 147 of cell 50m61n (six records, em8600, em8900,
  em9000) copied as stage-wide layout `st100_00m00n_e292` with its group cloned to 292 listing
  (100, 0, 0), placed on 50m60n at the border of new land: the party fights there and gains
  experience. So a cell's enemy set works as a stage-wide copy.

## A rebuilt scenery cell takes enemies (candidates NC63, NC64, 11 December 2026)

78 shipped cells have a terrain archive but no waypoint tile and no layout archive (for example
52m61n, 52m62n, 53m62n, 48m61n and the west and north rims). 52m61n was rebuilt with
`replace_world_region` (flat at its median height 36,200 with a 900 hill, edge blend 2,500), a door
at Gran Soren's west gate leading to a new entry point at (114000, 24000), and stage-wide set 25
copied to 1,500 east of the arrival, its heights read from the rebuilt ground.

In game: the entry point loads, the party stands on the drawn new ground, and the sixteen goblins
are there and fight on the cell. The blurred slope seen from the arrival is the border ramp up to
the old mountain (up to 3,000 units of change over the 2,500 blend), not the far model: lowering
the far model under the cell (NC64) changed nothing visible. Not tried there: saving and loading,
waypoints for the enemies (they fought without any), the minimap.

Corrected by NC65-NC67 (11 December 2026): the blurred slope is not the border ramp. It stood at
the arrival itself, in the middle of the flat ground. Sinking all fifteen `fm/fm_index` models by
200,000, high detail (NC66) or low detail (NC67), changed nothing. The six `area/area_index<NN>`
packs (high and low) each hold one model `st100_area<NN>_h|l` in world coordinates covering a whole
region (area30: x 10,000 to 140,043, z -80,000 to 40,000), and that model stays drawn where a cell
is loaded. Lowering its vertices over the rebuilt cell to 150 under the new ground removed the
slope (NC65, `scenery_area.lower_area_models`).

The scenery cell's own collision is 18 triangles in `st100h_` and 17 in `st100e_`, reaching across
the cell borders (box x 0 to 10,250, z -680 to 10,000). `replace_world_region` cut only floor
triangles wholly inside the cell and rebuilt only `st100h_`, so old surfaces stayed 1,400 above
the new ground. With `cut_walls` every triangle inside or reaching into the cell goes and both
files get the new ground; the arrival then has one surface. NC65 was built by `scenery_area` in
one call (materials auto, hill, door, way back to entry 9, set 25 with any_hour): clean ground,
goblins fought on it, the way back worked.

NC68 (11 December 2026): a block of two scenery cells, 52m61n and 52m62n (`cells_n` 2), with a
hill, a hollow, set 25 on the first cell and set 147 of cell 50m61n on the second. Both cells are
solid drawn ground with no seam, and the second set (a giant spider) is on the second cell. Saved
from the pause menu at (124531, 36200, 25013), returned to the title and loaded: the party stands
at the same place on the rebuilt ground. The pause-menu map shows blank parchment there with the
player marker; the minimap is blank.

NC69 (11 December 2026): the one-cell area with `map` (world map tile `map100_0207` redrawn from
the rebuilt cell) and `waypoints` (new tiles 52m61n, 52m62n, 53m61n, 53m62n, each with a minimap
texture `mm100_<number>`). The pause-menu map shows the area's drawing, with contour lines, in the
part the party has walked; the rest stays parchment until explored, as on shipped land. The
minimap stayed blank everywhere on the area, so the game showed no sign of reading a waypoint
tile added under a name it ships none for, on a scenery cell just as on new land.

NC70, NC71 (11 December 2026): objects. Scenery cell 52m61n ships no detail archive (its scenery
neighbour 52m62n does). A new `st100_52m61n_sub.arc` with the 161 object records of 50m46n moved
onto the rebuilt ground showed nothing in game (NC70), as for new cells. The same records appended
to the layouts of shipped neighbour 51m61n's detail archive (`host_objects`, 566 resources added)
put the trees, crates and bushes on the area, with the goblin set fighting among them (NC71).

## The place-name banner and the packed message file (candidates NC72-NC75, 11 December 2026)

A place area (radius 2,000, copied from region record 0, third word name + 681) was added on the
rebuilt scenery cell 52m61n and the party walked into it from the arrival 3,000 away.

- NC72: the area points at blank slot 221, named "Ashen Flat" in `map_placelist` of `bbs_rpg.arc`
  and `bbsrpg_core.arc`. About three seconds after crossing the edge a dark band appears at the top
  of the screen for some four seconds, with no text. Walking out and in again soon after shows
  nothing; a fresh start shows it again.
- NC73: the same area pointing at shipped slot 27: the band reads "Gran Soren". So place areas
  work on a rebuilt cell, and a walked crossing is what shows the banner (arrivals and position
  writes never did, NC43, NC44, NC51).
- NC74: slot 27 changed to "Soren Test" in both archives, in every language: the band still reads
  "Gran Soren". The banner does not read those tables.
- A byte search of every file under `nativePC` for a region name finds it in the two archives and
  in one loose file, `rom/message/message.pck` (19 MB). Layout: magic 0x58284039, entry count
  9,684, then (key, offset, size) rows sorted by key, entries back to back in that order, each a
  GMD table whose word at byte 8 is the language (0 jpn, 1 eng, 2 fre, 3 spa, 4 ger, 5 ita,
  7 zht). The file rebuilds byte for byte. It holds 14 place-name tables: per language the
  277-string list, equal to the archive table except for the label pointer words, and an older
  276-string list.
- NC75: slot 221 set to "Ashen Flat" in all 14 tables of the pack as well: the band reads
  "Ashen Flat". `name_place` now writes the pack (`message_pack.py`), the offline check compares a
  pack candidate table by table with the installed pack, and profiles accept that one loose path.

- NC76: the same on new land (empty cell 51m60n, circle of radius 2,000 at the block's centre,
  arrival 3,600 away): no band and no text in two runs, the party walking in and across the circle
  for about 40 seconds. Place areas join enemies and the minimap among the things that do not work
  on a cell the game ships no files for. The walk helper also steered badly there (it overshot the
  target and circled), so the crossing was slower than on the scenery cell.

- NC77: slot 27 renamed to "Soren Test" by `rename_place`, which writes the pack too, with a place
  area on the scenery cell pointing at 27: the band reads "Soren Test". This is NC74 with the pack
  written, so the pack alone decides the banner text.

## Walking between a scenery area and the shipped world (NC75, NC78, NC79, 11 December 2026)

52m61n shares its south border with walked cell 51m61n. With positions followed through the
engine's origin shifts (world z 20,000 is the border):

- Out: the party walked from the area's flat down the blend zone and across the border onto
  51m61n's mountainside, in every run. There is no unseen wall on the border.
- In: at x 115,200 to 116,500 the party climbing north stopped about 30 short of the border and
  slid back, in NC75, NC78 (waypoint tiles added) and NC79. At x 118,000 it crossed north to z
  20,606 once (NC78). No collision file under `stage100` holds a wall there; the triangles on both
  sides of the border at the stopping place slope 40 to 59 degrees, the old mountainside, which the
  blend zone keeps near the edge. So the border is open and the old ground's steepness decides
  whether it can be climbed; this cell's south side is a mountainside along its whole length.
- Along that border the new collision stood up to 61 above the neighbour's between the points of
  the 33-point grid the blend ran on. The blend now runs at the 65 points a cell is built with
  and, when the old collision is cut, against the surrounding cells' collision: the largest step
  between x 115,000 and 117,500 fell to 25. It did not change the result above.
- NC80: of the 55 scenery cells beside a walked cell, 48m61n's north border is the most level but
  the cell has no terrain model of its own (collision only), so it cannot be rebuilt. 45m51n was
  built at 45,600: its east border with 45m52n lies between 45,550 and 45,900 for half its length.
  The party walked from the arrival at (17,500, -47,000) east to (21,763, -47,048) in 45m52n and
  back to (17,608, -46,987). `walked_borders` (the `borders` of a scenery area's result) scores
  each such side offline; it gives this stretch as passable and the place on 52m61n where the
  party slid back as not.
- NC83: 45m51n again with `base_height: "border"` (45,563 chosen from the east side), a place
  name, enemy set 25 and the objects of 50m46n. Banner "Highmoor" on walking into the circle and
  the goblins on the hill: both work on a second cell. The objects did not show. 45m51n is one of
  22 scenery cells that ship a detail archive; its archive has textures and no layouts, and
  records added to it are not read.
- NC84: the same with the objects hosted in 46m51n's detail archive, which holds layouts: the
  trees, bushes and rocks stand on the area. The host is now the nearest cell, the rebuilt one
  included, whose detail archive already holds layouts.
- NC85, an island: sea cell 60m53n has a seabed model at 28,660, a main collision file holding
  only a water sheet (two triangles, group flag word 0x600, at 30,000) and a second file with the
  seabed as floor. The rebuild needs a floor group to add ground to; for a file without one, when
  all old triangles of the cell go anyway, the file is now written fresh with the new ground alone
  (`build_sbc`). The edge blend takes the old layer nearest the new height, here the water sheet,
  so the ground ends at the water line. In game the party arrived on sand at 30,532, walked over
  the 900-high hill, down to the edge at 30,040 where sand meets water in a straight beach, and
  on into the sea of the next cell, where the Brine took it and it woke on the mainland.
- NC86, borrowed ground: a cell's material file binds normal maps held in the cell archive and
  base colours held in area packs (50m46n: `f03_grass00_BM` and `f05_rock15_BM` in packs 03-05,
  `f05_rock15_NM` in the archive). `ground_from` copies the donor's grass and rock materials into
  the rebuilt cell's model and material file, its archive textures into the cell archive, and the
  pack textures in as loose files. In game the island on 60m53n was green; no load stop.
- NC87: the island across two sea cells with objects hosted in 61m52n's detail archive, an enemy
  set and a name all at once (13 archives and files). Arrival among pines and rocks on grass;
  the goblins stood on the hill at 41,000 / 104,000. No object host exists near 60m54n.
- NC88-NC92, island edges and arrival. (1) Grid points on the block's border belong to the cell
  beyond; where that is an empty cell no old ground is found there, so the border row kept the
  full height and stood out of the sea as a rim one grid step wide, drawn in rock (seen in NC89
  on the east side of 60m54n). `blend_edges` now takes the old surface just inside the border
  for such points; NC90 shows grass running into the water. (2) An object host two cells from
  the cell (tried with a temporary option, not kept) showed nothing on the cell. (3) Arriving
  by door directly on 60m54n never finished loading: with objects, without, and with all 73
  area textures loose. Arriving on 60m53n and walking onto 60m54n works. Cause not found.
- NC93-NC98, far view. No region model has geometry over the sea cells and the world far
  model `st100_all00` (stage100.arc, eight meshes, all in a writable format) has none within
  20,000 of the island, so an island is not drawn from a distance. `far_view_models` appends a
  17 by 17 copy of each rebuilt cell's ground, 150 lower, to every region model whose box holds
  the cell and to `st100_all00`. With the region models alone (NC96) the sea towards the island
  was empty from entry point 39 at 21,955 / 132,344. With the far model too (NC98) the game
  loads and the island plays as before; the view from the coast could not be repeated (the walk
  helper ends between rocks facing inland, mouse turns of the camera jump), so whether the
  island shows is open. Entry points for doors are the records of `st100` in game_main.arc
  (entry 82 of the start-point listing), not those of the restart file, which has its own
  numbering: to_entry 39 is 21,955 / 32,314 / 132,344.
- NC99-NC110, far view settled. A new entry point takes a facing angle `atan2(dx, dz)` towards
  a target (+z is south on the map), and the camera starts behind the party, so a door to such
  a point gives a repeatable view. Line of sight was first checked against the collision
  heights: entry point 39 clears the island's hill by about 120 units, which is why NC96 saw
  nothing. From 22,500 / 127,500 (2.8 cells) the island is drawn with its objects with or
  without `far_view`: the game draws the cell's own archive at that range. From 40,000 /
  147,500 (4.25 cells) the island's hill shows only with `far_view`. Test shapes told the
  models apart from the coast: the region high model and `st100_all00` both drew theirs, the
  region low model's did not appear. In one comparison the island sat exactly behind the
  Arisen's head; turn the angle a little off the target.
- NC111, why an arrival on 60m54n never loads. Of the 418 shipped cells, 17 have no detail
  archive (`split_sub`) in their 3 by 3 neighbourhood: 47m35n to 50m35n, 55m37n, 56m39n to
  56m41n, 60m54n, 70m44n to 70m51n. Every arrival that worked (45m51n, 60m53n, new land beside
  shipped cells, the coast points of NC99-NC110) had one. A door to a new entry point on
  70m51n, with nothing else changed, stayed on the loading screen like 60m54n did. So the stall
  is the game's and not the rebuilt cell's; which file of the detail archive the loading waits
  for was not looked into. `entrance_step` refuses such an arrival and `add_entrance` warns.
- NC113-NC115, grass. The grass file in a cell's detail archive (type 0x11C35522, magic `PGRS`,
  `scr\st100\model\grass\grass\st100_<cell>`) is decoded as far as planting needs: a header
  (0x34 bytes, four variants shipped), the box of all grass, a block count (0 to 9; 96 of the
  330 files have none), then per block 60 bytes (four unknown words, box, tuft counts of the
  three kinds, a flag word, a float), 25 nodes of 48 bytes (a 5 by 5 grid, x outer: box and
  first tuft and count per kind), 28 bytes (a word, total, counts, 1, 3), the 25 nodes again,
  and the tufts, 64 bytes each, sorted by kind and node. A footer names the three kinds'
  textures (`f00_graR60` and so on). A tuft is eight vertices of eight bytes; bytes 0 to 2 are
  x, y and z as fractions of the node's box (against the collision ground: median error 0.5
  units), byte 3 carries the vertex number, the rest is looks and is copied from shipped
  tufts. Coordinates are the cell's own. In game: a block appended to 61m52n's file with its
  boxes moved onto 60m53n drew its grass there (so blocks may lie outside the file's cell, more
  blocks than shipped are accepted, and the unknown words may repeat); 15 blocks in one file
  (6 shipped, 9 planted) work; tufts kept two cells from where they stand are not drawn.
- NC118-NC122, a tower and a forest. Plain triangles appended to a rebuilt cell's terrain model
  as one more mesh (6,786 triangles, every face with its own vertices, in the rock mesh's
  material and vertex format) and to both collision files as one more part in the floor group
  are drawn and stood on 300 m above the ground: the model's box may be far taller than a
  cell's ground, and the party and pawns follow a ramp of gradient 0.28 (0.35 at its inner
  edge) for 15 turns without a waypoint under them. UVs are 16-bit floats, so each face drops
  the whole turns of its texture coordinates. A column added to the region high model and to
  `st100_all00` showed from 4.25 cells away. Trees are `s00` layout records (type 46) named
  after their model (`om0524_50m46n_U119`); copies of such a record with a new identity,
  place, `mAngle/1` and `mScale` appended to the host's `s00` are drawn, and a scale of 2.5
  on all three axes drew the tree 2.5 times as large. Copies keep the pattern's name, so many
  records share one; nothing went wrong with that. Tree-shaped `om05` models: 36 kinds over
  the shipped detail archives.
- A walk cut short by killing the helper left a movement key held down, and the next start's
  menu presses then chose "Exit Game" over and over; the launcher helper now releases the keys.

One run of NC74 closed by itself 84 seconds after the game started, before any input; the same
candidate ran normally on the next start. Not explained.

## Walking between new cells does not work (DEEP1, DEEP3; 13 December 2026)

Two strips of eight new cells (`cells_m` 8, flat at 38,400): 51m60n to 58m60n and 51m59n to 58m59n,
the west-gate entry point moved onto the first cell, the party sent south with real key presses
(`border_walk.py`). In both the party stopped at runtime z 9,465 (world z 19,465), 535 short of the
border to the next new cell, and stayed on that line for minutes while moving freely along it; towards
the empty cell to the west it stopped at runtime x 535 (world x 100,535 and 90,535). Towards the
shipped cell 51m61n it went on to world x 109,959. The built collision files of the three hosts hold
only level faces near those lines, and no shipped collision reaches them, so the stop is the game's:
it keeps the player out of cells it ships no terrain for, at 535 units from their border.

This corrects the NC47-NC49 reading above. Those crossings were made with `step.py`, which writes
the player's position; the run took three and a half minutes including the launch, far less than
walking four cells takes. What NC47-NC49 show is that the hosted ground is drawn and solid out
there, not that it can be walked onto.

`scr\st100\etc\st100h_` in `stage100.arc` has entries over both strips (it indexes waypoint tiles,
which the game ships over sea as well), so it is not what decides this.

## Why enemies cannot stand on new land (EL1-EL11, 13 December 2026)

Method. A local read-only helper outside the repository lists the game's actor registry (the one
`world.js` samples inside the reviewed provider: count and table of the manager, each actor's class
and position), so "no enemy seen" could be told apart from "no enemy exists". Positions are relative
to the game's moving origin; on 51m60n the border to shipped cell 50m60n is runtime z 0.

- EL1: set 25 copied to shipped ground at (104000, 9300), party arriving at (104000, 10900) and
  standing still. Ten goblin actors exist at once and move towards the party. Over six readings in
  35 s the furthest was z -6; none crossed.
- EL2: the same with `waypoints` and `link_waypoints`. Furthest z +2, none further. (The tile for
  51m60n is a new cell's file, which the game never opens, see EL8; but scenery cells have no
  waypoint tile either and enemies walk there, so tiles are not what stops them.)
- EL11: the same with `mIsOnSplitAreaIgnore` 1 on all sixteen records. Within 15 s five goblins
  stood at z 0 or z 2 and stayed there for the remaining 40 s: a position limit on the line, not a
  choice of the creature's.
- EL3: the set placed on the new land with the flag set: the registry holds four actors, the party.
  No enemy actor is made, so nothing is hidden, fallen or culled.
- EL2, EL5: the player. Walking north off the new land crossed into 50m60n (the origin moved one
  cell). Put 350 north of the border on shipped ground and walked south with key presses for 40 s,
  the player stopped at z 9,465 of 50m60n, 535 short of the border, moving freely along that line:
  the same hold DEEP1 and DEEP3 found between new cells. Every earlier stay on new land began at
  an entry point.
- EL8, EL9: does the game open a new cell's own archive? `st100_51m60n.arc` was held open with
  share mode 0 from before the save loaded: arrival and play on the new land were unchanged. With
  shipped `st100_51m61n.arc` held the same way the open world never finished loading. So the game
  does not try to open the archive of a cell it did not ship; which cells exist is its own record,
  not the files present. (EL6, EL7 tried to read this from file access times: no use, the times
  did not move for cells the game certainly loaded.)
- EL5: harpy set 283 of 51m52n as `guards` at the same border: no actor. This is the MON7-MON9
  result again (a creature kind from elsewhere is not set), not a border effect.
- EL4, EL10: guards beside new land on 51m59n and 57m47n, two of the 26 empty cells that ship a
  waypoint archive. Neither run was usable: in EL4 the party was falling below the world when first
  read, at runtime x 535; in EL10 the goblins slid down the mountainside north of the border and
  were put away at its foot.

Is that record in an asset? A search of every archive entry outside the sound, voice and movie
folders (188,189 entries; textures, models and sound banks left out) and of the loose files looked
for the set of shipped cells, for each of the four archive kinds, as byte flags, bit flags, 16- and
32-bit flags in both grid orders, as lists of cell numbers and as cell names. Nothing: two single
48-byte coincidences in an event file and a GUI file, and no entry that matched a second stretch of
the grid. (The 32-bit and 0xFF patterns were too plain to count: they match runs of zeros.)

Conclusion: characters are kept out of cells the game did not ship. Enemies are held on the border
line and are not created beyond it; the party is held 535 short of it and gets onto new land only
through an entry point. Nothing in the asset files decides this.

## The minimap on new land, and more on enemies (EL12-EL21, 13 December 2026)

The minimap. `st100_51m59n_way.arc` is one of 26 waypoint archives the game ships for cells with no
terrain; 17 of them carry a minimap tile (`id\minimap\st100\mm100_<100 (m - 40) + n - 29>_ID`), 14
with nothing else in the archive. With new land on 51m59n the minimap disc was light instead of black
(EL14, EL16): the game was showing that shipped tile. EL15 put marked tiles (a checkerboard, a solid
corner at image row 0, column 0, and a diagonal) into all four waypoint archives over the cell:

- the tile replacing shipped `mm100_1130` (51m59n) showed, ending exactly at the terrain cell's east
  and south borders, the diagonal running from the north-west to the south-east: a tile covers the
  terrain cell of its name, columns along x, rows along z from the smallest z;
- the tile in the new file `st100_51m60n_way.arc` did not show;
- the tiles added to shipped `st100_52m59n_way.arc` and `st100_52m60n_way.arc`, which hold
  waypoints but had no tile, did not show.

So the game shows the 331 tiles it shipped and no other; which tiles exist is its own record, like the
terrain cells. `new_cell_minimap` redraws a shipped tile from the ground and `new_land` does it for
each new cell that has one (EL17). The 17 cells: 48m55n, 48m56n, 51m59n, 51m63n, 53m59n, 54m59n,
59m40n, 64m56n-64m59n, 65m56n-65m59n, 66m52n, 67m52n; nine touch shipped land. The 78 scenery cells
ship no waypoint archive and so no tile.

Enemies, continued.

- EL12, EL13: a goblin moved onto new land by writing its position. Without `mIsOnSplitAreaIgnore`
  its actor was freed within a second and a fresh one set at its record. With the flag it stayed,
  snapped to the new ground, and stood still while the others stayed pinned on the border. The game
  removes an enemy that is on a cell it did not ship unless the record says to ignore that; the flag
  lifts neither the border hold (EL11) nor the refusal to set a record there (EL3). These moves are a
  debugging aid outside the repository, not something a tool does.
- EL16: enemies set on 51m59n do not appear either. A shipped waypoint archive and minimap tile do
  not make a cell count for enemies.
- No shipped record stands over an empty cell. Every layout of the open world (the master archive,
  201 layout archives, 333 detail archives; 23,481 records of 40 classes with a position) was read:
  none lies in a cell without terrain. `mIsOnSplitAreaIgnore` is set on 10 enemy records and 124 NPC
  records, all over shipped cells.
- A second asset search, wider than the first. Every archive entry and loose file outside sound and
  video (about 68,000 entries, 1.4 GB unpacked) was searched for a list or grid of cells
  that matches the shipped terrain set, the minimap set, the waypoint set, the detail set or the
  layout set: cell numbers as byte pairs, 16-bit or 32-bit pairs in either order and with the
  origins 0, 30/40 and 29/40, the minimap number, m * 100 + n, grid indices, float pairs of cell
  origins or centres, names in text, and one value per cell in byte or bit grids 40, 64, 100 or 128
  wide in either order with 1 to 8 bytes per cell. The only matches are the three group lists
  already known (`st100_e`, `st100_p`, `st100_t`, which follow the layout archives). No file lists
  the cells that have terrain or the tiles that have a minimap.
- `scr\st100\etc\st100h_` in `stage100.arc` (the waypoint index) has non-zero entries for 404
  tiles, 117 of them tiles with no waypoint archive at all, so it is not a list of what exists.
- The per-cell far models (`splitfmfore/f00_fore.arc` to `f09`) cover 194 walked cells, all with
  terrain; nothing there for empty cells.
- EL20 (and EL18): a named circle on 51m59n showed no banner.

## Everything on one cell, and NPCs (EL22-EL26, 13 December 2026)

Scenery cells with a minimap. Of the 418 cells with terrain, 43 ship a waypoint archive that holds a
minimap tile and no waypoint (39 with the tile alone, 4 with an empty waypoint table) and have no
layout archive. Nothing walks there, so they are scenery like the 78 cells with no waypoint archive,
but the game shows a minimap on them. `world_cells` lists them as `scenery_minimap_cells`, and
`scenery_area` takes them without `allow_walked` and redraws the tile. EL22 (60m52n, open sea south
of the capital): enemies, the place-name banner and the minimap all work on one rebuilt cell.

NPCs. A copied NPC set did not appear in NC60 and NC61. The reason is in the records, not the place:

- 163 of the 328 shipped NPC records name a script (`mFSMPath`), an XFS state machine among the 279
  in the master archive; 161 have none and are placed by the NPC's day schedule (`mUse24Schedule`).
- A record with a script is created where it stands, on shipped ground and on a rebuilt scenery cell
  alike (EL23), under a stage-wide layout `st100_00m00n_n<group>` and a clone of its group in
  `st100_n` with the load flag cleared. A record with no script is not created that way (EL24).
- The guard's script (`q0019_southGate`) has five states: talk when the party comes near, walk to
  the party, return, wait, finish. "Return" names a fixed place (`SetInterfaceDemo`, a position at
  the gate) and "talk" a place to measure from (`Set Check Pos`), both in world coordinates. With
  those left alone the copy ran 2,600 units towards the gate and stopped at the cell's edge (EL23);
  with both moved to the record's new place it behaved as at the gate (EL25).
- Across the scripted records, 64 have every place of their script within 3,000 units of the
  record, 63 have scripts that name no place, and 36 name places further away (escorts and walks).
  `add_stage_npc` moves the places within 5,000 units of the record and reports the others.
- A record's script is named by path, so a copy with moved places needs its own script entry. The
  copy takes a name of the same length (the last two characters replaced), which lets the path be
  written in place in the record.
- Who appears is not free: NPC 324 appeared under the guard's record and script, NPC 900 did not
  (EL25). Which ids the game will create this way was not mapped.
- Over an empty cell no NPC is created (EL26), as no enemy is.

## What an empty cell allows, actor by actor (EL28-EL37, 13 December 2026)

Ten more trials on empty cell 51m60n and the shipped scenery cell north of it (50m60n), with the
party arriving by door on either side. Two asset searches came first: no file holds CRC32 values
(plain or inverted) of the cell names, archive paths or minimap names as a table (63,862 entries,
3.1 GB; the hits are scattered single values in sound, model and grass data), and no shipped
stage-wide record stands in a cell without terrain. The twelve waypoint archives named after cells
without terrain are waypoint tiles, which use their own grid.

What the game does, by kind of actor:

| | Created on the empty cell | Walks in from a shipped cell | Put there while it exists |
|---|---|---|---|
| The party | yes, through an entry point | held 535 units before the border | stays and plays |
| NPC, flag 0 | no (EL26) | held 535 units before the border (EL32) | deleted at once (EL32) |
| NPC, `mIsOnSplitAreaIgnore` 1 | no (EL34) | held 535 units before the border (EL34) | stays, stands on the ground, talks (EL33) |
| Enemy, flag 0 | no (EL1) | stops on the border line (EL2) | deleted within a second (EL12) |
| Enemy, `mIsOnSplitAreaIgnore` 1 | no (EL3) | stops on the border line (EL11) | stays but is not simulated: no gravity, no movement, not a target (EL13, EL37) |

"Put there while it exists" was done with the local debug helper only. No asset-side way to do it
was found:

- A script place on the new land makes the NPC walk to the hold line and stop (EL32, EL34).
- `SetInitPosNpc`, the script command that sets an NPC's position (957 uses, mostly in the day
  schedules), works on shipped ground: under the guard's record a copy of `n304_st100_0` put the
  NPC 300 units from his record (EL35). Pointed at the empty cell it is refused: as the first state
  the NPC is not created (EL35), as a later state the NPC is created and stays where he is (EL36).
- The 535-unit strip beside an empty cell also refuses creation: a guard 400 units from the border
  did not appear, 1,300 units away he did (EL30, EL31).

Script structure learned on the way (type `0x66B45610`): `mpRootCluster/mInitialStateId` names the
starting state; each state has `mpLinkList` entries with `mDestinationNodeId` and a condition id,
and `mpProcessList` entries with a command name (`mContainerName`) and its parameters. Changing the
start state and link targets by value is enough to reorder a script (EL36). 146 command names occur
in the 2,988 shipped scripts. `ApplyPosition` (33 uses in 17 stage scripts, targets by kind, group
and index with a world position) runs from stage scripts that quests start and from object scripts;
it was tried from an object script (AP1-AP3, next section).

NPCs elsewhere: a scripted NPC is created on an untouched scenery cell as well (EL31); the rebuilt
ground of a scenery area is not what makes it work.

## Object scripts, a lever, and `ApplyPosition` (AP1-AP8, 13 and 14 December 2026)

No asset file names the always-on stage scripts (`scr\st100\fsm\fix`, `fix_nosave`,
`event\st100\stage_FSM`): a search of all 240,184 archive entries for nine of their names found
only the three checkpoint scripts, each named by an object record's `mFSMPath` in a cell's
placeable layout (`om7115`, the gate, with `sekisho_gateopen`; `om4525`, the lever, with
`sekisho_lever`). An object's script is therefore the one script an asset edit can start anywhere.

- A copy of the gate record in the static layout of scenery cell 50m60n, its `mFSMPath` renamed to
  a copy of the script in the same archive, loads and runs the script (AP1-AP3).
- `ApplyPosition` targets: `mType` 5 is an NPC of stage-wide layout `st100_00m00n_nNN` (`mNo0` the
  set number, `mNo1` the record's `index` value, not its position in the file; AP1 named index 0 and
  moved nobody); `mType` 2 an enemy group; `mType` 1 with `mNo1` 65535 and `mPosType` 2 takes a
  start position number instead of a point (in the shipped script: four entries, probably the
  party). With `mPosType` 1 the NPC is put at `mPos` exactly (AP2), again on every pass when the
  script loops.
- A lever works as a trigger: the copied lever's script sets a stage flag when the player examines
  it, and the gate's script, changed by value to wait for that flag (its condition's `mIndex`),
  then runs its command once (AP3). Flag 397 is one of the numbers no script in `stage100.arc`
  uses.
- Onto an empty cell the command does not help: the flagged guard, alive at his post until the
  lever is pulled, is removed when the command sends him 1,500 units into new land (AP3); in the
  looping script he never appears (AP2). A debug position write leaves the same NPC alive there
  (EL33), so the command goes through the same check as creation.
- "Set No Delete" does not help either (AP5). One shipped script sets it
  (`AI\FSM\Npc\st100\quest\q0018_n104_02`); a guard running a copy that keeps it set is still
  removed when the lever's command sends him onto new land, while the guard sent to another place
  on the scenery cell arrives there.

- A script's own creation command was tried too (AP6-AP8). The only object script with one is the
  south gate's, `sekisho_gateopen2`, whose `EnemyGroup` command names a group number and an action
  type. A copy rewired to run that command for a copied goblin group when the lever is pulled made
  no actor on new land, and on the scenery cell it neither removed nor changed the ten goblins
  already there, with action type 0 or 1. The other creation commands (`NpcSet`, `EnemySet`,
  `SetLayout`) are in no object script, and no asset names the scripts that hold them, so they
  cannot be reached from a copied object.

What this adds for scenery cells and shipped ground: levers and scripted objects can be copied with
a script of their own, and a script can move NPCs and enemy groups when a flag is set. No tool
does this yet; the trials were built with the local helper.

## A second layer of ground over a shipped cell (EL38, SKY2-SKY9, 13 and 14 December 2026)

The checks that refuse actors on an empty cell look at the cell, not at the height. So new ground
was put where the cell is valid: 150 m above a normal walked cell (55m51n, outside the west gate
of the capital), leaving the cell's own ground, collision, waypoints and layouts as they are.

- Built with the ground writer and no removals: `replace_stage_ground` with `remove_meshes` and
  `cut_regions` empty adds one mesh to the cell's terrain model and one part to its collision
  files, for a rectangle smaller than the cell. One cell archive changes.
- The placing tools need no change: the door's entry point takes a height, and the enemy and NPC
  tools stand their records on the highest ground at the point, which is now the platform. The
  guard's script places moved to the platform's height as well.
- In game (SKY2): the party arrives on the platform; the guard walks up and talks; sixteen copied
  goblins run at the party and are fought and killed there; the minimap shows the shipped tile of
  the cell with the party's arrows. Waypoints of the cell lie on the ground 150 m below; the
  goblins still closed 2,100 units and attacked.
- Layers of neighbouring cells join (SKY3, built by `add_ground_layer`): two layers at the same
  height meeting at the border of 55m51n and 55m50n are walked as one. Pawns, goblins and the
  player crossed the seam. Each layer takes a material of its own cell, so the seam shows where
  the cells' ground differs.
- Edges are open: with `rim` 0 the player ran off the far edge and died of the 150 m fall (SKY3),
  and a gentle rim, 120 high over 500 units, was walked over by the player and a goblin (SKY5).
  A rim built as a wall stops the player: 300 high at 61 degrees against walking and against
  walking while jumping, 150 high at 61 degrees the same, 300 high at 45 degrees against walking
  (SKY7). `add_ground_layer` builds the 61-degree wall by default.
- One rectangle may cover several cells (SKY5, SKY6): `add_ground_layer` cuts it at the cell
  borders into pieces that share their border points. A hill of 500 lying on the border of 55m50n
  and 55m51n was walked from both sides without a gap.
- The place-name banner works on a layer: with two names from `name_world_place`, one on each
  half, walking from one area into the other showed the second name (SKY6). One name alone showed
  no banner when the party arrived inside its area and walked out and back in (SKY5).
- From below, the flat of a layer is not drawn: from 800 units below only the inner slopes of a
  ledge's rim showed, as thin strips (SKY5), and from the old ground 150 m below nothing of the
  layers was seen in four directions (SKY4). A layer is ground to stand on, not a floating island
  to look at from underneath.
- The copied guard is created when the party is near his place (present at 720 units in SKY2;
  absent at 1,000 units in SKY3 until the party came close), on a layer as on the ground.
- Enemies are as dangerous as anywhere: the sixteen goblins killed the player standing among them
  (SKY6).
- The height is free (SKY8): a strip that starts 300 under the old ground of 55m51n and rises to a
  terrace 820 above it is walked onto from the old ground, with no door. So a layer can be far
  above the map, or lie on it and join it like a hill or a bridge. Where a layer is within a few
  hundred units of the old ground the two are one surface to walk on.
- Actors on a low layer are made on the layer (SKY9): on a walled layer 900 above the field the
  copied guard talked and eight goblins walked at height 31,800 while a shipped traveller passed
  on the old road beneath. (The guard of SKY8 was found under his terrace, which had no rim.)
- Not looked at yet: a layer below the shipped ground.

This is the working way past the map's limits found so far: the 418 cells that ship terrain can
each carry more ground at another height, with everything that walks. `add_ground_layer` builds
it (SKY3); EL38 and SKY2 used a local helper around the same functions.
