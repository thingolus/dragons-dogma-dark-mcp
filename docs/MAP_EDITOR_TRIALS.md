# Map editor: first game trials (runbook)

Created by **Thingolus**, MIT licensed. This is the list of prepared
candidates that have **never been seen in the running game**, in the order
to try them, with what each one answers. Everything else in the map editor
is file-side until these run. Candidate archive ids live in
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
- If a trial is interrupted (power loss, crash of the script), run
  `scripts/stage_profile.py status`, then `scripts/stage_profile.py restore`
  before anything else.

```powershell
.venv/Scripts/python.exe scripts/stage_profile.py check --candidate A
```

```powershell
.venv/Scripts/python.exe scripts/native_stage_trial.py --candidate A --minutes 20
```

`check` changes nothing and never starts the game; all eight candidates
pass it. D, C2, C and T were rebuilt on 9 December 2026 after a reader
correction (see the research notes), so their ids differ from earlier notes.

## The candidates, in order

Load the inn save each time. "Spawn" is where that save puts you.

| Key | What changed | Where to look | It worked if | What a failure tells us |
| --- | --- | --- | --- | --- |
| A | Three copies of a nearby prop (`om8530`) added to one layout with new identities | 120, 240 and 360 units along +x from the spawn, 150 units toward +z, on the floor | Three extra props stand there | Layout cloning or new identities are not accepted as written |
| D2 | One existing mesh (713 vertices) raised by 120 units; no structural change | About 1,040 units from the spawn (x 6143, z -3835); may be out of sight from inside | A piece of scenery sits 1.2 m too high; game otherwise normal | In-place vertex edits already break rendering — the model reader is missing something basic |
| D | A new ramp and platform mesh appended to the area model; no collision | About 340 units from the spawn: ramp foot at z -2837, platform to z -3337, x 5487-5737, top at y 670 (1.2 m above the floor) | The ramp and platform are visible in the same stone as the floor you stand on (its texture will look stretched); you walk through them | Appended meshes are not rendered: check D2's result to see whether any mesh edit works |
| E | The same ramp/platform added to collision only, as a new part | Same place | An invisible ramp you can walk up | Appending a collision part is not accepted (crash, or you fall through / nothing there) |
| C2 | D and E together | Same place | A visible ramp you can walk up | — (follows from D and E) |
| B | The whole area collision regenerated as one part from its own triangles | Everywhere in the stage | You can walk around normally, stairs and walls behave | The from-scratch collision writer is not accepted; appended parts (E) remain the usable path |
| C | New mesh plus fully regenerated collision | Same place as D | Visible, walkable ramp and a normal stage | See B |
| T | Open world: terrain cell 49m47n rebuilt from a 65 by 65 heightmap with a 400-unit mound in its middle, new collision, waypoints re-seated (4 archives) | Cell 49m47n spans world x -30000 to -20000, z -10000 to 0 | The cell shows a smooth rock-textured hill, you can walk on it, and nothing crashes on approach | Whole-model replacement of a terrain cell is not accepted, or loses too much (the cell's other meshes are dropped by design) |

T needs you to travel to that cell, so run it last and only if the stage
220 trials went well. Its cell was picked as a worked example, not for
being near anything.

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
- If T works: the heightmap workflow is usable for reshaping the open world.
- New stage numbers remain a separate, unstarted question (M5b in the plan).
