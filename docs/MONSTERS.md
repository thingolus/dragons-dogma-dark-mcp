# Monster creator

Created by **Thingolus**, MIT licensed. On `main`, after 0.12.0. Experimental.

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
| A creature beside the shipped ones | Not possible from asset files: unknown creature names place nothing (NEW1). `import_creature` replaces a shipped creature instead |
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

## Importing a monster made outside the game

A creature is one archive, `nativePC/rom/enemy/em####.arc`: its model (`.mod`), materials (`.mrl`),
textures (`.tex`), motion lists (`.lmt`), and collision, parameters, effects and sounds. The importer
works on the first four.

```
list_creature_files(creature="em0100")
export_creature_files(creature="em0100", work="my-beast", images=true)
# edit or replace the files under private/creature-import/my-beast/ in outside tools
import_creature(creature="em0100", work="my-beast", save_as="BEAST")
spawn_monster(name="giant-goblin", at=[25300, 59347], count=3,
              base_archives=[...], save_as="BEAST2")   # optional: a pack to look at
```

`import_creature` takes every file in the work folder that differs from the shipped one. A `.png`
or `.dds` beside a texture replaces it at the same size. A file at a new path under `model/`,
`motion/` or `effect/` is added to the archive, so a material can name new textures.

| Question | Answer from trials (12 December 2026) |
|---|---|
| Can a creature be added beside the shipped ones? | No. A layout record naming `em0190`, with a copy of the goblin archive at that name, placed nothing (NEW1). The game places creatures by a fixed list of names, so an import takes a shipped creature's place wherever that creature appears |
| Do imported textures show? | Yes. Goblins with two body textures recoloured through the importer stood purple at the bridge (NEW2) |
| Can files be added to the archive? | Yes. Six extra textures added to the goblin archive changed nothing and did no harm (NEW5) |
| Can the model have its own skeleton? | No. The wolf's model (32 bones) in the goblin's place (28 bones) closed the game while the area loaded, with the wolf's motion lists (NEW3) and without them (NEW4). The importer refuses a model whose bone count differs |
| A new model on the shipped skeleton, or changed motion lists | Not tried: no such files were at hand. The importer checks their format and warns when a motion list leaves empty a slot the shipped list fills |

What stays the shipped creature's: which motion plays when, hit timing, collision, sounds and the
name the game shows. The importer does not make model or motion files; they come from outside tools
that write the game's MOD and LMT formats.

## Limits

- Only the reviewed writable fields of LOT version 16 are changed.
- The group's creature archives are loaded as for the base set.
- The number of free enemy groups is small (`inspect_stage_enemy_sets` reports them); each pack
  takes one.
- Tests are synthetic. The in-game observations are MON1 and MON3 in
  [MAP_EDITOR_TRIALS.md](MAP_EDITOR_TRIALS.md).
