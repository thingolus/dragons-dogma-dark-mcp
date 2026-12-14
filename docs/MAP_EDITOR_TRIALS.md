# Map editor: first game trials (runbook)

Created by **Thingolus**, MIT licensed. This is the list of candidates
prepared before the first game trials, in the order to try them, with what
each one answers. Since 10 December 2026 many of the questions have been
answered in the running game by other, quicker candidates: see "Results so
far" at the end before running any of these. Candidate archive ids live in
`private/native-trial/` on the machine that built them (not in Git).

## Before you start

- Close the game. Use the Gran Soren inn save the candidates were built
  around (stage 220, standing at about x 5837, y 550, z -2837). Four
  read-only copies of that save from 9 December 2026 exist under
  `Documents\DDDA-Save-Backups`, `%USERPROFILE%\DDDA-Save-Backups`,
  `C:\DDDA-Save-Backups` and `private\save-backups`.
- Each trial is one command. It checks the candidate against the installed
  archive, backs up saves, applies the change through a journaled profile,
  starts the game offline, and when you end the trial it closes the game,
  restores the original archive and restores the save.
- End a trial by creating the file `private/native-trial/stop` (or closing
  the game). Do not start the next trial until the script prints
  `finished; save matches original: True`.
- Before spending a game launch on a geometry candidate, look at it in
  the viewer's 3D preview (`scripts/stage_viewer.py`, then
  `http://127.0.0.1:8787/3d?stage=<N>&candidate=<archive id>`; add
  `&cell=49m47n` for the open-world ones). The archive id is the stage or
  cell archive listed for the key in `private/native-trial/`. A shape that
  already looks wrong there needs no trial.
- If a trial is interrupted (power loss, crash of the script), run
  `scripts/stage_profile.py status`, then `scripts/stage_profile.py restore`
  before anything else.

```powershell
.venv/Scripts/python.exe scripts/stage_profile.py check --candidate A
```

```powershell
.venv/Scripts/python.exe scripts/native_stage_trial.py --candidate A --minutes 20
```

`check` changes nothing and never starts the game; all nineteen candidates
pass it. Everything except A and D2 was rebuilt on 9 December 2026 after
two corrections found file-side (see the research notes), so ids differ
from earlier notes; `--candidate` always resolves the current ones. S was
rebuilt again later that day (placements now follow the ground under
them) and L1 was added.

## The candidates, in order

Load the inn save each time. "Spawn" is where that save puts you.

