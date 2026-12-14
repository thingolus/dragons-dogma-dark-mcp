# Monster creator

Created by **Thingolus**, MIT licensed. New in 0.13. Experimental.

The monster creator makes named variants of the game's creatures and places packs of them in the
open world. A monster is one shipped enemy record (its creature, equipment and behaviour) with its
size and strength changed.

## What it does and does not do

| | |
| --- | --- |
| Size (`scale`, 0.2 to 6) | Seen in game: goblins at 2.5 stood and fought at that size (MON1) |
| Experience paid | Seen in game: a kill paid the set 5,000 (MON1) |
| Strength (`hp`, `attack`, `defence`, `magic`, `magic_defence`, ratios of the creature's own values) | Written to the record's reviewed fields, in the form shipped records use (153 of 19,771 shipped enemy records set a health ratio, from 0.1 to 7; attack 0.2 to 3). Not confirmed in game: two trials at 30 and 50 times showed no clear effect (MON4, MON6). Stay within the shipped range |
| How far it senses (`sense`) | Written; not measured |
| Pack size and place | One to twelve in a ring on shipped ground, out at all hours unless `any_hour` is false |
| Which creatures | Seen working: the goblins of stage-wide set 25 (`em0101`, `em0100`). Creatures taken from a cell's own enemy set (a cyclops, wolves) did not appear in four trials (MON7 to MON9, MON11); the tool warns when the base is a cell's set |
| A creature under a new name | Unknown creature names place nothing (NEW1). `import_creature` puts the new creature, skeleton and motions included, in a shipped creature's place |
| A new model, new moves or a new shown name | Not with `create_monster`: the look, moves and name are the base creature's. `import_creature` (below) replaces a shipped creature's model, textures and motion files. The game's list of creature kinds is not extended |
| Packs on new land over empty cells | Not possible: the game sets enemies only over ground it shipped with. Scenery areas and shipped land work |

## In the editor page

`uv run python scripts/stage_viewer.py`, tab **Monsters**. List the creatures (of the whole world, or
of one cell), choose one, set size and strength, save it under a name. Then choose the monster,
pick the place on the map, set how many, give the build a name and press **build pack**. The
**Try** tab puts the saved build into the game and takes it out again. Seen in game this way (MON3).

## Through MCP

```
list_monster_bases()                      # creatures in the stage-wide sets
list_monster_bases(cell="50m61n")         # creatures in one cell's sets
create_monster(name="giant-goblin", source=25, record=0,
               scale=2.5, hp=3, attack=1.5, experience=5000)
spawn_monster(name="giant-goblin", at=[25300, 59347], count=3, save_as="GIANTS")
check_map_candidate(name="GIANTS")
apply_map_candidate(name="GIANTS")        # game closed; saves are backed up
restore_map_candidate()
```

`list_monster_bases` gives each record's set, record number, class and creature archive name
(`em####`). `create_monster` saves the definition under `private/monsters/`; `list_monsters` shows
them. `spawn_monster` copies the base set under a free group number in a private copy of the open
world's master archive, keeps only the chosen record, repeats it and writes the monster's values.
Pass an earlier result's archive as `base_archives` to put several packs, or a pack and an area
build, into one candidate.

The base set's story conditions come along with the copy and are reported: a monster made from a
set that appears only during a quest appears only then. Set 25 (goblins) is out from the start of
the game.

## Importing a new creature

A creature is one archive, `nativePC/rom/enemy/em####.arc`: its model (`.mod`), materials (`.mrl`),
textures (`.tex`), motion lists (`.lmt`), hit volumes (`.col`), lock-on points (`.lockon`), and
parameters, effects and sounds. The importer works on the first six.

The game places creatures by a fixed list of names, so a new creature takes the place of a shipped
one. Inside that place nearly everything can be new: the model with its own skeleton, the textures,
the motions, the hit volumes. One rule decides whether the game loads it: **the new skeleton must
keep every joint number of the creature it replaces**. Bones carry a joint number (the first byte of
each bone record in the model); the replaced creature's logic and files look joints up by number.

```
list_creature_slots()                     # every creature: bones, joint numbers, how often it is placed
list_creature_files(creature="em0100")
export_creature_files(creature="em0100", work="my-beast", images=true)
# put your files over the exported ones in private/creature-import/my-beast/
import_creature(creature="em0100", work="my-beast", save_as="BEAST")
```

`import_creature` takes every file in the work folder that differs from the shipped one. A `.png`
or `.dds` beside a texture replaces it at the same size. A file at a new path under `model/`,
`motion/`, `effect/` or `collision/` is added to the archive, so a material can name new textures.
Pick the slot with `list_creature_slots`: a creature the stages place once or twice costs the game
least, and its joint numbers are the ones your skeleton must contain.

| Question | Answer from trials (12 December 2026) |
|---|---|
| Can a creature be added under a new name? | No. A layout record naming `em0190`, with a copy of the goblin archive at that name, placed nothing (NEW1) |
| Do imported textures show? | Yes. Goblins with two body textures recoloured through the importer stood purple at the bridge (NEW2) |
| Can files be added to the archive? | Yes. Six extra textures in the goblin archive did no harm (NEW5) |
| Can the model have its own skeleton? | Yes, when it keeps the replaced creature's joint numbers. The cyclops model (66 bones; it has all 28 goblin joint numbers) in the goblin's place loads, is moved by the goblin's motions, fights, dies and pays experience (NEW6). The wolf model lacks six of the goblin's joint numbers and closed the game while the area loaded, with and without its motions (NEW3, NEW4). The importer refuses a model that lacks joint numbers |
| Can it have its own motions? | Yes. With the cyclops's motion lists in the goblin's lists it stands and strikes in its own poses and hurt the player. Slots the goblin fills and the new list leaves empty did not close the game (NEW7) |
| Its own hit volumes and lock-on points? | The cyclops's files in the goblin's place: the fight goes on, no crash (NEW8). Whether each volume sits where it should was not measured |
| A model made outside the game | Yes, on the replaced creature's bones. A generated robot of 1,169 vertices, weighted to the goblin's joints by `build_creature_model` and coloured by a generated picture, stood, walked, raised its arms to strike, took hits and died as the goblin (GEN1 to GEN3, GEN6). In a part group other than the body's it was not drawn (GEN5) |
| A model made outside the game on another creature's skeleton | Yes (14 December 2026). A generated colossus of 1,816 vertices, weighted to the cyclops's 66 bones by `build_creature_model(creature="em5000", ...)` and put in the goblin's place with the cyclops's material, textures and motion lists, walked, turned and struck in the cyclops's motions and was fought by the party (COL6). Made from the hobgoblin record (`em0101`) it stood in the bind pose, because that kind plays motion lists the import had not replaced (COL5). Before a fix to the tool no body was drawn while the enemy fought (COL1, COL4): see below |
| Motions made outside the game | Not tried. Every motion trial used a shipped creature's motion lists |

What stays the replaced creature's: which motion slot its logic plays when (so a new motion list
puts its own animations into those slot numbers), hit timing, parameters, sounds and the name the
game shows. The importer does not make model or motion files; they come from outside tools that
write the game's MOD and LMT formats, or from `build_creature_model` below.

