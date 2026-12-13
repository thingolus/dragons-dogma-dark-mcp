# Map editor workflows

Created by **Thingolus**, MIT licensed. On `main` (developed on branch `map-editor`); plan and status in
[MAP_EDITOR_PLAN.md](../MAP_EDITOR_PLAN.md), format findings in
[MAP_EDITOR_RESEARCH.md](MAP_EDITOR_RESEARCH.md), and the runbook for the
first game trials in [MAP_EDITOR_TRIALS.md](MAP_EDITOR_TRIALS.md).

**Read this first.** Tools never write to the game directory; they create
private artifacts that a journaled profile applies and rolls back. Each
part below says whether it has been seen working in the running game or
only checked on files. Seen in game (10-12 December 2026, trials NC1 to
NC140 in [MAP_EDITOR_TRIALS.md](MAP_EDITOR_TRIALS.md)):

- new areas on scenery cells: ground, hills, enemies, NPCs, copied objects,
  a minimap on the 43 cells that ship a minimap tile,
  a place name with its banner, the world-map drawing, saving and loading,
  a door in and back, or walking in over a level border;
- islands on open-sea cells, in grass and rock borrowed from another cell;
- grass tufts planted on new ground, and an area's shape seen from far
  off (`grass`, `far_view`);
- a forest scattered over an area, and a round tower 300 m high whose
  ramp the party walks to the top (`forest`, `towers`);
- scenery of your own: a model with its own picture, drawn and solid, on
  shipped ground, on an area or on new land (`add_scenery`, `scenery`);
- new land on cells the game shipped empty (ground and objects; enemies
  only beside it on shipped ground);
- renamed places, added doors and entry points, moved start points.

