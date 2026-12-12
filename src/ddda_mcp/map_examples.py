"""Example specs for the map editor: setups that were walked in the game.

Copyright (c) 2026 Thingolus. MIT.

The scripts print them (`scripts/new_land.py --example`, `scripts/scenery_area.py --example`), the
viewer fills its form from them and `map_editor_examples` returns them.
"""

# The setup walked in the game on 11 December 2026 (NC58): grass and rock land west of Gran Soren, a
# walk-in door beside the west gate leading onto it, a door leading back, and goblins at its border.
NEW_LAND = {
    "cell": "51m60n",
    "donor_cell": "50m46n",
    "materials": "auto",
    "slope": 0.35,
    "base_height": 38400.0,
    "hills": [{"x": 106000.0, "z": 16000.0, "height": 900.0, "radius": 2500.0}],
    "name": {"text": "The New Hills", "radius": 5000.0},
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [104000.0, 11500.0],
        "back": {"at": [104000.0, 13500.0], "to_stage": 100, "to_entry": 9},
    },
    "guards": [{"set": 25, "at": [104000.0, 9300.0], "any_hour": True}],
    "grass": True,  # tufts on the gentle ground (NC117)
    "forest": {"trees": 100},  # the donor cell's trees, scattered (NC125)
    # a round stone tower 300 m high with a ramp to its top (NC127); far_view shows it from afar (NC133)
    "towers": [
        {"at": [102500.0, 16500.0], "height": 30000.0, "stone": {"cell": "50m61n", "texture": "stone10"}}
    ],
    "far_view": True,
    # a cottage of the editor's own in front of the arrival, its door towards it (SCN6)
    "scenery": [{"example": "cottage", "at": [104350.0, 12600.0], "turn": 3.1416}],
}


# A continent in the bay east of Gran Soren (NC138, NC139; 12 December 2026): sixteen empty cells, a
# generated landmass with a mountain range (landform), a 600 m tower on its summit, a watchtower,
# grass and forest on the north-east peninsula (the only cells beside a shipped cell that can hold
# them), and far_view so that it stands across the water from Gran Soren's cliffs.
CONTINENT = {
    "cell": "51m56n",
    "cells_m": 4,
    "cells_n": 4,
    "donor_cell": "50m46n",
    "materials": "auto",
    "slope": 0.4,
    "base_height": 29000.0,  # about 1,000 under the sea, so the block's rim is sea floor
    "landform": {"kind": "continent", "seed": 2, "peak": 11000, "peaks": 11},
    "hills": [  # a peninsula in the north-east corner, to arrive on
        {"x": 94000.0, "z": 15500.0, "height": 2300.0, "radius": 9000.0},
        {"x": 88500.0, "z": 19000.0, "height": 900.0, "radius": 6000.0},
    ],
    "grass": True,
    "forest": {"trees": 110},
    "towers": [
        {
            "at": "summit",
            "height": 60000.0,
            "radius": 1100.0,
            "stone": {"cell": "50m61n", "texture": "stone10"},
        },
        {"at": [91500.0, 17500.0], "height": 5000.0, "stone": {"cell": "50m61n", "texture": "stone10"}},
    ],
    "far_view": True,
    "map": True,
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [91200.0, 15300.0],
        "angle": -0.5,
    },
}


# The setup walked in the game on 11 December 2026 (NC84): scenery cell 45m51n rebuilt at the height
# of the level walked ground east of it, so the party walks between the two; a door beside Gran
# Soren's west gate also leads onto it and one leads back; goblins on the hill, a forest copied from
# 50m46n, and the banner "Highmoor" on walking into the named circle.
SCENERY_AREA = {
    "cell": "45m51n",
    "base_height": "border",
    "materials": "auto",
    "hills": [{"x": 14000.0, "z": -46000.0, "height": 700.0, "radius": 2500.0}],
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [17500.0, -47000.0],
        "back": {"at": [16000.0, -44500.0], "to_stage": 100, "to_entry": 9},
    },
    "guards": [{"set": 25, "at": [14500.0, -45000.0], "any_hour": True}],
    "props": [{"cell": "45m51n", "donor": "50m46n"}],
    "name": {"text": "Highmoor", "at": [15500.0, -46500.0], "radius": 1500.0},
    "map": True,
}


