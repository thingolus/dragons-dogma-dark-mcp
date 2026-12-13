# DDDA Map/World Editor — research and development plan

**Date:** 9 December 2026
**Status:** implemented, merged to `main` on 12 December 2026 and tried in the game; see the status sections below.
**Owner:** Thingolus. MIT licensed, same conventions as the rest of this repository.

This plan covers a map editor for **Dragon's Dogma: Dark Arisen** (Steam build `2364871`, executable SHA-256 `19facc2642f79a09d14ce55eace5f228161f2f8bab60ec67eb3c6196cc6277b8`), with the end goal of authoring **entirely new worlds**. It extends this MCP repository; it is not a separate product plan.

Confidence tags used throughout: **[LOCAL]** verified by read-only inspection of the installed game during planning; **[SRC]** verified against published tool source; **[COMM]** community claim, plausible but unreplicated here; **[INF]** inference. Nothing below is native acceptance evidence; the evidence rules in `docs/VALIDATION.md` and `AGENTS.md` apply unchanged.

## Status (11 December 2026, branch `map-editor`)

In-game trials ran on 10 and 11 December 2026 with the game launched and driven
through the owned trial script, saves and files restored after each one (NC1 to
NC140 in `docs/MAP_EDITOR_TRIALS.md`; findings in `docs/MAP_EDITOR_RESEARCH.md`).
This supersedes the table below where they differ.

| Goal | State in the game |
| --- | --- |
| New playable area in the open world | Works on the 78 shipped scenery cells (`build_scenery_area`, `scripts/scenery_area.py`): ground and hills, both collision files, enemies fought on it, objects copied from another cell, place name with banner, world-map drawing, save and load, a door in and back |
| Joined to the world on foot | Works where the border to a walked cell is level (`base_height: "border"`; 45m51n walked both ways) |
| Islands | Work on open-sea scenery cells, with grass and rock borrowed from another cell (`ground_from`); the sea beyond behaves as the game's own |
| New land on cells shipped empty | Ground, collision and objects work through a shipped neighbour's files; enemies only beside it on shipped ground; no place-name banner |
| Place names | New names and renames show (loose `message.pck`) |
| Layout, enemy-group, start-point and door edits | Work |
| Grass | Works on scenery areas and on new land next to a shipped cell with a grass file (`grass`); cells without such a neighbour stay bare |
| Continents | `landform` generates a landmass with a mountain range for a block of up to 4 by 4 empty cells; the example in the bay east of Gran Soren is seen across the water with its 600 m tower |
| Forests | Work on scenery areas and new land next to a shipped cell that holds objects (`forest`): a shipped cell's trees scattered at random places, turns and sizes |
| Scenery of one's own | A model from a JSON or glTF file, or the built-in cottage, with its own picture as a new texture and material, drawn and solid on shipped ground, scenery areas and new land (`add_scenery`, `scenery`; walked into on the island, SCN5) |
| Teleports | `add_teleport`: a walk-in door at each of two places leading in front of the other, each marked by a built-in stone archway; both ways seen in game (TP1) |
| Built structures | A round tower with a walkable ramp to its top works on scenery areas and new land (`towers`; 300 m walked to the top; rock, or stone blocks borrowed from a shipped paving), and shows from afar with `far_view` |
| Seen from far away | The cell itself is drawn up to about three cells away; beyond that `far_view` shows the ground's shape (seen from 4.25 cells), without objects |
| Minimap on new areas | Does not work: the game reads no waypoint tile archive it did not ship |
| Arrival by door on the outer cell of a two-cell island | Does not finish loading. The same happens on an untouched shipped cell with no detail archive in or around it, so it is the game's rule; the builders refuse such an arrival |
| New stage ID (M5b) | Not pursued: it needs executable-level work, which is out of scope |

What is left is listed under "What new land does not have yet" in
`docs/MAP_EDITOR.md`.

## Status (9 December 2026, branch `map-editor`)

Everything below is offline/structural evidence unless it says native. Detail
and probes: `docs/MAP_EDITOR_RESEARCH.md`; generated census:
`docs/STAGE_ANATOMY.md`.