Not working, and said so where it applies: the minimap on new areas
(except on the 17 empty cells the game ships a minimap tile for),
enemies standing on new land over empty cells, the place-name banner
there, and three things on a cell with no detail archive in or around it
(the two-cell island's outer cell is one): objects, grass, and arriving
there by door.

## Quick start: a new area in the open world

A scenery cell is one the game ships with terrain but never walks on;
78 exist, sea included. One command builds a playable area there:

```powershell
uv run python scripts/scenery_area.py --example > myarea.json
uv run python scripts/scenery_area.py myarea.json --name MYAREA
uv run python scripts/native_stage_trial.py --candidate MYAREA
```

`--example` is an area joined on foot to the walked cell beside it;
`--example island` is an island on two open-sea cells. Edit the JSON
(cell, height, hills, enemy set, name) and build again. The trial
script launches the game with the area applied and restores saves and
files afterwards. The same is the MCP tool `build_scenery_area` (with
`save_as` and then `apply_map_candidate`) and the viewer's New land tab
(with *save as* and then the Try tab); details under
[A new area on a scenery cell](#a-new-area-on-a-scenery-cell).

## Quick start: new ground inside an existing stage

1. Start the viewer (`.venv/Scripts/python.exe scripts/stage_viewer.py`)
   and open `http://127.0.0.1:8787/`. Pick a stage (the Rift is 615; for the
   open world pick 100 and use a cell such as `49m47n`).
2. **New ground**: load the stage parts, choose the model, the mesh whose
   material the ground takes and the meshes to remove, drag the area, click
   hills, set an edge blend (for example 300) so the ground meets its
   surroundings, give a name and build.
3. Follow **view in 3D** under the result to look at it. Lower **skip
   meshes wider than** or set **cut away above y** if sky layers hide it.
4. Populate it: select a placement and **copy to next map click**, or move
   placements, then **build private candidate**.
5. `scripts/stage_profile.py check --candidate <name>` checks the saved
   candidate offline; `scripts/native_stage_trial.py --candidate <name>`
   tries it in the game with saves and files restored afterwards.
   `scripts/stage_profile.py list` checks every saved candidate and prints
   one line each.

The same steps exist as MCP tools (`replace_stage_ground`,
`edit_stage_layout`, `edit_start_points` and the rest below) for scripted
or agent-driven work.

## What you can do

| Goal | Tools | State |
| --- | --- | --- |
| See what a stage is made of | `build_stage_graph`, `stage_graph`, `inspect_stage`, `list_stage_cells`, `list_stage_archives`, `stage_format_registry` | Structural index of 3,396 archives |
| Look at a stage | `scripts/stage_viewer.py`, `export_stage_scene` | Top-down placements, start positions (entry, autosave and restart points), st100 grid + minimap, geometry / collision / navmesh overlays |
| Move, clone or remove placements (enemies, NPCs, props, lights) | viewer move queue; `inspect_stage_layout`, `edit_stage_layout`, `edit_game_parameters` | LOT v16, reviewed record classes |
| Change which enemy kinds a group lists, spawn caps, respawn days, hours, quest windows | `inspect_layout_groups`, `edit_layout_group_units`, `edit_game_parameters` | GPL v158, all 197 shipped files parse |
| Rename a place | `rename_world_place(slot, text)` | The 277 place names the game ships, in the two archives and the packed message file the banner reads |
| Say where a name applies | `inspect_place_areas`, `edit_place_areas` | Areas (position, radius, name) of the 23 stages that have them; not the Rift |
| Move where the player appears (entry, autosave and restart points) | `export_stage_scene` to list them; `edit_start_points` | Position and facing of existing records, optional snap to the ground |
| Add a way in: a walk-in door area and, if wanted, a new entry point | `inspect_doors`, `add_entrance`; `entrance` in a `new_land` spec | One door record and one entry record appended; verified in game on the open world, onto new land and back |
| Plant a forest, raise a tower | `forest` and `towers` of `build_scenery_area` | A shipped cell's trees scattered over the area; a round tower with a walkable ramp to its top; both verified in game on the island (NC118-NC122) |
| Add a model of your own, with its own picture | `list_scenery_files`, `add_scenery`; `scenery` of `build_scenery_area` and `build_new_land` | A JSON or glTF model (or the built-in cottage) drawn in a new texture and stood on or walked into; verified in game on shipped ground, the island and new land (SCN1-SCN6) |
| Place a chest, a pickup or another shipped object | `list_placeable_objects`, `add_placed_objects` | A copy of a shipped object record with chosen contents; verified in game on shipped ground and on new land (CH1, CH4) |
| Build a fort, a camp or a village in one call | `add_scenery_kit` | Built-in models at one height; the fort verified in game on new land (KIT1) |
| Join two places by a teleport | `add_teleport` | A walk-in door at each end, marked by a stone archway, leading in front of the other; verified in game both ways (TP1) |
| Build a new area with enemies on a scenery cell | `list_world_cells` (`scenery_cells`), `build_scenery_area` | Ground, collision, region model, door, way back and enemy sets in one call; verified in game on 52m61n |
| Put enemies beside new land, or anywhere on shipped ground | `inspect_stage_enemy_sets`, `add_stage_enemy_set`; `guards` in a `new_land` spec | A stage-wide enemy set copied under one of three free group numbers; verified in game with set 25 |
| Change door/flag logic, stage scripts | `inspect_game_parameters`, `edit_game_parameters` | `.stp`, `.sce`, `.mlm`, `.fsm` are plain XFS |
| Export geometry | `inspect_model`, `export_model` | MOD v212, positions + triangles as glTF |
| Bring in geometry | `import_model_gltf` (replace a model's geometry), `append_model_mesh_gltf` (add a mesh to an existing model), `remove_model_meshes` (take meshes out) | Three vertex formats; donor supplies materials |
| Choose a texture for new geometry | `inspect_materials` | MRL v32, read only: which textures each material and mesh of a model uses; pass the chosen mesh as `template_mesh` |
| Raise or lower existing ground | viewer brush mode; `sculpt_terrain` | Round brushes in world coordinates; moves existing model and collision vertices, waypoints and placements in every affected archive |
| Rebuild terrain from a heightmap | `export_terrain_heightmap`, `generate_terrain_model` | Model → 16-bit PGM → model; one mesh, donor's material |
| Replace the ground of a place in one step | viewer New ground panel; `replace_stage_ground` | Heightfield in, old meshes and floor collision out, edges blended, navmesh or waypoints, placements and start positions moved; interior stages and open-world cells |
| Draw new ground on the map screen | `redraw_map_tiles` | Relief shading and contours on map-screen tiles; needs the stage's measured calibration (known: Gran Soren) |
| Rebuild a block of open-world cells | `replace_world_region` | One heightmap over up to 4 by 4 cells; new cells meet exactly, the block's border blends into the old ground |
| Look at a stage or candidate in 3D | viewer `/3d` page | Model and both collision files; installed or candidate; no textures |
| Make geometry walkable | `inspect_collision` (lists surface groups with their flag words), `generate_collision` (optionally from chosen meshes), `append_collision_part`, `remove_collision_triangles` | SBC; generated single-part files, a new part on an existing file, or triangles cut out of one |
| Give AI a navmesh | `inspect_navigation`, `generate_navigation` (optionally from chosen surface groups) | NAV v33 interiors; no off-mesh links |
| Read and edit open-world navigation | `inspect_waypoints`, `edit_waypoints` | WAY v38; move/add nodes, flags and links inside one tile. No node removal, no cross-tile links |
| Check a candidate before launching | `validate_stage_archive` | Parses every reviewed entry, checks internal references and bounds, diffs against the original |
| Package and try a change | `repack_asset_archive`, `scripts/stage_profile.py`, `scripts/native_stage_trial.py` | Journaled apply/restore with save backup |

## The viewer

```powershell
.venv/Scripts/python.exe scripts/stage_viewer.py --port 8787
```

Open `http://127.0.0.1:8787/`. The map opens on the open world (stage
100); the stage list is at the top left. Drag to pan, wheel to zoom, **F**
or **fit** shows the whole stage, and the line at the bottom left gives the
world position and cell under the mouse. The side panel has seven tabs (the seventh, Monsters, is in MONSTERS.md); the first six:

| Tab | For |
| --- | --- |
| **Explore** | Layers (placements, minimap, geometry, collision, navmesh, buildable cells), the legend, and what a clicked marker is. |
| **Objects** | Moving or copying a placement, and building the queued changes. |
| **Sculpt** | Brushes that raise, lower or level existing ground. |
| **Ground** | New ground inside a stage or one open-world cell, and rebuilding a block of cells. |
| **New land** | New land on empty cells or a new area on scenery cells, in numbered steps. |
| **Try** | The saved candidates: check one, put it into the game, take it out again. |

Buttons marked **pick on map** (and *add hills by clicking the map*) turn
the next map click into a value for the fields beside them; a chip at the
top of the map names the active tool, and **Esc** or **done** ends it.
While something is being built a marker at the top right counts the
seconds; results that were refused show in red. Every build makes a private
candidate, and the form is kept in the browser between visits. The viewer
binds to localhost only and writes to the game directory only from the
**Try** tab, after a confirmation.

**Try** lists every build that was saved under a name (*save as*), newest
first. **check** runs the offline check. **put into the game** runs the
check, backs up the save and replaces the game's files through a journaled
profile with a recovery marker; the game must be closed, and it is refused
while another profile is applied. Start the game yourself, look, close it,
and press **take out again**: the original files come back, and the save
backup too if the save changed. The page does not start or drive the game.

In **Objects**, click a marker to see its archive, entry, record and
identity. To move it, type a position and press **queue this move**, or
tick **drag the selected placement** and drag it. **copy to next map
click** queues a copy of the selected placement at the next spot you click
(same height as the source; every other field, including type and set, is
copied, with a new identity). **build candidate** runs every queued move
and copy through the same validated editors the MCP tools use and reports
a repacked-archive artifact id per touched archive.

The **New land** tab starts with three examples, each a setup that was
walked in the game: *hills* (one cell west of Gran Soren), *continent*
(sixteen cells in the bay to its east) and *island* (a scenery area on two
open-sea cells). An example fills the whole form and moves the map to its
cells; change what you like and press **build new land** (empty cells,
orange dashes on the map) or **build scenery area** (shipped scenery
cells, blue dots). The steps are: where (first cell and block size),
height and shape, surface (materials, grass tufts, forest), tower, way in
and back, enemies and names, build. In step 2, **generate a continent**
makes the hills of a whole landmass from a seed (the die tries another),
and **preview the shape on the map** draws the ground that the base
height, the hills and the generator give: green for gentle ground, grey
for rock, blue for ground under the sea height given beside the button.
The preview is drawn from the numbers alone; the fit to the land around
(`edge_blend`) and the levelling under a tower are not in it. A link can
open a tab and an example directly:
`http://127.0.0.1:8787/#tab=land&example=continent&preview=1`.

Start positions are drawn as diamonds (white entry, blue autosave, pink
restart) and place areas as dashed circles labelled with the place name
they point at; both can be switched off.

**open 3D preview** (also `http://127.0.0.1:8787/3d?stage=<N>`) shows a
stage in 3D (for the open world, name a cell such as `49m47n`: it is
shown with its eight neighbours, terrain only): the visible model and, optionally, the walked-on
collision (`h`, green) and the second collision file (`e`, blue). Drag to
orbit, shift-drag or right-drag to pan, wheel to zoom. Give a candidate
archive id to see a built candidate instead of the installed stage; the
New ground result links straight to it. Meshes wider than the given limit
(50,000 by default; sky domes and cloud layers) are left out, so lower it
to see the ground in stages with wide backdrops (6,000 suits the Rift);
**cut away above y** leaves out meshes that start above that height and
collision wholly above it, which removes sky layers and opens up
ceilings and roofs (1,000 suits the Rift).
Placements and start positions of interior stages can be shown as
coloured points (from the installed files, not from a candidate).
Geometry only: no textures, materials or lighting.

**Rebuild a block of open-world cells** (Ground tab, stage 100) builds
`replace_world_region` candidates: give a block of cells (at most 4 by 4);
the heights start from the current ground, sampled on a 33 by 33 grid, and
the hills of the Hills card are added on top. The result links each
rebuilt cell to the 3D preview.

The **Ground** tab builds `replace_stage_ground` candidates from the page.
Press **load stage parts** to list the stage's models, their meshes and
the collision files (for the open world, type a cell such as `49m47n` in
the field next to the button first: the panel then works on that cell's
archive, keeps its walls and leaves the waypoints to `drape_waypoints`). Pick the model, the mesh whose material the new
ground takes, the meshes to remove and the collision files to add it to.
Press **drag the area on the map** and drag a rectangle, then **add hills
by clicking the map** and click to place hills (height and radius from
the fields; negative heights dig). The grid size and base height set the
heightfield. **cut the old floor inside the area** removes floor
triangles that lie inside the rectangle; large floors such as the Rift's,
whose few triangles reach far beyond any area, need **also floor
triangles that only reach into it**, which can leave old floor missing
just outside the rectangle. **build new ground** reports the
meshes, cut and added triangles, moved placements, the navmesh, each
archive's check and the ground under the start positions; with a name it
is saved for `scripts/stage_profile.py check --candidate <name>`.

To reshape ground, open the **Sculpt** tab (map clicks then add brushes), choose raise / lower (negative digs)
or level to a height, set a radius and click the map: each click places a
brush, drawn as a circle, and the panel shows the collision heights under
it, which helps when choosing a level or the `only between y` limits. **build sculpt candidate** runs
`sculpt_terrain` (described below) on every archive the brushes reach and
lists a private archive and its check result for each. Give it a name and
the set is saved so `scripts/stage_profile.py check --candidate <name>` and
the trial script can take all its archives at once.

Coordinates: for the open world (stage 100), cell `(m, n)` spans world
x in `[10000*(n-50), +10000)` and z in `[10000*(m-50), +10000)`; terrain and
collision inside a cell archive are cell-local. Interior stages are in world
coordinates. About 100 units make one metre by the look of the data; that
scale is an inference.

The **Monsters** tab is described in [MONSTERS.md](MONSTERS.md).

## Whole areas through MCP tools

The same builders the page and the scripts use are MCP tools, so an agent
can make an area from start to finish:

```text
map_editor_examples()                      → specs walked in the game (land, continent, highmoor, island)
list_world_cells()                         → empty cells beside land, and scenery cells
preview_land_shape(cell, cells_m, cells_n, base_height, hills, landform, sea)
                                           → lowest and highest point, share above the sea, summit, a coarse height grid
build_new_land(..., save_as="MYLAND")      → new land on empty cells, saved as a candidate
build_scenery_area(..., save_as="MYAREA")  → a new area on scenery cells, saved as a candidate
save_map_candidate(name, archives)         → the same for any other builder's archives
list_map_candidates(query) / check_map_candidate(name)
apply_map_candidate(name)                  → check, save backup, journaled profile; the game must be closed
map_candidate_status() / restore_map_candidate()
```

`build_new_land` takes what the `new_land` spec takes as typed arguments:
the block, `base_height`, `hills`, a `landform` (`seed`, `shore`, `peak`,
`peaks`, `roughness`), `shape_from`, materials, `grass`, `forest`,
`towers` (a tower's `at` is `[x, z]` or `"summit"`), `entrance`, `guards`,
`props`, `layouts`, `name`, `draw_on_map`, `far_view` and `waypoints`. Its
answer is a summary (cells, heights, landform, towers, tree and tuft
counts, warnings); builds of more than 40 archives list them only in the
saved candidate, so give `save_as`. `apply_map_candidate` and
`restore_map_candidate` are the same journaled route as
`scripts/stage_profile.py apply|restore`: the game must be closed, a
pending recovery marker is never bypassed, and nothing starts the game.
Seen on 12 December 2026 against the installed game: a one-cell continent
with a summit tower built, saved, checked, applied and restored through
these tools, the save unchanged (candidates MCP2, MCP3). That shows the
tools work, not anything in the game.

## Editing through MCP tools

A typical layout change:

```text
build_asset_index() → search_assets(index, "st220_00m00n_p02") → extract_indexed_asset(...)
inspect_stage_layout(entry) → edit_stage_layout(entry, [{op: clone_record, record: 2, new_index: 9000}])
edit_game_parameters(new_entry, [{path: "$/7/mPosition/0", expected: ..., value: ...}])
repack_asset_archive(archive, [{index, artifact_id, expected_sha256}]) → private archive id
```

Record identities (`index`) are not positions: shipped layouts contain gaps,
so cloning never renumbers and you pick an unused identity. Layout edits
exist once per layout; they do not need repeating in sibling archives.

Enemy groups: `inspect_layout_groups` shows each group's unit kinds, layout
ids and conditions. A layout id is `(stage, set number, split x, split z)`,
which ties the group to a LOT set file such as `st406_00m00n_e31`.
`edit_layout_group_units` sets, adds or removes kinds; numeric conditions
(`mSetCountMax`, `mRspnCondition.mRspnDay`, `mAppearBgn`/`mAppearEnd`, set
hours) go through `edit_game_parameters`. Listing a kind does not prove the
stage can spawn it — model residency is separate and untested here.

Custom geometry, the conservative way:

1. Export or model your mesh; write it as glTF/GLB into a folder configured
   under `mod_sources`.
2. Add it to an existing stage model with `append_model_mesh_gltf` (every
   existing mesh stays unchanged) or replace a single-mesh model's geometry
   with `import_model_gltf`.
3. Add its triangles to the stage's collision with `append_collision_part`
   (existing parts stay byte-identical), choosing the surface group of nearby
   floor.
4. Repack both entries into one archive and try it with the trial script.

To clear old ground first, `remove_model_meshes(model_entry, [numbers])`
takes meshes out of a model together with their vertices and strips and
leaves every other mesh (sky, fog, distant scenery) exactly as it was.
`inspect_model` lists the mesh numbers, and `inspect_materials` shows
which textures each uses. Remaining meshes are numbered again from 0, so
inspect the result before naming a `template_mesh`. Removal does not touch
collision, navigation or placements; those are separate files. Models whose
vertex blocks exceed 65,536 vertices are refused (2% of stage models).

## Terrain from a heightmap

The open world is a grid of cells; each cell's terrain model is cell-local,
10,000 by 10,000 units (x and z from 0), in `split/.../st100_<m>m<n>n.arc`
as `scr\st100\model\...\st100_<m>m<n>n`.

1. `export_terrain_heightmap(model_entry)` samples the model's top surface
   into a 16-bit PGM (default 65 by 65 points, about 1.5 m apart) and
   returns `base_height` and `height_range`. The PGM is a private artifact;
   copy it into a `mod_sources` folder to edit it. Any image editor that
   saves 16-bit greyscale PGM works: black is the base height, white is base
   plus range, row 0 is the lowest z.
2. `generate_terrain_model(donor_entry, source_name, relative_path,
   expected_sha256, base_height, height_range)` turns a PGM (or a JSON
   `{"heights": [[...]]}` grid of absolute heights) into a single-mesh
   model. Use the cell's own model as donor so the material stays valid.
   The new surface takes the material and vertex format of one donor
   mesh: the first one in a writable format, or `template_mesh`. `inspect_materials(material
   entry, model entry)` lists every mesh with its textures so you can pick.
3. Make it walkable. The better way keeps the cell's walls and barriers:
   `remove_collision_triangles(<the cell's st100h_<m>m<n>n_mrg00 entry>,
   regions=[{"x": 5000, "z": 5000, "radius": 8000}], group_flags=[1])`
   takes out the old floor (collision in a cell file is cell-local, so
   that circle covers the whole cell), then `append_collision_part(<that
   result>, <new model>, mesh=0, group_index=<the 0x1 group>,
   part_group_id=<the first part's group id before the cut>)` adds the new
   terrain. The quicker way, `generate_collision(model,
   reference_collision_entry_id=<the cell's h entry>)`, builds the whole
   file from the terrain alone and so drops every wall, rock and barrier
   in the cell (773 triangles in cell 49m47n, some reaching y 80,000);
   candidates T and T2 compare the two. Repack model and collision
   together, then `validate_stage_archive`.
4. `drape_waypoints(waypoint_entry, new_collision_entry)` re-seats AI
   waypoints on the new surface. Waypoint tiles are on a different grid
   from terrain cells, so one cell is overlapped by up to four tiles
   (`split_way/.../st100_<m>m<n>n_way.arc`); drape each. Set `max_shift`
   (for example 500) so nodes standing on bridges or buildings the
   heightfield lacks stay where they are.

`replace_stage_ground(stage=100, cell="49m47n", model_name="st100_49m47n",
collision_names=["st100h_49m47n_mrg00"], ...)` does steps 2 and 3 (the
wall-keeping way) in one call, and step 4 too with `drape_waypoints=true`
(waypoint nodes over the new ground take its height; `waypoint_max_shift`,
default 500, holds nodes that stand on bridges). On cell 49m47n it drapes
the same three tiles as the step-by-step dry run, 73 nodes in the first. Origin and cut regions are given in world
coordinates (cell 49m47n spans x -30000 to -20000, z -10000 to 0) and
moved into the cell's local space; `remove_meshes` can list all of the
cell model's meshes to replace its terrain outright. Navmesh regeneration
is refused there. On cell 49m47n
it builds in a few seconds and validates clean. `edge_blend=1500` fades
the heightfield into the old ground within 1,500 units of the area's edge
(the removed meshes' surface, else the cell's collision floor, else any
collision of the stage there, which reaches into the neighbouring cells),
so a cell's borders keep matching its neighbours: with the whole cell
raised by 400, the step at its eastern border went from a median 400 to
0 (worst 30, where the 65-point grid is coarser than the neighbour).

For more than one cell, `replace_world_region(m_first, m_last, n_first,
n_last, source_name, relative_path, expected_sha256, ...)` takes one
heightmap over the whole block (up to 4 by 4 cells; row 0 at the lowest
z). Each cell gets a 65 by 65 heightfield sampled from it, so the new
cells meet exactly where they touch; the block's outer border fades into
the surrounding ground over `edge_blend` (default 1,500); walls, waypoints,
placements and start positions are handled per cell as above, with shared
archives (waypoint tiles, layout archives, `game_main.arc`) carried from
cell to cell. On cells 49m47n and 49m48n it builds eight archives in under
half a minute, all validating clean, with no step at all between the two
new cells.

A full dry run of these steps on cell 49m47n (65 by 65 resample plus a
400-unit mound, cell edges unchanged) produced a cell archive and three
waypoint archives that all validate clean; they are recorded in
`private/native-trial/open_world_terrain_candidate.json` and have not been
tried in the game.

Measured on cell 49m47n: export at 65 by 65, regenerate, and compare on a
129 by 129 grid — median height difference 0, 99% of points within 44 units
(0.44 m), worst 203 units at a cliff edge. What this does not do: it drops
every other mesh of the donor (water planes, cliffs with their own
materials, overhangs), uses one material for the whole cell, does not
match neighbouring cells' edges for you (the result lists edge heights for
grids up to 33 by 33), and leaves the cell's second collision file
(`st100e_...`, a different kind) and its waypoints untouched.

## Sculpting terrain in place

`sculpt_terrain(stage, brushes)` is the lighter way to reshape ground. A
brush is a circle in world coordinates (the ones the viewer shows):

```json
{"x": -25000, "z": -5000, "radius": 3000, "height": 400}
```

`height` is the change at the centre (negative digs), falling off smoothly
to nothing at `radius`. Give `level` instead of `height` to flatten: the
ground is pulled to that absolute height, fully inside `inner_radius` and
blending back to the old shape at `radius`, which is how you make a flat
plot or a road bed. `inner_radius` gives a raise brush a flat-topped
plateau, and `min_y`/`max_y` restrict a brush to vertices between two
heights, which is how you shape a floor without lifting the roof above it.
Brushes apply in the order given.

The tool finds every archive of the stage a brush reaches and, in each,
moves what is already there: model vertices and collision vertices (both
collision files of an open-world cell) by the brush change at their own
height, and waypoint nodes, LOT placements such as props and enemies, and
start positions (where the player appears after entering, loading or
resting) by the change of the ground under them, so a lamp on a post stays
as high above the ground as it was. A stage's entry points are stored in
`game_main.arc`, which all stages share; a changed copy of it is part of
the result only when an entry point is under a brush. Nothing is added or removed, so every mesh,
material, collision surface type and link survives. It returns one private
archive per changed game archive with an offline check verdict; give them
all to `scripts/stage_profile.py` as `--target`/`--asset` pairs.

A level brush flattens everything in its height range, including rocks or
steps that are part of the terrain model, so keep it to open ground or
narrow the range. By default it keeps 2% of the original relief
(`strength` 0.98): flattening a vertical collision face completely would
leave a triangle with no area, which no shipped collision file contains,
and the collision editor refuses to write one. `strength: 1` is accepted
where the ground has no such face. If any model or collision file cannot
follow the others, the result says `consistent: false` and names it; do
not trial such a set.

Compared with the heightmap route above: sculpting keeps everything the
cell had and cannot make shapes finer than the existing vertices allow;
the heightmap route makes a clean new surface at any resolution but
replaces the cell's model with one mesh and one texture. Every layout
of the stage is moved, including the sets quests switch on, because they
all live in the stage's own archives. Sculpting does not move positions
written inside quest and AI scripts, enemy group areas (which normally
reach more than 1,000 units above the ground), effects, sounds, water or
far-distance models, and it warns when a brush finds almost no
vertices (large flat polygons, as in most interiors).

## Start positions

A stage's start positions are the spots where the player appears: entry
points (used when coming in from elsewhere), an autosave point and restart
points. `export_stage_scene` lists them with a role and a record number,
and the viewer draws them as diamonds. To move one:

```json
{"stage": 220, "edits": [
  {"role": "entry", "record": 0,
   "expected_position": [755.4233, 2.6962, -669.5714],
   "position": [815.0, 20.0, -669.5], "angle": 1.0, "snap_to_ground": true}
]}
```

`expected_position` is the position the scene lists now (the edit is
refused if the file holds something else). `snap_to_ground` replaces the
height with the collision height nearest to the one given, which is where
shipped start positions sit; without it the result warns when the point is
far from any collision surface. Entry points are stored in `game_main.arc`,
which every stage shares, so moving one returns a changed copy of that
archive; autosave and restart points are in the stage's own master archive.
The party offsets of a record are left as they are.

Doors decide which entry point is used. A stage's doors are records of
its `stNNN_door` file: an area, and the stage and entry point number it
leads to. `inspect_doors(stage)` lists them. `add_entrance` adds a walk-in
door area and, if the arrival is a new position, a new entry point with
the next record number:

```json
{"door_stage": 100,
 "area": {"center": [26268, 32100, 59347], "size": [800, 800], "height": 600},
 "to_stage": 100,
 "arrival": {"position": [-20635, 36396, -1618], "snap_to_ground": true}}
```

Give `"arrival": {"record": 7}` to lead to an existing entry point
instead. One record is appended to each file and nothing else changes.
This is verified in the game on the open world: the added door took the
party to the added entry point. Doors with a prompt, and door models, are
not built.

## A new place inside an existing stage

New stage numbers are not possible, so a new place is built by replacing
the ground of a stage the game already has.

**In one step**: `replace_stage_ground` runs steps 2 to 6 below on a
stage's master archive from a heightmap. For the Rift:

```text
replace_stage_ground(stage=615, model_name="st615_md00", template_mesh=12,
  remove_meshes=[11, 12], collision_names=["st615h_mrg00"],
  source_name=..., relative_path="arena.pgm", expected_sha256=...,
  size_x=3400, size_z=3400, origin_x=-1700, origin_z=-1700,
  base_height=-40, height_range=560, uv_repeat=5.3,
  cut_regions=[{"x": 0, "z": 0, "radius": 900}], cut_touching=true,
  regenerate_navigation=true, wall_inset=30, reseat_placements=true,
  snap_start_points=true)
```

It returns the repacked master archive (and navigation archive), their
offline check verdicts, what was cut and added, and the ground under each
start position, with a warning where a start position is left in the
air. `template_mesh` may be one of the removed meshes: the new ground
takes its material before it goes. `edge_blend` (a distance) fades the
heightfield into the old ground near the area's edge so the new ground
meets its surroundings without a step. With `reseat_placements`, layout
placements of the master archive that stood on removed ground (within 100
units of a removed mesh or a cut collision triangle) are raised or lowered
onto the new ground; placements on anything kept, and placements in other
archives, stay where they are. With `snap_start_points`, start positions
over the new ground are moved onto it through `edit_start_points`; an
entry point lives in the shared `game_main.arc`, so that archive then
joins the result and must be applied with the others. In the viewer both
are ticked by default. The steps it runs, for doing them one
by one:

1. Look at the stage model: `inspect_model` lists its meshes,
   `inspect_materials` their textures. A stage model also holds sky, fog
   and distant scenery; decide which meshes are the ground you want gone.
2. Add the new ground first, while the mesh whose material you want still
   exists: `generate_terrain_model(..., template_mesh=<a ground mesh>,
   keep_donor_meshes=true)` for a heightmap, or `append_model_mesh_gltf`
   for a modelled mesh. Then `remove_model_meshes` takes the old ground
   out. Removal renumbers the remaining meshes, so inspect again.
3. Clear the old collision where the new ground goes:
   `remove_collision_triangles(collision, regions=[{x, z, radius}],
   group_flags=[1])` takes out the floor triangles that lie wholly inside
   a vertical cylinder (`touching=true` also takes those that only reach
   into it, which is what large floor triangles need; `min_y` / `max_y`
   and `parts` narrow it further). Leave the wall groups alone if the
   place should keep its invisible boundary. Parts that lose triangles are
   rebuilt and renumbered, so inspect again afterwards.
4. Make it walkable. `inspect_collision` lists the surface groups of the
   stage's physics collision (`st<N>h_...`) with their flag words and how
   many floor, wall and ceiling triangles use each; across the stage
   master archives flag word `0x1` is the walkable floor (144,016 floor
   triangles) and `0x2000` the walls. `append_collision_part(collision,
   model, mesh=<the new mesh>, group_index=<the 0x1 group>)` adds the new
   ground and keeps everything else, including invisible boundary walls.
   The second, more detailed collision file (`st<N>e_...`) follows the
   visible surface in most stages; add the new mesh there the same way.
5. `generate_navigation(collision, group_flags=[1])` builds a navmesh from
   the walkable floor only; `wall_inset=30` pulls its border back from
   walls, as shipped navmeshes are (a median of 29 units). Only border
   vertices move, so a wall standing in the middle of a floor does not cut
   a hole. This is the least tested piece; leave the shipped navmesh in
   place for a first trial unless it no longer fits.
6. Check where the stage's start positions are (`export_stage_scene`), and
   keep the ground there or move them with `edit_start_points`
   (`snap_to_ground`, with the new archive in `base_archives`).
7. Repack model and collision into one archive, run the offline check,
   then try it.

Step 3 can be skipped for a first trial if the new ground is everywhere
at or above the old floor: the old floor then just lies unused beneath it.

What is still missing: placements, enemy groups, zones and effects stay
where they were and have to be moved or cleared separately; and there is
no way yet to change what the stage is called, its map or its music.

Worked example, file side only: the Rift (stage 615) is a flat arena about
nine metres in radius inside a ring of rocks. Three candidates were built
from it: one adding a mound, one replacing floor and rocks with a new
heightfield, and one doing the same with the old floor and rock collision
cut out first; plus a regenerated navmesh. All pass the offline check and
are listed in `docs/MAP_EDITOR_TRIALS.md` as R1, R2, R3 and N.

## Place names

The game's place names are one text table per language,
`id\DDN\message\common\map_placelist_<eng|jpn|fre|ger|ita|spa|zht>`, 277
strings each, labelled `map_list_area0` to `map_list_area275` plus a colon.
The same table is in two archives, `nativePC/rom/bbs_rpg.arc` and
`nativePC/rom/bbsrpg_core.arc`, and a third time in the loose packed
message file `nativePC/rom/message/message.pck`, which holds 9,684 text
tables. The banner shown on walking into a place reads the packed file:
in game, a name changed only in the two archives still showed the old
text (NC74), and a new name written only there showed an empty banner
(NC72). `name_world_place` writes all three; `edit_asset_text` reaches
only the archives.

`rename_world_place(slot, text)` changes a shipped name in all three
places and every language. By hand, the archives' tables are reached so:

1. `open_asset_archive` each archive, `inspect_asset(operation="entries",
   query="map_placelist")`, then `extract` the language you play in.
2. `inspect_asset(operation="text", query="Rift")` finds the string; the
   Rift is `map_list_area10`, "Beyond the Rift". Entries 221 to 242 are
   blank.
3. `edit_asset_text(entry, [{index, expected, text}])`, then
   `repack_asset_archive`.

A new place built inside an existing stage keeps that stage's name entry,
so renaming the entry renames the place. The banner on entering has been
seen (it reads the packed message file); where else each name appears
(the map, the save list) has not been observed.

Twenty-three stages also have a place-area file (`scr\stNNN\etc\stNNN`
in the master archive) that ties spheres or cylinders inside the stage to
name entries: Gran Soren's districts, Cassardis's houses, the Chambers of
stage 601. `inspect_place_areas(stage)` lists them with the name each one
points at; `edit_place_areas(stage, operations)` moves them, resizes them,
points them at another name, copies one to a new spot or removes one. For
a place built inside such a stage, add an area over it and point it at a
renamed entry. The Rift has no such file, and archives cannot gain new
entries with these tools, so there it is the name entry alone.

## New land in empty open-world cells

Everything above edits ground that already exists. The open world can also
gain land where it has none. The game registers a grid of 1,320 cells
(m 40 to 72 by n 30 to 69), but only 421 of them have a terrain archive.
`list_world_cells` shows the grid as text (`#` land, `.` registered and
empty) and lists the 131 empty cells that border land, with the sides they
touch.

### What works in the game

Tried on build 2364871 without the co-op runtime on 10 and 11 December
2026. `docs/MAP_EDITOR_RESEARCH.md` has each trial.

| Part | In the game |
| --- | --- |
| Ground to stand and walk on | Works. The game reads nothing from a new cell's own archive, so the builder adds the collision and the drawn mesh to the nearest shipped cell's files (the host) |
| Ground materials | Work: the host's material, or the donor's grass and rock |
| Trees, rocks, lights and other objects | Work, added to the host's detail archive |
| A way in and a way back | Works: a door area and a new entry point (`entrance`) |
| Walking from one new cell into the next | Does not work: the party is held 535 units inside the border of the new cell it arrived on (DEEP1, DEEP3). The ground beyond is drawn and solid. A block of new cells is one cell to walk on per entry point, and scenery beyond |
| Walking between new land and the shipped cell beside it | One way only: the party walks off the new land onto shipped ground (EL2), but coming from shipped ground it is held 535 units before the border (EL5). New land is entered through a door or teleport |
| Land more than one cell from shipped land | Drawn and solid, but out of reach: the game cannot start there (an entry point there never loads, and neither does a save made there) and the party cannot walk there |
| Saving on new land next to shipped land | Works: the save loads and the party stands on the new ground |
| World map drawing | Works; it shows once the player has been there, as everywhere |
| Enemies and NPCs | Do not appear when placed on new land, whichever files hold them: the game creates no actor for them (EL3), also on a cell where the minimap works (EL16). No shipped record of any kind stands over an empty cell, so there is no setting to copy. A copied enemy set on shipped ground at the border works (`guards`); its enemies come up to the border line and stop there (EL1, EL2, EL11), so they fight a party standing at the land's edge and no further in |
| Minimap | Works on 17 empty cells, black on the rest. The game shows only the minimap tiles it shipped, and it ships one for 48m55n, 48m56n, 51m59n, 51m63n, 53m59n, 54m59n, 59m40n, 64m56n to 64m59n, 65m56n to 65m59n, 66m52n and 67m52n (`list_world_cells`: `minimap_cells`; nine of them touch shipped land). On those, `build_new_land` redraws the tile from the new ground: light where it is gentle, black where it is steep (EL15, EL17). A tile added for any other cell is not shown |
| Place name | No banner on new land: walking into a named circle there showed nothing in two runs (NC76), nor on 51m59n where the minimap works (EL20). The same name on a rebuilt scenery cell shows its banner (NC75), so name a place on a scenery area or on shipped ground |

Arriving on new land also needs the area's base-colour textures as loose
files; `new_land` adds them to the candidate.

### Building it

`add_world_cell(cell, donor_cell)` builds the land for one of
them. With `cells_m` and `cells_n` it builds a block of up to 4 by 4 empty
cells, from `cell` northwards and eastwards, as one area: the cells share
one heights grid, so they meet exactly. Each cell gets:

- a 65 by 65 heightfield in the donor cell's terrain material;
- the donor's material file, with the normal maps it binds from the donor
  archive (base colours are shared through `stage100/area/area_index*_high`
  and are already loaded around the cell);
- both collision files, generated from the new ground.

The height is `base_height`, or by default the median of the neighbours'
ground along the cell's borders, plus any round `hills`, given in world
coordinates. Each border that has land outside it is fitted to that land,
and the fit fades in over `edge_blend`, so the new ground meets the old
without a step: under one unit in the 48m48n example. Borders with no land
outside stay open, and the corners ramp between them. For a block, the
fit applies to the block's outer border. A border that has land along at
least a quarter of its length is fitted, the rest of it follows the
nearest fitted point. Take a neighbour as
the donor, so the new cell uses a material the area already shows.

The result is a private archive for a path that does not exist yet. The
offline check (`scripts/stage_profile.py check`) knows such candidates. It
requires the path to be empty and to be the cell's own terrain path. The
journaled profile adds the file and deletes it again on restore. The 3D
preview draws new-cell candidates with their neighbours: give one of them
as the cell. The candidate box takes several archive ids, separated by
commas, so a whole block can be seen at once. For the open world the points layer
draws what the candidates add: enemies, objects and lights by group, and
waypoint nodes in cyan.

Enemy and NPC placements can be written, but none has appeared on new
land in the game so far (see the table above). `add_world_cell_layout(cell,
donor_cell, ground_archive_id)` builds the new cell's layout archive, which
is also a registered path that is still empty. The archive holds copies of a donor
cell's layout entries (enemy groups `e###` and NPCs `n##`; you can choose
which). Every record moves by the offset between the two cells, so a
group keeps its arrangement. Each record is set on the new ground at the
height it had above the old ground. Give the new cell's terrain candidate
as `ground_archive_id`.

Each copied entry gets a set number that no shipped layout uses, unless
you pass `keep_set_numbers`. Shipped numbers repeat across neighbouring
cells, so they may name encounter sets the game tracks. How a new set
saves and respawns is not known. Copying NPC entries may duplicate story
characters.

New ground can also copy the shape of land that exists (`shape_from`, a
cell name). The terrain model of the block of the same size starting at
that cell is sampled point for point. It is shifted so its median height
meets the new land's base height, then hills and the border fit apply as
usual. The terrain model is used rather than collision, which also holds
tree trunks, rocks and walls. Copy that cell's objects too
(`add_world_cell_props` with the same donor) and they stand on the ground
they were made for: a cloned cell. The viewer has a "shape copied from"
field.

The ground the game draws for new land is a mesh in the neighbouring
shipped cell's model (the host), because the game reads nothing from a new
cell's own archive. By default that mesh takes the host's main ground
material. With `ground: "donor"` it takes the donor cell's material, and
with `two_materials` (`materials: "auto"` in `new_land`, "grass and rock"
in the viewer) two of the donor's: ground steeper than `slope` (rise over
run, default 0.6) gets the donor's rock material, the rest its grass
material, picked by the textures the materials bind (`grass`, `rock`); if
the donor has no such pair, one material is used and the report says so.
Brought materials are copied into the host's model and material file,
with the textures the donor's archive holds for them; a material with a
data area outside its block (water and other animated ones) is refused.
The two meshes share their edge vertices and normals, so they meet without
a crack. Verified in game: grass with a rock hill from 50m46n on new land
51m60n hosted by 50m60n (NC40).

With `ambience`, a new cell also carries the donor's ambient sounds and
effects: the region's sound banks, sound zones and effect lists, which
shipped cells of a region share by name. Entries named after the donor
cell are not copied.

Trees, rocks, buildings and lights come from `add_world_cell_props(cell,
donor_cell, ground_archive_id)`, or `props` in a `new_land` spec, which
also puts them where the game reads them: in the host cell's detail
archive, merged into its layouts. A cell's objects live in its detail
archive (`split_sub`), another registered path that is empty for a new
cell. That archive holds object layouts (`p` placeables, `t`
target-only records, `s` lights, plus copies of the enemy and NPC
layouts) and every model, material, collision file, sound and effect
they use. The tool copies the donor's archive with the chosen letters
(default `p`, `t` and `s`). `t` records are AI target points
(`cAISensorTargetGeneralPoint`) that keep their position in a nested
`target/mPos`. The reviewed parameter editor reads but does not write
that field, so an allowlisted writer moves just those three floats. It
checks the old value first and parses the result again. Copied `e` and `n` layouts get fresh set
numbers, as `add_world_cell_layout` gives them. It moves each record onto the new ground at
its old height above the donor's ground, and leaves out the donor's grass
file, whose format is not decoded. Objects keep the donor's arrangement,
so pick a donor whose ground is like the new one. 50m46n, 63m53n and
46m52n have the most placeables.

A name for the new land comes from `name_world_place(text, x, y, z,
radius)`. The place-name list has 22 blank slots (221 on) that no place
area uses. The text goes into the first of them in every language, in
both archives that hold the list and in the packed message file, which
is where the banner reads it. A place area pointing at it is then
added to stage 100, copied from a region record such as Verda
Woodlands. `new_land` does this with `name` (the area is centred on the
block), and so does the viewer's "call it" field. With `base_archives`,
a second name continues from the first and takes the next blank slot.

Two things are not known:

- New land usually lies partly inside an existing region's circle
  (NC2's land is partly inside Deos Hills), and which overlapping area
  the game shows has not been seen.
- What a region record's second word (name + 681) points at is not known.

AI waypoints come from `add_world_waypoints(cell, ground_archive_ids)`.
Waypoint tiles use their own grid, a little smaller than the terrain grid,
so a new area usually needs the tiles of its own cell names plus one row
or column more. The tool builds a tile whose path is still empty. Nodes
stand every 540 units (the shipped density) on the highest ground under
them: the new cells you give and the installed terrain. Nodes link to
their eight neighbours where the slope is walkable (`max_slope`, rise over
run). Each new tile also carries the minimap texture of the terrain cell
with the same name. It is drawn white where the ground is gentle and black
where it is steep or missing, as shipped minimaps are (they also show
paths, which a drawn one does not).

In game the minimap shows only the tiles the game shipped. A tile for
another cell stays black whichever file carries it: a new waypoint
archive, a shipped one that had no tile, the host cell's, or a loose file
(EL15). 17 empty cells do ship a tile, in a waypoint archive that holds
nothing else (14) or waypoints as well (3): 48m55n, 48m56n, 51m59n, 51m63n, 53m59n, 54m59n, 59m40n, 64m56n to 64m59n, 65m56n to 65m59n, 66m52n and 67m52n.
On those, new land has a minimap: `build_new_land` replaces the shipped
tile with one drawn from the new ground (`minimap`, on by default; the
report lists the cells drawn and the ones that cannot be). Seen on 51m59n
with a hill and a steep rim (EL17). A tile covers the terrain cell of its
name, with image row 0 at the cell's smallest z, which is north on the map.
A place name shows no banner on new land (NC76, EL20), though the same name
on a scenery area does (NC75). The world-map
drawing does show: the map's fog opens where the player has walked, on
new land as elsewhere.

`link_world_waypoints` joins new tiles to each other and to the shipped
tiles around them. It uses mirrored node references, as shipped tiles do.
Given the new cells, it first adds nodes to shipped neighbour tiles where
their rectangle reaches over new ground. The shipped network often stops
thousands of units short of the old edge, on slopes the AI does not use.
`bridge_old_ground` fills that gap too, up to `bridge_distance` from the
new cells. That changes where AI may walk in a shipped area, so it is off
by default.

The stage viewer has a **New land** section that does all of this in one
step. It lists the empty cells beside land. You give the first cell, the
block size, the material cell, optionally a cell to copy enemies from,
and whether to add waypoints; the hills clicked on the map are added.
It builds the terrain, the layout and the waypoint tiles over the block,
keeping within the 32 archives one trial candidate may hold (the offline
check's limit; it was 16). It can save the result
as a named candidate and links to the 3D preview of all of it.

The viewer panel also shows the empty cells beside land and the chosen
block on the stage 100 map. To pick the first cell, set map clicks to
"pick the new-land cell" and click the map. If no material cell is given,
the panel takes one from the land around the block. "list groups" shows a
cell's enemy groups and NPCs to choose from, and "onto" puts them on any
cell of the block. "objects from" copies a cell's objects the same way.

For repeatable builds, `scripts/new_land.py` takes the same settings as
a JSON file; `--example` prints one. It lists any number of layouts, one
per new cell, as `layouts: [{cell, donor, entries, keep_set_numbers}]`,
and objects as `props: [{cell, donor, letters}]`.
It runs the offline check, and with `--name` saves the candidate for
`scripts/stage_profile.py`:

```powershell
uv run python scripts/new_land.py --example > myland.json
uv run python scripts/new_land.py myland.json --name MYLAND
```

### A way in

No empty cell touches ground the player can walk on: every one lies behind
backdrop mountains or sea. New land is therefore reached through a door.
In a `new_land` spec:

```json
"entrance": {
  "door": {"stage": 100, "center": [26268, 32100, 59347], "size": [800, 800], "height": 600},
  "arrive": [104000, 14000],
  "back": {"at": [104000, 12500], "to_stage": 100, "to_entry": 9}
}
```

`door` is a box in any stage (here beside Gran Soren's west gate); the
party is taken as soon as the player stands in it. `arrive` is the spot on
the new land, set on its ground, and becomes a new entry point of the open
world. `back` adds a second box on the new land that leads to an existing
entry point (`export_stage_scene` lists them; `inspect_doors` shows which
doors use which). Keep each box away from the spot the other one arrives
at, or the party goes straight back. No door model or prompt is added, so
mark the spot with objects if you want it seen. The same thing outside
`new_land` is the `add_entrance` tool (see "Start positions").

The arrival has to be on a cell next to shipped land; the tool refuses
one further out.

### How far out

Cells more than one away from shipped land are built and hosted like the
rest, and the result lists them as `deep_cells`. In the game they are
drawn, and solid where the player was put on them by a debug position
write (a strip four cells long, NC48). They cannot be reached in play,
though. The game cannot start on one: an entry point there, or a save
made there, stays on the loading screen. And the party cannot walk
there: on two strips of eight new cells (DEEP1 on 51m60n southwards,
DEEP3 on 51m59n) the party was held 535 units inside the border of the
cell it arrived on, on the side of the next new cell and on the side of
an empty cell alike, with the ground beyond in view; the border to the
shipped cell beside it stayed open. So a block of new cells gives one
cell to walk on for each entry point on a cell beside shipped land, and
the rest is scenery. An earlier version of this guide said such land is
walked onto; that came from position writes, not from walking. The
block stays at most 4 by 4. For a large land that is walked from end to
end, rebuild scenery cells (`build_scenery_area`, up to eight).

### Enemies beside new land

The game sets an enemy only where its place is over a cell the game
shipped with. Over new land it does not appear, whichever archive holds
it. What works is a set on shipped ground just across the border: the
enemies are there and fight the party on the edge of the new land.

Why, as far as the game shows it (13 December 2026, EL1 to EL11): the game
keeps its own list of the cells it shipped with and keeps every character
out of the others.

- It never opens a new cell's own archive. With that file held open by
  another program so that nothing else could read it, the new land loaded
  and played as always; the same done to a shipped neighbour's archive
  left the open world loading for ever.
- An enemy record over new land makes no actor at all. The running game's
  actor list held the party's four and nothing else.
- Enemies set on shipped ground walk to the border and stop on the line.
  Read every few seconds for a minute, none was more than 2 units past
  it, and several stood on it at once. Waypoint tiles over the new land
  change nothing, and neither does `mIsOnSplitAreaIgnore`.
- The party is treated the same way with a wider margin: walking from
  shipped ground it is held 535 units before the border. It stands on new
  land only because an entry point put it there, and from there it can
  walk off but not back.

None of this is in a file the editor can change. For enemies or NPCs on
land of your own, build on scenery cells (`build_scenery_area`), which the
game does ship: everything works there.

`inspect_stage_enemy_sets` lists the open world's stage-wide enemy sets
(layouts that belong to no cell), each with its enemy kinds and the
conditions of its group. `add_stage_enemy_set(source, at, radius,
any_hour)` copies one to a place on shipped ground: the records keep their
arrangement, drawn in to `radius`, and stand on the ground there; the
group is cloned into a free number with its areas moved along. The game
shipped three free numbers, so at most three copies fit. A group's story
conditions come along with the copy and are reported. With `cell` the
source is one of that cell's own enemy sets (523 shipped), which gives a
choice of enemies: `{"set": 147, "cell": "50m61n", ...}`.

In a `new_land` spec the same is `guards`. The viewer's New land panel
has the fields "enemies at the border"; with "map clicks" set to one of
the "new land:" choices, a click on the map fills the door, the arrival,
the way back or the enemies' place, reads the ground height for the door
and says when the enemies' place is not on shipped ground:

```json
"guards": [{"set": 25, "at": [104000, 9300], "any_hour": true}]
```

Verified in game (NC53, NC56, NC58, NC62): set 25, sixteen goblins, copied
beside Gran Soren and to the border of new land in 51m60n; set 147 of
cell 50m61n copied to the same border.

### A new area on a scenery cell

78 of the cells the game ships with are scenery only: they have terrain
but no waypoint tile and no layout archive, so nothing ever walks there
(`list_world_cells` lists them as `scenery_cells`). Rebuilding the ground
of such a cell with `replace_world_region` gives a new area on a cell the
game knows, and there enemies work. In game (NC64) cell 52m61n was rebuilt
flat with a hill, a door beside Gran Soren's west gate led to a new entry
point on it, and a copied goblin set placed on it fought the party there.

`build_scenery_area` does it in one call: `cell` (with `cells_m`,
`cells_n` for a block of up to eight), `base_height`, `hills` and a
`landform` (as for [a continent](#a-continent)) for the ground, `auto_materials` for the cell's grass and rock, `entrance` (a
door on shipped ground, `arrive` on the area, an optional way `back`) and
`guards` (up to three enemy sets, as in `add_stage_enemy_set`). Two things
it does that the single steps do not:

- it cuts all of the cell's old collision, in both collision files. A
  scenery cell's collision is a few huge triangles that reach across its
  borders; left in, steep ones stand as unseen walls over the new ground
  (`keep_walls` leaves them);
- it lowers the region terrain model under the new ground. The six
  `area/area_index<NN>` packs each hold one model of a whole region that
  stays drawn over a loaded cell; over a cell rebuilt lower than before it
  showed as a blurred slope through the new ground.

In game (NC65) the area built this way was clean flat ground with its
hill, the goblins fought on it and the way back returned the party. A
block of two cells with an enemy set on each also works, and so does
saving on the area and loading that save (NC68). `draw_on_map` draws the
area on the world map, which shows where the party has walked (NC69).
`name` gives the area a place name whose banner shows when the party
walks into its circle (NC75).
The minimap is blank on those 78 cells: they ship no minimap tile, and the
game shows only the tiles it shipped (EL15). `waypoints` adds waypoint
tiles.

43 more cells are scenery with a minimap (`list_world_cells`:
`scenery_minimap_cells`): they ship terrain and a minimap tile, and no
layout archive and no waypoint, so nothing walks there either. Many are
open sea beside the coast (60m40n to 60m45n, 60m52n, 62m54n, 62m55n), some
are mountains at the map's edge. `build_scenery_area` takes them like the
others and redraws the tile from the new ground (`minimap`, on by
default; the result lists the cells drawn and those not shown). An area
there has everything: in game (EL22) an island on 60m52n had a goblin
pack that fought the party, the banner of its place name, and the
minimap showing the new ground.

`npcs` puts people on the area: each is a copy of one scripted NPC of
the open world (`inspect_stage_npcs` lists them; `add_stage_npc` is the
same step on its own, for any shipped ground). About half of the shipped
NPC records name a script, and such an NPC is created where its record
stands and then does what the script says. Many scripts name fixed
places, such as a post to return to, so the copy gets its own copy of the
script with every place within 5,000 units of the record moved along. In
game (EL25) gate guard Ser Rickart (cell 55m52n, set 66), copied onto the
island, walked up to the party and spoke his line, and the same record
given NPC 324 stood at its post. Left with the original script he walked
to the island's north edge, towards the gate (EL23). What did not appear:
a record with no script, which follows the NPC's day schedule (EL24); the
guard's record given NPC 900 (EL25); and any NPC on new land over an empty
cell (EL26). A copied NPC says and does what the original does; other
scripted NPCs are copied the same way but were not tried.

`props` copies a `props` copies a
donor cell's trees, rocks, buildings and lights onto a cell of the area;
they are written into the detail archive of the nearest shipped cell that
already holds object layouts, the only place the game reads them from
(NC70, NC71; a detail archive with textures only is not read for them
either, NC83, NC84).

In the viewer (`scripts/stage_viewer.py`) the New land panel has a
"build scenery area" button. It uses the panel's first cell, block,
height, hills, fit, texture repeats, grass and rock, way in, way back and
enemy set fields; "list them" names the scenery cells. On the map the
scenery cells are outlined in dotted blue (empty cells beside land in
dashed orange), and a map click in "pick the new-land cell" mode chooses
one as the first cell.

`scripts/scenery_area.py` builds an area from a JSON file with the same
settings and saves it as a trial candidate. Its `--example` is the setup
seen working in the game on 45m51n (NC84): joined to the walked ground
east of it, a door from Gran Soren's west gate and one back, goblins, a
forest copied from 50m46n and the place name "Highmoor"; `--example island`
is the two-cell island of NC87 and NC90, with `far_view` as in NC109,
grass, a scattered forest and a stone tower (played as printed, NC124).

```powershell
uv run python scripts/scenery_area.py --example > myarea.json
uv run python scripts/scenery_area.py --example island > myisland.json
uv run python scripts/scenery_area.py myarea.json --name MYAREA
uv run python scripts/native_stage_trial.py --candidate MYAREA
```

The same by hand, each step continuing from the archives of the one before
(`base_archives`): `replace_world_region` for the ground, `add_entrance`
for the way in, `add_stage_enemy_set` for enemies. Where the new ground
meets a much higher or lower neighbour the border is a steep ramp; choose
a base height near the cell's old ground. The region model is only ever
lowered, so from far away ground built higher than the old is not seen.

The border with the shipped world is open: the party walked off 52m61n
into the walked cell south of it (NC75 to NC79). Walking in works only
where the old ground at the border is not too steep to climb, since the
blend zone keeps its shape near the edge; around 52m61n it is a
mountainside, so that area still needs its door. On 45m51n, built at
45,600, the party walked east into 45m52n and back onto the area with
no door at all (NC80). `list_world_cells` gives the 55 scenery cells that
touch a walked cell as `scenery_next_to_walked`, with the sides, and the
result of `build_scenery_area` has `borders`: for each side with a
walked cell beyond it, the share of the border that can be walked
across (ground on both sides rising less than 0.55 per unit), the
longest such stretch and the ground heights just outside. `join_border`
(in a spec, `base_height: "border"`; in the viewer, "border" in the
height field of "build scenery area") builds the area at the height of
the level walked ground beside it, so it joins the world on foot;
`entrance` can then be left out.

A scenery cell of open sea makes an island. Such a cell has a flat
seabed (about 28,660), a water sheet in its collision at 30,000 and the
shared sea model. Built with a `base_height` a few hundred above 30,000
and the default `edge_blend`, the ground runs down to the water line at
the cell's edge. In game (NC85, cell 60m53n at 30,350 with two hills) the
party stood on a sand island with the coast of Gransys across the water,
the edge was a clean beach, and wading out past it the Brine took the
party and washed it ashore on the mainland, as on the game's own coast.
The ground takes the seabed's sand; an island is reached by a door
(`entrance`).

`ground_from` names a shipped cell whose grass and rock the new ground
is drawn in, for areas whose own cell has sand or a single rock material.
The two materials and the textures they bind are copied into the cell's
archive, and their base colours, which the game streams from area packs,
are added to the candidate as loose texture files. In game (NC86) the
island on 60m53n with `ground_from: "50m46n"` was green with that cell's
grass. Cells with both a grass and a rock mesh qualify; others are
refused with a message.

Everything else a scenery area takes works on an island too. In game
(NC87) a two-cell island on 60m53n and 60m54n, with `ground_from`, the
objects of 50m46n, an enemy set and a name, had pines and rocks on
grass and a goblin pack on its hill. Objects need a shipped cell
nearby whose detail archive holds layouts: 60m53n found one (61m52n),
60m54n did not and is refused for `props`.

`grass` (off unless set) plants grass tufts on the new ground. The game
keeps a cell's grass in a file of its detail archive (`PGRS`, see the
research notes for the layout) and reads none it did not ship for a
cell, so the tufts go into the grass file of a shipped cell beside each
rebuilt cell, just as objects do. `true` plants at the density that
neighbour's own grass has, leaving out ground steeper than `slope`;
`{density, max_slope, min_height, like, seed}` sets tufts per square
unit, the steepest ground that still gets grass, the lowest (30,120
keeps an island's beach bare), a shipped cell whose tufts are copied
when the neighbour's file is empty (default: `ground_from`), and the
random seed. The three grass kinds and their textures are the
neighbour's. Seen in game on the island's first cell, 15,205 tufts kept
in 60m52n's file (NC114). A cell with no such file in or around it stays
bare, with a warning: grass kept two cells away is not drawn (NC115), so
the island's outer cell 60m54n has none. `new_land` takes the same
`grass` key; on 51m60n the flat ground stood in grass and the rock hill
stayed bare (NC117).

`forest` scatters trees over the area. Trees are records of a cell's
layout of large objects (`s00`) whose name starts with the object
model's name; the plant models are the `om05` ones, and those at least
600 high and as high as wide count as trees (36 over the shipped cells).
`{like, trees, kinds, max_slope, min_height, spacing, scale, seed}`:
`like` is the shipped cell whose trees are used (default: `ground_from`),
`trees` how many to a cell (default 120, at most 400), `kinds` the
models to use (`["om0522", "om0524"]`; default: every tree of the
cell), `max_slope` the steepest ground a tree stands on (0.5),
`spacing` the least distance between two (450), `scale` the smallest
and largest size (0.8 to 1.25). Each tree is a copy of one of that
cell's tree records at a random place, turned at random and sized at
random; they are hosted in a shipped neighbour's detail archive as
`props` are, with the models and textures they need, so a cell with no
such neighbour gets none (a warning says so). Towers (to 1,000 beyond
the foot), the arrival point and the door back are kept clear. Seen in game on the island: 150 trees
of 50m46n, pines and small trees mixed, with their shade (NC119); pines
written at 2.5 times their size stood that large (NC121). Whether a
tree's collision grows with its size was not tested. `new_land` takes
the same `forest` key (default `like`: its `donor_cell`); 100 trees stood
on 51m60n (NC125).

`towers` builds round towers, at most two: `[{at [x, z], height, radius,
ramp_width, gradient, sides, start_angle, parapet, stone}]`. A tower is a shaft
(default radius 900) with a ramp (450 wide) that starts in the ground at
`start_angle`, winds up around the shaft anticlockwise at `gradient`
(rise over run along its middle, default 0.28), carries a low wall on
its outer edge and ends level with the flat top, which is ringed by
battlements (a low wall with every other piece raised, open where the
ramp arrives; NC128). `guards` are placed after the towers and stand on
the highest surface at their place, so an enemy set placed at a tower's
middle with a radius inside its top stands up there: sixteen goblins of
set 25 fought the party on a tower top (NC129), and on the island
example's 300 m tower after the whole climb (NC130). The default height is 30,000 (300 m); the most is 60,000. The
ground under the tower is levelled first and returns to its shape over
1,500 beyond the foot. The tower is added to the cell's terrain model in
its rock material (the ground's when there is no rock) and to both
collision files, so it is drawn and stood on like the ground. `stone`
`{cell, texture}` draws it in another material instead: the one of that
shipped cell's terrain model that binds a texture with that word in its
name, brought in with its textures as `ground_from` brings grass and
rock. `{"cell": "50m61n", "texture": "stone10"}` is a paving of square
blocks and gave a tower of stone blocks in game (NC123); other pavings
are `stone05`, `stone06` and `stone08` on 48m53n and 49m53n, `stone09`
and `stone60` on 66m47n (`inspect_materials` lists what a model binds). Seen in
game on the island (NC118): the party and the pawns walked the 15 turns
of the ramp, 1.1 km, to the top 300 m up and stood there. With
`far_view` a plain column a little smaller than the shaft goes into the
far models as well; it showed from the hill above Cassardis, 4.25 cells
away (NC120). The tower has no inside, the minimap does not show it,
and the world-map drawing leaves it out. `new_land` takes `towers` too:
the tower goes into the shipped neighbour's model and collision files
that hold the new land itself; the ground is levelled under it as on a
scenery area (synthetic check only: the tower tried in game stood on
flat ground). With `far_view: true` in the `new_land` spec the new
ground and a column for each tower go into the models drawn from afar:
the 300 m tower on 51m60n stood against the sky from 6.3 cells away
across the bay (NC133). `scripts/new_land.py --example` prints this
land with grass, forest, tower and `far_view`; as printed it loaded
with all of them in view from the arrival point (NC134). A stone tower 120 m high stood on 51m60n and
held the party on its ramp, 7 m above the ground when last looked at
(NC127; the climb to the top was not finished there).

`far_view` (off unless set) adds a coarse copy of the new ground, 17 by
17 points a cell and 150 lower, to the region models and to the world
far model `st100_all00`, which are what the game draws of cells that
are not loaded. Seen in game (NC109, NC110): from a hill 4.25 cells
south of the island its hill stands in the sea with `far_view` and the
sea is empty without it. Closer in the game draws the cell itself: from
the coast 2.8 cells away the island showed with its trees, hill and
beach whether `far_view` was set or not (NC107, NC108). The copy is
ground only, in one material, so from far off an area is a plain shape
without its objects. Set it for areas meant to be seen from more than
about three cells away.

Put the arrival point on a cell that has a detail archive
(`split_sub`) itself or in one of the eight cells around it. Where
there is none the game stays on its loading screen: on 60m54n, the
island's outer cell (NC88, NC91, NC92), and equally on 70m51n, a
shipped cell nothing was changed on (NC111). Every arrival that worked
had one. Seventeen shipped cells are in that position; the builders
refuse an arrival there and `add_entrance` warns. Walking onto such a cell
is fine: arrive on 60m53n and walk over.

Use a scenery cell when the area needs enemies, and empty cells
(`new_land`) to add land where the world has none.

### Scenery of your own

Trees, rocks and buildings copied with `props` are the game's own. A
piece of scenery is a model you bring: plain triangles that are added to
the terrain model of the cell the piece stands in and to that cell's two
collision files, the same places a tower goes. It is drawn, it blocks
the party, and what is level enough is stood on; a model with a doorway
is walked into.

```
add_scenery(scenery=[{"example": "cottage", "at": [25600, 59950],
                      "turn": 2.3, "height": 32190}], save_as="HOUSE")
```

Each piece takes:

| Key | Meaning |
| --- | --- |
| `model` or `example` | A file in `private/scenery/` (`.json`, `.gltf` with embedded buffers, `.glb`), or a built-in model: `"cottage"`, a timber-framed cottage; `"archway"`, a stone gateway 2.4 m wide and 3.2 m high inside; `"bridge"`, a plank bridge 4 m wide and 20 m long whose deck top is its foot (give `height` to span a gap) |
| `at` | `[x, z]` in world units |
| `turn`, `scale` | Radians anticlockwise seen from above; a size factor (0.01 to 100) |
| `height`, `lift` | The foot's own height instead of the ground's; an amount above either |
| `solid` | `false` leaves the collision alone: drawn only |
| `picture` | A `.png` in `private/scenery/`, opaque, sides powers of two up to 2048: it becomes a new texture and a new material in the cell's archive |
| `stone` | `{cell, texture}` as for a tower, instead of a picture |

A `.json` model is `{"vertices": [{"position": [x, y, z], "normal":
[...], "uv": [u, v]}], "triangles": [[a, b, c]]}`; `normal` and `uv`
may be left out. Units are the game's (about a centimetre), y is up, x
east and z south, a triangle's corners run anticlockwise seen from
outside, and v 0 is the picture's top. A glTF file is read as
`import_model_gltf` reads it: node transforms are not applied, so export
with transforms baked in. At most 60,000 triangles a piece, eight
pieces a call. `list_scenery_files` lists the folder.

Without a picture or stone a piece is drawn in the cell's rock. With a
picture, a material of the cell that binds one base-colour texture and
nothing else is copied under a new name and bound to the new texture
(cell 55m52n lends one where the cell has none), so the game's light
falls on the piece as on plain ground: no gloss, no bump map.

`add_scenery` works on every cell the game ships with terrain and
stands the piece on the highest surface at its place; where several
surfaces lie over each other (a bridge over a slope) the result warns
and `height` picks one. `build_scenery_area` and `build_new_land` take
the same pieces as `scenery`, level the ground under each as under a
tower, and keep the forest's trees off them; on new land the piece goes
into the shipped neighbour's files that hold the land. The viewer's New
land tab has a **Scenery of your own** card with a map pick, and the
island and new-land examples carry a cottage.

Seen in game (12 and 13 December 2026):

- SCN2, SCN3: cottages beside and on the bridge west of Gran Soren, in
  their own picture; the half-size one on the bridge stopped the party,
  who walked round it.
- SCN4, SCN5: a cottage on the island. On the unlevelled slope its door
  step stood too high to walk over (SCN4); with the ground levelled the
  party walked in through the doorway and stood under the roof (SCN5).
- SCN6: the same cottage on new land over the empty cell 51m60n.
- TP1: the archway on the bridge west of Gran Soren, walked through.
- BR1: the plank bridge laid on that bridge's deck; the party walked
  along its planks between the rails.
- MD1 to MD4: stairs, wall, fence, watchtower, ruin and dock on new land.
  The party walked up the stairs and stood on the landing and on the
  wall's walk. Steps 15 high stopped the party when they were the
  collision themselves, so the stairs are stood on as a ramp.
- MD5: four models from `.json` files (ramps rising 0.15 to 0.4 for each
  unit along) on new land; the player stood on each.
- KIT1: the fort kit on new land; the party walked in through its gate.

More built-in models: `"stairs"` (stone steps 3 m wide to a landing 3 m
up, 10 m long), `"wall"` (10 m of stone wall 3 m high with a walk on top
and a parapet; pieces 1,000 apart join end to end, and the stairs'
landing meets the walk), `"fence"` (10 m of wooden fence), `"watchtower"`
(a hollow stone tower 5 m across and 8 m high with a doorway), `"ruin"`
(a paved floor, broken walls and columns) and `"dock"` (a pier 16 m long
whose deck top is the foot, for use with `height` or `lift`).

`add_scenery_kit(kit, at, turn)` places a group of these in one call, at
one height so that the pieces meet: `"fort"` (a walled yard 24 m square
with a gateway, stairs to the wall's walk, a watchtower and a cottage; 15
pieces), `"camp"` (a fenced yard around a ruin) and `"village"` (three
cottages, a fence and a gateway). The ground under a kit should be level;
the result warns when it is not. Both tools take a place on new land when
that land's shipped archives are given as `base_archives`.

Limits: the piece is part of the ground, so it does not move or break and
does not show on the minimap, and it is drawn only as
far as its cell is (about three cells; `far_view` does not include it).
Grass planted on the area grows through a floor at ground height.
`stone` and plain rock go through the same code as the cottage and the
towers but were not tried in game as scenery. A position written by a
debug helper more than about 45 above a surface throws the player off
it; that is the helper, not the scenery.

### Chests and other shipped objects

`add_placed_objects` places copies of objects the open world ships:
`kind` `"chest"`, `"large_chest"` or `"pickup"` (an item lying on the
ground), or `object` with any shipped name from `list_placeable_objects`
(crates, barrels, gather spots and so on).

```
add_placed_objects(objects=[
    {"kind": "chest", "at": [26000, 59500], "table": 1334},
    {"kind": "pickup", "at": [26200, 59250], "item": 1660}])
```

`table` is an item-set table that a shipped object of that kind uses
(the chest's random contents; `list_placeable_objects` names them) and
`item` is one item number. Without either the copy keeps the contents of
the shipped record it was made from. The record goes into the detail
archive of the nearest cell that holds layouts: into a placeable layout
whose group loads without conditions, or else into the cell's static
layout (`s00`), which always loads. On new land, give the land's shipped
archives as `base_archives`.

Seen in game: a chest on the west bridge opened and gave an item from its
table (CH1); a chest, a large chest, a crate and a pickup stood on new
land 51m60n and the pickup was taken (CH4). Not working: a record in a
layout of a cell diagonal to the new land (CH2), and a new placeable
layout listed in a group (CH3); the tool uses neither. Enemy and NPC
records appended to a static layout the same way did not appear (EM1).
When an object in a static layout comes back after being opened is not
known.

### Teleports

`add_teleport` joins two places of the open world. Each end gets a
walk-in door area; walking into it loads the world again with the party
4.5 m in front of the other end.

```
add_teleport(a={"at": [25750, 59816], "turn": -0.838, "height": 32190},
             b={"at": [15658, 126862], "turn": -2.477}, save_as="GATES")
```

An end is `at` `[x, z]`, `turn` (radians, anticlockwise seen from above;
the end faces south at 0, and arrivals stand on the side it faces) and
optionally `height`, the floor there (default: the highest ground).
`two_way: false` makes the door at `a` only. `marker` is `"archway"`
(the default: the built-in stone gateway at each end that has a door,
with the door area between its pillars) or `null` for a bare area nobody
sees. Both ends stand on cells the game ships with terrain, at least
1,500 apart, with ground 450 in front of each.

Nothing here is new to the game: the doors and entry points are the
records `add_entrance` writes (stage 100's door file and
`game_main.arc`, which every stage shares) and the gateways are
`add_scenery` pieces. The game shows its loading screen on the way; no
prompt is shown.

Seen in game (TP1, 13 December 2026): an archway on the bridge west of
Gran Soren and one on cell 62m51n, seven cells south. Walking between
the pillars of the first loaded the world with the party in front of
the second; walking into the second brought them back in front of the
first.

An end may stand on new land. Give `add_teleport` the land's archives of
shipped cells, `game_main.arc` and `stage100.arc` from `build_new_land`
as `base_archives`: the tool finds the land's ground in them, puts the
archway into the shipped cell that holds that ground, and refuses an
end where the game cannot arrive (a cell more than one from shipped
land, or one with no detail archive around it). Seen in game (TPL1, 13
December 2026): an archway on new land in 51m60n and one on the bridge;
walking into either loaded the world in front of the other. Since the
party cannot walk from one new cell to the next, a teleport per cell is
how a block of new land beside shipped cells is joined up. `add_scenery`
takes new land the same way. An end on a rebuilt scenery area is an
ordinary shipped cell for both tools.

### A continent

`landform` generates the hills for a whole block instead of placing them
by hand: `{"kind": "continent", "seed": 2}` makes a landmass with bays, a
mountain range through its middle with crags around each mountain, and
foothills. The same seed always gives the same land. `shore` (default
2,200) is how far the broad middle rises above the base, `peak` (default
10,000) the highest mountain above the base, `peaks` how many mountains
the range has, `roughness` (0 to 1) how many small hills and hollows.
Nothing generated reaches the block's border, so give a `base_height`
about 1,000 under the sea (29,000 in the bays around Gran Soren): the rim
is then sea floor and the coast forms by itself. The spec's own `hills`
are added on top, for example a peninsula to arrive on. A tower's `at`
may be `"summit"`, the highest point of the generated land.

`python scripts/new_land.py --example continent` prints the one tried in
the game: sixteen empty cells in the bay east of Gran Soren (51m56n, 4 by
4), a range 160 m above the sea, a stone tower 600 m high on its summit,
a watchtower, and `far_view`. From the cliffs below Gran Soren, 2.6
cells from its coast, the land, its crags and the tower stand across the
water (NC138, NC140); arriving on its north-east peninsula the party
stands in grass under the mountain wall (NC136, NC139). It builds in
about 90 seconds.

What it does not have: trees and grass anywhere but the north-east
peninsula. Both are kept in a shipped neighbour's detail archive, and
only 51m58n and 51m59n lie beside one (50m59n). The game can also start
only on those two cells, and the party cannot leave the cell it arrives
on (see [How far out](#how-far-out)): the rest is a view. The mountains are
smooth at the ground's 156-unit grid and too steep to climb.

### A highland: a large land where everything works

Enemies, NPCs, place names and saving work on scenery cells and not on empty
ones (and on 43 of them the minimap too, see above), so the largest land with all of them is the largest block of
scenery cells: eight mountain cells at the world's western edge (47m35n,
4 by 2). `python scripts/scenery_area.py --example highland` (the viewer's
*highland* example, `map_editor_examples` in MCP) rebuilds them with a
generated landform, grass and forest, goblins standing on the land, the
name "The Westmarch", the world-map drawing, `far_view` and a 300 m stone
tower on the summit. Seen in game on 12 December 2026 (HL1): the party
arrives among trees and grass and the pawns fight the goblins at once.
Grass and trees grow on the four eastern cells only (the western four
have no shipped cell with a detail archive beside them). The tower and
the banner were not looked at in that trial. It builds in under three
minutes.

### A second layer: more ground over the same map

The game decides by cell, not by height, whether an enemy or an NPC may exist. An empty cell takes
none; a cell that ships terrain takes them at any height. `add_ground_layer` uses that: it adds
ground at another height over the 418 cells that ship terrain, beside the ground they already
have. One mesh joins each cell's terrain model and one part its collision files; nothing is
removed, so the world below stays as it was.

```json
{"origin": [5000, 52000], "size": [10000, 5000], "height": 46000,
 "hills": [{"x": 10000, "z": 54500, "radius": 1500, "height": 500}]}
```

- `origin` is the corner with the smallest x and z, `size` the rectangle's sides, in world units.
  The rectangle may cover up to 16 cells, all of which must ship terrain (`list_world_cells`). It
  is cut at the cell borders into pieces that share their border points, so a hill on a border is
  walked without a gap. Each piece takes a ground material of its own cell (`mesh` picks which),
  so pick cells with like ground, or expect a visible seam.
- `rim` (default 300) is the height of a wall of about 61 degrees along the outer edge. It stops
  the player, walking or jumping at it. A layer has no other walls: with `rim` 0 and with a gentle
  rim the player walked off and died of the fall. The result gives the wall's angle
  (`rim_wall_degrees`); it drops, with a warning below 45 degrees, when `spacing` is coarser than
  `rim` / 1.8.
- `hills` are bumps and hollows (`height` may be negative); `relief` gives rows of offsets over the
  whole rectangle instead, for ground of any shape. `spacing` sets the distance between ground
  points and `texture_span` the length one repeat of the ground picture covers.
- The result names, cell by cell, the ground under the rectangle now, and warns when the layer
  comes within 300 units of it or lies below it.
- Getting there and filling it: pass the result as `base_archives` to `add_entrance` or
  `add_teleport` with a height for the way in, to `name_world_place` with the layer's height for a
  place name, and to `add_stage_enemy_set`, `add_stage_npc`, `add_placed_objects` and
  `add_scenery`, which stand things on the highest ground at a point and so land on a layer above
  the old ground.

Seen in game on layers 150 m above two walked cells outside the capital's west gate (SKY2 to
SKY7): the party arrives by door, a copied gate guard walks up and talks, sixteen copied goblins
attack and are fought (they also killed a player who stood still among them), the minimap shows
the cell's shipped tile, a new place name shows its banner, and pawns, goblins and the player
cross between the pieces of two cells.

What a layer is not: it is single-sided ground. From below its flat is not drawn, and from the
old ground 150 m under it nothing of it was seen, so it is room to play on, not a floating island
to look at. The cell's waypoints stay on the old ground; the goblins found the party without
them. A layer below the shipped ground has not been tried.

The height is free. A layer does not have to float: one that starts under the old ground and
rises out of it is walked onto from the old ground, as a ramp to a terrace 820 units up was in
SKY8. That is the way to a plateau, a bridge or a second storey inside the map. It is not a way
onto empty cells: a layer needs a cell that ships terrain under it at every point.

### What new land does not have yet

- enemies and NPCs standing on new land over empty cells (see above for its
  border; on scenery cells both work). The game refuses each asset-side way
  of getting one there: a record on the land is not created, a walker is
  held 535 units before the border, and a script's position commands are
  ignored or remove the NPC, and a script's enemy-group command creates nothing there (EL35, EL36, AP3, AP5, AP6). An NPC with `mIsOnSplitAreaIgnore` 1 does live and talk on new
  land once it is there (EL33), which only a debug tool managed; an enemy
  moved the same way stands frozen (EL37). What does work is new ground at
  another height over a cell that ships terrain: enemies fight and NPCs talk
  on a platform 150 m above a walked cell (`add_ground_layer`; SKY2, SKY3);
- a minimap outside the 17 cells that ship a tile, and paths on any of them;
- trees and grass on cells with no shipped cell beside them that holds
  objects or a grass file;
- the place-name banner over empty cells.

These were each tried several ways in the game without success (see the
research notes); where they matter, build on scenery cells instead.

From a distance new land is seen only with `far_view` (see "towers"
above); without it the world's far model is just lowered under the land.

## The map screen

Interior stages draw their map screen from 512 by 512 tiles in
`map\st<N>\map<N>_<RRCC>_ID.arc`. `redraw_map_tiles(stage,
candidate_archive_id, model_name, mesh, units_per_pixel, x_at_column_0,
z_at_row_0)` draws one mesh of a candidate (for example the `new_mesh`
that `replace_stage_ground` reports) onto every tile it overlaps: the
parchment stays, the new ground is shaded by its slope and crossed by
contour lines every `contour` units. Each touched tile comes back as its
own private repacked archive, to be applied with the stage's archives. Tiles with a
`d<NN>` or `u<NN>` suffix are other floors of the map (a lower level, an
upper storey) and are left alone.

The open world's map is calibrated too (stage 100: 117.1875 units per
pixel). It was fitted by matching the map's pale clearings against the
minimaps' walkable areas. For a new cell, give `cell`, since its model is
cell-local; contours every 500 units suit that scale. `new_land` draws
every new cell with `map`, and so does the viewer's "draw on the world
map" box. Tiles shared by several cells accumulate the drawing.

The calibration is not in the game files and is measured per stage (see
the research notes). Gran Soren (220, and 230 after the dragon) is `11.6, -17568, -23841`, Cassardis (200) `12.2, -15756, -18803`, the Encampment (210) `11.46, -17447, -11981`. Drawing
candidate D's ramp with it puts the ramp beside the inn, where it is.
Other stages need their own measurement; the Rift has no map at all. The
minimap (`mm` tiles) is not drawn. Measured calibrations are kept in
`map_tiles.KNOWN_CALIBRATIONS`; for those stages the calibration
arguments can be left out, and `replace_stage_ground(redraw_map=true)` (or
the New ground panel's map box) redraws the tiles under the new ground in
the same call, adding their archives to the result.

## Combining edits to the same archive

Each tool returns a new private archive, and only one archive can replace
a given game file. To put two edits into the same file, continue from the
first result:

- The entry-level tools (`edit_stage_layout`, `edit_game_parameters`,
  `repack_asset_archive` and so on) take an archive or entry id, so give
  them the id of the earlier candidate instead of the game's archive.
- `sculpt_terrain` and `edit_start_points` find their archives themselves.
  Pass the earlier candidates as `base_archives`, a list of
  `{"target": "nativePC/...", "archive_id": "..."}`; they then read
  collision and start positions from those candidates and build on them.
  The result names the archive it continued from.

A candidate must descend from the file that is installed now; the offline
check follows the chain back to it and refuses anything else.

## Checking a candidate offline

`validate_stage_archive(archive_id)` runs every MOD, SBC, NAV, LOT, GPL, WAY
and stage XFS entry of a private archive through this project's readers. An
entry a reader refuses is an error; broken internal references (a collision
tree that misses faces, a face naming a missing surface group, repeated
layout identities, one-way waypoint links, navigation outside the collision
bounds) are warnings. For a repacked archive it compares against the
original automatically: it lists added, removed and changed entries with
before/after counts and marks findings the original already had.

For scale: the 1,543 shipped stage archives hold 37,766 entries of these
formats; none is refused, and the only findings game-wide are one layout
with a repeated identity and one navmesh with a one-way link. So an error
or warning on a candidate almost certainly comes from the edit. A clean
result still says nothing about whether the engine accepts the file.

## Trying a change in the game

```powershell
.venv/Scripts/python.exe scripts/native_stage_trial.py --target nativePC/rom/stage/stage200/stage220.arc --asset <repacked archive id>
```

The script first runs the offline check against the installed archive and
stops there if the candidate was built from a different file, belongs to
another path or shows new errors (`--force` overrides). It then backs up
saves, applies the archive through a journaled profile, launches the owned
offline game and writes copied world state to
`private/native-trial/status.json`. Creating `private/native-trial/stop` ends
the trial; it then always closes the game, restores the original archive and
restores the save backup. Repeat `--target`/`--asset` in pairs for an edit
that spans several archives, such as a terrain cell plus its waypoint tiles.
`scripts/stage_profile.py check|apply|restore|status` does the check, apply
and restore steps on their own (the MCP tools `check_map_candidate`,
`apply_map_candidate`, `restore_map_candidate`, `map_candidate_status` and the
viewer's Try tab do the same for saved candidates); `check` changes nothing and never starts the
game. Menu navigation and looking at the
result need a person (or an approved game window) — the scripts do not press
buttons.

## Limits worth knowing

- **New stage IDs are not possible with these tools.** Stage archives are
  registered inside the executable; this work only replaces or extends
  content of stages the game already knows.
- Mesh writing covers three vertex formats (5e7f202c, d8297028 and
  a7d7d036, together 99% of stage vertices), one mesh at a time, with a
  material the donor already has. New geometry is written in the format of
  the mesh whose material it takes (`template_mesh`, or the first mesh in
  a writable format), so the material's shader gets the vertex layout it
  already uses. One normal byte has unknown meaning. Materials can be read
  (texture bindings only) but not written, so there are no new shaders or
  material slots; a texture a material already uses can be exchanged
  (`export_texture`, then `import_texture_dds` or `import_texture_png`),
  which changes every mesh that uses it. PNG import needs an 8-bit image
  of the texture's size and encodes BC1/BC3 with a plain built-in encoder
  (a shipped map tile re-encodes at 57.7 dB; colour that varies in two
  directions inside a 4 by 4 block loses detail, as with any BC1).
- Generated collision uses single-triangle faces and a generated edge rule
  (about 97% agreement with shipped data). Surface group flag words are
  counted, not decoded: `0x1` is on floors and `0x2000` on walls, so put new
  ground in the `0x1` group. Old collision can be cut out
  (`remove_collision_triangles`); parts the cut touches are rebuilt the
  same generated way. Which collision file the player walks on is `h`; the
  second file (`e`) looks like camera collision (see the research notes).
- Generated navmeshes have no off-mesh links (jumps, drops, doors), no node
  attributes and no simplification; the inset from walls is optional
  (`wall_inset`) and moves border vertices only.
- Zone (`.zon`: object, sound, effect, light-and-fog and character zones),
  scheduler (`.sdl`), fog/weather, music and quest-control files are not
  editable here; a place built inside an existing stage keeps that stage's
  zones, ambience and music. Place names and place areas are editable
  (see "Place names"); interior maps cannot be redrawn yet.
- Save impact of changed worlds has not been studied. Keep backups; the trial
  scripts take and restore one automatically.