### A model of your own on a shipped skeleton

`build_creature_model` writes the model file itself from plain geometry, so no outside tool for the
game's model format is needed. The new shape hangs on the shipped creature's bones, and the
shipped motions move it.

```
list_creature_bones(creature="em0100")            # joint numbers, parents, bind positions
# write private/creature-import/my-beast/model.json
build_creature_model(creature="em0100", work="my-beast")
import_creature(creature="em0100", work="my-beast", save_as="BEAST")
```

`model.json` holds the vertices and triangles:

```json
{"vertices": [{"position": [0, 100, 12], "normal": [0, 0, 1], "uv": [0.5, 0.5],
               "weights": [[2, 0.7], [3, 0.3]]}],
 "triangles": [[0, 1, 2]]}
```

Positions are in the bind pose `list_creature_bones` gives (y up, the creature faces +z, about a
centimetre a unit). Each vertex has one to four joint weights; a vertex follows its joints as they
move. Triangles run counter-clockwise seen from outside. Normals may be left out. A model takes up
to 65,535 vertices.

`build_creature_model(creature="em0100", work="tin-robot", example=true)` writes a ready example
first: a tin robot for the goblin's joints, with its colour picture for each goblin kind. It is the
model of the GEN trials.

Which shipped mesh the new one is copied from matters. The tool takes the largest skinned mesh of
the lowest part group and skips meshes under the entry word 0xe6c8: the goblin and the cyclops each
have a whole-body mesh under that word, and new geometry copied from the cyclops's was not drawn in game
while the enemy fought (COL1, COL4). With the cyclops's largest other body mesh as the template the
same geometry was drawn (COL5, COL6). What that word means to the game is not known from files.

A model for another creature's skeleton is built against that creature (`creature="em5000"`
for the cyclops) and then put into the replaced creature's work folder under the replaced
creature's model name, together with the other creature's material, texture and motion files, as
in the NEW6 and NEW7 trials. The picture replaces the texture the template's material reads (the
cyclops's `e5000_skin_BM`).

What the built model does not have: the shipped model's armour pieces, damage states and distance
versions (it is one mesh, drawn at every distance, on the body's material), and a shadow of its own
has not been looked at. The picture goes in as the creature's colour texture (`..._all_BM`); kinds
that share the archive have their own (the hobgoblin reads `e0101_all_BM`), and the shipped normal
and shine textures still lie over it. The creature's weapon stays the shipped one.

## Limits

- Only the reviewed writable fields of LOT version 16 are changed.
- The group's creature archives are loaded as for the base set.
- The number of free enemy groups is small (`inspect_stage_enemy_sets` reports them); each pack
  takes one.
- Tests are synthetic. The in-game observations are MON1 and MON3 in
  [MAP_EDITOR_TRIALS.md](MAP_EDITOR_TRIALS.md).