| Milestone | State | What exists |
| --- | --- | --- |
| M1 stage atlas | done | Stage graph over 3,396 archives, format registry, 6 tools |
| M2 layout editing | file side done; native trial open | LOT clone/remove with replayable provenance; `.stp`/`.sce`/`.mlm`/FSM confirmed plain XFS (already editable); GPL v158 fully decoded (197/197 files) with unit-kind editing and reviewed tunables. `.zon` files (object, sound, effect, light-and-fog and character zones) are refused by the reviewed XFS reader, so they stay read-only. Save-impact study not run |
| M3 viewer v1 | done (2D) | Localhost top-down viewer: placements, st100 grid + minimap, geometry/collision/navmesh overlays, click-to-inspect, a placement move queue and terrain brushes, both of which build private candidate archives. A 3D preview of interior stages, open-world cells and candidates followed in M9 |
| M4 geometry | read + write done file side; native trial open | MOD v212 reader (14 vertex formats), glTF export; static writer for three vertex formats (5e7f202c, d8297028, a7d7d036; new geometry takes the template mesh's format), mesh append (`append_model_mesh_gltf`) and removal (`remove_model_meshes`), in-place mesh offset, `import_model_gltf`, and heightfield terrain in both directions (`generate_terrain_model`, `export_terrain_heightmap`). MRL v32 material reader (`inspect_materials`: texture bindings per material, joined to model meshes; all 28,152 shipped files parse) and `template_mesh` to choose which donor material new geometry uses. In-place sculpting (``sculpt_terrain``) moves existing model, collision, waypoint, placement and start-position heights across a stage's archives without structural change, and adjusts normals in all nine float vertex formats. Textures a material already uses can be replaced from DDS or from PNG (`import_texture_png`, built-in BC1/BC3 encoder). Rendering in-game is untested; other formats, LODs and material authoring are not implemented |
| M5a slot hijack | candidates built, not observed in-game | Seven stage-220 archives prepared (layout clones; in-place mesh move; custom ramp/platform mesh; appended collision part; mesh + appended part; regenerated collision; mesh + regenerated collision). The apply → launch → close → restore cycle ran three times cleanly but only reached the title screen |
| M5b new stage ID | stopped, needs direction | Registration lives in an executable data table; no hook or patch written |
| M6 collision | read + write done file side; native trial open | SBC reader validated on 3,532/3,532 resources; BVH/face/edge semantics decoded; `generate_collision` reproduces a shipped terrain cell's triangle set and size; `append_collision_part` adds a part and leaves existing parts unchanged; `remove_collision_triangles` cuts triangles out by region, part and surface group and rebuilds only the parts it touches. Surface group flag words counted (0x1 on floors, 0x2000 on walls); their bits are not decoded |
| M7 navigation | read + write done file side; native trial open | NAV nodes, links and the quadtree decoded on 53/53 files; `generate_navigation` builds a navmesh from collision, optionally from chosen surface groups and pulled back from walls (`wall_inset`; shipped borders keep a median of 29 units). No off-mesh links or node attributes. WAY v38 open-world waypoint graphs read on 309/309 files; the writer rebuilds all 309 byte for byte `edit_waypoints` edits nodes and links inside a tile, and `drape_waypoints` re-seats nodes on edited terrain (waypoints are in world coordinates on the terrain collision) |
| M8 world bootstrap | first piece, file side | Start positions are read (126 files, 506 records; entry points in the shared `game_main.arc`, autosave and restart points in master archives), listed by `export_stage_scene`, drawn in the viewer, moved by `edit_start_points` and kept on the ground by `sculpt_terrain`. The route to new ground inside an existing stage (remove old ground meshes, add terrain or a modelled mesh, cut the old collision out, add collision parts, regenerate the navmesh) is written up in `docs/MAP_EDITOR.md` and was run file side on the Rift (stage 615; candidates R1, R2, R3, N). Place names are found and editable (`map_placelist`, a labelled text table; candidate G), and the place areas that tie spots inside 23 stages to name entries are typed and editable (`edit_place_areas`); whether those areas are what shows a name on screen is not observed. Zones: ten classes identified (object, sound, effect, light-and-fog, character), header of the object zones read, bodies not decoded. Maps: interior map tiles located; Gran Soren's map-to-world calibration found from walls and a landmark (11.6 units per pixel), and `redraw_map_tiles` draws new ground onto the map-screen tiles with it; other stages need their own calibration and the minimap is not drawn. Music: a 125-track stream list chosen by stage scripts; no stage-to-track table found. Scheduler and a minimal quest are not started |
| M9 integrated editor | first authoring pieces, file side | `replace_stage_ground` runs the new-ground route as one reviewed call, for interior stages and open-world cells: heightfield in, old meshes and floor collision out with walls kept, edges blended into the old ground, navmesh (interiors) or waypoints (open world), placements and start positions moved onto the new ground. The viewer's New ground panel drives it (area, hills, mesh and collision choices, named candidates), and placements can be copied to a clicked spot. The viewer queues placement moves and terrain brushes (raise / lower, level), shows collision heights under a click, runs the offline check on every archive it builds and saves named candidates for the trial scripts. A WebGL 3D preview shows interior stages, open-world cells and built candidates (model, both collision files, cutaway; no textures); every prepared candidate was checked against the installed stage with its data. No deploy from the viewer. User guide: `docs/MAP_EDITOR.md`; trial runbook: `docs/MAP_EDITOR_TRIALS.md` The viewer is now a tabbed editor (Explore, Objects, Sculpt, Ground, New land, Try) with examples, map picks, a shape preview and a Try tab that applies and restores saved candidates; whole areas and the candidate route are MCP tools (`build_new_land`, `preview_land_shape`, `map_editor_examples`, `save_`/`list_`/`check_`/`apply_`/`restore_map_candidate`, `map_candidate_status`), 12 December 2026. Open in game on new land: enemies, minimap, place-name banner |
| M10 new-world composition | first piece, file side | `replace_world_region` rebuilds a block of up to 4 by 4 open-world cells from one heightmap (cells meet exactly, the block blends into the old ground, walls kept, waypoints, placements and start positions follow). `list_world_cells` and `add_world_cell` build new land in the 902 registered but empty cells, one cell or a block of up to 4 by 4 at a time (candidates NC1 and NC2, untested in the game); `add_world_cell_layout` puts copied enemy groups on them (NC3), and `add_world_waypoints` gives them AI waypoint tiles (NC4). Multi-stage worlds, transitions and memory budgets are not started |

Offline validation: `validate_stage_archive` checks and diffs a candidate
archive; all 37,766 reviewed entries of the 1,543 shipped stage archives
pass it without a refusal, and the seven prepared candidates validate clean.

Robustness: `tests/test_format_fuzz.py` mutates valid MOD, SBC, NAV, GPL, LOT,
WAY and glTF inputs and requires acceptance or a typed refusal; a one-off
70,000-input campaign found no unexpected exception after two fixes.

No in-game observation exists for any map-editor change. The game window
could not be viewed or controlled in the sessions so far (that approval has
to be given at the desktop app), so every trial stopped at the title screen.

Next, with the owner at the PC: follow `docs/MAP_EDITOR_TRIALS.md` (one
command per candidate, `--candidate A` and so on; an eighth candidate T
covers an open-world terrain cell). In short, run the prepared trials in the order
A (layout), D2 (existing mesh moved), D (new mesh), E (appended collision
part), C2 (mesh + appended part), B (regenerated collision), C (mesh +
regenerated collision) using `scripts/native_stage_trial.py`; candidate ids
are in `private/native-trial/candidates.json`. Then decide how M5b should
proceed.

## 1. Objective, decisions and scope

Confirmed decisions (9 December 2026):

1. **End goal: full custom worlds** — new terrain/geometry, collision, navigation and a bootable standalone world, with honest go/no-go gates where the research may fail. Earlier milestones must each ship something independently useful.
2. **Form: MCP tools + GUI viewer.** Typed MCP tools do parsing/validation/repacking following this repo's patterns; a separate viewer with a 3D viewport reads and writes through the same core library.
3. **Placement: this repository** (`dragons-dogma-dark-mcp`), reusing the asset atlas, ARC v7 workspace, LOT editor, journaled mod profiles, and validation conventions.
4. **Live testing: allowed within existing guards** — owned sessions, hash-verified builds, callback-copied observations, save/profile restoration, lease expiry. No new exemptions.

Out of scope for every milestone: distributing game assets, arbitrary memory writes as MCP tools, loading research scripts with import-time side effects, co-op repository changes, and claiming synthetic/offline checks as native acceptance.

### Honest feasibility statement

No MT Framework title has a community-made stage with new geometry after ~20 years of modding (Monster Hunter, RE5/RE6, DMC4 all stopped at quest/placement editing on existing geometry) [COMM]. The Dark Souls ecosystem needed a serializer era, then a collision breakthrough via middleware tooling (2019), then years more for navmesh — and its first custom maps shipped enemy-less ([PC Gamer](https://www.pcgamer.com/uk/dark-souls-modders-have-added-the-first-custom-map-into-the-game/)) [COMM]. This plan therefore treats "new worlds" as the top rung of a capability ladder with two decisive experiments (M5) scheduled as early as the groundwork permits, so the hard blockers are confirmed or cleared cheaply instead of discovered after a year of tooling.

## 2. Evidence base

### 2.1 Stage anatomy (verified locally, read-only)

`nativePC\rom\stage\stage{100..800}` [LOCAL]:

- **stage100 = Gransys open world**, streamed as a 2D grid of cells named `st100_{col}m{row}n` (observed ranges ~40–72 m, ~30–69 n) at grouping levels m40–m70:
  - `split\` — per-cell ARC: terrain `.mod` + `.mrl` + **collision** `.sbc` (`scr\st100\collision\mNN\marge\st100h/e_NNmMMn_mrg00`; separate `h`/`e` variants)
  - `lot\` — per-cell `.lot` layout ARCs (`st100_NNmMMn_eNNN`)
  - `split_sub\` — grass (`.gr2s`, `.gr2`), `split_way\` — per-cell minimap `.tex` tiles, `splitfmfore\` — far foliage
  - `area\` — area-level high/low LOD model bundles; `fm\` — far/field models
  - `stage100.arc` — stage-global data: 279 FSM scripts, schedulers, zones, fog/sky/door/flag params, camera, sound, per-language stage text, event lists [LOCAL]
- **Interior/town stages (stage200–800)** are triplets: `stageXXX.arc` + `stageXXX_om.arc` (objects) + `stageXXX_nav.arc` (**navmesh**, type `0x4EF19843`, single `stXXX_nav` entry). Some stages (501, 606–609, 703, 801–804) have no `_nav` ARC [LOCAL].
- **BBI** is the stage4xx family in the base game (~15 triplets under `rom\stage\stage400`); `rom\dl1` adds only `stage443_set.arc` / `stage444_set.arc` overlays. The DLC path demonstrates an **overlay/set mechanism over already-registered stages**, not data-driven registration of new ones [LOCAL+INF].
- **Quests** are per-quest ARCs (`rom\quest\f00\q0001.arc` …): `.fsm` + `questCtrl` + GMD logs + stream audio, with optional per-stage companions (`q0003_st002.arc`) [LOCAL]. Quest/world coupling is separable at the archive level.
- **DDDA.exe is already Large Address Aware** (PE characteristics 0x0123) on the pinned build [LOCAL]. The community's "mandatory 4GB patch" advice predates this build; plan for a ~4 GB ceiling minus fixed engine pools.

### 2.2 The streaming manifest is hardcoded in the executable

An exe string scan found **5,505 literal `rom\stage\...` path strings**: 1,320 each of the stage100 `lot`/`split`/`split_sub`/`split_way` cell ARC names plus every `stageXXX`, `stageXXX_nav`, `stageXXX_om` name [LOCAL]. DDDA has **no data-driven stage list file**. Its successor DDON moved exactly this data into files — `.slt` rStageList, `.sal` rStageAdjoinList, `.ari` rAreaInfo, `.wal` rWarpLocation, `.fal`/`.fmd` field area data ([ddon-extractor extension mapping](https://ddon-research.github.io/ddon-extractor/docs/architecture/extension-mapping)) [SRC] — which both confirms the concept ("stage list") exists engine-side and gives reference deserializers for the format family.

**Consequence:** shipping a *new* stage ID or extra grid cells requires patching exe tables or hooking the loader. Pure file drops can only *replace* registered payloads. This is the plan's central constraint and the subject of decisive experiment M5.

### 2.3 Format matrix

Type hashes are `CRC32(resourceClassName) & 0x7FFFFFFF`, verified against [Gibbed.MT's DDDA project config](https://github.com/gibbed/Gibbed.MT) and local ARC headers [LOCAL+SRC]. "Write path" = can we synthesize/modify and repack today.

| Format | Hash | Role in a stage | RE status | Write path today |
| --- | --- | --- | --- | --- |
| ARC v7 container | — | all packaging | full | **yes** (this repo, `assets.py`) |
| `.lot` rLayout | 0x15302EF4 | enemy/NPC/object/light placement | full ([dd-tools lot2xml](https://github.com/chrispurnell/dd-tools)) [SRC] | **yes** (this repo, LOT 16 editor, reviewed fields) |
| `.gpl` rLayoutGroupParamList | 0x2A37242D | which enemy groups a stage loads | partial (XFS) [COMM] | likely via XFS editor; **test** |
| `.mod` rModel | 0x58A15856 | terrain/object geometry | high; gen-2 MT Framework | import to DCC: yes ([RevilMax](https://github.com/PredatorCZ/RevilMax), Noesis). **Export to game: [MtMax](https://github.com/tge-was-taken/umvc3-tools) (UMvC3, same gen) — DDDA compat untested** |
| `.mrl` rMaterial | 0x2749C8A8 | materials (1:1 with .mod) | partial (umvc3-tools mtmrlconv MRL↔YML) [SRC] | plausible; version delta untested |
| `.tex` rTexture | 0x241F5DEB | textures, minimap tiles | full | **yes** (this repo, TEX 0x99 DDS round trip) |
| `.sbc` rCollision | 0x51FC779F | walkable/physics collision per cell/stage | **none public** — hardest gap after the exe manifest | no; M6 research |
| `.nav` rNavigationMesh | 0x4EF19843 | interior-stage AI navmesh | **none public**; exe DTI strings name `rNavigationMesh::nodeData/nodeInfo` [LOCAL] | no; M7 research |
| `.way` rAIWayPoint | 0x5F36B659 | open-world AI waypoint graph per cell (~309 in st100) | none public | no; M7 research |
| `.sdl` rScheduler | 0x4C0DB839 | time-of-day/weather/water scheduling | shared MT format, no DD editor | no; M8 candidate (XFS test) |
| `.wfp`/`.wep`/`.sky`/`.stc` | 0x0525AEE2 / 0x6186627D / 0x5EA7A3E9 / 0x3E356F93 | fog, weather effects, sky, stars | XFS-candidates, untested | probe with XFS editor in M2 |
| `.zon` rZone | 0x1B520B68 | zones of ten classes (523 files): OM 102, sound trigger / occlusion / generator 242, effect / wind / control 145, light-and-fog 17, character 16, strong wind 1 | magic `zon\0`, then a class name; body not decoded | M8 research |
| `.stp` rStartPos | 0x671F21DA | entry/spawn/autosave/restart points | unknown, small | M5 prerequisite; likely XFS |
| `.sce` rScenario | 0x65B275E5 | flag/door/gsf logic | unknown | M8 |
| `.sap` rAIStageActionParameter | 0x089BEF2C | AI stage actions | full (dd-tools sap2xml) [SRC] | convertible; adopt in M2 |
| `.spn` / `.mlm` / `.pcf` / `.prp` | 0x02373BA7 / 0x1823137D / 0x6EE70EFF / 0x272B80EA | place names, landmarks, AI paths, props incl. `nextset_stXXX` adjacency [INF] | unknown/XFS candidates | M2 probe / M8 |
| `.efl`/`.epv`/`.efs` effects | 0x6D5AE854 / 0x12191BA1 / 0x02833703 | placed effects and lights | unknown | M8 |
| `.fsm` rAIFSM | 0x66B45610 | stage events, quests, NPC logic | XFS-serialized class trees; semantics largely undeciphered a decade on [COMM] | minimal-viable-FSM research in M8 |
| GMD text | — | area names, quest logs | full | **yes** (this repo) |
| grass `.gr2s`/`.gr2`/`.grw` | 0x628DFB41 / 0x11C35522 / 0x0437BCF2 | grass models/placement/wind | unknown | optional, late |

dd-tools also ships converters for ajp amr aor atr bed cit ean eap edp fed gfd gpl hed hpe imx irp ist ite itl lot map nnl qct qlv sap skl plus a generic XFS toolset and `xml2bin` [SRC]. Note: its `map2xml` parses *magic-spell* parameter tables, not world maps.

### 2.4 Runtime precedent: Riftstone

[Riftstone](https://github.com/Nyrquellts/Riftstone) (MIT, `dinput8.dll` loader + native plugins + browser-based "Studio" editor) demonstrates on this exact game [COMM, project claims]:

- per-stage **enemy model residency** is a real engine constraint (its `stage_enemies` plugin forces loading up to 16 extra enemy types);
- fixed engine tables can be enlarged by patching (active-enemy cap 10→30/64, collision table 800→4096);
- stage **navmesh is decodable from the exe** and usable for reachability-checked procedural placement *on existing stages* — the read half of our M7;
- an overlay-folder, no-file-modification deployment model works for this game.

Riftstone never creates a new stage ID [SRC-absence]. Its architecture (hook loader + web studio) is the closest working precedent for our M5/M9 shape.

### 2.5 Other precedents

- **RE6 Mercenaries custom stages**: repurposed campaign geometry into playable arenas by replacing existing stage slots with custom spawn/boundary data — the proven MT Framework ceiling [COMM].
- **MHGU [rise-to-gu](https://github.com/Twelve-eight/rise-to-gu)**: round-trips MT Framework SBC stage collision and *generates* `.ainvm` navmesh — proof both format families are crackable and synthesizable by one determined project, and the main reference for M6/M7 (versions will differ) [SRC].
- **Dark Souls trajectory** (serializers → layout era → collision breakthrough → enemy-less custom maps → navmesh last → one integrated editor, Smithbox) is the architectural template for milestone ordering [COMM].
- **DDON/Arrowgene**: server-side layout customization within client-fixed maps; its ~295 Java deserializers are reference code for the evolved format family [SRC].

### 2.6 Legal and distribution posture

Capcom enforcement history targets monetized mods, asset redistribution, live-service titles and mod videos; DDDA format-research tools (ARCtool, Gibbed.MT, dd-tools, Riftstone) have remained hosted for ~10 years [COMM]. Rules for this project, continuous with `AGENTS.md`: no game assets, saves or binaries in Git or releases; MIT with retained notices; free distribution only; never consult or incorporate material from the 2020 Capcom breach — it would poison the clean-room status of everything here; keep third-party research pinned by commit and license-reviewed before copying code.

## 3. Architecture

```mermaid
flowchart TD
    subgraph core [ddda_mcp core - new formats package]
        Formats[stage format parsers/writers: lot gpl stp zon sdl wfp sbc nav way mod mrl]
        Graph[stage graph model: stages, cells, archives, cross-references]
        Validate[validators: structural round-trip, reference, bounds]
    end
    MCP[MCP server: typed stage tools] --> core
    Viewer[GUI viewer: local web app, three.js] -->|scene JSON + glTF export, edit commands| MCP
    core --> Atlas[existing asset atlas + ARC workspace + journaled profiles]
    MCP --> Native[existing owned-session / deployment / checkpoint guards]
    Native --> Hook[stage registration hook plugin - M5+, built like the research bridge]
```

Principles, unchanged from this repo's rules:

- **One core library, many consumers.** Parsers/writers live in `src/ddda_mcp/` next to the existing LOT/XFS/TEX code; the MCP tools and the viewer both consume them. No second implementation in the GUI.
- **Typed, allowlisted operations.** No arbitrary evaluation, no raw memory writes, no freeform file paths. Every editor preserves unknown bits, validates references, requires expected-old-values, and reparses before storing — the `edit_game_parameters` contract extended to stage data.
- **Viewer as a local web app** (three.js viewport served from localhost by an opt-in MCP-adjacent process), following Riftstone Studio's proven shape and avoiding a heavyweight native UI stack. The viewer renders exported scene JSON + glTF and submits edit commands that run through the same typed validation as the MCP tools. It must function read-only when the game or native layer is absent.
- **Native work stays behind the existing guards**: hash-verified builds, owned sessions, expiring leases, callback-copied observations, journaled profiles, save backup/restore, recovery markers. The M5 stage-registration hook is developed like the existing research bridge (pinned sources, reviewed, built locally), never distributed with game data.
- **Evidence discipline**: structural round-trips and viewer screenshots are synthetic evidence; only reviewed native procedures produce native acceptance claims, recorded per `docs/VALIDATION.md`.

### Proposed MCP tool surface (indicative, final contracts at each milestone)

| Milestone | Tools |
| --- | --- |
| M1 | `inspect_stage`, `stage_graph`, `list_stage_cells`, `extract_stage_entry` (atlas-integrated) |
| M2 | `edit_stage_layout` (LOT multi-copy aware), `edit_stage_params` (gpl/stp/fog/zone XFS probes), `validate_stage`, `diff_stage` |
| M3–M4 | `export_stage_scene` (scene JSON + glTF), `export_model`, `import_model` (gated on M4 result), `edit_material` |
| M5 | `clone_stage` (file-side), `stage_hook_status` (native, guarded) |
| M6–M7 | `inspect_collision`, `generate_collision`, `inspect_navmesh`, `generate_navmesh` (each lands only when its research gate passes) |
| M8 | `bootstrap_stage` (entry points, names, minimap, music, autosave), `create_minimal_quest` |

## 4. Milestones

Each milestone is independently shippable, has an explicit exit gate, and never claims more than its evidence. Estimates are rough engineering effort, not calendar promises, and exclude the research-risk tails called out per milestone.

### M0 — Research and plan (this document) — done

Deliverable: this plan plus the two tagged research reports' findings folded into it. Exit gate: user review.

### M1 — Stage atlas and anatomy (read-only) — ~2–3 weeks

Fully enumerate and cross-reference every stage's archives through the existing asset atlas: stage graph (stage → archives → entries → type/role), cell grid model for st100, cross-reference resolution (which LOT references which model/script), and a generated `docs/STAGE_ANATOMY.md` that points at source paths/hashes rather than duplicating them. Includes a type-hash registry for all stage formats with Gibbed.MT-verified names.

Exit gate: every archive under `rom\stage`, `rom\dl1\stage`, `rom\map`, `rom\quest` enumerated; stage graph queries answer "what makes up stage700" end-to-end; zero writes.

### M2 — Layout-level world editing on existing geometry — ~3–5 weeks

The proven-possible rung (RE6-Mercenaries-class capability, exceeded by validation):

- Extend the LOT editor to stage workflows: multi-copy consistency (the same LOT data is duplicated across sibling archives and all copies must be edited together [COMM — verify]), placement add/remove within reviewed record classes, light placement (LOT type 46).
- `.gpl` enemy-residency editing (XFS probe) so added enemy types actually spawn [COMM — verify].
- Adopt/port `.sap` conversion; probe `.stp`, `.zon`, fog/weather XFS files with the existing XFS editor; record which open cleanly and which refuse.
- Save-impact study on a disposable save: empirically document what added/moved placements do to the rolling save (chest/kill/discovery state is undocumented [COMM]).
- Ship through existing journaled profiles with rollback.

Exit gate: a reviewed "remix" mod (new encounters + props + lights on an existing stage) built purely through MCP tools, deployed and rolled back cleanly; save-impact notes recorded; native verification via existing fixture/suite machinery where the development profile allows.

### M3 — Viewer v1: read-only 3D viewport — ~3–4 weeks (parallel with M2 after M1)

Local web viewer rendering: st100 cell grid with terrain placeholder geometry (bounding boxes from .mod headers if full mesh decode isn't ready), LOT placements as gizmos with field inspection, minimap underlays from `split_way` textures, stage selector for interiors. Read-only; selection copies a field path usable with the MCP editing tools.

Exit gate: open any stage, see placements in 3D context, inspect any LOT record; no write path.

### M4 — Geometry read pipeline and the MOD-export test — ~4–6 weeks

- Full `.mod`/`.mrl` → glTF decode in the core library (reference: RevilMax, Gibbed.MT, umvc3-tools) so the viewer renders real terrain and objects.
- **Decisive sub-experiment 4a:** validate MtMax (or a port of its writer) against DDDA's MOD version: export a vanilla stage model, reimport byte-comparably, then a trivially modified mesh into an interior stage slot, verified in-game under existing native guards. This answers "can we put new render geometry in the game at all."
- `.mrl` material round-trip via mtmrlconv conventions; TEX already round-trips.

Exit gate: viewer shows textured real geometry for st100 and interiors; 4a verdict recorded (works / works-with-version-delta / fails). A 4a failure does not block M5 but downgrades M6's goal to geometry-transplant-only.

### M5 — Decisive experiments: stage slot hijack, then stage clone — ~4–8 weeks, research risk high

The two experiments that decide whether "new worlds" is real. Native work throughout under existing ownership/lease/save-restore guards, on disposable saves, with the recovery marker rules of `AGENTS.md`.

- **5a — Slot hijack (file-side only):** take a small registered interior stage (st80x family; some lack `_nav`, minimizing moving parts [LOCAL]) and replace its `.lot`/models/params payloads in place, keeping names and registration untouched. Expected to work given RE6 precedent; establishes the minimal bootable payload set empirically (what can be emptied before the stage stops loading — partially answers "does a questless stage boot").
- **5b — Stage clone / new stage ID (hook-side):** a reviewed loader-hook plugin (built like the research bridge from pinned sources) that registers one additional stage ID mapping to cloned archives, plus a warp entry (teleport-to-stage via hook, since ferrystone destination encoding is unknown). This creates the first "new stage ID" datum in the ecosystem — or a documented negative.

Exit gate: both experiments produce recorded native evidence (success or failure with diagnostics). **Go/no-go:** 5b success ⇒ M6–M10 proceed as planned. 5b failure after bounded effort ⇒ the plan re-scopes: "new worlds" become curated slot-replacement worlds (hijack path), and M8–M10 adjust accordingly. Either outcome is publishable research.

### M6 — Collision (.sbc): read, then write — ~6–12 weeks, research risk highest

No public RE exists [SRC-absence]. Attack order: exe DTI reflection tables (`mSbcFilter`, `mSbcType`, `mColliderCollision` strings exist [LOCAL]) → structure recovery via Ghidra against the pinned build (existing decompile tooling) → cross-check with rise-to-gu's MHGU SBC implementation and DDON deserializers → read path (visualize collision in the viewer, diff against render geometry) → write path (first: transplant/transform existing collision; then: synthesize from arbitrary meshes).

Fallbacks if full synthesis stalls: collision transplanting from donor stages (Souls-era trick), or runtime collision via hook (Riftstone enlarged the collision table, so the runtime representation is partially known [COMM]).

Exit gate: custom or transplanted geometry that the player can *walk on* in a hijacked/cloned stage, natively verified. This is the single gate between "model viewer" and "map editor".

### M7 — Navigation (.nav interiors, .way open-world) — ~6–10 weeks, research risk high

Read half first (Riftstone already decodes navmesh from the exe — study its MIT source as the primary lead [SRC]); viewer overlay; then generation, informed by rise-to-gu's `.ainvm` generator. Ship order copies the Souls precedent: M6 worlds are enemy-light (static/scripted encounters that don't need pathing) until M7 lands; `.way` graph synthesis for open-world cells comes after interior `.nav`.

Exit gate: AI-driven enemies pathing correctly on custom geometry, natively verified.

### M8 — World bootstrap: making a stage a place — ~4–8 weeks

Entry points (`.stp`), zone triggers (`.zon`), GMD area names, minimap TEX tiles + `.mlm` landmarks, music/reverb IDs, fog/sky/scheduler params, autosave/restart points, and a **minimal viable quest**: smallest XFS FSM that grants one trigger + one reward (via `questReward.qr` in `game_main.arc` [COMM]), so a new stage is reachable, named, mapped, and has one thing to do. FSM semantics are the risk; scope is strictly "minimal viable", not a quest editor.

Exit gate: a cloned/hijacked custom stage that a player can enter through normal play (or one hook-provided warp), with name, map, music, save safety, and one working objective; documented bootstrap checklist.

### M9 — Integrated editor (viewer v2: authoring) — ~6–10 weeks

Smithbox-shaped consolidation: in-viewport placement editing (move/rotate/scale gizmos writing through typed validation), terrain/mesh import pipeline UI (M4/M6 paths), collision and navmesh overlays, stage bootstrap wizard (M8 checklist), validator panel (reference/bounds/multi-copy consistency), one-click journaled deploy + rollback, and test-warp integration with owned sessions where the development profile allows.

Exit gate: an end-to-end authored map — geometry in, collision generated, nav generated, bootstrapped, deployed, entered — performed entirely through the editor by someone who is not its developer.

### M10 — New-world composition (stretch) — open-ended

Multi-stage worlds with transitions; grid-streamed custom overworld research (st100's 1,320-cell manifest makes a custom *overworld* the hardest variant — hook-side manifest extension or wholesale st100 replacement are the two candidate routes [INF]); encounter/population tooling at world scale; memory-budget validation against the ~4 GB LAA ceiling and patched engine pools.

No exit gate is promised here; scope is set after M9 retrospective.

## 5. Milestone dependencies and parallelism

```mermaid
flowchart LR
    M1 --> M2 --> M5a
    M1 --> M3 --> M4
    M4 --> M5a[M5a hijack]
    M5a --> M5b[M5b clone - go/no-go]
    M5b --> M6 --> M7
    M5b --> M8
    M6 --> M9
    M7 --> M9
    M8 --> M9
    M9 --> M10
```

M2 and M3 run in parallel after M1. M5a needs only M1+M2 (geometry swap variant needs M4). The M5b gate re-scopes everything downstream. M6/M7/M8 can interleave; M8 has the least research risk and fills gaps while M6/M7 grind.

## 6. Risk register

| # | Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- | --- |
| 1 | New stage IDs impossible even with hooks (M5b fails) | medium | re-scopes "new worlds" to slot-replacement worlds | M5 scheduled early; hijack path (5a) is the fallback product |
| 2 | SBC collision resists RE (M6 stalls) | medium-high | no walkable custom geometry | transplant fallback; runtime-collision fallback; Ghidra + DTI + rise-to-gu leads |
| 3 | Navmesh generation too hard (M7 stalls) | medium | enemy-less custom maps | ship enemy-light worlds (Souls precedent); scripted encounters |
| 4 | MtMax MOD version mismatch (M4a fails) | medium | no new render meshes | geometry transplant between stages still enables "remix worlds" |
| 5 | FSM semantics opaque (M8 quest bootstrap) | medium | dead-diorama worlds | minimal-FSM scope; stage boots may not need quest data (5a measures this) |
| 6 | Save corruption from modified worlds | medium | player data loss | disposable-save studies in M2/M5; existing backup/journal machinery is mandatory in every workflow; document per-change save impact |
| 7 | 32-bit memory + fixed pools exceeded by custom content | low-medium | crashes in big worlds | LAA already set [LOCAL]; budget validation in M10; Riftstone-style pool patches only as reviewed hooks |
| 8 | Scope absorption into this repo destabilizes the 0.11 toolkit | medium | regression in shipped tools | new code behind its own modules/tools; existing test+smoke suites stay green per `AGENTS.md`; release packaging audit unchanged |
| 9 | Legal exposure | low | takedown | §2.6 rules; no assets ever; free, MIT, clean-room |

## 7. Open research questions (tracked, not assumed)

1. Exe stage-table structure: how a stage number resolves to archives, entry points and transitions (M5 answers operationally; Ghidra answers structurally).
2. Ferrystone/portcrystal destination encoding (M8).
3. Minimal bootable payload set for a stage; whether quest/script-less stages boot (M5a).
4. `.sbc` and `.nav`/`.way` internal structures (M6/M7).
5. Save-file schema for per-stage world state (M2 empirical study).
6. LOT multi-copy duplication rules across sibling archives (M2).
7. `.gpl` residency semantics and the per-stage enemy-model limit interaction with Riftstone's findings (M2).
8. MtMax writer compatibility with DDDA MOD version (M4a).
9. `nextset_stXXX.prp` adjacency/preload semantics (M8).
10. `_om` archive internals and the unconfirmed second collision-like type in om `etc` entries (M1).

## 8. Validation and evidence rules

- Structural round-trips, viewer renders, and offline replays are **synthetic evidence**; in-game results under owned sessions with recorded build identity are **native evidence**; only the latter supports acceptance claims, milestone by milestone, recorded in `docs/VALIDATION.md` style.
- Every parser follows the house editing contract: identify format from bytes, preserve unknown bits and record sizes, expected-old-value edits, reparse before store, bounded limits, refusal over guessing.
- Native experiments use existing machinery only: owned sessions, fixtures/suites with checkpoint reload and save/profile restoration, journaled deployment with rollback, recovery markers preserved.
- The Python test suite and Ruff gate every behavioral change; the read-only stdio smoke gates integration changes; the archive audit gates releases. New formats ship with synthetic fixtures, never game data.

## 9. References

Pinned-commit review before any code adaptation; licenses verified before copying.

- [dd-tools (Chris Purnell)](https://github.com/chrispurnell/dd-tools) — LOT/XFS/SAP/GPL + ~30 converters, already the pinned reference for this repo's parsers
- [Gibbed.MT](https://github.com/gibbed/Gibbed.MT) — ARC v7 + DDDA type-hash tables
- [umvc3-tools (tge-was-taken)](https://github.com/tge-was-taken/umvc3-tools) — MtMax MOD import/export, mtmrlconv, mttexconv
- [RevilMax (PredatorCZ)](https://github.com/PredatorCZ/RevilMax) — MOD import reference
- [Riftstone (Nyrquellts)](https://github.com/Nyrquellts/Riftstone) — runtime hooks, navmesh decode, loader+studio architecture ([Nexus page](https://www.nexusmods.com/dragonsdogma/mods/1174))
- [rise-to-gu (Twelve-eight)](https://github.com/Twelve-eight/rise-to-gu) — MT Framework SBC round-trip + navmesh generation precedent (MHGU)
- [ddon-extractor](https://ddon-research.github.io/ddon-extractor/docs/architecture/extension-mapping) and [Arrowgene DDON server](https://github.com/sebastian-heinz/Arrowgene.DragonsDogmaOnline) — evolved format family reference
- [ArisenTools (mhvuze)](https://github.com/mhvuze/ArisenTools), [gmdDump](https://github.com/mhvuze/gmdDump) — ARC/TEX/GMD utilities
- [DDDAFix (Lyall)](https://github.com/Lyall/DDDAFix) — engine frustum/load behavior notes
- Community: [enemy-spawn editing thread](https://steamcommunity.com/app/367500/discussions/8/451852225132661829/), [FSM editing thread](https://steamcommunity.com/app/367500/discussions/8/451850849192009271/), [RE6 Mercenaries stage mods](https://www.nexusmods.com/residentevil6), [Dark Souls custom-map history](https://www.pcgamer.com/uk/dark-souls-modders-have-added-the-first-custom-map-into-the-game/), [soulsmodding tool index](https://soulsmodding.wikidot.com/tool:main)