| Key | What changed | Where to look | It worked if | What a failure tells us |
| --- | --- | --- | --- | --- |
| A | Three copies of a nearby prop (`om8530`) added to one layout with new identities | 120, 240 and 360 units along +x from the spawn, 150 units toward +z, on the floor | Three extra props stand there | Layout cloning or new identities are not accepted as written |
| D2 | One existing mesh (713 vertices) raised by 120 units; no structural change | About 1,040 units from the spawn (x 6143, z -3835); may be out of sight from inside | A piece of scenery sits 1.2 m too high; game otherwise normal | In-place vertex edits already break rendering — the model reader is missing something basic |
| D | A new ramp and platform mesh appended to the area model; no collision | About 340 units from the spawn: ramp foot at z -2837, platform to z -3337, x 5487-5737, top at y 670 (1.2 m above the floor) | The ramp and platform are visible in the same stone as the floor you stand on (its texture will look stretched); you walk through them | Appended meshes are not rendered: check D2's result to see whether any mesh edit works |
| DM | D, plus Gran Soren's map-screen tile 0303 redrawn with the ramp (relief shading and contour lines) using the measured map calibration; its d01 variant, another floor of the map, is left alone (2 archives) | Open the map screen in Gran Soren and find the inn | The map shows a small hatched patch beside the inn where the ramp is | The redrawn tile is not used (cached, or read from elsewhere), or the calibration is wrong; compare where the patch sits with the ramp |
| P | The stone texture `st220_stone27_BM` re-encoded from a PNG with a strong red tint by the built-in encoder (1 archive) | Around the spawn: floors and walls made of that stone | Those surfaces look red, without blocky colour errors | The PNG import or encoder writes something the game does not read; keep DDS import for now |
| E | The same ramp/platform added to collision only, as a new part | Same place | An invisible ramp you can walk up | Appending a collision part is not accepted (crash, or you fall through / nothing there) |
| C2 | D and E together | Same place | A visible ramp you can walk up | — (follows from D and E) |
| B | The whole area collision regenerated as one part from its own triangles | Everywhere in the stage | You can walk around normally, stairs and walls behave | The from-scratch collision writer is not accepted; appended parts (E) remain the usable path |
| C | New mesh plus fully regenerated collision | Same place as D | Visible, walkable ramp and a normal stage | See B |
| S | Open world: cell 49m47n sculpted in place — a 400-unit rise of radius 3,000 around world x -25000, z -5000. Existing vertices of the model and both collision files move, and placements and waypoint nodes follow the ground under them; nothing is added or removed (4 archives) | Cell 49m47n spans world x -30000 to -20000, z -10000 to 0 | The ground bulges into a hill with its original textures, props and enemies stand on it, you can walk on it | In-place vertex edits of a terrain cell or its collision are not accepted; compare with D2, which is the same kind of edit on one mesh |
| L1 | Open world: the same spot levelled instead of raised — ground within 800 units of world x -25000, z -5000 pulled to height 38500 (it was between about 37,900 and 39,400), blending back to the old shape at 1,500 units; 2% of the relief is kept (3 archives) | Same cell | A nearly flat plot cut into the slope, with props standing on it and walkable ground | Compare with S: if S works and L1 does not, large height changes over short distances are the problem, not in-place editing |
| T | Open world: terrain cell 49m47n rebuilt from a 65 by 65 heightmap with a 400-unit mound in its middle, new collision, waypoints re-seated (4 archives) | Cell 49m47n spans world x -30000 to -20000, z -10000 to 0 | The cell shows a smooth rock-textured hill, you can walk on it, and nothing crashes on approach | Whole-model replacement of a terrain cell is not accepted, or loses too much (the cell's other meshes are dropped by design) |
| T2 | Open world: T's terrain, but the cell's walked-on collision keeps everything except its old floor: the 592 floor (0x1) triangles are cut and T's terrain added, so the 0x2000 walls, the 75 0x102090 walls and six tall 0x2050 walls stay (T drops all of them, 773 triangles). Same waypoints (4 archives) | Same cell | Like T, and rocks and barriers in the cell still block you | With T working too: either is usable, T2 is the safer default. With T failing and T2 working: dropping the walls was the problem |
| W1 | Open world: cells 49m47n and 49m48n rebuilt together from one grid (the current ground plus a 600-unit ridge across their shared border), the block's edge blended into the old ground, walls kept, waypoints, placements and start positions moved (8 archives) | World x -30000 to -10000, z -10000 to 0; the ridge runs along z about -5000 across x -20000 | A smooth ridge crossing from one cell into the next without a step, the surroundings unchanged at the block's edge | Rebuilding several cells together fails where single cells work (T2): look for a seam at x -20000 or at the block's border |
| NC1 | Open world: new land in cell 48m48n, which is registered but had no terrain archive (world x -20000 to -10000, z -20000 to -10000): a new archive at a new path with a heightfield in 49m48n's terrain material, a 1,200-unit rise in its middle, borders fitted to 49m48n (north) and 48m49n (east), both collision files generated. No placements, waypoints or minimap tile (1 new archive; restore deletes it) | Walk south out of cell 49m48n, or west out of 48m49n, towards world x -15000, z -15000 | Ground continues past where the world used to end, with a smooth rocky rise, and you can walk on it | Nothing there, or you fall through: the game does not load cell archives it shipped without, and new land needs the executable (stopped) or existing cells |
| NC2 | Open world: new land over eight registered but empty cells, 47m45n to 48m48n (world x -50000 to -10000, z -30000 to -10000), built together from one grid in 49m46n's terrain material: a 2,500-unit hill near x -40000, z -22000, a 1,500 hill near x -26000, z -24000 and an 800 hollow near x -17000, z -17000; the north and east sides fitted to the land there over 5,000, the south and west open (8 new archives; restore deletes them). Includes NC1's cell, so run one or the other | Walk south out of cells 49m45n to 49m48n | A wide stretch of new hills where the world used to end, joined to the old ground without a step, and no seam between the new cells | Like NC1. With NC1 working and NC2 not: several new cells at once are the problem (memory, or loading more than one new cell) |
| NC3 | NC1 plus a layout archive for 48m48n, also at a new path: cell 51m49n's 22-enemy group e104 copied as e292 (a set number no shipped layout uses), moved 30,000 west and 30,000 south onto the new ground (2 new archives) | Same place as NC1 | NC1's land with a group of enemies on it | With NC1 working: layouts for new cells, or new set numbers, are not loaded; try again with the shipped number (`keep_set_numbers`) |
| NC4 | NC2 plus enemies and AI waypoints: cell 51m49n's 22-enemy group copied onto 48m48n as a new set, new waypoint tiles over the new land (540-unit node grid, minimaps drawn from the slope) joined to each other and to the shipped tiles 49m46n-49m49n, which gain nodes on the new ground (24 archives) | Same place as NC2; watch the enemies and your pawns | The enemies move about on the new hills and pawns follow you there | With NC2 and NC3 working: new waypoint tiles are not used or break AI; run NC2 with NC3's layout instead |
| NC5 | NC4 with the gap bridged: the shipped tiles north of the new land also get nodes on the old ground between their network and the new land (within 6,000 of it), so the old and new networks join (25 archives) | Same as NC4; watch whether enemies or pawns from the old land walk into the new land | AI crosses between the old land and the new | With NC4 working: bridging nodes on old slopes are not used or confuse AI; keep the gap |
| NC6 | NC4 with objects, on ground in two materials (grass, rock on slopes over 0.6): the trees, rocks, lights and other objects of cells 50m46n and 50m47n (about 330 records with the models and effects they use) copied onto the new cells 48m46n and 48m47n and set on the new ground; every new cell carries the region's ambient sounds and effects (26 archives) | Same as NC2 | Woods and rocks on the new hills, standing on the ground | With NC4 working: detail archives for new cells are not loaded, or copied object layouts need something more |
| NC7 | NC6 plus a name: "The New Hills" in blank place-name slot 221 in every language, and a place area of radius 22,000 over the new block in stage 100's place-area file (29 archives) | Walk onto the new land from the north | The place-name banner shows "The New Hills" (it lies partly inside Deos Hills; note which name shows where) | With G working: blank slots or added areas are not used, or the larger region wins |
| NC8 | A cloned cell: new land at 48m48n with the ground shape of 50m46n (its terrain model, raised about 7,550 to meet the land around), 50m46n's 161 objects, lights and AI target points on it, grass and rock, ambient sound, waypoint tiles joined to the shipped ones (6 archives) | Same place as NC1 | A copy of 50m46n's woods and ground south of 49m48n, with objects standing on the ground | With NC1 working: copied detail archives or object layouts are not loaded for new cells |
| NC9 | NC8 drawn on the world map: map tile 02-05 shaded and contoured (every 500 units) over the new cell, with the world map calibration fitted against the minimaps (7 archives) | Open the map, south of the area around 49m48n | The new cell appears on the map as shaded ground with contour lines, where you find it in the world | With NC8 working: the calibration is off (note where the drawing appears instead) or map tiles are cached |
| R1 | The Rift: a mound 110 units high and 320 in radius added to the arena floor, as one new mesh in the floor's material and vertex format (a different format from the stage 220 trials) and a walkable part in the physics collision | Enter the Rift at any riftstone (the Pawn Guild in Gran Soren is closest to the inn). You arrive at about x 13, z -514; the riftstone is at x 0, z -1000 and the mound is on the opposite side of you from it, centred about 900 units away at x 300, z 350 | A smooth mound in the floor's texture that you can walk over | With D and C2 working: the second vertex format is written wrongly. With D and C2 failing too: see those |
| R2 | The Rift: the arena floor and the rock ring (two meshes) removed and replaced by one new heightfield — gently rolling floor, the same mound, and a ring of smooth hills up to about 500 units where the rocks were; added to both collision files | Same place | The rocks are gone, the ground rolls, sky and fog look as before, you can walk on the new ground and are still held inside the old invisible wall | Removing meshes or adding a large one breaks the model (compare R1), or the detailed collision file does not accept a new part |
| R3 | The Rift: R2, with the old collision under the new ground taken out first — the six floor triangles of the arena in the physics collision and 4,710 rock and floor triangles in the detailed file; the first part of both files is rebuilt from what is left, so the invisible arena wall is a rebuilt part too | Same place | Looks and walks like R2, and you are still held inside the invisible wall | With R2 working: collision parts rebuilt by the cutter are not accepted (single-triangle faces and a generated tree in place of the shipped ones), so clear old collision only where it matters |
| N | The Rift: only the navmesh regenerated from the walkable floor of the shipped collision (128 large triangles instead of 2,582 nodes) | Same place; watch the pawns | The stage loads and pawns still stand and walk about | The generated navmesh is not accepted or not usable; keep shipped navmeshes and treat navmesh generation as open |
| G | Place names: "Gran Soren" and "Beyond the Rift" get " (edited)" appended in every language, in both archives that hold the name table | Anywhere the game shows a place name: the save list on the title screen, the banner when you enter Gran Soren or the Rift, the map | The two names show with " (edited)"; write down every place you see it, and every place that still shows the old name | The names shown come from somewhere else, or the table is cached in the save; place names then need more research |

S, L1, T2, T, W1 and NC1-NC9 need you to travel to that cell, so run them last and only if
the stage 220 trials went well; S and L1 before T, because they change far
less, and T2 before T. The
cell was picked as a worked example, not for being near anything.

G changes no stage and can be run at any time, also together with a
Rift candidate (different archives).

R1, R2, R3 and N need only a riftstone. Run R1 after C2, then R2, then
R3, and N on its own; each changes one archive. C, D and C2 were rebuilt once more on
9 December 2026 after the writer learned how shipped models join their
triangle strips, and T with them.

## What to write down

For each trial: did the game reach the stage, did the change appear, could
you collide with it, anything odd (missing textures, flicker, wrong
lighting, enemies or NPCs misbehaving nearby), and whether the script ended
with the save matching. `private/native-trial/status.json` holds the copied
world state the script published while you played (stage number and player
position), which is enough to confirm where you stood. A crash is a useful
result too: note what was on screen and keep the crash report for
`analyze_crash_report`.

## After the trials

- If A works: layout editing, the viewer's move queue and enemy-group edits
  can be treated as usable for existing stages.
- If D/E/C2 work: custom geometry with collision works by extension of
  existing stage files, which is the base for building new areas inside
  existing stages.
- If B works too: collision can be generated from scratch, so a stage's
  geometry can be replaced outright.
- If S works: `sculpt_terrain` is usable for reshaping existing ground.
- If T works: the heightmap workflow is usable for replacing a cell's ground.
- If R1 and R2 work: the ground of an interior stage can be replaced while
  its sky and scenery stay, which is the route to a new place in an
  existing stage (`docs/MAP_EDITOR.md`, "A new place inside an existing
  stage").
- If R3 works too: old collision can be cut out, so a replaced place does
  not have to keep its old floor and obstacles underneath.
- If N works: generated navmeshes are usable at least for simple floors.
- If G works: a place built inside an existing stage can be given its own
  name by editing that stage's entry.
- New stage numbers remain a separate, unstarted question (M5b in the plan).

## Results so far (10-11 December 2026, build 2364871, no co-op runtime)

These come from scripted trials that arrive next to the change instead of
walking there from the inn. `docs/MAP_EDITOR_RESEARCH.md` has every run.

| Question | Answer in the game | Trials |
| --- | --- | --- |
| In-place sculpt of an open-world cell (S) | Loads, the player stands on it | 49m47n runs |
| Collision with a part appended or rebuilt after a cut (E, R3's method) | Accepted | 49m47n runs |
| A replaced terrain model (T2's) | Accepted | 49m47n runs |
| Does the game load an archive for a new cell (NC1)? | No. It reads nothing from a new cell's own files | NC29-NC35 |
| New land's ground | Works when its collision and mesh are added to the nearest shipped cell's files | NC14, NC15, NC32, NC35 |
| Two ground materials on new land (NC6) | Work when the donor's materials are copied into the host's model | NC40 |
| Objects on new land (NC6, NC8) | Appear when added to the host cell's layouts | NC25-NC27 |
| Enemies on new land (NC3, NC4) | Do not appear | NC28, NC36-NC39 |
| Minimap on new land (NC4) | Stays blank | NC41, NC42 |
| World map drawing over new land (NC9) | Shows where the player has been | NC43 |
| Place name over new land (NC7) | Not seen; the label does not change after an arrival, on shipped ground either | NC43, NC44, C0 |
| A door and a new entry point | Work, onto new land and back | D1, NC45, NC46 |
| New land more than one cell out | Drawn, and solid where the player was put by a position write; the game cannot start or load a save there | NC47-NC49 |
| A strip of eight new cells south from 51m60n (DEEP1) and from 51m59n (DEEP3), flat, the party walking south from the first cell | The party is held at 535 units from the first cell's border, towards the next new cell (z 19,465) and towards the empty cell to the west (x 100,535 and 90,535), for minutes of walking along the line; the grass beyond is drawn. Towards shipped 51m61n it walked on to x 109,959. No collision face lies on those lines in the built files, so the game keeps the party out of cells it ships no terrain for | DEEP1, DEEP3 |
| A copied stage-wide enemy set on shipped ground, also at the border of new land | Works | NC53, NC56, NC58 |
| The same set placed on new land | No enemy | NC52, NC54, NC55, NC57 |
| A cell's own enemy set copied as a stage-wide set | Works | NC62 |
| A scenery cell (52m61n) rebuilt with `replace_world_region`, a door to it, enemies on it | Works: solid drawn ground, the entry point loads, goblins fight on it | NC63, NC64 |
| The same area from `build_scenery_area` in one call, old collision cut, region model lowered, way back | Works: clean ground with no blurred slope, goblins fight on it, the way back returns the party | NC65 |
| A two-cell scenery area with an enemy set on each cell; save on it, return to title, load | Works: no seam, both sets appear, the load puts the party back on the area. The map there is blank parchment | NC68 |
| A scenery area drawn on the world map, with new waypoint tiles and minimap textures | The world map shows the drawing where the party has walked. The minimap stays blank | NC69 |
| Objects of 50m46n on a scenery area, in a new detail archive of the cell's own | Nothing appears | NC70 |
| The same objects hosted in shipped neighbour 51m61n's detail archive | Works: trees, crates and bushes stand on the area | NC71 |
| A place area on a scenery area pointing at a new name written to the two archives only | The banner's dark band shows on walking in, with no text | NC72 |
| The same area pointing at shipped name 27 | Banner "Gran Soren" | NC73 |
| Name 27 changed to "Soren Test" in both archives | Banner still "Gran Soren": the banner does not read the archives' tables | NC74 |
| The new name also written to `rom/message/message.pck` | Banner "Ashen Flat" | NC75 |
| New land on empty cell 51m60n with a named circle (radius 2,000) at its centre, name in the message pack | No banner in two runs, walking in from the arrival and across the circle for about 40 seconds | NC76 |
| Shipped name 27 renamed with `rename_place` (archives and message pack), a place area on the scenery area pointing at it | Banner "Soren Test" | NC77 |
| Walking off the scenery area 52m61n south into walked cell 51m61n | Works every time; no unseen wall on the border | NC75, NC78, NC79 |
| Walking back in over the same border | Crossed once at x 118,000; at x 115,200-116,500 the party slides back on the old mountainside (40-59 degrees) kept by the blend zone. Waypoint tiles and a finer border blend change nothing | NC75, NC78, NC79 |
| Scenery area on 45m51n at height 45,600, whose east border with walked cell 45m52n is level | The party walked east off the area into 45m52n and back west onto it; an area can join the world without a door | NC80 |
| The 45m51n area at the automatic border height with a name, an enemy set and a donor's objects written into the cell's own shipped detail archive (textures only) | Banner and goblins work; no objects | NC83 |
| The same, objects hosted in neighbour 46m51n's detail archive, which holds layouts | Trees, bushes and rocks on the area | NC84 |
| Sea scenery cell 60m53n rebuilt at 30,350 with two hills, a door onto it | A sand island in the sea, a clean beach at the cell's edge; wading out, the Brine takes the party to the mainland | NC85 |
| The same island with `ground_from: "50m46n"` | Drawn in the forest cell's grass; three loose textures in the candidate | NC86 |
| Two-cell island (60m53n, 60m54n) with `ground_from`, objects of 50m46n, enemy set 25, a name | Forest and rocks on grass; the goblin pack on the hill; pawns call it out | NC87 |
| The same island, arrival point on the outer cell 60m54n (with objects; without; with all 73 loose area textures) | The loading screen never ends, three times | NC88, NC91, NC92 |
| Objects of 60m54n hosted two cells away in 61m52n | None on the cell when standing on it | NC89 |
| Island edge beside an empty cell, after the border fix | Grass runs down into the water; before, the border row stood up as a rock rim | NC89, NC90 |
| Island with `far_view` (region models only, NC96; with the world far model too, NC98), looked for from entry point 39, three cells north | NC96: open sea where the island lies. NC98: loads and plays; no usable view towards the island was reached (the NC96 reading was a view blocked by a hill, see NC99-NC110) | NC93-NC98 |
| The same island looked at from new entry points with a set facing angle: the coast 2.8 cells away (22,500 / 127,500) and a hill 4.25 cells away (40,000 / 147,500), each with and without `far_view`; one run with test shapes (a spire in the region high model, another in the low model, a block in the world far model) | 2.8 cells: island with pines, hill and beach in both runs, so the cell itself is drawn at that range. 4.25 cells: the hill stands in the sea with `far_view`, open sea without. Shapes: the high model's spire and the far model's block showed from the coast, the low model's spire did not | NC99-NC110 |
| Nothing changed but a door to a new entry point on 70m51n (15,000 / 33,600 / 202,000), a shipped cell with waypoints and no detail archive in its 3 by 3 neighbourhood | Loading screen stays, as on 60m54n | NC111 |
| `scripts/scenery_area.py --example island` as printed, now with `far_view` | Loads; the party stands in the copied forest on the island's grass | NC112 |
| Grass: one block of 61m52n's grass file copied with its boxes moved onto 60m53n (NC113); the builder's `grass` option, tufts planted on the new ground of 60m53n in 60m52n's file (NC114); the same with 60m54n's tufts in 60m52n's file, two cells away (NC115, walked to 43,400 / 103,800) | NC113: grass blades around the party at the arrival point. NC114: grass over the island's ground, at ground height. NC115: bare ground on 60m54n | NC113-NC115 |
| `scripts/scenery_area.py --example island` as printed, now with `grass` | Loads; forest, objects and grass on 60m53n | NC116 |
| `new_land` example on 51m60n with `grass`: 16,051 tufts in 50m60n's file | Grass over the flat ground, the rock hill bare, tufts on its flat top | NC117 |
| Island with `towers`: one tower at 35,000 / 106,500, 30,000 high, 6,786 triangles in the cell's rock material and in both collision files | Drawn in rock from the arrival point. The party and the three pawns walked the ramp's 15.25 turns to the flat top (height 60,479, the foot at 30,479) and stood on it inside its low wall | NC118 |
| The same with `forest` (150 trees like 50m46n) | Pines and small trees at scattered places around the tower, with shade on the grass; the walk to the beach passed between them | NC119 |
| The same with `far_view`, looked at from a new entry point on the hill 4.25 cells north (40,000 / 147,500) | The tower's column stands above the island against the sky | NC120 |
| Forest of one kind (`om0524`) written at 2.5 times its size | Trunks about two and a half times as thick as in NC119 | NC121 |
| `scripts/scenery_area.py --example island` as printed, now with `forest` and `towers` (and the goblin set) | Loads; the party stands among the trees facing the tower | NC122 |
| The tower with `stone` `{cell: 50m61n, texture: stone10}` | Shaft and ramp in square stone blocks, lit and shaded like the ground | NC123 |
| `new_land` on 51m60n with `forest` (100 trees) and a stone tower 12,000 high, held in 50m60n's model and collision files | Trees and tower on the new land from the arrival point (NC125); with the door back moved out of the walking helper's way, the party stood on the ramp 745 above the ground (NC127; the helper steered poorly on this land and the climb was stopped there). NC125 and NC126 ended when the helper steered the party through the door back, which the candidate without forest or tower (NC117) did as well | NC125-NC127 |
| A stone tower 3,000 high with battlements on its top, climbed | The party stands on the top inside the battlements, raised and low pieces in turn, the gap at the ramp's landing | NC128 |
| The same tower with `guards` set 25 at its middle (`any_hour`) | Goblins and hobgoblins stand on the tower top and fight the party there | NC129 |
| `new_land` on 51m60n with a 300 m tower and `far_view`, looked at from shipped ground at (39316, 11425), 6.3 cells away (first recorded as (49300, 1400): the helper's world origin was one cell off) | The tower's column stands against the sky beside the Bluemoon Tower ruins, a sliver of the new ground at its foot. A first vantage point (95000, -25000) lay in a canyon and showed nothing (NC132) | NC132, NC133 |
| `scripts/new_land.py --example continent`: sixteen cells 51m56n to 54m59n, generated landform (seed 2), 600 m tower on the summit, watchtower, grass, forest, `far_view` | Hand-placed hills first (NC135: loads, forest and grass at the arrival; the walk ended in the door back). Generated land: the party stands in grass under the mountain wall (NC136, round mountains; NC139, with crags, the watchtower beside the party). From the cliffs at (39316, 11425) the land, its crags and the tower stand across the water (NC138; NC140 as printed, with the tower on the highest point). An arrival written for (49300, 1400) was in the sea and drowned the party (NC137) | NC135-NC140 |
| The same example exactly as printed, door at Gran Soren's west gate (NC141) | Arrives on 51m59n beside the watchtower's foot, on grass and rock, with the mountain range ahead; built after the summit search and the faster encoder |
| `scripts/scenery_area.py --example highland`: eight scenery cells 47m35n to 50m36n, generated landform (seed 7), grass, forest, goblins on the land, name, 300 m tower on the summit (HL1) | Loads; the party stands in forest and grass at 62,178 and the pawns kill the goblins within seconds (+403 XP). Tower and banner not looked at |
| Monster creator: `giant-goblin` (set 25 record 0, scale 2.5, hp 3, attack 1.5, experience 5000), three in a ring west of Gran Soren's gate (MON1, 12 December) | Three goblins about two and a half times their size attack on the bridge; a pawn calls them no normal goblins; a kill pays +5,304 XP. Strength ratios not measured (the party killed them within seconds). Install restored, save matches |
| Monster made and placed from the editor page's Monsters tab: `brute-hobgoblin` (set 25 record 5, em0100, scale 1.8, hp 4, attack 2, experience 3000), two at the same place (MON3) | The pack attacks on arrival ("A goblin pack!"); a kill pays +3,183 XP. Strength ratios again not measured. Install restored, save matches |
| Strength ratios: one goblin at hp 50 (MON4); three at hp 30 and attack 30, scale 1.5, no experience set (MON6), photographed every 5 to 12 seconds | Inconclusive. MON4: the goblin is not in any frame and the party stands idle from 12 s on. MON6: enemy health bars are up for about 20 s, but one goblin is dead within 6 s (+583 XP, the creature's own) and the pawns' health bars stay full. Nothing here shows the ratios taking effect. Installs restored, saves match |
| Monsters from a cell's own enemy set, placed west of Gran Soren's gate: one cyclops (`em5000`, set 60 of 47m53n) at scale 1.8 (MON7); four wolves (`em0200`, set 98 of 50m43n) at scale 2 (MON8, and MON9 after the placement fix) | None appears: three frames over 15 s each show the party standing idle on the bridge. Cause not found. The same wolves with bit 27 of the group's bits set on the copy (all 13 shipped stage-wide groups carry it, no cell group does) do not appear either (MON11); that change was not kept |
| `giant-goblin` again after the placement fix (pack stands around the source set's middle; each member on the surface nearest the one at the pack's middle instead of the highest) (MON10) | Works as in MON1: horned goblins well over the party's height at the bridge end, a pawn calls them no normal goblins. Before the fix one member of MON1 stood on the gatehouse roof |
| A creature under a new name: a copy of the goblin archive at `nativePC/rom/enemy/em0190.arc` with recoloured body textures, and a pack of three whose records name `em0190` (NEW1) | Nothing appears; the party stands idle. A creature name the game does not ship places nothing |
| Creature importer, textures: goblin body textures recoloured as PNG files and imported into `em0100.arc`; the `giant-goblin` pack beside it (NEW2) | Purple goblins at the bridge end; the fight and the experience are as before |
| Creature importer, another skeleton: the wolf's model, material and textures in the goblin's place, with the wolf's motion lists (NEW3) and without (NEW4) | The game closes while the area loads, both times. Install restored, save matches |
| Creature importer, added files only: six wolf textures added to `em0100.arc`, nothing replaced (NEW5) | Goblins as shipped; added entries do no harm |
| Creature importer, another skeleton that keeps the joint numbers: the cyclops model (66 bones, all 28 goblin joint numbers), material and textures in the goblin's place, goblin motions (NEW6) | Two cyclops bodies at the bridge, bent by the goblin's motions; they fight, die and pay 583 experience. The wolf of NEW3/NEW4 lacks six goblin joint numbers |
| The same with the cyclops's motion lists in the goblin's lists; 159 slots the goblin fills are empty (NEW7) | The body stands and strikes in its own poses; the player loses health; no crash |
| The same with the cyclops's hit volumes and lock-on points as well (NEW8) | The fight goes on for 40 s, no crash |
| A generated model: a robot of boxes and tubes (1,169 vertices) weighted to the goblin's 28 bones, written as the goblin's model with a generated colour picture; plain goblins (GEN1), then the `giant-goblin` pack (GEN2, GEN3) | Loads. The robots walk, strike and fall with the goblin's motions and bend at the joints. GEN2 showed them dark: the pack's goblin kind reads `e0101_all_BM`, not `e0100_all_BM`; with the picture in both they are coloured (GEN3) |
| The same model built by `build_creature_model` with `example` (GEN4 to GEN6) | GEN4: killed out of view before the first picture. GEN5: enemies with health bars and no body, because the mesh took the first mesh's part group (an equipment piece); the tool now takes the largest mesh of the lowest part group. GEN6: coloured robots as in GEN3 |
| A generated model on another creature's skeleton (14 December 2026): a rock colossus of 1,816 vertices weighted to the cyclops's 66 bones, written as the goblin's model beside the cyclops's material, textures and motion lists (the NEW7 files), with a generated picture as the skin texture. COL1: the NEW7 placement. COL4: two of a monster made from it (scale 0.6, hp 50) on the west bridge | The enemies load and fight: pawns call them out, a pawn climbs one, weapons hang in the air. No body is drawn. `build_creature_model` had taken the cyclops's largest mesh of the lowest part group as its template, a whole-body mesh under the entry word 0xe6c8 that is not drawn itself. The tool now skips meshes with that word; the goblin's template is the same as before |
| The same after that fix, monster made from set 25 record 0 (`em0101`) (COL5) | The body is drawn in its picture: rock plates with glowing cracks, horns, crystal spines. It stands in the bind pose with its arms out and does not move: the hobgoblin kind plays motion lists the import did not replace |
| The same, monster made from record 5 (`em0100`) (COL6) | The colossus walks, turns and strikes in the cyclops's motions on the bridge, the pawns fight it with fire and blades, and it bends at the joints. Install restored, save matches |
| One of the same placed 1,168 units west of the arrival point, which is beside the bridge and not on it (COL2; COL3 with the NEW7 creature files) | Nothing appeared in either. The place was the difference: the same monster placed on the deck appeared (COL4) |
| Scenery of one's own: the generated cottage (160 triangles, its own 512 by 512 picture as a new texture and material) added to shipped cell 55m52n beside Gran Soren's west bridge by `add_scenery` | Loads. SCN1: both cottages stood below the bridge, out of view. SCN2: a tiled roof and chimney showed over the bridge wall | SCN1, SCN2 |
| The same, one half-size cottage on the bridge deck ahead of the arrival and one raised beside the bridge | Both drawn in their picture (plaster, timber frame, windows, roof tiles, stone step). Sent to walk into the small one, the party was stopped by its walls and went round it | SCN3 |
| `scripts/scenery_area.py --example island` (without guards) with `scenery`: a cottage 1,100 from the arrival | SCN4: stands among the trees before the tower, but on the slope its door step was about 70 high and stopped the walk. SCN5, with the ground levelled under scenery: the party walked in through the doorway and stood inside under the roof; grass tufts grow through the floor | SCN4, SCN5 |
| `scripts/new_land.py --example` with `scenery`: the cottage on new land 51m60n, held in 50m60n's files | Loads; the cottage stands in the forest before the tower. Not walked into | SCN6 |
| `add_teleport`: an archway on the bridge west of Gran Soren (55m52n) and one on 62m51n, a walk-in door between the pillars of each leading 450 in front of the other | Both ways work. Walking between the first archway's pillars loaded the world with the party at (15380, 126508) in front of the second; walking into the second brought them back to (25415, 60117). The first archway is drawn in its stone picture; the second was not photographed | TP1 |
| `add_teleport` with one end on new land (51m60n, built by `build_new_land`; its shipped archives given as `base_archives`) and one on the west bridge | Both ways work. The archway is drawn and solid on the new land; walking in arrived on the bridge at (25,415, 60,117), and the bridge archway brought the party back to (105,000, 16,450) on the new land | TPL1 |
| The built-in plank bridge laid by `add_scenery` along the deck of the bridge west of Gran Soren, its top 15 above the stones | Drawn (planks, stone posts, wooden rails); the party walked along it at the deck's height | BR1 |
| Built-in stairs, wall (two pieces), fence, watchtower, ruin and dock placed by `add_scenery` on new land 51m60n (the land's shipped archives as `base_archives`) | All drawn in their pictures. With the steps themselves as collision (15 high, 30 deep) the party stopped at the foot (MD1). With a ramp as collision the player stood on it at two heights and walked up it by key presses from the foot to 179 above the ground; the landing and the wall's walk held at 300 (MD4) | MD1-MD4 |
| Four models from `.json` files on new land: ramps 3 m wide rising 0.15, 0.25, 0.3 and 0.4 per unit along, each with a landing | The player stood on every ramp at its middle and on a landing. A position written 50 or more above a surface threw the player off to the ground; written 20-40 above, the player stayed, so that is the debug helper | MD5 |
| `add_scenery_kit` "fort" on new land 51m60n: ten wall pieces, gateway, stairs, watchtower and cottage at one height | Drawn whole; the party came in through the gateway and stood in the yard between the cottage and the stairs | KIT1 |
| `add_scenery_kit` "camp" and "village" on new land 51m60n | Built and loaded; the screenshots faced away from both, with a building's shadow beside the player at the village. Not confirmed | KIT2 |
| `add_placed_objects`: a chest with item-set table 1334, a large chest and a pickup on the bridge west of Gran Soren, appended to placeable layout `st100_55m51n_p02` | The chest stood on the bridge, a pawn remarked on it, and it opened and gave a Large Coin Pouch. In this build the two-byte contents fields were written four bytes wide, so the other two objects' contents were wrong; fixed before CH2 | CH1 |
| The same three objects and a crate on new land 51m60n, in a layout of the cell diagonal to it (`st100_50m61n_p205`), and then in a new layout `st100_50m60n_p2` listed in group 2 | Nothing appeared either time | CH2, CH3 |
| The same four objects on new land 51m60n appended to the static layout `st100_50m60n_s00` of the cell beside it | Chest, large chest, crate and pickup all stood on the new land; the pickup was taken | CH4 |
| Three enemy records (em0201) and one NPC record appended to the same static layout, moved onto the new land | None appeared | EM1 |
| Goblin set 25 copied to shipped ground 400 to 1,000 north of new land 51m60n, the party arriving 900 inside the land and standing still, the running game's actor list read every few seconds (EL1); the same with waypoint tiles built over the new land and linked (EL2); the same with `mIsOnSplitAreaIgnore` 1 on every record (EL11) | Ten goblin actors come to the border and stay on the shipped side for a minute. The furthest reading is the border line itself (2 units past it), and in EL11 five stood on that line at once. None stepped onto the new land: the game holds an enemy's position at the border of a cell it did not ship | EL1, EL2, EL11 |
| The same set placed on the new land with `mIsOnSplitAreaIgnore` 1, actor list read | Four actors, the party; no enemy actor exists anywhere | EL3 |
| The player put on shipped ground 350 north of that border and walked south with key presses for 40 s (EL5); earlier in the day the player walked north off the new land (EL2) | Southwards the player is held 535 short of the border (z 9,465 of cell 50m60n) and moves freely along that line. Northwards the walk went through onto the shipped cell. New land is entered only through an entry point | EL5, EL2 |
| The new cell's own terrain archive held open by another program with no sharing, from before the save loads (EL8); the same done to shipped neighbour 51m61n's archive (EL9) | EL8: arrival and play on the new land as always. EL9: the open world never finishes loading. So the game never opens a new cell's archive | EL8, EL9 |
| A harpy set (283 of cell 51m52n) copied to the same border as `guards` | No enemy actor. Like the wolves and the cyclops of MON7 to MON9, a creature kind from another part of the world is not set | EL5 |
| A goblin of the border set (`mIsOnSplitAreaIgnore` 0) moved onto the new land by writing its position with a local debug helper | Gone within a second: its actor is deleted and a new one is set at its record on the shipped side | EL12 |
| The same with `mIsOnSplitAreaIgnore` 1 on every record | The moved goblin stays on the new land, snapped to the ground, for the rest of the run, but stands still with the party 680 units away; the others stay pinned on the border line. So the flag stops the removal, not the border hold, and it does not make the game set a record there (EL3) | EL13 |
| New land on 51m59n, an empty cell whose shipped waypoint archive holds only minimap tile `mm100_1130`; no minimap change (EL14, EL16), then marked test tiles in all four waypoint archives over the cell (EL15) | EL14, EL16: the minimap disc is light, not black: the shipped blank tile. EL15: the marked tile replacing `mm100_1130` shows, covering the terrain cell exactly, image row 0 at the smallest z. The tile in new archive 51m60n and the tiles added to shipped archives 52m59n and 52m60n (which had none) stay black | EL14-EL16 |
| Goblin set 25 placed on that land (51m59n) | Four actors, the party. A cell with a working minimap still takes no enemy | EL16 |
| `new_land` on 51m59n with a 1,500 hill, the shipped tile redrawn by the new minimap step | The minimap shows the land light, the rim towards 50m59n and the hill's flank black, the hilltop light, each where it is on the ground | EL17 |
| A named circle (radius 2,500) on new land 51m59n, the party arriving outside it and walking in | No banner in eight screenshots over the crossing. (EL18, the first try, ended when the player slid off the rim.) | EL18, EL20 |
| Control at the west gate with the actor list read | The two gate guards show as actors of their own class (category 9) beside the goblins: the helper sees NPCs | EL21 |
| `build_scenery_area` on sea cell 60m52n, which ships terrain, a minimap tile and no layouts or waypoints: an island with goblin set 25, a named circle and the redrawn minimap tile | All three work together: the goblin pack fights the party, the banner shows on walking into the circle, the minimap shows the new ground | EL22 |
| Gate guards 323 (set 66 of 55m52n) and 324 (set 143) copied onto that island as stage-wide NPC sets, scripts untouched | Guard 323 is created and walks to the island's north edge, towards his post at the gate, and stands there. 324, whose record has no script, does not appear | EL23 |
| Three records with no script on the island (set 143 as NPC 323 with no day schedule; set 143 unchanged; stage-wide set 100), each under a clone of group 66 | No NPC | EL24 |
| The guard's record three times, each with a copy of its script whose two places are moved to the record's new place: as NPC 323, 324 and 900 | 323 walks up to the party and speaks his line about the sealed gate; 324 stands at its post; 900 does not appear | EL25 |
| `build_scenery_area` with `npcs` (the finished tool): the island on 60m52n with guard 323 and the same record as NPC 324, a name and the minimap | Both NPCs are created and walk up to the party; 323 speaks his line | EL27 |
| The same two guards with moved scripts on new land over empty cell 51m59n | No NPC: as with enemies, none is created over a cell the game did not ship | EL26 |
| Guard 323 with its moved script on shipped scenery cell 50m60n, nothing built: 400 units from the border to empty cell 51m60n (EL30), then 1,300 units from it, beside the arrival point (EL31) | EL30: no NPC. EL31: the guard is created and stands there. A scripted NPC needs no rebuilt cell, only a place more than 535 units from an empty cell | EL30, EL31 |
| The same guard 400 units from the border, with new land on 51m60n, the party arriving on the land (EL28) and on the shipped side (EL29) | No NPC either way | EL28, EL29 |
| Guard 324 on 50m60n, 1,300 units from the border, the two places of his script moved onto the new land 1,500 units past it; a second guard as control; then the same with `mIsOnSplitAreaIgnore` 1 (EL34) | The guard walks south and stops at 9,465, exactly 535 units before the border, with the flag and without. He is held on the same line as the party | EL32, EL34 |
| Guard 324 moved onto the new land by the local debug helper (EL32); guard 323 with `mIsOnSplitAreaIgnore` 1 moved the same way (EL33) | Without the flag the guard is deleted at once. With the flag he stays, drops onto the ground, and when the party is put beside him he speaks his line: a talking NPC on new land | EL32, EL33 |
| Guard 323 with `mIsOnSplitAreaIgnore` 1 placed on the new land itself | No NPC | EL34 |
| NPC 304's record (set 181 of 50m39n) copied to 50m60n with its script `n304_st100_0`, whose first state sets the NPC's position (`SetInitPosNpc`): once pointed at the new land, once at shipped ground | Neither appears; this NPC is not created from its record alone | EL33 |
| The guard's record with a copy of `n304_st100_0` as its script: guard 324 with the position set 300 units north of his record (control), guard 323 with the flag and the position set on the new land | The control stands at the script's position, 300 units from his record: the command works. The guard sent to the new land does not exist | EL35 |
| The same two, the script rewired by three value edits so that it starts in its idle state and runs the position command afterwards (`mInitialStateId` 0 to 1, the two link targets swapped) | The control again moves to the script's position. The flagged guard is now created and stays at his record: the command does not move him onto the empty cell | EL36 |
| Sixteen goblins with `mIsOnSplitAreaIgnore` 1 beside new land that has waypoints; one moved onto the land by the local debug helper, the party put 530 units from it | The others stand on the border line. The moved goblin stays in the registry at exactly the written position, 40 units above the ground, for minutes; it does not fall, move or attack, and the pawns ignore it | EL37 |
| A copy of the checkpoint gate object `om7115` (a record with `mFSMPath`) in the static layout of scenery cell 50m60n, its script a copy of `sekisho_gateopen` started in the state that holds `ApplyPosition`; the two targets name the copied guards' groups with record number 0 | The gate stands there. Neither guard is moved: both walk up and talk as before. The copied records carry `index` 1, so the targets named nobody | AP1 |
| The same with record number 1, the script looping between two states: guard 324 to a point 350 units north of his record (control), flagged guard 323 to a point 1,500 units inside new land 51m60n | Guard 324 stands at exactly the script's point and returns to it within seconds when the debug helper moves him away. Guard 323 does not exist | AP2 |
| The same, but the gate's script waits for a stage flag (397, unused by shipped scripts) that a copied lever (`om4525` with a copy of `sekisho_lever`) sets when examined; the command runs once | Before the lever both guards exist and stand at their posts. After `Examine` on the lever guard 324 is at the script's point and guard 323 is gone from the registry: the command removes an NPC it sends onto an empty cell | AP3 |
| A second layer: a flat 6,000 x 6,000 platform with a low rim at height 46,000 over walked cell 55m51n (ground about 31,000), added as one more mesh and one more collision part with nothing removed or cut; a door onto it, sixteen copied goblins and the copied guard, each placed by the existing tools on the highest ground at its point | Party, guard 323 and at least ten goblins stand on the platform at height 46,000 about 30 s after arrival. Stopped before anything else was looked at | EL38 |
| The same platform, the goblins 2,100 units from the arrival point | The guard walks up and speaks his line. The goblins run at the party and the pawns fight them: bodies on the platform, an enemy health bar, spell effects. The minimap shows the cell's shipped tile with the party's arrows. All actors stay at height 46,000 | SKY2 |
| Built by `add_ground_layer`: two layers at height 46,000 with no rim, meeting at the border of cells 55m51n and 55m50n (each 6,000 x 6,000), the party arriving on the first, the goblins on the second 3,000 units away, the guard 1,000 units from the arrival point | The seam is level; each layer shows its own cell's ground material. The pawns cross onto the second layer and fight the goblins there, a goblin crosses the other way, and the player runs over the seam and the whole second layer. With no rim the player ran off its far edge and died of the fall. The guard is not there at first; he appears when the party comes within a few hundred units of his place | SKY3 |
| Three guards on a scenery cell and a lever whose script sends them elsewhere with `ApplyPosition`: one (id 324, no script of his own) to another place on the scenery cell, two onto new land: id 321 with a copy of the one shipped script that sets "Set No Delete" (changed to keep it set), and a third with that script and `mIsOnSplitAreaIgnore` 1 | Before the lever the third guard is not there at all. After it, 324 stands at his new place on the scenery cell and 321 is gone. "Set No Delete" does not keep an NPC that is sent onto an empty cell | AP5 |
| Three layers over 55m51n: one 5,000 x 6,000 at height 46,000, a small one at 46,800 beside it and a small one at 43,000; the party is put on the old ground under them (debug position write) and looks up in four directions | From the old ground, 150 m below, nothing of the layers is seen in the sky | SKY4 |
| One `add_ground_layer` rectangle of 10,000 x 5,000 over the border of 55m50n and 55m51n with a hill of 500 on the border and a hollow, a ledge 800 higher beside it, goblins, a guard and one place name; rim 120 over the outer 500 units | The hill is walked from both sides of the border without a gap; its two halves show the two cells' materials. The goblins are fought on the 55m50n side. From 800 units below, the flat of the ledge is not drawn: only the inner slopes of its rim show, as thin strips. The player walks over the gentle rim at the east edge and falls to the old ground; a goblin went over the south rim. No banner with one name (the party arrived inside its area and walked out and back) | SKY5 |
| As SKY5 with the rim as a wall (300 high, 61 degrees) and two place names from `name_world_place`, one on each half | Walking from the first named area into the second shows the second name's banner. The sixteen goblins then killed the player, who stood still | SKY6 |
| Four pads of 2,000 x 2,000 with rims of 300 at 61 degrees, 300 at 45 degrees, 150 at 61 degrees and 600 at 72 degrees; the player walks at the east rim of the first three for 12 seconds each, and walks while jumping at the 61-degree ones | Every rim stops the player at the foot of its wall: walking at 45 and 61 degrees, and walking while jumping at 61 degrees with heights 300 and 150. The 72-degree pad was not tried | SKY7 |
| A layer at ground level in 55m51n: a strip of 3,500 x 1,100 whose west end lies 300 under the old ground and which rises 900 over 2,000 units to a terrace 820 above the field, no rim; a guard placed on the terrace; the party arrives on the old ground west of it | The player runs from the old ground up the ramp onto the terrace with no door between them (height read 31,600 on the terrace, old ground there about 30,780). Without a rim the player went over the terrace's edge and walked on below. The guard was found standing on the old ground under the terrace | SKY8 |
| A walled layer of 4,500 x 3,000 close above the old ground of 55m51n (height 31,800, the field under it at about 30,860), outside the capital's wall, with the copied goblins and the copied guard on it; the party arrives on it by door | The guard stands on the layer beside the party and talks; eight goblins stand and walk on the layer (all read at height 31,800) while a shipped traveller walks the old road beneath at 30,958. Actors placed on a low layer are made on the layer | SKY9 |
| A copy of goblin set 25 placed 700 units inside new land (51m60n), and on the scenery cell beside it a lever and a gate object whose script is a copy of the south gate's (`sekisho_gateopen2`), rewired to wait for the lever's flag and then run its `EnemyGroup` command for the copy's group (action type 0, as shipped) | Before the lever the registry holds the party only. After it, no actor exists on the new land. (Seven actors that appeared 13,000 units away were the giant spiders of a shipped cell, loaded in the meantime.) | AP6 |
| The same with the goblins on the scenery cell, 2,300 units from the party: a control for what the command does | Ten goblins exist before the lever and the same ten after it, walking at the party. The command changes nothing that can be seen on a group that is already there | AP7 |
| As AP7 with the command's action type 1 | Ten goblins before, ten after, also 14 seconds later. Neither action type creates or removes the group; whether the copied script reaches the command at all is not shown by these runs | AP8 |
| Goblin guards beside new land on two empty cells that ship a waypoint archive: 51m59n, whose shipped neighbour lies at sea level (EL4), and 57m47n, beside a mountainside (EL10) | Not usable as walking tests. EL4: the party was falling below the world when first read. EL10: the goblins slid down the mountainside north of the border and were put away | EL4, EL10 |
| `scripts/new_land.py --example` as printed: grass, forest, 300 m stone tower, `far_view`, guards at the border | Loads; from the arrival point the party stands in grass among the trees with the tower behind them. Not walked further | NC134 |
| `scripts/scenery_area.py --example island` as printed, with `guards` on the 300 m tower | The party climbed the ramp to the top (about 20 minutes) and fought the goblins standing there | NC130 |
| `scripts/scenery_area.py --example island` as printed, with the stone tower | Loads; the party walks among the trees beside the tower's foot | NC124 |
| Region far models `fm_index` sunk out of sight, high or low detail | No visible change at the scenery cell | NC66, NC67 |
| A copied stage-wide NPC set | No NPC | NC60, NC61 |

Not yet tried in the game: the stage 220 candidates A, D2, D, DM, P, B, C,
the Rift candidates R1-R3 and N, the name edit G, L1, W1, and AI on
waypoint tiles over new land (NC4, NC5).