# The island walked in the game on 11 December 2026 (NC87, NC90): two open-sea cells built a little
# above the water in the grass and rock of forest cell 50m46n, with that cell's objects on the
# first cell, goblins on the hill and a name. The arrival point is on the cell nearer the mainland;
# arriving on the outer cell did not finish loading.
ISLAND = {
    "cell": "60m53n",
    "cells_n": 2,
    "base_height": 30300.0,
    "ground_from": "50m46n",
    "hills": [
        {"x": 40000.0, "z": 105000.0, "height": 1500.0, "radius": 4500.0},
        {"x": 34500.0, "z": 105000.0, "height": 600.0, "radius": 2500.0},
        {"x": 46000.0, "z": 104000.0, "height": 500.0, "radius": 2500.0},
    ],
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [35500.0, 103000.0],
        "angle": 0.05,  # facing the tower
        "back": {"at": [36500.0, 102000.0], "to_stage": 100, "to_entry": 9},
    },
    "forest": {"like": "50m46n", "trees": 120},  # that cell's trees, scattered (NC119)
    # a round tower 300 m high with a ramp winding up to its top (NC118); far_view shows it from afar (NC120)
    # in the stone blocks of 50m61n's paving (NC123, NC124); without "stone" it is the island's rock
    "towers": [
        {"at": [35000.0, 106500.0], "height": 30000.0, "stone": {"cell": "50m61n", "texture": "stone10"}}
    ],
    # an enemy set at the tower's middle stands on its top (NC129)
    "guards": [{"set": 25, "at": [35000.0, 106500.0], "any_hour": True}],
    "name": {"text": "Brine Rock", "at": [38000.0, 104000.0], "radius": 2000.0},
    # a cottage of the editor's own, its door towards the arrival (SCN5)
    "scenery": [{"example": "cottage", "at": [35850.0, 104100.0], "turn": 3.1416}],
    "map": True,
    "far_view": True,  # the island's shape is then seen from beyond three cells (NC109)
    "grass": {"min_height": 30120.0},  # grass tufts above the beach (NC114); the outer cell stays bare
}


# The highland walked in the game on 12 December 2026 (HL1): the largest block of scenery cells,
# eight mountain cells at the world's western edge, rebuilt as a generated land with a tower on its
# summit. On a scenery area the goblins stand on the land itself and the place name shows. Grass
# and forest grow on the four eastern cells, which lie beside shipped cells with detail archives.
HIGHLAND = {
    "cell": "47m35n",
    "cells_m": 4,
    "cells_n": 2,
    "base_height": 62000.0,
    "materials": "auto",
    "slope": 0.45,
    "landform": {"kind": "continent", "seed": 7, "shore": 1500.0, "peak": 9000.0, "peaks": 5},
    "grass": {"like": "50m46n"},
    "forest": {"like": "50m46n", "trees": 90},
    "towers": [
        {
            "at": "summit",
            "height": 30000.0,
            "radius": 1000.0,
            "stone": {"cell": "50m61n", "texture": "stone10"},
        }
    ],
    "guards": [{"set": 25, "at": [-134000.0, -6000.0], "any_hour": True}],
    "name": {"text": "The Westmarch", "at": [-135000.0, -5000.0], "radius": 6000.0},
    "map": True,
    "far_view": True,
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [-132500.0, -5000.0],
        "angle": -1.5,
    },
}

EXAMPLES = {
    "land": {
        "kind": "new_land",
        "about": "One cell of new land west of Gran Soren's bay: hills, grass, forest, a 300 m stone tower.",
        "spec": NEW_LAND,
    },
    "continent": {
        "kind": "new_land",
        "about": "Sixteen cells in the bay east of Gran Soren: generated landmass with a mountain range and a 600 m tower.",
        "spec": CONTINENT,
    },
    "highmoor": {
        "kind": "scenery_area",
        "about": "Scenery cell 45m51n joined to the walked ground beside it, with goblins, a forest and a place name.",
        "spec": SCENERY_AREA,
    },
    "highland": {
        "kind": "scenery_area",
        "about": "Eight mountain scenery cells in the far west as a generated highland: forest, goblins on it, a place name, a 300 m tower on the summit.",
        "spec": HIGHLAND,
    },
    "island": {
        "kind": "scenery_area",
        "about": "An island on two open-sea scenery cells with a tower and goblins on its top.",
        "spec": ISLAND,
    },
}
