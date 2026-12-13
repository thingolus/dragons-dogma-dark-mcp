"""Local stage viewer with a placement move queue, terrain brushes and new ground (map editor M3/M9).

Serves a single-page top-down map of a stage's LOT placements with the st100
grid, minimap underlay and geometry/collision/navmesh overlays. Binds
127.0.0.1 only and reads the game read-only. Queued moves and terrain
brushes can be built into private repacked archives through the project's
validated editors; the viewer never writes to the game directory and never
deploys.

Run: .venv/Scripts/python.exe scripts/stage_viewer.py [--port 8787]
"""

import argparse
import json
import math
import re
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ddda_mcp.artifacts import Artifacts  # noqa: E402
from ddda_mcp.assets import Assets  # noqa: E402
from ddda_mcp.common import ToolFailure  # noqa: E402
from ddda_mcp.config import Config  # noqa: E402
from ddda_mcp.game_parameters import GameParameters  # noqa: E402
from ddda_mcp.new_cells import layout_entries, new_land, world_cells  # noqa: E402
from ddda_mcp.new_place import (  # noqa: E402
    candidate_record_path,
    ground_options,
    region_heights,
    replace_stage_ground,
    replace_world_region,
    save_candidate_record,
)
from ddda_mcp.preview import candidate_points, stage_triangles  # noqa: E402
from ddda_mcp.scenery_area import scenery_area  # noqa: E402
from ddda_mcp.stage_edit import build_move_candidate  # noqa: E402
from ddda_mcp.stage_scene import (  # noqa: E402
    build_scene,
    ground_heights,
    minimap_tile,
    scene_summary,
    stage_collision,
    stage_geometry,
    stage_navigation,
)
from ddda_mcp.stages import classify  # noqa: E402
from ddda_mcp.terrain import save_sculpt_record, sculpt_record_path, sculpt_report  # noqa: E402
from ddda_mcp.textures import png  # noqa: E402

CONFIG = Config.load(ROOT)
LOCK = threading.Lock()
SCENES: dict[int, dict] = {}
TILES: dict[tuple, bytes] = {}
GROUND: dict = {}
RECORDS = ROOT / "private" / "native-trial"
TOKEN = secrets.token_hex(16)

PAGE = """<!doctype html>
<meta charset="utf-8">
<title>DDDA map editor</title>
<style>
 :root { --bg:#14161a; --panel:#1c1f26; --card:#232730; --line:#30343d; --text:#d8dce2; --dim:#8a93a3;
         --accent:#7ee787; --blue:#7ee0ff; --warn:#ff9f1c; --bad:#ff6b6b; }
 * { box-sizing:border-box; }
 body { margin:0; font:13px/1.45 system-ui, sans-serif; background:var(--bg); color:var(--text); display:flex; height:100vh; }
 #side { width:400px; min-width:400px; display:flex; flex-direction:column; background:var(--panel); border-right:1px solid var(--line); }
 #head { padding:10px 12px 8px; border-bottom:1px solid var(--line); }
 #head h1 { margin:0 0 6px; font-size:15px; font-weight:600; }
 #head .row { margin:0; }
 #tabs { display:flex; border-bottom:1px solid var(--line); }
 #tabs button { flex:1; background:none; border:0; border-bottom:2px solid transparent; color:var(--dim); padding:8px 2px;
   font:inherit; cursor:pointer; border-radius:0; }
 #tabs button:hover { color:var(--text); background:#20242c; }
 #tabs button.on { color:var(--accent); border-bottom-color:var(--accent); }
 #panels { flex:1; overflow-y:auto; padding:10px 12px 30px; }
 #wrap { flex:1; position:relative; overflow:hidden; }
 canvas { position:absolute; inset:0; width:100%; height:100%; cursor:grab; }
 canvas.tool { cursor:crosshair; }
 .card { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:8px 10px; margin-bottom:10px; }
 details.card > summary { cursor:pointer; font-weight:600; margin:-2px 0; list-style:none; display:flex; align-items:center; gap:6px; }
 details.card > summary::before { content:'▸'; color:var(--dim); width:10px; }
 details.card[open] > summary::before { content:'▾'; }
 details.card[open] > summary { margin-bottom:6px; }
 .card h3, h3 { margin:0 0 6px; font-size:13px; font-weight:600; }
 .step { display:inline-block; min-width:18px; height:18px; line-height:18px; text-align:center; border-radius:9px;
   background:#2f3b33; color:var(--accent); font-size:11px; }
 .row { display:flex; flex-wrap:wrap; align-items:center; gap:4px 6px; margin:4px 0; }
 .row > label { display:inline-flex; align-items:center; gap:4px; }
 label { cursor:pointer; }
 .k, .hint { color:var(--dim); }
 .hint { font-size:12px; margin:3px 0; }
 input, select, button { font:inherit; color:var(--text); background:#15181d; border:1px solid #3a404b; border-radius:5px; padding:2px 5px; }
 input[type=checkbox] { accent-color:var(--accent); }
 input:focus, select:focus { outline:1px solid var(--accent); border-color:var(--accent); }
 select { max-width:100%; }
 button { cursor:pointer; background:#2a2f39; padding:3px 9px; }
 button:hover { background:#353b47; }
 button:disabled, button.primary:disabled { opacity:.45; cursor:default; background:#2a2f39; border-color:#3a404b; }
 button.primary { background:#238636; border-color:#2ea043; color:#fff; font-weight:600; padding:5px 12px; }
 button.primary:hover { background:#2ea043; }
 button.pick { padding:2px 7px; color:var(--blue); border-color:#2d5563; }
 button.pick.on { background:#0f4a5c; color:#fff; border-color:var(--blue); }
 .result { margin-top:6px; color:var(--dim); font-size:12px; word-break:break-word; }
 .result:not(:empty) { background:#181b20; border:1px solid var(--line); border-radius:6px; padding:6px 8px; color:var(--text); }
 .result.err:not(:empty) { border-color:var(--bad); color:var(--bad); }
 .result b { color:var(--accent); }
 .result a { color:var(--blue); }
 #detail div { padding:1px 0; }
 .legend { display:grid; grid-template-columns:1fr 1fr; gap:2px 10px; }
 .legend span { display:inline-block; width:10px; height:10px; border-radius:5px; margin-right:5px; }
 #status { color:var(--dim); font-size:12px; margin-top:4px; }
 .hud { position:absolute; background:rgba(20,22,26,.88); border:1px solid var(--line); border-radius:6px; padding:4px 9px;
   font-size:12px; pointer-events:none; }
 #coords { left:10px; bottom:10px; font-variant-numeric:tabular-nums; }
 #helpline { right:10px; bottom:10px; color:var(--dim); }
 #toolchip { left:50%; top:10px; transform:translateX(-50%); color:#fff; background:#0f4a5c; border-color:var(--blue);
   pointer-events:auto; display:none; }
 #toolchip button { margin-left:8px; padding:0 6px; }
 #busy { right:10px; top:10px; color:#fff; background:#5a3d0a; border-color:var(--warn); display:none; }
 #busy::before { content:''; display:inline-block; width:9px; height:9px; margin-right:7px; border:2px solid var(--warn);
   border-top-color:transparent; border-radius:50%; animation:spin .8s linear infinite; vertical-align:-1px; }
 @keyframes spin { to { transform:rotate(360deg); } }
 #mapbuttons { position:absolute; left:10px; top:10px; display:flex; gap:6px; }
 .tabhide { display:none !important; }
 @media (max-width: 820px) { body { flex-direction:column; } #side { width:100%; min-width:0; height:58vh; border-right:0; border-bottom:1px solid var(--line); } #helpline { display:none; } }
 pre { font-size:8px; line-height:8px; overflow-x:auto; }
</style>
<div id="side">
 <div id="head">
  <h1>DDDA map editor</h1>
  <div class="row"><select id="stage" title="The stage shown on the map. Stage 100 is the open world."></select>
   <a id="open3d" href="/3d" target="_blank" style="color:var(--blue)">3D preview</a></div>
  <div id="status">loading…</div>
 </div>
 <div id="tabs">
  <button data-tab="explore" class="on" title="Look around: layers, what is placed where">Explore</button>
  <button data-tab="objects" title="Move or copy placed enemies, NPCs and objects">Objects</button>
  <button data-tab="sculpt" title="Raise, lower or level existing ground with brushes">Sculpt</button>
  <button data-tab="ground" title="Lay new ground inside a stage, or rebuild open-world cells">Ground</button>
  <button data-tab="land" title="New land on empty cells, or a new area on scenery cells">New land</button>
  <button data-tab="monsters" title="Make a sized, strengthened variant of a creature and place a pack of it">Monsters</button>
  <button data-tab="trials" title="Saved candidates: check them, put one into the game, take it out again">Try</button>
 </div>
 <div id="panels">

 <div class="card" data-tabs="explore">
  <h3>Layers</h3>
  <div class="row">
   <label><input type="checkbox" id="dots" checked> placements</label>
   <label><input type="checkbox" id="tiles" checked> minimap</label>
   <label><input type="checkbox" id="starts" checked> start positions</label>
   <label title="Orange boxes: walk-in door areas, teleports included. A dashed line runs to the entry point a door leads to when that is in this stage"><input type="checkbox" id="doors" checked> doors and teleports</label>
   <label><input type="checkbox" id="areas" checked> place names</label>
  </div>
  <div class="row">
   <label><input type="checkbox" id="geom"> geometry</label>
   <label><input type="checkbox" id="coll"> collision</label>
   <label><input type="checkbox" id="nav"> navmesh</label>
   <label title="Orange dashes: empty cells beside land, for new land. Blue dots: scenery cells, for a scenery area"><input type="checkbox" id="lshow" checked> buildable cells</label>
  </div>
 </div>
 <div class="card" data-tabs="explore">
  <h3>Legend</h3>
  <div class="legend">
   <div><span style="background:#e5484d"></span>enemy</div>
   <div><span style="background:#46a758"></span>npc</div>
   <div><span style="background:#4f8cff"></span>placeable</div>
   <div><span style="background:#f5d90a"></span>light</div>
   <div><span style="background:#8a93a3"></span>target-only</div>
   <div><span style="background:#fff;border-radius:0;transform:rotate(45deg)"></span>start position</div>
  </div>
  <div class="hint">Drag the map to pan, wheel to zoom, click a dot to inspect it. Positions are the values in the files;
   which sets the game loads at run time is not verified.</div>
 </div>

 <div class="card" data-tabs="explore objects">
  <h3>Selection</h3>
  <div id="detail">click a placement</div>
  <div id="mover" style="display:none">
   <div class="row">x <input id="mx" size="9"> y <input id="my" size="9"> z <input id="mz" size="9"></div>
   <div class="row"><button id="queue">queue this move</button> <button id="copyat">copy to next map click</button></div>
   <div class="row"><label><input type="checkbox" id="dragmode"> drag the selected placement on the map (x/z)</label></div>
  </div>
 </div>
 <div class="card" data-tabs="objects">
  <h3>Queued moves and copies: <span id="qcount">0</span></h3>
  <div class="hint">Select a dot, change its position or drag it, then build. The result is a private candidate; nothing is deployed.</div>
  <div class="row"><button id="build" class="primary">build candidate</button> <button id="clear">clear</button></div>
  <div id="result" class="result"></div>
 </div>

 <div class="card" data-tabs="sculpt">
  <h3>Terrain brushes: <span id="bcount">0</span></h3>
  <div class="hint">Click the map to drop a brush. Each brush raises, lowers or levels the existing ground inside its circle.</div>
  <div class="row"><label><input type="checkbox" id="brushmode"> map clicks add a brush</label></div>
  <div class="row"><select id="bkind"><option value="height">raise / lower by</option>
   <option value="level">level to height</option></select> <input id="bh" size="7" value="200"></div>
  <div class="row">radius <input id="br" size="7" value="1500"> flat top radius <input id="bi" size="7" value="0"></div>
  <div class="row">only ground between y <input id="bmin" size="6" placeholder="any"> and <input id="bmax" size="6" placeholder="any"></div>
  <div id="ground" class="hint"></div>
  <div id="brushes"></div>
  <div class="row">save as <input id="bname" size="10" placeholder="optional name"></div>
  <div class="row"><button id="sculpt" class="primary">build sculpt candidate</button> <button id="bclear">clear</button></div>
  <div id="sresult" class="result"></div>
 </div>

 <div class="card" data-tabs="ground">
  <h3><span class="step">1</span> Stage parts</h3>
  <div class="row"><button id="gload">load stage parts</button> <input id="gcell" size="8" placeholder="cell (st100)" title="The open world needs a cell, for example 49m47n"></div>
  <div id="gparts" class="hint"></div>
  <div class="row">model <select id="gmodel"></select></div>
  <div class="row">material from mesh <select id="gtemplate"></select></div>
  <div class="k">remove meshes</div><div id="gremove"></div>
  <div class="k">add to collision</div><div id="gcoll"></div>
 </div>
 <div class="card" data-tabs="ground" id="areacard">
  <h3><span class="step">2</span> Area</h3>
  <div class="row"><button class="pick" data-tool="area">drag the area on the map</button></div>
  <div class="row">grid <select id="gside"><option>17</option><option selected>33</option><option>65</option></select>
   base height <input id="gbase" size="7" value="0"></div>
  <div class="row">texture repeats <input id="guv" size="6" placeholder="auto"> blend into old ground over <input id="gblend" size="6" placeholder="0"></div>
 </div>

 <div class="card" data-tabs="ground land" id="hillcard">
  <h3>Hills</h3>
  <div class="row"><button class="pick" data-tool="hill">add hills by clicking the map</button>
   height <input id="ghh" size="6" value="200" title="Negative digs a hollow"> radius <input id="ghr" size="6" value="500"></div>
  <div id="ghills"></div>
  <div class="row"><button id="hclear">remove all hills</button></div>
 </div>

 <div class="card" data-tabs="ground">
  <h3><span class="step">3</span> Build new ground</h3>
  <div class="row"><label><input type="checkbox" id="gcut" checked> cut the old floor inside the area</label></div>
  <div class="row"><label><input type="checkbox" id="gtouch"> also floor triangles that only reach into it (large floors)</label></div>
  <div class="row"><label><input type="checkbox" id="gnav"> regenerate navmesh</label> wall inset <input id="ginset" size="4" value="30"></div>
  <div class="row"><label><input type="checkbox" id="greseat" checked> move placements onto the new ground</label></div>
  <div class="row"><label><input type="checkbox" id="gsnap" checked> move start positions onto it</label></div>
  <div class="row"><label><input type="checkbox" id="gdrape" checked> open world: move AI waypoints onto it</label></div>
  <div class="row"><label><input type="checkbox" id="gmap" checked> draw it on the map screen (stages with a measured map)</label></div>
  <div class="row">save as <input id="gname" size="10" placeholder="optional name"></div>
  <div class="row"><button id="gbuild" class="primary">build new ground</button> <button id="gclear">clear</button></div>
  <div id="gresult" class="result"></div>
 </div>
 <details class="card" data-tabs="ground">
  <summary>Rebuild a block of open-world cells</summary>
  <div class="hint">Stage 100. Starts from the current ground and adds the hills above; at most 4 by 4 cells.</div>
  <div class="row">cells m <input id="rm0" size="3"> to <input id="rm1" size="3"> n <input id="rn0" size="3"> to <input id="rn1" size="3"></div>
  <div class="row">blend into old ground over <input id="rblend" size="6" value="1500"> save as <input id="rname" size="9" placeholder="optional"></div>
  <div class="row"><button id="rbuild" class="primary">build region</button></div>
  <div id="rresult" class="result"></div>
 </details>

 <div class="card" data-tabs="land">
  <h3>Start from an example</h3>
  <div class="row"><button id="exland" title="One cell of grass and rock hills west of Gran Soren, with forest, tower and doors">hills (1 cell)</button>
   <button id="excontinent" title="Sixteen cells in the bay east of Gran Soren: generated landmass, mountain range, 600 m tower">continent (16 cells)</button>
   <button id="exisland" title="A scenery area: an island on two open-sea cells">island (scenery)</button>
   <button id="exhighland" title="A scenery area: eight mountain cells in the far west as a generated highland with forest, goblins, a name and a tower">highland (scenery, 8 cells)</button>
   <button id="exreset">clear form</button></div>
  <div class="hint">Each fills the form below with a setup that was walked in the game. <b>New land</b> goes on empty cells
   (orange dashes on the map); a <b>scenery area</b> rebuilds shipped cells nothing walks on (blue dots), where enemies and place names also work.</div>
 </div>
 <details class="card" data-tabs="land" open>
  <summary><span class="step">1</span> Where</summary>
  <div class="row">first cell <input id="lcell" size="7" placeholder="48m48n"> <button class="pick" data-tool="newcell">pick on map</button>
   <button id="lcells" title="List the empty cells beside land and the scenery cells">list cells</button></div>
  <div class="row">block <input id="lcm" size="2" value="1" title="Cells southwards (m)"> south by <input id="lcn" size="2" value="1" title="Cells eastwards (n)"> east <span class="k">(at most 4 by 4; 1 cell = 100 m)</span></div>
 </details>
 <details class="card" data-tabs="land" open id="shapecard">
  <summary><span class="step">2</span> Height and shape</summary>
  <div class="row">height <input id="lbase" size="7" placeholder="auto" title="Empty: the median of the ground around. For an island or continent give a height about 1,000 under the sea (29,000 near Gran Soren). Scenery areas also take the word border"> fit to the land around over <input id="lblend" size="6" value="3000"></div>
  <div class="row">shape copied from <input id="lshape" size="7" placeholder="flat" title="A cell with land whose shape the new ground copies; good with its objects"></div>
  <div class="row"><label title="Generates the hills of a landmass with bays, a mountain range and foothills over the whole block (new land only)"><input type="checkbox" id="lfon"> generate a continent</label>
   seed <input id="lfseed" size="4" value="1" title="Another seed, another land"> <button id="lfdice" title="Try another seed">🎲</button></div>
  <div class="row">summit <input id="lfpeak" size="6" value="10000" title="The highest mountain above the base height"> mountains <input id="lfpeaks" size="3" value="9">
   roughness <input id="lfrough" size="4" value="0.5" title="0 to 1: how many small hills and hollows"></div>
  <div class="row"><button id="lpreview">preview the shape on the map</button> sea at <input id="lsea" size="6" value="30013" title="Only for the preview: ground below this height is drawn as water"></div>
  <div id="lpreviewinfo" class="hint">Hills from the Hills card are added on top.</div>
 </details>
 <details class="card" data-tabs="land" open>
  <summary><span class="step">3</span> Surface</summary>
  <div class="row">material from <input id="ldonor" size="7" placeholder="auto" title="A cell with land whose ground material (and trees, by default) the new land takes. Scenery areas: that cell's grass and rock instead of the area's own"></div>
  <div class="row"><label><input type="checkbox" id="lmat" checked> grass and rock</label> rock above slope <input id="lrock" size="4" value="0.6"></div>
  <div class="row"><label title="Without grass and rock: use the donor cell's ground material instead of the neighbouring cell's"><input type="checkbox" id="lgdonor"> one material: the donor's</label>
   texture repeats <input id="luv" size="4" value="8"></div>
  <div class="row"><label title="Grass tufts on the gentle ground; needs a shipped cell beside the new cell that has a grass file"><input type="checkbox" id="lgrass"> grass tufts</label> above height <input id="lgrassmin" size="6" placeholder="any"></div>
  <div class="row" title="Scatters the trees of a shipped cell; needs a shipped cell beside the new cell that holds objects">forest like <input id="lforest" size="7" placeholder="none"> trees a cell <input id="ltrees" size="4" value="120"></div>
  <div class="row"><label><input type="checkbox" id="lamb" checked> ambient sound and effects</label></div>
 </details>
 <details class="card" data-tabs="land">
  <summary><span class="step">4</span> Tower</summary>
  <div class="hint">A round tower with a ramp winding up to its top; the ground is levelled under it.</div>
  <div class="row">at x <input id="ltx" size="7" placeholder="none"> z <input id="ltz" size="7"> <button class="pick" data-tool="tower">pick on map</button></div>
  <div class="row"><label title="With a generated continent: on its highest point"><input type="checkbox" id="ltsummit"> on the continent's summit</label></div>
  <div class="row">height <input id="lth" size="6" value="30000" title="30,000 is 300 m; at most 60,000"> radius <input id="ltr" size="5" value="900"></div>
  <div class="row">stone of <input id="ltscell" size="7" placeholder="rock" title="A shipped cell whose terrain has the wanted material"> <input id="ltstex" size="8" placeholder="texture" title="A word of the texture name that material binds">
   <button id="ltstone" title="The square paving of 50m61n, which reads as masonry">stone blocks</button></div>
  <div id="lmoretowers" class="hint"></div>
 </details>
 <details class="card" data-tabs="land">
  <summary><span class="step">5</span> Scenery of your own</summary>
  <div class="hint">A model of your own, drawn and solid like the ground, which is levelled under it. Leave the model empty for the built-in cottage; other models and pictures are files in private/scenery/.</div>
  <div class="row">at x <input id="lsx" size="7" placeholder="none"> z <input id="lsz" size="7"> <button class="pick" data-tool="scenery">pick on map</button></div>
  <div class="row">turn <input id="lsturn" size="5" value="0" title="Radians, anticlockwise seen from above; the cottage's door faces south at 0"> scale <input id="lsscale" size="4" value="1"></div>
  <div class="row">model <input id="lsmodel" size="12" placeholder="cottage" title="A .json, .gltf or .glb file in private/scenery/, or a built-in model: cottage, archway, bridge, stairs, wall, fence, watchtower, ruin, dock"> picture <input id="lspic" size="10" placeholder="none" title="A .png file in private/scenery/, sides powers of two"></div>
  <div id="lmorescenery" class="hint"></div>
 </details>
 <details class="card" data-tabs="land">
  <summary><span class="step">6</span> Way in and back</summary>
  <div class="hint">A box the player walks into (in any stage) takes the party to the arrival spot. No door model is added.</div>
  <div class="row" title="Switch the map to the stage the door is in, then pick">door in stage <input id="ldstage" size="3" value="100"> size <input id="ldsize" size="4" value="600"> <button class="pick" data-tool="door">pick on map</button></div>
  <div class="row">x <input id="ldx" size="7" placeholder="none"> y <input id="ldy" size="6" title="The floor under the door"> z <input id="ldz" size="7"> <button id="ldgate" title="Just outside Gran Soren's west gate">west gate</button></div>
  <div class="row">arrive at x <input id="lax" size="7" placeholder="centre"> z <input id="laz" size="7"> <button class="pick" data-tool="arrive">pick on map</button></div>
  <div class="row">facing <input id="laang" size="5" placeholder="0" title="Radians; 0 faces south (+z), 1.57 east"> <span class="k">(arrive on a cell next to shipped land)</span></div>
  <div class="row" title="A second box, on the new land, leading to an existing entry point of a stage">way back at x <input id="lbx" size="7" placeholder="none"> z <input id="lbz" size="7"> <button class="pick" data-tool="back">pick on map</button></div>
  <div class="row">to stage <input id="lbstage" size="3" value="100"> entry <input id="lbentry" size="3" value="9"></div>
 </details>
 <details class="card" data-tabs="land">
  <summary><span class="step">7</span> Enemies, objects, names</summary>
  <div class="row" title="A copy of an enemy set. On new land it must stand on shipped ground beside it; on a scenery area it stands on the area itself">enemy set <input id="lgset" size="3" placeholder="none" title="25 is goblins"> of cell <input id="lgcell" size="7" placeholder="stage-wide" title="Leave empty for a stage-wide set; or a cell and one of its set numbers"></div>
  <div class="row">at x <input id="lgx" size="7"> z <input id="lgz" size="7"> <button class="pick" data-tool="guard">pick on map</button> <label><input type="checkbox" id="lghour" checked> any hour</label></div>
  <div class="row" title="Trees, rocks, buildings and lights of that cell, moved onto the new ground; 50m46n and 63m53n have many">objects from <input id="lprop" size="7" placeholder="none"> onto <input id="lpropto" size="7" placeholder="first cell"></div>
  <div class="row">call it <input id="lplace" size="16" placeholder="optional place name" title="Shows as a banner on scenery areas; not on new land"></div>
  <div class="row"><label><input type="checkbox" id="lmap"> draw on the world map</label> <label title="A coarse copy of the ground, and a column per tower, in the models drawn from far away"><input type="checkbox" id="lfar"> seen from afar</label></div>
 </details>
 <details class="card" data-tabs="land">
  <summary>Advanced: layouts and waypoints (new land)</summary>
  <div class="hint">In the game so far, enemies copied onto new land do not appear. Its minimap shows only on the 17 empty cells the game ships a minimap tile for.</div>
  <div class="row">enemies from <input id="llot" size="7" placeholder="none"> onto <input id="llotto" size="7" placeholder="first cell"> <button id="llist">list groups</button></div>
  <div id="lgroups" class="hint"></div>
  <div class="row"><label><input type="checkbox" id="lkeep"> keep their set numbers</label></div>
  <div class="row"><label><input type="checkbox" id="lway"> waypoints</label> every <input id="lsp" size="4" value="540"> max slope <input id="lslope" size="3" value="1"></div>
  <div class="row"><label><input type="checkbox" id="lmini" checked> minimap</label> walkable up to slope <input id="lwalk" size="4" value="0.45"></div>
  <div class="row"><label><input type="checkbox" id="llink" checked> join to the tiles around</label> <label><input type="checkbox" id="lbridge"> also across old ground</label> within <input id="lbd" size="5" value="6000"></div>
 </details>
 <div class="card" data-tabs="land">
  <h3><span class="step">8</span> Build</h3>
  <div class="row">save as <input id="lname" size="12" placeholder="candidate name" title="Saves the result as private/native-trial/candidate_NAME.json for scripts/stage_profile.py"></div>
  <div class="row"><button id="lbuild" class="primary" title="For empty cells (orange dashes)">build new land</button>
   <button id="sbuild" class="primary" title="For shipped scenery cells (blue dots), at most eight">build scenery area</button></div>
  <div class="hint">Builds a private candidate and checks it offline; nothing is deployed. A continent takes about 90 seconds.</div>
  <div id="lresult" class="result"></div>
 </div>

 <div class="card" data-tabs="monsters">
  <h3>1 · Make a monster</h3>
  <div class="hint">A monster is one of the game's creatures made larger or smaller and stronger or weaker. Its look, moves and
   shown name stay the creature's own. Pick a creature, set what changes, save it under a name.</div>
  <div class="row" title="Leave empty for the sets that belong to the whole open world, or name a cell such as 50m61n for that cell's creatures">creatures of cell <input id="mcell" size="7" placeholder="whole world"> <button id="mbload">list creatures</button></div>
  <div class="row">creature <select id="mbase" style="max-width:230px"></select></div>
  <div class="row">name <input id="mname" size="14" placeholder="giant-goblin"> size <input id="mscale" size="4" value="2"></div>
  <div class="row" title="Ratios of the creature's own values; empty leaves a value alone">health <input id="mhp" size="3" placeholder="1"> attack <input id="matk" size="3" placeholder="1"> defence <input id="mdef" size="3" placeholder="1"></div>
  <div class="row" title="Ratios of the creature's own values; empty leaves a value alone">magic <input id="mmag" size="3" placeholder="1"> magic defence <input id="mmdef" size="3" placeholder="1"> senses <input id="msense" size="3" placeholder="1"></div>
  <div class="row">experience paid <input id="mexp" size="6" placeholder="as is"></div>
  <div class="row"><button id="msave" class="primary">save monster</button></div>
  <div id="mresult" class="result"></div>
 </div>
 <div class="card" data-tabs="monsters">
  <h3>2 · Place a pack</h3>
  <div class="hint">A pack stands in a ring on ground the game shipped with (not on new land over empty cells). The result is
   saved as a candidate; the Try tab puts it into the game.</div>
  <div class="row">monster <select id="mpick" style="max-width:200px"></select> <button id="mrefresh">refresh</button></div>
  <div class="row">at x <input id="mx" size="7"> z <input id="mz" size="7"> <button class="pick" data-tool="monster">pick on map</button></div>
  <div class="row">how many <input id="mcount" size="2" value="3"> apart <input id="mspace" size="4" value="300"> <label><input type="checkbox" id="mhour" checked> any hour</label></div>
  <div class="row">save as <input id="mkey" size="10" placeholder="GIANTS"> <button id="mspawn" class="primary">build pack</button></div>
  <div id="presult" class="result"></div>
 </div>
 <div class="card" data-tabs="trials">
  <h3>Try a candidate in the game</h3>
  <div class="hint">Every build saved under a name is listed here, newest first. <b>Put into the game</b> checks the candidate,
   backs up the save and replaces the game's files through a journaled profile; close the game first. Play, close the game,
   then press <b>take out again</b>: the original files come back, and the save too if it changed.</div>
  <div id="tstatus" class="result"></div>
  <div class="row"><button id="trestore" class="primary">take out again</button> <button id="trefresh">refresh</button></div>
 </div>
 <div class="card" data-tabs="trials">
  <h3>Saved candidates</h3>
  <div class="row"><input id="tquery" size="14" placeholder="filter by name"> <span id="ttotal" class="k"></span></div>
  <div id="tlist"></div>
  <div class="row"><button id="tmore" style="display:none">show more</button></div>
  <div id="tresult" class="result"></div>
 </div>
 <select id="gmode" style="display:none"><option value="off">off</option><option value="area">area</option><option value="hill">hill</option>
  <option value="newcell">newcell</option><option value="door">door</option><option value="arrive">arrive</option>
  <option value="back">back</option><option value="guard">guard</option><option value="tower">tower</option><option value="monster">monster</option></select>
 </div>
</div>
<div id="wrap"><canvas id="c"></canvas>
 <div id="mapbuttons"><button id="fitbtn" title="Show the whole stage (F)">fit</button><button id="helpbtn" title="How to use the editor">?</button></div>
 <div id="toolchip" class="hud"><span id="toolname"></span><button id="toolstop" title="Esc">done</button></div>
 <div id="busy" class="hud">working…</div>
 <div id="coords" class="hud">move the mouse over the map</div>
 <div id="helpline" class="hud">drag: pan · wheel: zoom · click: select · F: fit · Esc: stop a map tool</div>
 <div id="help" class="card" style="display:none;position:absolute;left:10px;top:44px;max-width:460px;z-index:5">
  <h3>How to use the editor</h3>
  <div class="hint"><b>Explore</b> shows what the game's files place where. <b>Objects</b> moves or copies a placement.
   <b>Sculpt</b> reshapes existing ground with brushes. <b>Ground</b> lays a new floor inside a stage.
   <b>New land</b> adds land to the open world: pick an example, change what you like, press build.</div>
  <div class="hint">Buttons marked <span style="color:var(--blue)">pick on map</span> wait for a click on the map and fill the fields beside them.
   Every build makes a private candidate under <span class="k">private/</span>; to try one in the game run
   <span class="k">python scripts/stage_profile.py check --candidate NAME</span> and follow docs/MAP_EDITOR.md.</div>
  <div class="row"><button id="helpclose">close</button></div>
 </div>
</div>
<script>
const canvas = document.getElementById('c'), wrap = document.getElementById('wrap');
const ctx = canvas.getContext('2d');
const colors = {enemy:'#e5484d', npc:'#46a758', placeable:'#4f8cff', light:'#f5d90a', target_only:'#8a93a3'};
let scene = null, geometry = null, geometryFor = null, collision = null, collisionFor = null,
    navmesh = null, navmeshFor = null,
    view = {x:0, z:0, scale:0.01}, images = new Map(), hover = null, selected = null;

function resize(){ canvas.width = wrap.clientWidth; canvas.height = wrap.clientHeight; draw(); }
window.addEventListener('resize', resize);

function worldToScreen(x, z){ return [(x - view.x) * view.scale + canvas.width/2,
                                      (z - view.z) * view.scale + canvas.height/2]; }
function screenToWorld(px, py){ return [(px - canvas.width/2) / view.scale + view.x,
                                        (py - canvas.height/2) / view.scale + view.z]; }

function fit(){
  if (!scene || !scene.extent.x) { view = {x:0, z:0, scale:0.01}; return; }
  const [x0,x1] = scene.extent.x, [z0,z1] = scene.extent.z;
  view.x = (x0+x1)/2; view.z = (z0+z1)/2;
  view.scale = Math.min(canvas.width/((x1-x0)+2000), canvas.height/((z1-z0)+2000)) * 0.9;
}

function draw(){
  ctx.fillStyle = '#14161a'; ctx.fillRect(0,0,canvas.width,canvas.height);
  if (!scene) return;
  const showTiles = document.getElementById('tiles').checked;
  if (document.getElementById('geom').checked && geometry && geometryFor === scene.stage){
    ctx.fillStyle = 'rgba(96,108,128,0.35)';
    for (const model of geometry.models){
      const xz = model.xz;
      ctx.beginPath();
      for (let i = 0; i + 5 < xz.length; i += 6){
        const [ax, az] = worldToScreen(xz[i], xz[i+1]);
        const [bx, bz] = worldToScreen(xz[i+2], xz[i+3]);
        const [cx2, cz2] = worldToScreen(xz[i+4], xz[i+5]);
        ctx.moveTo(ax, az); ctx.lineTo(bx, bz); ctx.lineTo(cx2, cz2);
      }
      ctx.fill();
    }
  }
  if (document.getElementById('coll').checked && collision && collisionFor === scene.stage){
    ctx.fillStyle = 'rgba(70,167,88,0.30)';
    const xz = collision.xz;
    ctx.beginPath();
    for (let i = 0; i + 5 < xz.length; i += 6){
      const [ax, az] = worldToScreen(xz[i], xz[i+1]);
      const [bx, bz] = worldToScreen(xz[i+2], xz[i+3]);
      const [cx2, cz2] = worldToScreen(xz[i+4], xz[i+5]);
      ctx.moveTo(ax, az); ctx.lineTo(bx, bz); ctx.lineTo(cx2, cz2);
    }
    ctx.fill();
  }
  if (document.getElementById('nav').checked && navmesh && navmeshFor === scene.stage){
    ctx.fillStyle = 'rgba(142,78,198,0.28)';
    ctx.strokeStyle = 'rgba(190,147,228,0.55)';
    const xz = navmesh.xz;
    ctx.beginPath();
    for (let i = 0; i + 5 < xz.length; i += 6){
      const [ax, az] = worldToScreen(xz[i], xz[i+1]);
      const [bx, bz] = worldToScreen(xz[i+2], xz[i+3]);
      const [cx2, cz2] = worldToScreen(xz[i+4], xz[i+5]);
      ctx.moveTo(ax, az); ctx.lineTo(bx, bz); ctx.lineTo(cx2, cz2); ctx.closePath();
    }
    ctx.fill();
    if (view.scale > 0.05) ctx.stroke();
  }
  for (const cell of scene.cells){
    const [sx, sz] = worldToScreen(cell.x0, cell.z0);
    const s = cell.size * view.scale;
    if (sx > canvas.width || sz > canvas.height || sx + s < 0 || sz + s < 0) continue;
    if (showTiles){
      const key = cell.m + 'm' + cell.n;
      if (!images.has(key)){
        images.set(key, null);
        const img = new Image();
        img.onload = () => { images.set(key, img); draw(); };
        img.onerror = () => images.set(key, false);
        img.src = `/api/tile/${scene.stage}/${cell.m}/${cell.n}.png`;
      }
      const img = images.get(key);
      if (img) ctx.drawImage(img, sx, sz, s, s);
    }
    ctx.strokeStyle = '#2a2e37'; ctx.strokeRect(sx, sz, s, s);
    if (s > 40){ ctx.fillStyle = '#566070'; ctx.fillText(cell.m+'m'+cell.n, sx+3, sz+12); }
  }
  // placements: small when zoomed out, faint while building ground or land so the map stays readable
  const showDots = document.getElementById('dots').checked;
  const dotSize = view.scale < 0.006 ? 1.3 : view.scale < 0.015 ? 2 : 3;
  const faint = typeof currentTab === 'string' && (currentTab === 'land' || currentTab === 'ground');
  for (const p of scene.placements){
    if (p.position[0] === null || (!showDots && p !== selected && !p.orig)) continue;
    const [sx, sz] = worldToScreen(p.position[0], p.position[2]);
    if (sx < -8 || sz < -8 || sx > canvas.width+8 || sz > canvas.height+8) continue;
    ctx.fillStyle = colors[p.group] || '#fff';
    ctx.globalAlpha = faint && p !== selected ? 0.3 : 1;
    ctx.beginPath(); ctx.arc(sx, sz, p === selected ? 6 : dotSize, 0, 7); ctx.fill();
    ctx.globalAlpha = 1;
    if (p === selected){ ctx.strokeStyle = '#fff'; ctx.stroke(); }
    if (p.orig){
      const [ox, oz] = worldToScreen(p.orig[0], p.orig[2]);
      ctx.strokeStyle = '#ff9f1c';
      ctx.beginPath(); ctx.moveTo(ox, oz); ctx.lineTo(sx, sz); ctx.stroke();
      ctx.beginPath(); ctx.arc(sx, sz, 7, 0, 7); ctx.stroke();
    }
  }
  if (document.getElementById('areas').checked){
    ctx.save();
    ctx.setLineDash([6, 4]);
    for (const a of scene.place_areas || []){
      const [sx, sz] = worldToScreen(a.position[0], a.position[2]);
      const r = a.radius * view.scale;
      if (sx + r < 0 || sz + r < 0 || sx - r > canvas.width || sz - r > canvas.height) continue;
      ctx.strokeStyle = '#c792ea';
      ctx.beginPath(); ctx.arc(sx, sz, Math.max(r, 3), 0, 7); ctx.stroke();
      if (r > 12 || view.scale > 0.02){
        ctx.fillStyle = '#c792ea';
        ctx.fillText((a.name_text || ('name ' + a.name)) + ' (area ' + a.record + ')', sx + 4, sz - 4);
      }
    }
    ctx.restore();
  }
  if (document.getElementById('starts').checked){
    for (const p of scene.start_points || []){
      if (!p.used) continue;
      const [sx, sz] = worldToScreen(p.position[0], p.position[2]);
      if (sx < -8 || sz < -8 || sx > canvas.width+8 || sz > canvas.height+8) continue;
      ctx.fillStyle = p.role === 'entry' ? '#ffffff' : p.role === 'restart' ? '#ff8fd0' : '#7ee0ff';
      ctx.strokeStyle = '#000';
      ctx.beginPath(); ctx.moveTo(sx, sz-6); ctx.lineTo(sx+6, sz); ctx.lineTo(sx, sz+6); ctx.lineTo(sx-6, sz);
      ctx.closePath(); ctx.fill(); ctx.stroke();
      if (view.scale > 0.02){ ctx.fillStyle = '#e8ecf2'; ctx.fillText(p.role + ' ' + p.record + ' y ' + Math.round(p.position[1]), sx + 9, sz + 4); }
    }
  }
  if (document.getElementById('doors').checked){
    // walk-in door areas (teleports and stage doors): the box and where it leads
    for (const d of scene.doors || []){
      const [x0, z0] = worldToScreen(d.bounds[0][0], d.bounds[0][2]), [x1, z1] = worldToScreen(d.bounds[1][0], d.bounds[1][2]);
      const l = Math.min(x0, x1), t = Math.min(z0, z1), w = Math.max(6, Math.abs(x1 - x0)), h = Math.max(6, Math.abs(z1 - z0));
      if (l > canvas.width || t > canvas.height || l + w < 0 || t + h < 0) continue;
      ctx.strokeStyle = '#ffb347'; ctx.lineWidth = 2; ctx.strokeRect(l, t, w, h); ctx.lineWidth = 1;
      const to = (scene.start_points || []).find(p => p.role === 'entry' && p.record === d.to_entry);
      if (d.to_stage === scene.stage && to){
        const [ex, ez] = worldToScreen(to.position[0], to.position[2]);
        ctx.setLineDash([5, 5]); ctx.beginPath(); ctx.moveTo(l + w / 2, t + h / 2); ctx.lineTo(ex, ez); ctx.stroke(); ctx.setLineDash([]);
      }
      if (view.scale > 0.02){ ctx.fillStyle = '#ffb347'; ctx.fillText('door ' + d.record + ' to stage ' + d.to_stage + ' entry ' + d.to_entry, l + w + 4, t + 10); }
    }
  }
  drawRelief();
  drawGround();
  drawLand();
  for (const c of copies){
    const [sx, sz] = worldToScreen(c.position[0], c.position[2]);
    const [ox, oz] = worldToScreen(c.source.position[0], c.source.position[2]);
    ctx.strokeStyle = colors[c.source.group] || '#fff';
    ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(ox, oz); ctx.lineTo(sx, sz); ctx.stroke(); ctx.setLineDash([]);
    ctx.beginPath(); ctx.arc(sx, sz, 5, 0, 7); ctx.stroke();
  }
  for (const b of brushes) drawBrush(b, false);
  if (brushMode() && cursor){
    const ghost = brushFromInputs(cursor[0], cursor[1]);
    if (ghost) drawBrush(ghost, true);
  }
  if (hover){
    const [sx, sz] = worldToScreen(hover.position[0], hover.position[2]);
    ctx.fillStyle = '#e8ecf2'; ctx.fillText((hover.name || hover.group) + ' #' + hover.index, sx + 8, sz - 6);
  }
}

const ground = {rect: null, hills: [], options: null, start: null};
const groundMode = () => document.getElementById('gmode').value;
const gnum = id => { const v = document.getElementById(id).value.trim(); return v === '' ? null : Number(v); };

function groundHeights(){
  const r = ground.rect, n = parseInt(document.getElementById('gside').value), base = gnum('gbase') ?? 0;
  const rows = [];
  for (let i = 0; i < n; i++){
    const z = r.z0 + (r.z1 - r.z0) * i / (n - 1), row = [];
    for (let j = 0; j < n; j++){
      const x = r.x0 + (r.x1 - r.x0) * j / (n - 1);
      let h = base;
      for (const hill of ground.hills){
        const d = Math.hypot(x - hill.x, z - hill.z);
        if (d < hill.radius) h += hill.height * 0.5 * (1 + Math.cos(Math.PI * d / hill.radius));
      }
      row.push(Math.round(h * 100) / 100);
    }
    rows.push(row);
  }
  return rows;
}

function drawGround(){
  if (ground.rect){
    const [ax, az] = worldToScreen(ground.rect.x0, ground.rect.z0);
    const [bx, bz] = worldToScreen(ground.rect.x1, ground.rect.z1);
    ctx.save(); ctx.setLineDash([8, 4]); ctx.strokeStyle = '#7ee787'; ctx.lineWidth = 2;
    ctx.strokeRect(ax, az, bx - ax, bz - az); ctx.restore();
    ctx.fillStyle = '#7ee787';
    ctx.fillText('new ground ' + Math.round(ground.rect.x1 - ground.rect.x0) + ' x ' +
      Math.round(ground.rect.z1 - ground.rect.z0), ax + 4, az - 4);
  }
  for (const hill of ground.hills){
    const [sx, sz] = worldToScreen(hill.x, hill.z);
    ctx.strokeStyle = ctx.fillStyle = hill.height >= 0 ? '#7ee787' : '#4fc3f7';
    ctx.beginPath(); ctx.arc(sx, sz, hill.radius * view.scale, 0, 7); ctx.stroke();
    ctx.fillText((hill.height > 0 ? '+' : '') + hill.height, sx + 4, sz - 4);
  }
  drawLandSpots();
}

function showHills(){
  const list = document.getElementById('ghills');
  list.innerHTML = ground.hills.map((h, i) =>
    `<div>hill ${i + 1}: x ${h.x}, z ${h.z}, ${h.height > 0 ? '+' : ''}${h.height}, r ${h.radius}` +
    ` <button data-hill="${i}">remove</button></div>`).join('');
  for (const button of list.querySelectorAll('button'))
    button.onclick = () => { ground.hills.splice(parseInt(button.dataset.hill), 1); showHills(); draw(); };
}

function addHill(x, z){
  const out = document.getElementById('gresult');
  const hill = {x: Math.round(x), z: Math.round(z), height: gnum('ghh'), radius: gnum('ghr')};
  if (!Number.isFinite(hill.height) || !Number.isFinite(hill.radius) || hill.radius <= 0){
    out.textContent = 'hill height must be a number and its radius positive'; return;
  }
  if (ground.hills.length >= 64){ out.textContent = 'at most 64 hills'; return; }
  ground.hills.push(hill); showHills(); draw();
}

function fillGroundModel(){
  const model = (ground.options?.models || []).find(m => m.name === document.getElementById('gmodel').value);
  const template = document.getElementById('gtemplate'), remove = document.getElementById('gremove');
  template.innerHTML = ''; remove.innerHTML = '';
  if (!model) return;
  for (const m of model.meshes){
    if (m.writable){
      const option = document.createElement('option');
      option.value = m.mesh; option.textContent = m.mesh + ': ' + m.material + ' (' + m.vertices + ' vertices)';
      template.appendChild(option);
    }
    remove.innerHTML += `<label style="width:auto;display:block"><input type="checkbox" data-mesh="${m.mesh}"> ` +
      `${m.mesh}: ${esc(m.material)} (${m.vertices})</label>`;
  }
}

const brushes = [];
let cursor = null;
const brushMode = () => document.getElementById('brushmode').checked;

function brushFromInputs(x, z){
  const num = id => { const v = document.getElementById(id).value.trim(); return v === '' ? null : Number(v); };
  const kind = document.getElementById('bkind').value, amount = num('bh');
  const b = {x: Math.round(x), z: Math.round(z), radius: num('br'), inner_radius: num('bi') || 0};
  b[kind] = amount;
  const lo = num('bmin'), hi = num('bmax');
  if (lo !== null) b.min_y = lo;
  if (hi !== null) b.max_y = hi;
  const ok = Number.isFinite(b.radius) && b.radius > 0 && amount !== null && Number.isFinite(amount) &&
    (kind === 'level' || amount !== 0) &&
    Number.isFinite(b.inner_radius) && b.inner_radius >= 0 && b.inner_radius < b.radius &&
    (lo === null || Number.isFinite(lo)) && (hi === null || Number.isFinite(hi)) &&
    (lo === null || hi === null || lo <= hi);
  return ok ? b : null;
}

const brushLabel = b => b.level !== undefined ? 'level ' + b.level : (b.height > 0 ? '+' : '') + b.height;

function drawBrush(b, ghost){
  const [sx, sz] = worldToScreen(b.x, b.z);
  ctx.save();
  ctx.globalAlpha = ghost ? 0.5 : 1;
  ctx.strokeStyle = ctx.fillStyle = b.level !== undefined ? '#b388ff' : b.height > 0 ? '#ff9f1c' : '#4fc3f7';
  ctx.lineWidth = ghost ? 1 : 2;
  ctx.beginPath(); ctx.arc(sx, sz, b.radius * view.scale, 0, 7); ctx.stroke();
  if (b.inner_radius > 0){
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.arc(sx, sz, b.inner_radius * view.scale, 0, 7); ctx.stroke();
  }
  if (!ghost){
    ctx.beginPath(); ctx.arc(sx, sz, 2, 0, 7); ctx.fill();
    ctx.fillText(brushLabel(b), sx + 5, sz - 5);
  }
  ctx.restore();
}

function showBrushes(){
  document.getElementById('bcount').textContent = brushes.length;
  const list = document.getElementById('brushes');
  list.innerHTML = brushes.map((b, i) =>
    `<div>${i + 1}. x ${b.x}, z ${b.z}, r ${b.radius}, ${brushLabel(b)}` +
    (b.inner_radius ? `, flat ${b.inner_radius}` : '') +
    (b.min_y !== undefined || b.max_y !== undefined ? `, y ${b.min_y ?? 'any'} to ${b.max_y ?? 'any'}` : '') +
    ` <button data-brush="${i}">remove</button></div>`).join('');
  for (const button of list.querySelectorAll('button'))
    button.onclick = () => { brushes.splice(parseInt(button.dataset.brush), 1); showBrushes(); draw(); };
}

async function addBrush(x, z){
  const out = document.getElementById('ground');
  const b = brushFromInputs(x, z);
  if (!b){ out.textContent = 'radius must be positive, the amount a number (not zero for raise / lower), flat top smaller than radius'; return; }
  if (brushes.length >= 32){ out.textContent = 'at most 32 brushes'; return; }
  brushes.push(b); showBrushes(); draw();
  out.textContent = 'reading ground height…';
  try {
    const r = await fetch(`/api/height/${scene.stage}?x=${b.x}&z=${b.z}`);
    const body = await r.json();
    out.textContent = !r.ok ? 'ground height unavailable'
      : body.heights.length ? 'collision heights there: ' + body.heights.join(', ')
      : 'no collision surface under that point';
  } catch (err) { out.textContent = 'ground height unavailable'; }
}

function nearest(px, py){
  if (!scene) return null;
  let best = null, bestD = 100;
  for (const p of scene.placements){
    if (p.position[0] === null) continue;
    const [sx, sz] = worldToScreen(p.position[0], p.position[2]);
    const d = (sx-px)*(sx-px) + (sz-py)*(sz-py);
    if (d < bestD){ bestD = d; best = p; }
  }
  return best;
}

canvas.addEventListener('wheel', e => {
  e.preventDefault();
  const [wx, wz] = screenToWorld(e.offsetX, e.offsetY);
  view.scale *= e.deltaY < 0 ? 1.2 : 1/1.2;
  const [nx, nz] = screenToWorld(e.offsetX, e.offsetY);
  view.x += wx - nx; view.z += wz - nz;
  draw();
});
let drag = null, moving = null, moved = false, copySource = null;
const queue = new Map();
const copies = [];
const queuedCount = () => queue.size + copies.length;
const esc = v => String(v).replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
const keyOf = p => p.archive + '|' + p.entry + '|' + p.record;

function setPosition(p, x, y, z){
  if (![x, y, z].every(Number.isFinite)) return;
  if (!p.orig) p.orig = p.position.slice();
  p.position = [Math.fround(x), Math.fround(y), Math.fround(z)];
  if (p.position.every((v, i) => v === p.orig[i])){ queue.delete(keyOf(p)); delete p.orig; }
  else queue.set(keyOf(p), p);
  document.getElementById('qcount').textContent = queuedCount();
}

function showSelection(){
  const d = document.getElementById('detail'), mover = document.getElementById('mover');
  if (!selected){ d.textContent = 'click a placement'; mover.style.display = 'none'; return; }
  const p = selected;
  d.innerHTML = ['archive','entry_name','entry','set','record','index','type','group','name']
    .map(k => `<div><span class="k">${k}</span> ${esc(p[k])}</div>`).join('') +
    `<div><span class="k">position</span> ${p.position.map(v => v && v.toFixed(1)).join(', ')}</div>` +
    `<div><span class="k">angle_y</span> ${esc(p.angle_y)}</div>`;
  mover.style.display = 'block';
  ['mx','my','mz'].forEach((id, i) => document.getElementById(id).value = p.position[i]);
}

canvas.addEventListener('mousedown', e => {
  moved = false;
  if (groundMode() === 'area' && scene){
    ground.start = screenToWorld(e.offsetX, e.offsetY);
    return;
  }
  if (document.getElementById('dragmode').checked && selected && nearest(e.offsetX, e.offsetY) === selected)
    moving = selected;
  else drag = [e.offsetX, e.offsetY];
});
window.addEventListener('mouseup', () => {
  drag = null; ground.start = null;
  if (moving){ moving = null; showSelection(); }
});
canvas.addEventListener('mousemove', e => {
  if (ground.start){
    const [wx, wz] = screenToWorld(e.offsetX, e.offsetY), [sx, sz] = ground.start;
    ground.rect = {x0: Math.round(Math.min(sx, wx)), x1: Math.round(Math.max(sx, wx)),
                   z0: Math.round(Math.min(sz, wz)), z1: Math.round(Math.max(sz, wz))};
    moved = true;
  } else if (moving){
    const [wx, wz] = screenToWorld(e.offsetX, e.offsetY);
    setPosition(moving, wx, moving.position[1], wz);
    moved = true;
  } else if (drag){
    view.x -= (e.offsetX - drag[0]) / view.scale;
    view.z -= (e.offsetY - drag[1]) / view.scale;
    if (Math.abs(e.offsetX - drag[0]) + Math.abs(e.offsetY - drag[1]) > 2) moved = true;
    drag = [e.offsetX, e.offsetY];
  } else {
    hover = nearest(e.offsetX, e.offsetY);
  }
  cursor = screenToWorld(e.offsetX, e.offsetY);
  draw();
});
canvas.addEventListener('click', e => {
  if (moved) return;
  if (groundMode() === 'hill' && scene){ addHill(...screenToWorld(e.offsetX, e.offsetY)); return; }
  if (groundMode() === 'newcell' && scene){ pickLandCell(...screenToWorld(e.offsetX, e.offsetY)); return; }
  if (groundMode() === 'monster' && scene){
    const [mx, mz] = screenToWorld(e.offsetX, e.offsetY);
    document.getElementById('mx').value = Math.round(mx); document.getElementById('mz').value = Math.round(mz);
    setTool('off');
    if (scene.stage !== 100) document.getElementById('presult').textContent = 'packs are placed in the open world: switch the map to stage 100';
    return;
  }
  if (['door', 'arrive', 'back', 'guard', 'tower', 'scenery'].includes(groundMode()) && scene){ pickLandSpot(groundMode(), ...screenToWorld(e.offsetX, e.offsetY)); return; }
  if (copySource && scene){
    const [wx, wz] = screenToWorld(e.offsetX, e.offsetY), s = copySource;
    if (copies.length >= 100){ document.getElementById('result').textContent = 'at most 100 copies'; return; }
    copies.push({source: s, position: [Math.fround(wx), s.position[1], Math.fround(wz)]});
    copySource = null; document.getElementById('copyat').textContent = 'copy to next map click';
    document.getElementById('qcount').textContent = queuedCount(); draw(); return;
  }
  if (brushMode() && scene){ addBrush(...screenToWorld(e.offsetX, e.offsetY)); return; }
  selected = nearest(e.offsetX, e.offsetY);
  showSelection();
  draw();
});
document.getElementById('copyat').onclick = () => {
  if (!selected) return;
  copySource = selected;
  document.getElementById('copyat').textContent = 'click the map where the copy goes…';
};
document.getElementById('queue').onclick = () => {
  if (!selected) return;
  setPosition(selected, ...['mx','my','mz'].map(id => parseFloat(document.getElementById(id).value)));
  showSelection(); draw();
};
document.getElementById('clear').onclick = () => {
  for (const p of queue.values()){ p.position = p.orig; delete p.orig; }
  queue.clear(); copies.length = 0; copySource = null; document.getElementById('qcount').textContent = 0;
  document.getElementById('result').textContent = ''; showSelection(); draw();
};
document.getElementById('build').onclick = async () => {
  const out = document.getElementById('result');
  if (!queuedCount()){ out.textContent = 'no moves or copies queued'; return; }
  out.textContent = 'building…';
  const moves = [...queue.values()].map(p => (
    {archive: p.archive, entry: p.entry, record: p.record, expected: p.orig, position: p.position}));
  const copyList = copies.map(c => ({archive: c.source.archive, entry: c.source.entry, record: c.source.record,
    expected: c.source.orig || c.source.position, position: c.position}));
  const r = await fetch('/api/candidate', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'},
    body: JSON.stringify({moves, copies: copyList})});
  const body = await r.json();
  out.innerHTML = r.ok
    ? body.archives.map(a => `<div>${esc(a.target)}<br>candidate <b>${esc(a.repacked_archive_id)}</b></div>`).join('') +
      '<div>private only — nothing deployed</div>'
    : 'refused: ' + esc(body.message || body.error);
};

document.getElementById('brushmode').onchange = () => draw();
document.getElementById('bclear').onclick = () => {
  brushes.length = 0; showBrushes();
  document.getElementById('sresult').textContent = ''; document.getElementById('ground').textContent = ''; draw();
};
document.getElementById('sculpt').onclick = async () => {
  const out = document.getElementById('sresult');
  if (!scene || !brushes.length){ out.textContent = 'no brushes placed'; return; }
  out.textContent = 'sculpting… (can take a minute)';
  const name = document.getElementById('bname').value.trim();
  const r = await fetch('/api/sculpt', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'},
    body: JSON.stringify({stage: scene.stage, brushes, name: name || null})});
  const body = await r.json();
  if (!r.ok){ out.textContent = 'refused: ' + (body.message || body.error); return; }
  const totals = Object.entries(body.changed_entries).filter(e => e[1]).map(e => e[1] + ' ' + e[0]).join(', ');
  out.innerHTML = `<div>changed ${esc(totals)} in ${body.archives.length} archive(s)</div>` +
    body.archives.map(a => `<div>${esc(a.target.split('/').pop())} — check ${esc(a.verdict)}<br>` +
      `candidate <b>${esc(a.repacked_archive_id)}</b></div>`).join('') +
    body.warnings.map(w => `<div style="color:#ff9f1c">${esc(w)}</div>`).join('') +
    (body.consistent ? '' : '<div style="color:#ff5d5d">not saved: the files disagree with each other</div>') +
    (body.record ? `<div>saved as candidate <b>${esc(body.record)}</b>: scripts/stage_profile.py check --candidate ${esc(body.record)}</div>` : '') +
    '<div>private only — nothing deployed, not seen in the game</div>';
};

document.getElementById('gload').onclick = async () => {
  const info = document.getElementById('gparts');
  if (!scene){ info.textContent = 'pick a stage first'; return; }
  info.textContent = 'reading the stage master archive…';
  const cell = document.getElementById('gcell').value.trim();
  const r = await fetch('/api/ground/' + scene.stage + (/^[0-9]{1,3}m[0-9]{1,3}n$/.test(cell) ? '?cell=' + cell : ''));
  const body = await r.json();
  if (!r.ok){ info.textContent = 'unavailable: ' + (body.message || body.error) +
    (scene.stage === 100 ? ' (the open world needs a cell, e.g. 49m47n)' : ''); return; }
  ground.options = body;
  const models = document.getElementById('gmodel');
  models.innerHTML = body.models.map(m => `<option>${esc(m.name)}</option>`).join('');
  models.onchange = fillGroundModel; fillGroundModel();
  document.getElementById('gcoll').innerHTML = body.collision.map(c =>
    `<label style="width:auto;display:block"><input type="checkbox" data-coll="${esc(c.name)}"` +
    `${c.name.includes('h_') ? ' checked' : ''}> ${esc(c.name)} (${c.triangles} triangles; ` +
    c.groups.map(g => g.flags + ' ' + g.floor + ' floor').join(', ') + ')</label>').join('');
  document.getElementById('gnav').disabled = !body.navigation_archive;
  info.textContent = body.models.length + ' model(s), ' + body.collision.length + ' collision file(s)' +
    (body.navigation_archive ? ', a navmesh' : ', no navmesh archive');
};
document.getElementById('gmode').onchange = () => draw();
document.getElementById('gclear').onclick = () => {
  ground.rect = null; ground.hills.length = 0; showHills();
  document.getElementById('gresult').textContent = ''; draw();
};
document.getElementById('gbuild').onclick = async () => {
  const out = document.getElementById('gresult');
  if (!scene || !ground.options){ out.textContent = 'load the stage parts first'; return; }
  if (!ground.rect || ground.rect.x1 - ground.rect.x0 < 10 || ground.rect.z1 - ground.rect.z0 < 10){
    out.textContent = 'drag the ground area on the map first'; return;
  }
  const checked = attr => [...document.querySelectorAll(`[data-${attr}]`)].filter(e => e.checked)
    .map(e => e.dataset[attr]);
  const sizeX = ground.rect.x1 - ground.rect.x0, sizeZ = ground.rect.z1 - ground.rect.z0;
  const uv = gnum('guv');
  const body = {
    stage: scene.stage, model: document.getElementById('gmodel').value,
    template_mesh: parseInt(document.getElementById('gtemplate').value),
    remove_meshes: checked('mesh').map(Number), collision: checked('coll'),
    heights: groundHeights(), size_x: sizeX, size_z: sizeZ, origin: [ground.rect.x0, ground.rect.z0],
    uv_repeat: uv ?? Math.max(sizeX, sizeZ) / 640, cut: document.getElementById('gcut').checked, cut_touching: document.getElementById('gtouch').checked,
    navigation: document.getElementById('gnav').checked && !document.getElementById('gnav').disabled,
    wall_inset: gnum('ginset') ?? 0, reseat: document.getElementById('greseat').checked,
    edge_blend: gnum('gblend') ?? 0, snap: document.getElementById('gsnap').checked,
    name: document.getElementById('gname').value.trim() || null,
    cell: ground.options.cell || null,
    drape: Boolean(ground.options.cell) && document.getElementById('gdrape').checked,
    redraw_map: Boolean(ground.options.map_calibrated) && document.getElementById('gmap').checked,
  };
  out.textContent = 'building… (can take a minute)';
  const r = await fetch('/api/new_ground', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify(body)});
  const res = await r.json();
  if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
  out.innerHTML = `<div>model meshes ${res.model.meshes.join(' → ')}, new mesh ${res.model.new_mesh}</div>` +
    (res.model.edge_blend ? `<div>edge blended at ${res.model.edge_blend.blended_points} points` +
      (res.model.edge_blend.no_old_surface ? ` (${res.model.edge_blend.no_old_surface} with no old ground)` : '') + '</div>' : '') +
    res.collision.map(c => `<div>${esc(c.entry)}: cut ${c.cut ? c.cut.removed_triangles : 0}, ` +
      `added ${c.new_part.triangles} triangles</div>`).join('') +
    (res.placements ? `<div>placements moved: ${res.placements.moved}</div>` : '') +
    (res.start_points_moved ? `<div>start positions moved: ${res.start_points_moved.points.length}</div>` : '') +
    (res.map_tiles ? `<div>map tiles redrawn: ${res.map_tiles.length}</div>` : '') +
    (res.waypoints ? `<div>waypoints moved: ${res.waypoints.reduce((s, w) => s + w.moved, 0)} in ${res.waypoints.length} tile(s)</div>` : '') +
    (res.navigation ? `<div>navmesh ${res.navigation.generated.nodes} nodes (was ${res.navigation.shipped.nodes})</div>` : '') +
    res.archives.map(a => `<div>${esc(a.target.split('/').pop())}: check ${esc(a.verdict)}<br>` +
      `candidate <b>${esc(a.repacked_archive_id)}</b>` +
      (a.target.endsWith('stage' + res.stage + '.arc') || (ground.options.cell && a.target.includes('/split/'))
        ? ` <a target="_blank" style="color:#7ee0ff" href="/3d?stage=${res.stage}${ground.options.cell ? '&cell=' + ground.options.cell : ''}&candidate=${esc(a.repacked_archive_id)}">view in 3D</a>` : '') +
      `</div>`).join('') +
    res.start_positions.map(s => `<div>${esc(s.role)} ${s.record}: ground ${s.ground.map(h => Math.round(h)).join(', ')}</div>`).join('') +
    res.warnings.map(w => `<div style="color:#ff9f1c">${esc(w)}</div>`).join('') +
    (res.record ? `<div>saved as candidate <b>${esc(res.record)}</b>: scripts/stage_profile.py check --candidate ${esc(res.record)}</div>` : '') +
    '<div>private only — nothing deployed, not seen in the game</div>';
};

document.getElementById('rbuild').onclick = async () => {
  const out = document.getElementById('rresult');
  if (!scene || scene.stage !== 100){ out.textContent = 'pick stage 100 first'; return; }
  const v = id => parseInt(document.getElementById(id).value);
  const body = {m_range: [v('rm0'), v('rm1')], n_range: [v('rn0'), v('rn1')], hills: ground.hills,
    edge_blend: gnum('rblend') ?? 0, name: document.getElementById('rname').value.trim() || null};
  if (![...body.m_range, ...body.n_range].every(Number.isFinite)){ out.textContent = 'give the cell ranges'; return; }
  out.textContent = 'sampling the ground and building… (can take a few minutes)';
  const r = await fetch('/api/new_region', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify(body)});
  const res = await r.json();
  if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
  out.innerHTML = res.cells.map(c => `<div>${esc(c.cell)}: ` + (c.skipped ? esc(c.skipped) :
      `meshes ${c.meshes.join(' → ')}, waypoints moved ${c.waypoints_moved}, check ${esc(c.archive.verdict)}`) + '</div>').join('') +
    `<div>${res.archives.length} archives</div>` +
    (res.record ? `<div>saved as candidate <b>${esc(res.record)}</b>: scripts/stage_profile.py check --candidate ${esc(res.record)}</div>` : '') +
    res.cells.filter(c => c.archive).map(c => `<div><a target="_blank" style="color:#7ee0ff" href="/3d?stage=100&cell=${esc(c.cell)}&candidate=${esc(c.archive.repacked_archive_id)}">view ${esc(c.cell)} in 3D</a></div>`).join('') +
    '<div>private only — nothing deployed, not seen in the game</div>';
};

const land = {built: null, scenery: new Set()};
async function loadLandCells(){
  const r = await fetch('/api/world_cells');
  const res = await r.json();
  if (r.ok){ land.built = new Set(res.built_cells); land.scenery = new Set(res.scenery_cells || []); }
  return [r, res];
}
function cellAt(x, z){ return [Math.floor(z / 10000) + 50, Math.floor(x / 10000) + 50]; }
const cellName = (m, n) => String(m).padStart(2, '0') + 'm' + String(n).padStart(2, '0') + 'n';
function landBlock(){
  const c = /^([0-9][0-9])m([0-9][0-9])n$/.exec(document.getElementById('lcell').value.trim());
  if (!c) return null;
  return {m: +c[1], n: +c[2], cm: Math.max(1, Math.min(4, parseInt(document.getElementById('lcm').value) || 1)),
          cn: Math.max(1, Math.min(4, parseInt(document.getElementById('lcn').value) || 1))};
}
function drawLand(){
  if (!scene || scene.stage !== 100 || !document.getElementById('lshow').checked) return;
  if (land.built){
    ctx.save(); ctx.strokeStyle = 'rgba(255,159,28,0.55)'; ctx.setLineDash([4, 4]);
    for (let m = 40; m <= 72; m++) for (let n = 30; n <= 69; n++){
      if (land.built.has(cellName(m, n))) continue;
      const beside = [[1,0],[-1,0],[0,1],[0,-1]].some(([a, b]) => land.built.has(cellName(m + a, n + b)));
      if (!beside) continue;
      const [ax, az] = worldToScreen(10000 * (n - 50), 10000 * (m - 50));
      const [bx, bz] = worldToScreen(10000 * (n - 49), 10000 * (m - 49));
      ctx.strokeRect(ax, az, bx - ax, bz - az);
    }
    ctx.strokeStyle = 'rgba(126,224,255,0.6)'; ctx.setLineDash([2, 5]);  // scenery cells: shipped ground nothing walks on
    for (const name of land.scenery){
      const m = +name.slice(0, 2), n = +name.slice(3, 5);
      const [ax, az] = worldToScreen(10000 * (n - 50), 10000 * (m - 50));
      const [bx, bz] = worldToScreen(10000 * (n - 49), 10000 * (m - 49));
      ctx.strokeRect(ax + 2, az + 2, bx - ax - 4, bz - az - 4);
    }
    ctx.restore();
  }
  const b = landBlock();
  if (b){
    const [ax, az] = worldToScreen(10000 * (b.n - 50), 10000 * (b.m - 50));
    const [bx, bz] = worldToScreen(10000 * (b.n - 50 + b.cn), 10000 * (b.m - 50 + b.cm));
    ctx.save(); ctx.fillStyle = 'rgba(126,231,135,0.18)'; ctx.fillRect(ax, az, bx - ax, bz - az);
    ctx.strokeStyle = '#7ee787'; ctx.lineWidth = 2; ctx.strokeRect(ax, az, bx - ax, bz - az); ctx.restore();
    ctx.fillStyle = '#7ee787'; ctx.fillText((land.scenery.has(cellName(b.m, b.n)) ? 'scenery area ' : 'new land ') + b.cm + ' x ' + b.cn, ax + 4, az + 14);
  }
}
const LAND_SPOTS = {door: ['ldx', 'ldz', 'way in'], arrive: ['lax', 'laz', 'arrive'], back: ['lbx', 'lbz', 'way back'], guard: ['lgx', 'lgz', 'enemies'], tower: ['ltx', 'ltz', 'tower'], scenery: ['lsx', 'lsz', 'scenery']};
async function pickLandSpot(kind, x, z){
  const out = document.getElementById('lresult'), [fx, fz] = LAND_SPOTS[kind];
  document.getElementById(fx).value = Math.round(x); document.getElementById(fz).value = Math.round(z);
  if (kind === 'tower') document.getElementById('ltsummit').checked = false;
  if (kind !== 'guard') setTool('off');
  draw();
  if (kind !== 'door' && scene.stage !== 100){ out.textContent = 'this spot is in the open world: load stage 100 to pick it'; return; }
  if (kind === 'guard' && !document.getElementById('lgset').value) document.getElementById('lgset').value = 25;
  if (kind !== 'door' && kind !== 'guard') return;
  out.textContent = 'reading ground height…';
  try {
    const r = await fetch(`/api/height/${scene.stage}?x=${Math.round(x)}&z=${Math.round(z)}`);
    const body = await r.json();
    const top = r.ok && body.heights.length ? Math.max(...body.heights) : null;
    if (kind === 'door'){
      document.getElementById('ldstage').value = scene.stage;
      if (top !== null) document.getElementById('ldy').value = Math.round(top - 100);
      out.textContent = top !== null ? 'door floor set 100 under the ground there' : 'no ground found there: type the door floor height (y)';
    } else {
      out.textContent = top !== null ? 'enemies will stand on shipped ground there' : 'no shipped ground there: enemies appear only on shipped land, so pick a spot across the border';
    }
  } catch (err) { out.textContent = 'ground height unavailable'; }
}
function drawLandSpots(){
  if (!scene) return;
  for (const [kind, [fx, fz, label]] of Object.entries(LAND_SPOTS)){
    const x = parseFloat(document.getElementById(fx).value), z = parseFloat(document.getElementById(fz).value);
    if (!isFinite(x) || !isFinite(z)) continue;
    if (kind === 'door' ? parseInt(document.getElementById('ldstage').value) !== scene.stage : scene.stage !== 100) continue;
    const [px, py] = worldToScreen(x, z);
    ctx.strokeStyle = ctx.fillStyle = kind === 'guard' ? '#ff5d5d' : kind === 'tower' ? '#ffd866' : '#7ee0ff'; ctx.lineWidth = 2;
    ctx.strokeRect(px - 6, py - 6, 12, 12); ctx.font = '11px sans-serif'; ctx.fillText(label, px + 9, py + 4);
  }
}
function pickLandCell(x, z){
  const [m, n] = cellAt(x, z), name = cellName(m, n);
  const out = document.getElementById('lresult');
  if (land.scenery.has(name)){
    document.getElementById('lcell').value = name;
    out.textContent = 'first cell ' + name + ': a scenery cell, for "build scenery area"'; draw(); return;
  }
  if (land.built && land.built.has(name)){ out.textContent = name + ' already has land; pick an empty cell or a scenery cell (dotted blue)'; return; }
  document.getElementById('lcell').value = name; setTool('off');
  if (!document.getElementById('ldonor').value.trim() && land.built){
    const next = [[1,0],[0,1],[-1,0],[0,-1]].map(([a, b]) => cellName(m + a, n + b)).find(c => land.built.has(c));
    if (next) document.getElementById('ldonor').value = next;
  }
  out.textContent = 'first cell ' + name; draw();
}
for (const id of ['lcell', 'lcm', 'lcn', 'lshow']) document.getElementById(id).addEventListener('input', () => draw());
document.getElementById('llot').addEventListener('input', () => { document.getElementById('lgroups').textContent = ''; });
document.getElementById('llist').onclick = async () => {
  const out = document.getElementById('lgroups'), cell = document.getElementById('llot').value.trim();
  if (!/^[0-9][0-9]m[0-9][0-9]n$/.test(cell)){ out.textContent = 'give a cell like 51m49n'; return; }
  const r = await fetch('/api/lot_entries/' + cell);
  const res = await r.json();
  if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
  if (!res.entries.length){ out.textContent = cell + ' has no layout'; return; }
  out.innerHTML = res.entries.map(e => `<label><input type="checkbox" class="lentry" value="${esc(e.entry)}" checked> ${esc(e.entry)} ` +
    `(${Object.entries(e.kinds).map(([k, v]) => v + ' ' + esc(k)).join(', ')})</label>`).join('<br>');
};
document.getElementById('lcells').onclick = async () => {
  const out = document.getElementById('lresult');
  const [r, res] = await loadLandCells();
  if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
  draw();
  out.innerHTML = `<div>${res.built} of ${res.registered.cells} registered cells have land; empty cells beside land:</div>` +
    '<div>' + res.empty_next_to_land.map(c => `${esc(c.cell)} (${c.land_on.map(esc).join(', ')})`).join(', ') + '</div>' +
    `<div>scenery cells (terrain, nothing walks there; "build scenery area"): ${(res.scenery_cells || []).map(esc).join(', ')}</div>` +
    '<pre style="font-size:8px;line-height:8px">' + res.grid.map(esc).join('\\n') + '</pre>';
};

document.getElementById('sbuild').onclick = async () => {
  const out = document.getElementById('lresult');
  const text = id => document.getElementById(id).value.trim();
  const body = {cell: text('lcell'), cells_m: parseInt(text('lcm')) || 1, cells_n: parseInt(text('lcn')) || 1,
    base_height: text('lbase').toLowerCase() === 'border' ? 'border' : gnum('lbase'), hills: ground.hills, edge_blend: gnum('lblend') ?? 2500, uv_repeat: gnum('luv') ?? 8,
    materials: document.getElementById('lmat').checked ? 'auto' : null, slope: gnum('lrock') ?? 0.6, name: text('lname') || null,
    map: document.getElementById('lmap').checked};
  if (text('lprop')) body.props = [{cell: text('lpropto') || body.cell, donor: text('lprop')}];
  if (text('lplace')) body.place_name = text('lplace');
  if (text('ldonor')) body.ground_from = text('ldonor');
  if (document.getElementById('lfar').checked) body.far_view = true;
  if (document.getElementById('lgrass').checked) body.grass = gnum('lgrassmin') == null ? true : {min_height: gnum('lgrassmin')};
  if (text('lforest')) body.forest = {like: text('lforest'), trees: parseInt(text('ltrees')) || 120};
  { const towers = towersFromForm(); if (towers.length) body.towers = towers; }
  { const scenery = sceneryFromForm(); if (scenery.length) body.scenery = scenery; }
  { const form = landformFromForm(); if (form) body.landform = form; }
  if (!/^[0-9][0-9]m[0-9][0-9]n$/.test(body.cell)){ out.textContent = 'give the first cell, like 52m61n'; return; }
  if (text('lgset') && text('lgx') && text('lgz')) body.guards = [{set: parseInt(text('lgset')), at: [gnum('lgx'), gnum('lgz')], any_hour: document.getElementById('lghour').checked, cell: text('lgcell') || null}];
  if (text('ldx')){
    const size = gnum('ldsize') ?? 600;
    const door = {stage: parseInt(text('ldstage')) || 100, center: [gnum('ldx'), gnum('ldy'), gnum('ldz')], size: [size, size], height: 600};
    if (door.center.some(v => v === null || v === undefined)){ out.textContent = 'the way in needs x, y and z of the door (y is the floor there)'; return; }
    body.entrance = {door};
    if (text('lax') && text('laz')) body.entrance.arrive = [gnum('lax'), gnum('laz')];
    if (text('laang')) body.entrance.angle = gnum('laang');
    if (text('lbx') && text('lbz')) body.entrance.back = {at: [gnum('lbx'), gnum('lbz')], to_stage: parseInt(text('lbstage')) || 100, to_entry: parseInt(text('lbentry')) || 0};
  }
  out.textContent = 'building… (can take a minute)';
  const r = await fetch('/api/scenery_area', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify(body)});
  const res = await r.json();
  if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
  const own = res.archives.filter(a => res.cells.some(c => a.target.endsWith('st100_' + c + '.arc')));
  out.innerHTML = `<div>scenery area on ${res.cells.map(esc).join(', ')}</div>` +
    res.archives.map(a => `<div>${esc(a.target.split('/').pop())}: check ${esc(a.verdict)}</div>`).join('') +
    (false ? `<div>continent of ${res.landform.hills} generated hills, summit at ${res.landform.summit.map(Math.round).join(', ')}</div>` : '') +
    (res.towers || []).map(w => `<div>tower on ${esc(w.cell)}: foot ${Math.round(w.foot)}, top ${Math.round(w.top)}, ${w.ramp_turns} turns of ramp</div>`).join('') +
    (res.scenery || []).map(w => `<div>${esc(w.model)} on ${esc(w.cell)}: foot ${Math.round(w.foot)}, top ${Math.round(w.top)}</div>`).join('') +
    (res.forest || []).filter(f => f.trees).map(f => `<div>forest on ${esc(f.cell)}: ${f.trees} trees</div>`).join('') +
    (res.grass || []).filter(g => g.tufts).map(g => `<div>grass on ${esc(g.cell)}: ${g.tufts} tufts</div>`).join('') +
    ((res.far_view || []).length ? `<div>seen from afar: added to ${res.far_view.length} distant models</div>` : '') +
    (res.region_models_lowered.length ? `<div>region models lowered under the new ground: ${res.region_models_lowered.map(a => esc(a.target.split('/').pop())).join(', ')}</div>` : '') +
    (res.entrance ? `<div>way in: door ${res.entrance.door.record} of stage ${res.entrance.door.stage} to new entry point ${res.entrance.arrival.record} at ${res.entrance.arrival.position.map(Math.round).join(', ')}` +
      (res.entrance.back ? `; way back: door ${res.entrance.back.door.record} to stage ${res.entrance.back.door.to_stage} entry ${res.entrance.back.door.to_entry}` : '') + '</div>' : '') +
    (res.guards || []).map(g => `<div>enemy set ${g.source} copied as set ${g.set}: ${g.records} placed (${g.units.map(esc).join(', ')})</div>` + g.warnings.map(w => `<div style="color:#ff9f1c">${esc(w)}</div>`).join('')).join('') +
    ((res.map_tiles || []).length ? `<div>world map tiles redrawn: ${res.map_tiles.map(t => t.tile.join('-')).join(', ')}</div>` : '') +
    (res.name ? `<div>named ${esc(res.name.text.eng || Object.values(res.name.text)[0])} (place-name slot ${res.name.slot})</div>` : '') +
    (res.base_height ? `<div>built at height ${res.base_height.height}, the level ground on the ${esc(res.base_height.from_side)} border</div>` : '') +
    (res.borders || []).map(b => `<div>${esc(b.side)} border meets ${esc(b.walked_cells.join(', '))}: ${Math.round(b.passable_share * 100)}% can be walked across` +
      (b.height_outside ? `, ground outside ${Math.round(b.height_outside[0])} to ${Math.round(b.height_outside[1])}` : '') + `</div>`).join('') +
    (res.props || []).map((p, i) => `<div>objects on ${esc(p.cell)}: ${p.records} records in ${p.layouts.length} layouts, hosted by ${esc(res.object_hosts[i].cell)}</div>`).join('') +
    (res.warnings || []).map(w => `<div style="color:#ff9f1c">${esc(w)}</div>`).join('') +
    (res.record ? `<div>saved as candidate <b>${esc(res.record)}</b>: scripts/stage_profile.py check --candidate ${esc(res.record)}</div>` : '') +
    `<div><a target="_blank" style="color:#7ee0ff" href="/3d?stage=100&cell=${esc(res.cells[0])}&candidate=${esc(own.map(a => a.repacked_archive_id).join(','))}">view in 3D</a></div>` +
    `<div>private only — nothing deployed. ${esc(res.verified)}</div>`;
};

document.getElementById('lbuild').onclick = async () => {
  const out = document.getElementById('lresult');
  const text = id => document.getElementById(id).value.trim();
  if (!text('ldonor') && land.built){
    const b = landBlock();  // a cell with land beside the block lends its material
    if (b) for (let m = b.m - 1; m <= b.m + b.cm && !text('ldonor'); m++) for (let n = b.n - 1; n <= b.n + b.cn; n++){
      if (land.built.has(cellName(m, n))){ document.getElementById('ldonor').value = cellName(m, n); break; }
    }
  }
  const body = {cell: text('lcell'), donor_cell: text('ldonor'), cells_m: parseInt(text('lcm')) || 1,
    cells_n: parseInt(text('lcn')) || 1, base_height: gnum('lbase'), hills: ground.hills,
    edge_blend: gnum('lblend') ?? 0, layout_donor: text('llot') || null,
    waypoints: document.getElementById('lway').checked, name: text('lname') || null,
    uv_repeat: gnum('luv') ?? 1, ambience: document.getElementById('lamb').checked,
    materials: document.getElementById('lmat').checked ? 'auto' : null, ground: document.getElementById('lgdonor').checked ? 'donor' : 'host', slope: gnum('lrock') ?? 0.6, keep_set_numbers: document.getElementById('lkeep').checked,
    spacing: gnum('lsp') ?? 540, max_slope: gnum('lslope') ?? 1, minimap: document.getElementById('lmini').checked,
    walkable: gnum('lwalk') ?? 0.45, link_waypoints: document.getElementById('llink').checked,
    bridge_old_ground: document.getElementById('lbridge').checked, bridge_distance: gnum('lbd') ?? 6000};
  const picked = [...document.querySelectorAll('.lentry')];
  if (body.layout_donor){
    const layout = {cell: text('llotto') || body.cell, donor: body.layout_donor, keep_set_numbers: body.keep_set_numbers};
    if (picked.length){
      layout.entries = picked.filter(x => x.checked).map(x => x.value);
      if (!layout.entries.length){ out.textContent = 'tick at least one enemy group, or clear "enemies from"'; return; }
    }
    body.layouts = [layout];
    body.layout_donor = null;
  }
  if (text('lprop')) body.props = [{cell: text('lpropto') || body.cell, donor: text('lprop')}];
  if (text('lplace')) body.place_name = text('lplace');
  body.map = document.getElementById('lmap').checked;
  if (text('lshape')) body.shape_from = text('lshape');
  { const form = landformFromForm(); if (form) body.landform = form; }
  if (document.getElementById('lfar').checked) body.far_view = true;
  if (document.getElementById('lgrass').checked) body.grass = gnum('lgrassmin') == null ? true : {min_height: gnum('lgrassmin')};
  if (text('lforest')) body.forest = {like: text('lforest'), trees: parseInt(text('ltrees')) || 120};
  { const towers = towersFromForm(); if (towers.length) body.towers = towers; }
  { const scenery = sceneryFromForm(); if (scenery.length) body.scenery = scenery; }
  if (text('lgset') && text('lgx') && text('lgz')) body.guards = [{set: parseInt(text('lgset')), at: [gnum('lgx'), gnum('lgz')], any_hour: document.getElementById('lghour').checked, cell: text('lgcell') || null}];
  if (text('ldx')){
    const size = gnum('ldsize') ?? 600;
    const door = {stage: parseInt(text('ldstage')) || 100, center: [gnum('ldx'), gnum('ldy'), gnum('ldz')], size: [size, size], height: 600};
    if (door.center.some(v => v === null || v === undefined)){ out.textContent = 'the way in needs x, y and z of the door (y is the floor there)'; return; }
    body.entrance = {door};
    if (text('lax') && text('laz')) body.entrance.arrive = [gnum('lax'), gnum('laz')];
    if (text('laang')) body.entrance.angle = gnum('laang');
    if (text('lbx') && text('lbz')) body.entrance.back = {at: [gnum('lbx'), gnum('lbz')], to_stage: parseInt(text('lbstage')) || 100, to_entry: parseInt(text('lbentry')) || 0};
  }
  if (!/^\\d\\dm\\d\\dn$/.test(body.cell) || !/^\\d\\dm\\d\\dn$/.test(body.donor_cell)){ out.textContent = 'give the first cell and the material cell, like 48m48n'; return; }
  out.textContent = 'building… (can take a minute)';
  const r = await fetch('/api/new_land', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify(body)});
  const res = await r.json();
  if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
  const ids = res.cells.map(c => c.repacked_archive_id).join(',');
  out.innerHTML = res.cells.map(c => `<div>${esc(c.cell)}: check ${esc(c.verdict)}</div>`).join('') +
    `<div>height ${Math.round(res.heights.min)} to ${Math.round(res.heights.max)}; fitted to ${(res.heights.edge_blend?.joined || []).map(esc).join(', ') || 'no land'}</div>` +
    (res.landform ? `<div>continent of ${res.landform.hills} generated hills, summit at ${res.landform.summit.map(Math.round).join(', ')}</div>` : '') +
    (res.towers || []).map(w => `<div>tower on ${esc(w.cell)}: foot ${Math.round(w.foot)}, top ${Math.round(w.top)}, ${w.ramp_turns} turns of ramp</div>`).join('') +
    (res.scenery || []).map(w => `<div>${esc(w.model)} on ${esc(w.cell)}: foot ${Math.round(w.foot)}, top ${Math.round(w.top)}</div>`).join('') +
    (res.forest || []).filter(f => f.trees).map(f => `<div>forest on ${esc(f.cell)}: ${f.trees} trees</div>`).join('') +
    (res.grass || []).filter(g => g.tufts).map(g => `<div>grass on ${esc(g.cell)}: ${g.tufts} tufts</div>`).join('') +
    ((res.far_view || []).length ? `<div>seen from afar: added to ${res.far_view.length} distant models</div>` : '') +
    (res.layouts || []).map(l => `<div>enemies on ${esc(l.cell)}: ${l.entries.map(e => esc(e.entry) + ' (' + e.records.length + ')').join(', ')}</div>`).join('') +
    (res.props || []).map(p => `<div>objects on ${esc(p.cell)}: ${p.records} records in ${p.layouts.length} layouts, ${p.resources} resources</div>`).join('') +
    ((res.map_tiles || []).length ? `<div>world map tiles redrawn: ${res.map_tiles.map(t => t.tile.join('-')).join(', ')}</div>` : '') +
    (res.name ? `<div>named ${esc(res.name.text.eng || Object.values(res.name.text)[0])} (place-name slot ${res.name.slot})</div>` : '') +
    (res.waypoints.length ? `<div>waypoint tiles: ${res.waypoints.map(t => esc(t.cell) + (t.shipped ? ' (shipped, joined)' : '')).join(', ')}</div>` : '') +
    (res.linked ? `<div>links: ${res.linked.links.map(l => l.tiles.map(esc).join('-') + ' ' + l.links).join(', ') || 'none'}` +
      (Object.keys(res.linked.shipped_tiles_extended).length ? '; shipped tiles extended: ' + Object.entries(res.linked.shipped_tiles_extended).map(([c, s]) => esc(c) + ' +' + s.nodes + ' nodes (' + s.joined_to_existing + ' joined)').join(', ') : '') + '</div>' : '') +
    (res.entrance ? `<div>way in: door ${res.entrance.door.record} of stage ${res.entrance.door.stage} to new entry point ${res.entrance.arrival.record} at ${res.entrance.arrival.position.map(Math.round).join(', ')}` +
      (res.entrance.back ? `; way back: door ${res.entrance.back.door.record} to stage ${res.entrance.back.door.to_stage} entry ${res.entrance.back.door.to_entry}` : '') + '</div>' : '') +
    (res.guards || []).map(g => `<div>enemy set ${g.source} copied as set ${g.set}: ${g.records} placed (${g.units.map(esc).join(', ')})</div>` + g.warnings.map(w => `<div style="color:#ff9f1c">${esc(w)}</div>`).join('')).join('') +
    (res.warnings || []).map(w => `<div style="color:#ff9f1c">${esc(w)}</div>`).join('') +
    res.left_out.map(t => `<div style="color:#ff9f1c">left out ${esc(t.tile)}: ${esc(t.reason)}</div>`).join('') +
    `<div>${res.archives.length} archives, ${res.archives.filter(a => a.shipped).length} of them changed shipped tiles</div>` +
    (res.record ? `<div>saved as candidate <b>${esc(res.record)}</b>: scripts/stage_profile.py check --candidate ${esc(res.record)}</div>` : '') +
    `<div><a target="_blank" style="color:#7ee0ff" href="/3d?stage=100&cell=${esc(res.cells[0].cell)}&candidate=${esc(ids)}">view in 3D</a></div>` +
    '<div>private only — nothing deployed; this build has not been seen in the game</div>';
};

// ---- editor shell: tabs, map tools, heads-up display, examples, shape preview ----
var currentTab = 'explore';
const TOOL_NAMES = {area: 'drag the new ground area on the map', hill: 'click the map to add hills',
  newcell: 'click the first cell of the new land', door: 'click where the way-in door goes',
  arrive: 'click where the party arrives', back: 'click where the way back goes',
  guard: 'click where the enemies stand', tower: 'click where the tower stands', monster: 'click where the pack stands'};
function setTool(mode){
  document.getElementById('gmode').value = mode;
  for (const b of document.querySelectorAll('button.pick')) b.classList.toggle('on', b.dataset.tool === mode);
  const chip = document.getElementById('toolchip');
  chip.style.display = mode === 'off' ? 'none' : 'block';
  document.getElementById('toolname').textContent = TOOL_NAMES[mode] || '';
  canvas.classList.toggle('tool', mode !== 'off' || brushMode());
  draw();
}
for (const b of document.querySelectorAll('button.pick'))
  b.onclick = () => setTool(groundMode() === b.dataset.tool ? 'off' : b.dataset.tool);
document.getElementById('toolstop').onclick = () => setTool('off');
function showTab(name){
  for (const b of document.querySelectorAll('#tabs button')) b.classList.toggle('on', b.dataset.tab === name);
  for (const el of document.querySelectorAll('[data-tabs]'))
    el.classList.toggle('tabhide', !el.dataset.tabs.split(' ').includes(name));
  document.getElementById('brushmode').checked = name === 'sculpt';
  document.getElementById(name === 'land' ? 'shapecard' : 'areacard').after(document.getElementById('hillcard'));
  currentTab = name;
  setTool('off');
  if (name === 'trials'){ loadTrials(false); trialStatus(); }
  if (name === 'monsters'){ loadMonsters(); if (!document.getElementById('mbase').options.length) loadBases(); }
  if (name === 'land' && scene && scene.stage !== 100 && document.getElementById('lresult').textContent === '')
    document.getElementById('lresult').textContent = 'New land is built in the open world: switch the map to stage 100.';
}
for (const b of document.querySelectorAll('#tabs button')) b.onclick = () => showTab(b.dataset.tab);
document.getElementById('fitbtn').onclick = () => { fit(); draw(); };
document.getElementById('helpbtn').onclick = () => {
  const h = document.getElementById('help'); h.style.display = h.style.display === 'none' ? 'block' : 'none'; };
document.getElementById('helpclose').onclick = () => { document.getElementById('help').style.display = 'none'; };
document.getElementById('hclear').onclick = () => { ground.hills.length = 0; showHills(); draw(); };
window.addEventListener('keydown', e => {
  if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
  if (e.key === 'Escape') setTool('off');
  if (e.key === 'f' || e.key === 'F'){ fit(); draw(); }
});
canvas.addEventListener('mousemove', e => {
  const [x, z] = screenToWorld(e.offsetX, e.offsetY);
  let text = 'x ' + Math.round(x) + '   z ' + Math.round(z);
  if (scene && scene.stage === 100){
    const [m, n] = cellAt(x, z), name = cellName(m, n);
    text += '   cell ' + name + (land.scenery.has(name) ? ' (scenery)' : land.built ? (land.built.has(name) ? '' : ' (empty)') : '');
  }
  document.getElementById('coords').textContent = text;
});
// results that start with "refused" or "unavailable" show as errors
for (const el of document.querySelectorAll('.result'))
  new MutationObserver(() => el.classList.toggle('err', /^(refused|unavailable|not saved)/.test(el.textContent)))
    .observe(el, {childList: true, characterData: true, subtree: true});
// a busy marker while anything is being built
(() => {
  const plain = window.fetch, chip = document.getElementById('busy');
  let running = 0, since = 0, timer = null;
  window.fetch = async (url, options) => {
    const slow = options && options.method === 'POST';
    if (slow && !running++){
      since = Date.now(); chip.style.display = 'block';
      timer = setInterval(() => { chip.textContent = 'working… ' + Math.round((Date.now() - since) / 1000) + ' s'; }, 500);
    }
    try { return await plain(url, options); }
    finally { if (slow && !--running){ clearInterval(timer); chip.style.display = 'none'; chip.textContent = 'working…'; } }
  };
})();

// the land form: more towers than the form's one, the continent generator, examples
land.moreTowers = []; land.moreScenery = []; land.relief = null;
const setv = (id, v) => { document.getElementById(id).value = v === null || v === undefined ? '' : v; };
const setc = (id, v) => { document.getElementById(id).checked = Boolean(v); };
function showMoreTowers(){
  const el = document.getElementById('lmoretowers');
  el.innerHTML = land.moreTowers.map((t, i) => `also a tower at ${esc(Array.isArray(t.at) ? t.at.join(', ') : t.at)}, ` +
    `height ${esc(t.height ?? 30000)} <button data-more="${i}">remove</button>`).join('<br>');
  for (const b of el.querySelectorAll('button'))
    b.onclick = () => { land.moreTowers.splice(parseInt(b.dataset.more), 1); showMoreTowers(); draw(); };
}
function landformFromForm(){
  if (!document.getElementById('lfon').checked) return null;
  return {kind: 'continent', seed: parseInt(document.getElementById('lfseed').value) || 0, peak: gnum('lfpeak') ?? 10000,
    peaks: parseInt(document.getElementById('lfpeaks').value) || 0, roughness: gnum('lfrough') ?? 0.5};
}
function towersFromForm(){
  const text = id => document.getElementById(id).value.trim();
  const summit = document.getElementById('ltsummit').checked;
  const towers = [];
  if (summit || (text('ltx') && text('ltz'))){
    const tower = {at: summit ? 'summit' : [gnum('ltx'), gnum('ltz')], height: gnum('lth') ?? 30000};
    if (gnum('ltr') !== null && gnum('ltr') !== 900) tower.radius = gnum('ltr');
    if (text('ltscell') && text('ltstex')) tower.stone = {cell: text('ltscell'), texture: text('ltstex')};
    towers.push(tower);
  }
  return towers.concat(land.moreTowers);
}
function showMoreScenery(){
  const el = document.getElementById('lmorescenery');
  el.innerHTML = land.moreScenery.map((p, i) => `also ${esc(p.example || p.model)} at ${esc(p.at.join(', '))} ` +
    `<button data-more="${i}">remove</button>`).join('<br>');
  for (const b of el.querySelectorAll('button'))
    b.onclick = () => { land.moreScenery.splice(parseInt(b.dataset.more), 1); showMoreScenery(); };
}
function sceneryFromForm(){
  const text = id => document.getElementById(id).value.trim();
  const pieces = [];
  if (text('lsx') && text('lsz')){
    const piece = {at: [gnum('lsx'), gnum('lsz')]};
    if (['archway', 'bridge', 'stairs', 'wall', 'fence', 'watchtower', 'ruin', 'dock'].includes(text('lsmodel'))) piece.example = text('lsmodel'); else if (text('lsmodel') && text('lsmodel') !== 'cottage') piece.model = text('lsmodel'); else piece.example = 'cottage';
    if (text('lspic')) piece.picture = text('lspic');
    if (gnum('lsturn')) piece.turn = gnum('lsturn');
    if (gnum('lsscale') !== null && gnum('lsscale') !== 1) piece.scale = gnum('lsscale');
    pieces.push(piece);
  }
  return pieces.concat(land.moreScenery);
}
function fillLandForm(spec, scenery){
  const e = spec.entrance || {}, door = e.door || {}, back = e.back || {}, g = (spec.guards || [])[0] || {};
  const towers = spec.towers || [], t = towers[0] || {}, f = spec.landform, forest = spec.forest;
  setv('lcell', spec.cell); setv('lcm', spec.cells_m || 1); setv('lcn', spec.cells_n || 1);
  setv('lbase', spec.base_height); setv('lblend', spec.edge_blend ?? (scenery ? 2500 : 3000)); setv('lshape', spec.shape_from);
  setc('lfon', f); if (f){ setv('lfseed', f.seed ?? 1); setv('lfpeak', f.peak ?? 10000); setv('lfpeaks', f.peaks ?? 9); setv('lfrough', f.roughness ?? 0.5); }
  ground.hills.length = 0; for (const h of spec.hills || []) ground.hills.push({...h}); showHills();
  setv('ldonor', scenery ? spec.ground_from : spec.donor_cell); setc('lmat', spec.materials === 'auto'); setv('lrock', spec.slope ?? 0.6);
  setc('lgdonor', spec.ground === 'donor'); setv('luv', spec.uv_repeat ?? 8); setc('lamb', spec.ambience);
  setc('lgrass', spec.grass); setv('lgrassmin', spec.grass && spec.grass.min_height);
  setv('lforest', forest ? (forest.like || spec.donor_cell || '') : ''); setv('ltrees', (forest && forest.trees) || 120);
  setc('ltsummit', t.at === 'summit'); setv('ltx', Array.isArray(t.at) ? t.at[0] : ''); setv('ltz', Array.isArray(t.at) ? t.at[1] : '');
  setv('lth', t.height ?? 30000); setv('ltr', t.radius ?? 900); setv('ltscell', t.stone && t.stone.cell); setv('ltstex', t.stone && t.stone.texture);
  land.moreTowers = towers.slice(1); showMoreTowers();
  { const pieces = spec.scenery || [], p = pieces[0] || {};
    setv('lsx', p.at ? p.at[0] : ''); setv('lsz', p.at ? p.at[1] : ''); setv('lsturn', p.turn ?? 0); setv('lsscale', p.scale ?? 1);
    setv('lsmodel', p.model || ''); setv('lspic', p.picture || '');
    land.moreScenery = pieces.slice(1); showMoreScenery(); }
  setv('ldstage', door.stage ?? 100); setv('ldsize', door.size ? door.size[0] : 600);
  setv('ldx', door.center && door.center[0]); setv('ldy', door.center && door.center[1]); setv('ldz', door.center && door.center[2]);
  setv('lax', e.arrive && e.arrive[0]); setv('laz', e.arrive && e.arrive[1]); setv('laang', e.angle);
  setv('lbx', back.at && back.at[0]); setv('lbz', back.at && back.at[1]); setv('lbstage', back.to_stage ?? 100); setv('lbentry', back.to_entry ?? 9);
  setv('lgset', g.set); setv('lgcell', g.cell); setv('lgx', g.at && g.at[0]); setv('lgz', g.at && g.at[1]); setc('lghour', g.any_hour ?? true);
  const prop = (spec.props || [])[0] || {};
  setv('lprop', prop.donor); setv('lpropto', prop.cell);
  setv('lplace', spec.name && (spec.name.text || spec.name)); setc('lmap', spec.map); setc('lfar', spec.far_view);
  setc('lway', spec.waypoints); setv('llot', ''); document.getElementById('lgroups').textContent = '';
  land.relief = null; document.getElementById('lpreviewinfo').textContent = 'Hills from the Hills card are added on top.';
  for (const d of document.querySelectorAll('details[data-tabs="land"]')) d.open = true;
  const b = landBlock();
  if (b && scene && scene.stage === 100){
    view.x = 10000 * (b.n - 50 + b.cn / 2); view.z = 10000 * (b.m - 50 + b.cm / 2);
    view.scale = Math.min(canvas.width, canvas.height) / (10000 * (Math.max(b.cm, b.cn) + 3));
  }
  draw();
}
async function loadExample(kind){
  const out = document.getElementById('lresult');
  try {
    const res = await (await fetch('/api/examples')).json();
    fillLandForm(res[kind], kind === 'island' || kind === 'highland');
    out.textContent = kind === 'island' || kind === 'highland' ? 'Scenery example loaded: press "build scenery area".'
      : 'Example loaded: press "preview the shape on the map" or "build new land".';
  } catch (err) { out.textContent = 'unavailable: the examples could not be read'; }
}
document.getElementById('exland').onclick = () => loadExample('land');
document.getElementById('excontinent').onclick = () => loadExample('continent');
document.getElementById('exisland').onclick = () => loadExample('island');
document.getElementById('exhighland').onclick = () => loadExample('highland');
document.getElementById('exreset').onclick = () => { fillLandForm({materials: 'auto', ambience: true}, false); document.getElementById('lresult').textContent = ''; };
document.getElementById('lfdice').onclick = () => {
  setv('lfseed', 1 + Math.floor(Math.random() * 9999)); setc('lfon', true); document.getElementById('lpreview').click(); };
document.getElementById('ltstone').onclick = () => { setv('ltscell', '50m61n'); setv('ltstex', 'stone10'); };
document.getElementById('ldgate').onclick = () => { setv('ldstage', 100); setv('ldx', 26268); setv('ldy', 32100); setv('ldz', 59347); setv('ldsize', 800); draw(); };
document.getElementById('lpreview').onclick = async () => {
  const info = document.getElementById('lpreviewinfo'), b = landBlock();
  if (!b){ info.textContent = 'give the first cell (step 1) before the preview'; return; }
  info.textContent = 'drawing the shape…';
  const body = {cell: cellName(b.m, b.n), cells_m: b.cm, cells_n: b.cn, base_height: gnum('lbase') ?? 0, hills: ground.hills,
    landform: landformFromForm(), sea: gnum('lsea')};
  const r = await fetch('/api/relief', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify(body)});
  const res = await r.json();
  if (!r.ok){ info.textContent = 'refused: ' + (res.message || res.error); return; }
  const img = new Image();
  img.onload = () => { land.relief = {img, m: b.m, n: b.n, cm: b.cm, cn: b.cn, summit: res.summit}; draw(); };
  img.src = 'data:image/png;base64,' + res.png;
  info.textContent = `height ${Math.round(res.min)} to ${Math.round(res.max)}; ${Math.round(res.land_share * 100)}% above the sea` +
    (res.summit ? `; summit at ${Math.round(res.summit[0])}, ${Math.round(res.summit[1])}` : '') +
    '. Green is gentle ground, grey is rock, blue is under the sea. The fit to the land around is not shown.';
};
function drawRelief(){
  const r = land.relief;
  if (!r || !scene || scene.stage !== 100) return;
  const [ax, az] = worldToScreen(10000 * (r.n - 50), 10000 * (r.m - 50));
  const [bx, bz] = worldToScreen(10000 * (r.n - 50 + r.cn), 10000 * (r.m - 50 + r.cm));
  ctx.save(); ctx.globalAlpha = 0.92; ctx.imageSmoothingEnabled = true; ctx.drawImage(r.img, ax, az, bx - ax, bz - az); ctx.restore();
  if (r.summit && document.getElementById('ltsummit').checked){
    const [sx, sz] = worldToScreen(r.summit[0], r.summit[1]);
    ctx.strokeStyle = ctx.fillStyle = '#ffd866'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(sx, sz, 7, 0, 7); ctx.stroke(); ctx.fillText('tower (summit)', sx + 10, sz + 4);
  }
  for (const t of land.moreTowers){
    if (!Array.isArray(t.at)) continue;
    const [sx, sz] = worldToScreen(t.at[0], t.at[1]);
    ctx.strokeStyle = ctx.fillStyle = '#ffd866'; ctx.beginPath(); ctx.arc(sx, sz, 5, 0, 7); ctx.stroke(); ctx.fillText('tower', sx + 8, sz + 4);
  }
}
// ---- trials: saved candidates, into the game and out again ----
const trials = {offset: 0, rows: []};
async function postJson(path, body){
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify(body)});
  return [r.ok, await r.json()];
}
async function trialStatus(){
  const el = document.getElementById('tstatus');
  try {
    const s = await (await fetch('/api/trial/status')).json();
    const state = (s.profile && s.profile.state) || 'unknown';
    el.innerHTML = state === 'applied' || s.applied_candidate
      ? `<b>${esc(s.applied_candidate || 'a profile')}</b> is in the game directory (${esc(state)}). Save ${s.save_matches_original ? 'unchanged' : 'changed since'}.`
      : 'The game directory holds the original files.';
    document.getElementById('trestore').disabled = !(state === 'applied' || s.applied_candidate);
  } catch (err) { el.textContent = 'unavailable: the state could not be read'; }
}
function showTrials(){
  const el = document.getElementById('tlist');
  el.innerHTML = trials.rows.map((c, i) => `<div class="row" style="border-top:1px solid var(--line);padding-top:4px"><b>${esc(c.candidate)}</b>` +
    `<span class="k">${c.archives ?? '?'} files</span><button data-check="${i}">check</button><button data-apply="${i}">put into the game</button>` +
    `<div class="hint" style="flex-basis:100%">${esc(c.edit || '')}</div></div>`).join('') || '<div class="hint">No saved candidates yet: give a build a name under "save as".</div>';
  const out = document.getElementById('tresult');
  for (const b of el.querySelectorAll('button[data-check]')) b.onclick = async () => {
    const name = trials.rows[parseInt(b.dataset.check)].candidate;
    out.textContent = 'checking ' + name + '…';
    const [ok, res] = await postJson('/api/trial/check', {name});
    out.textContent = !ok ? 'refused: ' + (res.message || res.error)
      : res.ok ? `${name}: offline check ok (${res.archives} files).`
      : 'refused: ' + name + ' fails the offline check: ' + res.problems.map(p => p.problems.join('; ')).join('; ').slice(0, 400);
  };
  for (const b of el.querySelectorAll('button[data-apply]')) b.onclick = async () => {
    const name = trials.rows[parseInt(b.dataset.apply)].candidate;
    if (!confirm(`Put ${name} into the game directory?\n\nThe game must be closed. The save is backed up first, and "take out again" restores the original files.`)) return;
    out.textContent = 'putting ' + name + ' into the game…';
    const [ok, res] = await postJson('/api/trial/apply', {name});
    out.textContent = ok ? `${name} is in the game (${res.applied.files} files). Start the game, look, close it, then press "take out again".`
      : 'refused: ' + (res.message || res.error);
    trialStatus();
  };
}
async function loadTrials(more){
  if (!more){ trials.offset = 0; trials.rows = []; }
  const q = encodeURIComponent(document.getElementById('tquery').value.trim().replace(/[^A-Za-z0-9_]/g, ''));
  const res = await (await fetch(`/api/trial/list?offset=${trials.offset}&query=${q}`)).json();
  trials.rows = trials.rows.concat(res.candidates || []);
  trials.offset = res.next_offset || 0;
  document.getElementById('tmore').style.display = res.next_offset ? '' : 'none';
  document.getElementById('ttotal').textContent = (res.total ?? 0) + ' saved';
  showTrials();
}
document.getElementById('trefresh').onclick = () => { loadTrials(false); trialStatus(); };
document.getElementById('tmore').onclick = () => loadTrials(true);
document.getElementById('tquery').oninput = () => loadTrials(false);
document.getElementById('trestore').onclick = async () => {
  const out = document.getElementById('tresult');
  if (!confirm('Take the candidate out of the game directory again? The game must be closed.')) return;
  out.textContent = 'restoring…';
  const [ok, res] = await postJson('/api/trial/restore', {});
  out.textContent = ok ? `Original files restored${res.save_restore ? ', and the save from before' : ''}. Save matches the original: ${res.save_matches_original}.`
    : 'refused: ' + (res.message || res.error);
  trialStatus();
};

// ---- monsters ----
var monsterBases = [];
async function loadBases(){
  const out = document.getElementById('mresult'), sel = document.getElementById('mbase');
  const cell = document.getElementById('mcell').value.trim();
  if (cell && !/^[0-9]{2}m[0-9]{2}n$/.test(cell)){ out.textContent = 'a cell looks like 50m61n'; return; }
  out.textContent = 'reading creatures…';
  try {
    const r = await fetch('/api/monster/bases' + (cell ? '/' + cell : ''));
    const res = await r.json();
    if (!r.ok){ out.textContent = 'refused: ' + (res.message || res.error); return; }
    monsterBases = [];
    for (const s of res.sets) for (const rec of s.records || [])
      monsterBases.push({set: s.set, record: rec.record, cell: res.cell, label: `${rec.name} · set ${s.set} #${rec.record}` + (s.gated_by && s.gated_by.some(g => /Scenario|LotFlag|Fsm|Request|SimpleEv/.test(g)) ? ' (story-gated)' : '')});
    sel.innerHTML = monsterBases.map((b, i) => `<option value="${i}">${esc(b.label)}</option>`).join('');
    out.textContent = monsterBases.length ? monsterBases.length + ' creatures listed.' : 'No creatures there.';
  } catch (err) { out.textContent = 'unavailable: the creatures could not be read'; }
}
async function loadMonsters(){
  try {
    const res = await (await fetch('/api/monster/list')).json();
    const sel = document.getElementById('mpick'), keep = sel.value;
    sel.innerHTML = res.monsters.filter(m => !m.unreadable).map(m =>
      `<option value="${esc(m.monster)}">${esc(m.monster)} (${esc(m.base.name || '?')} × ${m.changes.scale ?? 1})</option>`).join('');
    if (keep) sel.value = keep;
  } catch (err) { /* the list stays as it was */ }
}
document.getElementById('mbload').onclick = loadBases;
document.getElementById('mrefresh').onclick = loadMonsters;
document.getElementById('msave').onclick = async () => {
  const out = document.getElementById('mresult'), base = monsterBases[parseInt(document.getElementById('mbase').value)];
  if (!base){ out.textContent = 'list the creatures and choose one first'; return; }
  const num = id => { const v = document.getElementById(id).value.trim(); return v === '' ? null : parseFloat(v); };
  const exp = document.getElementById('mexp').value.trim();
  const body = {name: document.getElementById('mname').value.trim(), source: base.set, record: base.record, cell: base.cell || null,
    scale: num('mscale') ?? 1, hp: num('mhp'), attack: num('matk'), defence: num('mdef'), magic: num('mmag'), magic_defence: num('mmdef'),
    sense: num('msense'), experience: exp === '' ? null : parseInt(exp)};
  out.textContent = 'saving…';
  const [ok, res] = await postJson('/api/monster/create', body);
  out.textContent = ok ? `Saved ${res.monster}: ${res.base.name} with ` + Object.entries(res.changes).map(([k, v]) => k + ' ' + v).join(', ') + '.'
    : 'refused: ' + (res.message || res.error);
  if (ok){ await loadMonsters(); document.getElementById('mpick').value = res.monster; }
};
document.getElementById('mspawn').onclick = async () => {
  const out = document.getElementById('presult'), text = id => document.getElementById(id).value.trim();
  if (!text('mpick')){ out.textContent = 'save a monster first'; return; }
  if (!text('mx') || !text('mz')){ out.textContent = 'pick where the pack stands'; return; }
  if (!text('mkey')){ out.textContent = 'give the build a name under "save as"'; return; }
  const body = {name: text('mpick'), at: [parseFloat(text('mx')), parseFloat(text('mz'))], count: parseInt(text('mcount')),
    spacing: parseFloat(text('mspace')), any_hour: document.getElementById('mhour').checked, save_as: text('mkey')};
  out.textContent = 'building the pack…';
  const [ok, res] = await postJson('/api/monster/spawn', body);
  out.textContent = ok ? `Built ${res.count} × ${res.monster} as enemy set ${res.set}, saved as ${res.candidate.candidate}. Open the Try tab to put it into the game.` +
      (res.warnings.length ? ' Note: ' + res.warnings.join(' ') : '')
    : 'refused: ' + (res.message || res.error);
};

// ---- the land form is kept between visits ----
const KEPT = [...document.querySelectorAll('#panels input[id], #panels select[id]')].filter(e => e.id !== 'gmode' && e.id !== 'tquery' && e.id !== 'brushmode');
function keepForm(){
  const values = {};
  for (const e of KEPT) values[e.id] = e.type === 'checkbox' ? e.checked : e.value;
  try { localStorage.setItem('ddda-map-editor', JSON.stringify({values, hills: ground.hills, towers: land.moreTowers, scenery: land.moreScenery})); } catch (err) { /* private mode */ }
}
function recallForm(){
  let kept = null;
  try { kept = JSON.parse(localStorage.getItem('ddda-map-editor') || 'null'); } catch (err) { return; }
  if (!kept || !kept.values) return;
  for (const e of KEPT){
    if (!(e.id in kept.values) || e.tagName === 'SELECT') continue;
    if (e.type === 'checkbox') e.checked = Boolean(kept.values[e.id]); else e.value = kept.values[e.id];
  }
  ground.hills.length = 0; for (const h of kept.hills || []) ground.hills.push(h); showHills();
  land.moreTowers = kept.towers || []; showMoreTowers();
  land.moreScenery = kept.scenery || []; showMoreScenery();
}
document.getElementById('panels').addEventListener('change', keepForm);
window.addEventListener('beforeunload', keepForm);
recallForm();
showTab('explore');

async function load(stage){
  document.getElementById('status').textContent = 'loading stage ' + stage + '…';
  if (stage === 100 && !land.built) loadLandCells().then(() => draw());
  scene = null; images.clear(); selected = null; queue.clear(); brushes.length = 0; showBrushes();
  document.getElementById('qcount').textContent = 0; showSelection(); draw();
  document.getElementById('open3d').href = '/3d?stage=' + stage;
  const r = await fetch('/api/scene/' + stage);
  scene = await r.json();
  document.getElementById('status').textContent =
    scene.placements.length + ' placements, ' + scene.cells.length + ' cells, ' +
    scene.sources.length + ' source archives';
  fit(); draw();
}

(async () => {
  const stages = await (await fetch('/api/stages')).json();
  const sel = document.getElementById('stage');
  for (const s of stages){
    const option = document.createElement('option');
    option.value = s; option.textContent = 'stage ' + s + (s === 100 ? ' (open world)' : '');
    sel.appendChild(option);
  }
  sel.onchange = () => load(parseInt(sel.value));
  document.getElementById('tiles').onchange = () => draw();
  document.getElementById('dots').onchange = () => draw();
  document.getElementById('starts').onchange = () => draw();
  document.getElementById('doors').onchange = () => draw();
  document.getElementById('areas').onchange = () => draw();
  document.getElementById('nav').onchange = async e => {
    if (e.target.checked && scene && navmeshFor !== scene.stage){
      document.getElementById('status').textContent = 'loading navmesh…';
      navmesh = await (await fetch('/api/navigation/' + scene.stage)).json();
      navmeshFor = scene.stage;
      document.getElementById('status').textContent =
        navmesh.nodes + ' navmesh polygons, ' + navmesh.links + ' links';
    }
    draw();
  };
  document.getElementById('coll').onchange = async e => {
    if (e.target.checked && scene && collisionFor !== scene.stage){
      document.getElementById('status').textContent = 'loading collision…';
      collision = await (await fetch('/api/collision/' + scene.stage)).json();
      collisionFor = scene.stage;
      document.getElementById('status').textContent =
        collision.triangles + ' collision triangles from ' + collision.resources +
        ' resources (1/' + collision.decimation + ')';
    }
    draw();
  };
  document.getElementById('geom').onchange = async e => {
    if (e.target.checked && scene && geometryFor !== scene.stage){
      document.getElementById('status').textContent = 'loading geometry…';
      geometry = await (await fetch('/api/geometry/' + scene.stage)).json();
      geometryFor = scene.stage;
      document.getElementById('status').textContent =
        geometry.triangles + ' footprint triangles from ' + geometry.models.length + ' models';
    }
    draw();
  };
  resize();
  // a link may open a tab and an example: /#tab=land&example=continent&preview=1
  const hash = new URLSearchParams(location.hash.slice(1));
  if (stages.length) { sel.value = stages.includes(100) ? 100 : stages[0]; await load(parseInt(sel.value)); }
  if (hash.get('tab')) showTab(hash.get('tab'));
  if (['land', 'continent', 'island', 'highland'].includes(hash.get('example'))){
    await loadExample(hash.get('example'));
    if (hash.get('preview')) document.getElementById('lpreview').click();
  }
})();
</script>
"""

PAGE3D = """<!doctype html>
<meta charset="utf-8">
<title>DDDA stage preview (3D)</title>
<style>
 body { margin:0; font:13px system-ui; background:#14161a; color:#d8dce2; display:flex; height:100vh; }
 #side { width:280px; padding:10px; background:#1c1f26; border-right:1px solid #30343d; overflow-y:auto; }
 #wrap { flex:1; position:relative; } canvas { position:absolute; inset:0; width:100%; height:100%; }
 input[type=text] { width:95%; } label { display:block; margin:4px 0; } .k { color:#8a93a3; }
</style>
<div id="side">
 <h3>3D preview</h3>
 <label>stage <input id="stage" size="4"> cell <input id="cell" size="7" placeholder="open world: 49m47n"></label>
 <label>candidate archive <span class="k">(optional)</span><input id="cand" type="text" placeholder="repacked archive id(s), comma-separated"></label>
 <label><input type="checkbox" id="lmodel" checked> visible model</label>
 <label><input type="checkbox" id="lh"> collision h (walked on)</label>
 <label><input type="checkbox" id="le"> collision e</label>
 <label><input type="checkbox" id="lpts" checked> placements and start positions (interiors: installed; open world: what the candidates add, waypoints in cyan)</label>
 <label>skip meshes wider than <input id="extent" size="7" value="50000"></label>
 <label>cut away above y <input id="above" size="7" placeholder="nothing"></label>
 <button id="load">load</button>
 <div id="status" class="k"></div>
 <p class="k">Drag to orbit, shift-drag (or right-drag) to pan, wheel to zoom.
 For the open world (stage 100) give a cell: it is shown with its eight
 neighbours. Geometry as serialized; materials, textures and lighting are
 not reproduced. Read-only.</p>
</div>
<div id="wrap"><canvas id="c"></canvas></div>
<script>
const canvas = document.getElementById('c'), wrap = document.getElementById('wrap');
const gl = canvas.getContext('webgl', {antialias: true});
const params = new URLSearchParams(location.search);
document.getElementById('stage').value = params.get('stage') || '615';
document.getElementById('cand').value = params.get('candidate') || '';
document.getElementById('cell').value = params.get('cell') || '';
const COLORS = {model: [0.78, 0.72, 0.62, 1.0], h: [0.30, 0.80, 0.40, 0.45], e: [0.35, 0.55, 0.95, 0.45]};
let layers = {}, box = null;
let cam = {yaw: 0.8, pitch: 0.6, dist: 5000, tx: 0, ty: 0, tz: 0};

function shader(type, src){
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}
const prog = gl.createProgram();
gl.attachShader(prog, shader(gl.VERTEX_SHADER, `
attribute vec3 pos; attribute vec3 nrm; uniform mat4 mvp; varying vec3 vn; varying float vy;
void main(){ vn = nrm; vy = pos.y; gl_Position = mvp * vec4(pos, 1.0); }`));
gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, `
precision mediump float; varying vec3 vn; varying float vy; uniform vec4 color; uniform vec2 yr;
void main(){
  float light = 0.35 + 0.65 * abs(dot(normalize(vn), normalize(vec3(0.4, 1.0, 0.3))));
  float t = clamp((vy - yr.x) / max(yr.y - yr.x, 1.0), 0.0, 1.0);
  gl_FragColor = vec4(color.rgb * light * (0.75 + 0.35 * t), color.a);
}`));
gl.linkProgram(prog); gl.useProgram(prog);
const loc = {pos: gl.getAttribLocation(prog, 'pos'), nrm: gl.getAttribLocation(prog, 'nrm'),
  mvp: gl.getUniformLocation(prog, 'mvp'), color: gl.getUniformLocation(prog, 'color'), yr: gl.getUniformLocation(prog, 'yr')};

const pprog = gl.createProgram();
gl.attachShader(pprog, shader(gl.VERTEX_SHADER, `
attribute vec3 pos; attribute vec3 col; uniform mat4 mvp; varying vec3 vc;
void main(){ vc = col; gl_Position = mvp * vec4(pos, 1.0); gl_PointSize = 7.0; }`));
gl.attachShader(pprog, shader(gl.FRAGMENT_SHADER, `
precision mediump float; varying vec3 vc;
void main(){ vec2 d = gl_PointCoord - vec2(0.5); if (dot(d, d) > 0.25) discard; gl_FragColor = vec4(vc, 1.0); }`));
gl.linkProgram(pprog);
const ploc = {pos: gl.getAttribLocation(pprog, 'pos'), col: gl.getAttribLocation(pprog, 'col'), mvp: gl.getUniformLocation(pprog, 'mvp')};
const GROUP_COLORS = {enemy: [0.9, 0.28, 0.3], npc: [0.27, 0.65, 0.35], placeable: [0.31, 0.55, 1.0],
  light: [0.96, 0.85, 0.04], target_only: [0.54, 0.58, 0.64]};
const ROLE_COLORS = {entry: [1, 1, 1], autosave: [0.49, 0.88, 1.0], restart: [1.0, 0.56, 0.82]};
let points = null;

async function loadPoints(stage){
  points = null;
  if (!document.getElementById('lpts').checked) return 0;
  const pos = [], col = [];
  if (stage === 100){
    // The open world has too many placements to draw; show only what the candidates add.
    const ids = document.getElementById('cand').value.replace(/[^0-9a-f,]/g, '');
    if (!ids) return 0;
    const r = await fetch('/api/candidate_points?ids=' + ids);
    if (!r.ok) return 0;
    for (const p of await r.json()){
      pos.push(...p.position); col.push(...(GROUP_COLORS[p.group] || [0.3, 0.9, 0.95]));
    }
  } else {
  const r = await fetch('/api/scene/' + stage);
  if (!r.ok) return 0;
  const scene = await r.json();
  for (const p of scene.placements){
    if (p.position[0] === null) continue;
    pos.push(...p.position); col.push(...(GROUP_COLORS[p.group] || [1, 1, 1]));
  }
  for (const s of scene.start_points || []){
    if (!s.used) continue;
    pos.push(...s.position); col.push(...ROLE_COLORS[s.role]);
  }
  }
  if (!pos.length) return 0;
  const pb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pos), gl.STATIC_DRAW);
  const cb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, cb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(col), gl.STATIC_DRAW);
  points = {pb, cb, count: pos.length / 3};
  return points.count;
}

function normals(p){
  const n = new Float32Array(p.length);
  for (let i = 0; i < p.length; i += 9){
    const ux = p[i+3]-p[i], uy = p[i+4]-p[i+1], uz = p[i+5]-p[i+2];
    const vx = p[i+6]-p[i], vy = p[i+7]-p[i+1], vz = p[i+8]-p[i+2];
    let nx = uy*vz-uz*vy, ny = uz*vx-ux*vz, nz = ux*vy-uy*vx;
    const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
    for (let k = 0; k < 9; k += 3){ n[i+k] = nx; n[i+k+1] = ny; n[i+k+2] = nz; }
  }
  return n;
}

function upload(name, positions){
  const pb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pb); gl.bufferData(gl.ARRAY_BUFFER, positions, gl.STATIC_DRAW);
  const nb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, nb); gl.bufferData(gl.ARRAY_BUFFER, normals(positions), gl.STATIC_DRAW);
  layers[name] = {pb, nb, count: positions.length / 3};
}

function mul(a, b){
  const o = new Float32Array(16);
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++){
    let s = 0; for (let k = 0; k < 4; k++) s += a[k*4+j] * b[i*4+k]; o[i*4+j] = s;
  }
  return o;
}
function perspective(fov, aspect, near, far){
  const f = 1 / Math.tan(fov / 2), r = 1 / (near - far);
  return new Float32Array([f/aspect,0,0,0, 0,f,0,0, 0,0,(far+near)*r,-1, 0,0,2*far*near*r,0]);
}
function lookAt(e, t){
  let zx = e[0]-t[0], zy = e[1]-t[1], zz = e[2]-t[2]; let l = Math.hypot(zx, zy, zz); zx /= l; zy /= l; zz /= l;
  let xx = zz, xy = 0, xz = -zx; l = Math.hypot(xx, xz) || 1; xx /= l; xz /= l;
  const yx = zy*xz - zz*xy, yy = zz*xx - zx*xz, yz = zx*xy - zy*xx;
  return new Float32Array([xx,yx,zx,0, xy,yy,zy,0, xz,yz,zz,0,
    -(xx*e[0]+xy*e[1]+xz*e[2]), -(yx*e[0]+yy*e[1]+yz*e[2]), -(zx*e[0]+zy*e[1]+zz*e[2]), 1]);
}

function draw(){
  canvas.width = wrap.clientWidth; canvas.height = wrap.clientHeight;
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.clearColor(0.08, 0.09, 0.10, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  if (!box) return;
  const eye = [cam.tx + cam.dist * Math.cos(cam.pitch) * Math.sin(cam.yaw), cam.ty + cam.dist * Math.sin(cam.pitch),
               cam.tz + cam.dist * Math.cos(cam.pitch) * Math.cos(cam.yaw)];
  const mvp = mul(perspective(0.9, canvas.width / canvas.height, cam.dist / 500, cam.dist * 50), lookAt(eye, [cam.tx, cam.ty, cam.tz]));
  gl.uniformMatrix4fv(loc.mvp, false, mvp);
  gl.uniform2f(loc.yr, box.lo[1], box.hi[1]);
  gl.enable(gl.DEPTH_TEST);
  for (const name of ['model', 'h', 'e']){
    const layer = layers[name];
    if (!layer || !document.getElementById('l' + name).checked) continue;
    const c = COLORS[name];
    if (c[3] < 1){ gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); }
    else { gl.disable(gl.BLEND); gl.depthMask(true); }
    gl.uniform4fv(loc.color, c);
    gl.bindBuffer(gl.ARRAY_BUFFER, layer.pb); gl.enableVertexAttribArray(loc.pos); gl.vertexAttribPointer(loc.pos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, layer.nb); gl.enableVertexAttribArray(loc.nrm); gl.vertexAttribPointer(loc.nrm, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, layer.count);
  }
  gl.depthMask(true);
  gl.disable(gl.BLEND);
  if (points && document.getElementById('lpts').checked){
    gl.useProgram(pprog);
    gl.uniformMatrix4fv(ploc.mvp, false, mvp);
    gl.disableVertexAttribArray(loc.nrm);
    gl.bindBuffer(gl.ARRAY_BUFFER, points.pb); gl.enableVertexAttribArray(ploc.pos); gl.vertexAttribPointer(ploc.pos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, points.cb); gl.enableVertexAttribArray(ploc.col); gl.vertexAttribPointer(ploc.col, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.POINTS, 0, points.count);
    gl.disableVertexAttribArray(ploc.col);
    gl.useProgram(prog);
  }
}

async function load(){
  const out = document.getElementById('status');
  const stage = parseInt(document.getElementById('stage').value), cand = document.getElementById('cand').value.replace(/[^0-9a-f,]/g, '').replace(/,+/g, ',').replace(/^,|,$/g, '');
  const extent = parseInt(document.getElementById('extent').value) || 50000;
  layers = {}; box = null; const notes = [];
  for (const name of ['model', 'h', 'e']){
    if (!document.getElementById('l' + name).checked && name !== 'model') continue;
    out.textContent = 'loading ' + name + '…';
    let url = `/api/mesh/${stage}?layer=${name}&extent=${extent}`;
    const above = document.getElementById('above').value.trim();
    if (/^-?[0-9]{1,8}$/.test(above)) url += '&above=' + above;
    const cell = document.getElementById('cell').value.trim();
    if (/^[0-9]{1,3}m[0-9]{1,3}n$/.test(cell)) url += '&cell=' + cell;
    if (cand) url += '&candidate=' + encodeURIComponent(cand);
    const r = await fetch(url);
    if (!r.ok){ const body = await r.json(); notes.push(name + ': ' + (body.message || body.error)); continue; }
    const stats = JSON.parse(r.headers.get('X-Preview-Stats'));
    upload(name, new Float32Array(await r.arrayBuffer()));
    notes.push(`${name}: ${stats.triangles} triangles` + (stats.decimation > 1 ? ` (1/${stats.decimation})` : '') +
      (stats.skipped_large_triangles ? `, ${stats.skipped_large_triangles} in wide meshes skipped` : '') +
      (stats.cut_away_triangles ? `, ${stats.cut_away_triangles} cut away` : ''));
    if (name === 'model' || !box) box = {lo: stats.box_min, hi: stats.box_max};
  }
  const shown = await loadPoints(stage);
  if (shown) notes.push(stage === 100 ? `${shown} points the candidates add (placements, objects, waypoints)` : `${shown} placements and start positions (installed files)`);
  if (box){
    cam.tx = (box.lo[0] + box.hi[0]) / 2; cam.ty = (box.lo[1] + box.hi[1]) / 2; cam.tz = (box.lo[2] + box.hi[2]) / 2;
    cam.dist = Math.max(box.hi[0] - box.lo[0], box.hi[2] - box.lo[2], 1000) * 0.9;
  }
  out.innerHTML = notes.map(n => '<div>' + n.replace(/[&<>]/g, '') + '</div>').join('') + (cand ? '<div>showing candidate ' + cand.replace(/[^0-9a-f,]/g, '').replace(/,/g, ', ') + '</div>' : '');
  draw();
}

let drag = null;
canvas.addEventListener('contextmenu', e => e.preventDefault());
canvas.addEventListener('mousedown', e => { drag = {x: e.clientX, y: e.clientY, pan: e.shiftKey || e.button === 2}; });
window.addEventListener('mouseup', () => { drag = null; });
window.addEventListener('mousemove', e => {
  if (!drag) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY;
  if (drag.pan){
    const s = cam.dist / 800;
    cam.tx -= (Math.cos(cam.yaw) * dx) * s; cam.tz += (Math.sin(cam.yaw) * dx) * s; cam.ty += dy * s;
  } else {
    cam.yaw -= dx * 0.008; cam.pitch = Math.max(-1.5, Math.min(1.5, cam.pitch + dy * 0.008));
  }
  draw();
});
canvas.addEventListener('wheel', e => { e.preventDefault(); cam.dist *= e.deltaY < 0 ? 0.85 : 1/0.85; draw(); });
window.addEventListener('resize', draw);
for (const id of ['lmodel', 'lh', 'le']) document.getElementById(id).onchange = () => layers[id.slice(1)] ? draw() : load();
document.getElementById('lpts').onchange = () => points ? draw() : load();
document.getElementById('load').onclick = load;
load();
</script>
"""


def list_stages():
    from ddda_mcp.assets import native_root

    root = native_root(CONFIG)
    stages = set()
    for pattern in ("rom/stage/**/*.arc", "rom/dl1/**/*.arc"):
        for path in root.glob(pattern):
            row = classify(path.relative_to(root).as_posix())
            if row and row["stage"] is not None and row["domain"] in {"stage", "dl1"}:
                stages.add(row["stage"])
    return sorted(stages)


def new_ground(body):
    """Build new ground candidates from the page's area, hills and choices; optionally record them by name."""
    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    stage, name = body.get("stage"), body.get("name")
    if not isinstance(stage, int) or isinstance(stage, bool) or not 0 <= stage <= 999:
        raise ToolFailure("invalid_parameters", "Expected a stage number.")
    numbers = [body.get(k) for k in ("size_x", "size_z", "uv_repeat", "wall_inset")] + list(
        body.get("origin") or [None]
    )
    if len(body.get("origin") or []) != 2 or not all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in numbers
    ):
        raise ToolFailure(
            "invalid_parameters", "Expected numeric size_x, size_z, origin [x, z], uv_repeat, wall_inset."
        )
    if not all(abs(v) <= 1e7 for v in body["origin"]):
        raise ToolFailure("invalid_parameters", "origin is out of bounds.")
    if not (
        0 < body["size_x"] <= 1e6
        and 0 < body["size_z"] <= 1e6
        and 0 < body["uv_repeat"] <= 1000
        and 0 <= body["wall_inset"] <= 1000
    ):
        raise ToolFailure("invalid_parameters", "Size, texture repeats or wall inset are out of bounds.")
    x0, z0 = body["origin"]
    spec = {
        "model": body.get("model"),
        "heights": body.get("heights"),
        "size_x": body["size_x"],
        "size_z": body["size_z"],
        "origin": [x0, z0],
        "uv_repeat": body["uv_repeat"],
        "template_mesh": body.get("template_mesh"),
        "remove_meshes": body.get("remove_meshes") or [],
        "collision": body.get("collision") or [],
        "cut_regions": [
            {"x_min": x0, "x_max": x0 + body["size_x"], "z_min": z0, "z_max": z0 + body["size_z"]}
        ]
        if body.get("cut")
        else [],
        "cut_touching": bool(body.get("cut_touching")),
        "navigation": bool(body.get("navigation")),
        "wall_inset": body["wall_inset"],
        "reseat_placements": bool(body.get("reseat")),
        "snap_start_points": bool(body.get("snap")),
        "edge_blend": body.get("edge_blend") or 0.0,
        "drape_waypoints": bool(body.get("drape")),
        "redraw_map": bool(body.get("redraw_map")),
        "cell": body.get("cell") if isinstance(body.get("cell"), str) else None,
    }
    if not isinstance(spec["model"], str) or not isinstance(spec["template_mesh"], int):
        raise ToolFailure("invalid_parameters", "Choose a model and a material mesh.")
    if not isinstance(spec["collision"], list) or not all(isinstance(c, str) for c in spec["collision"]):
        raise ToolFailure("invalid_parameters", "Collision entries are names.")
    with LOCK:
        CONFIG.require_development()
        if name is not None:
            candidate_record_path(RECORDS, name)
        assets = Assets(CONFIG, Artifacts(CONFIG))
        result = replace_stage_ground(assets, CONFIG, stage, spec)
        result["record"] = None
        if name:
            edit = (
                f"New ground over x {x0:.0f}..{x0 + body['size_x']:.0f}, z {z0:.0f}..{z0 + body['size_z']:.0f} "
                f"in stage {stage} (viewer), meshes removed {spec['remove_meshes']}."
            )
            save_candidate_record(RECORDS, name, result, edit)
            result["record"] = name
    print(f"new ground built: {[a['repacked_archive_id'] for a in result['archives']]}")
    return result


def new_land_request(body):
    """Build new land in empty registered cells from the page's form and hills."""
    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    hills = body.get("hills") or []
    if not isinstance(hills, list) or not all(isinstance(h, dict) for h in hills) or len(hills) > 32:
        raise ToolFailure("invalid_parameters", "Hills are up to 32 objects.")
    spec = {
        "cell": body.get("cell"),
        "donor_cell": body.get("donor_cell"),
        "cells_m": body.get("cells_m", 1),
        "cells_n": body.get("cells_n", 1),
        "base_height": body.get("base_height"),
        "hills": [{k: h.get(k) for k in ("x", "z", "height", "radius")} for h in hills],
        "edge_blend": body.get("edge_blend") or 0.0,
        "layout_donor": body.get("layout_donor"),
        "waypoints": body.get("waypoints") is True,
        "keep_set_numbers": body.get("keep_set_numbers") is True,
        "minimap": body.get("minimap") is not False,
        "link_waypoints": body.get("link_waypoints") is not False,
        "bridge_old_ground": body.get("bridge_old_ground") is True,
        "ambience": body.get("ambience") is True,
        "map": body.get("map") is True,
        "materials": "auto" if body.get("materials") == "auto" else None,
        "ground": "donor" if body.get("ground") == "donor" else "host",
        "name": body.get("place_name") if isinstance(body.get("place_name"), str) else None,
        "shape_from": body.get("shape_from") if isinstance(body.get("shape_from"), str) else None,
        "grass": body["grass"] if body.get("grass") is True or isinstance(body.get("grass"), dict) else None,
        "forest": body["forest"] if isinstance(body.get("forest"), dict) else None,
        "towers": body["towers"] if isinstance(body.get("towers"), list) else None,
        "scenery": body["scenery"] if isinstance(body.get("scenery"), list) else None,
        "far_view": body.get("far_view") is True,
    }
    if isinstance(body.get("landform"), dict):
        spec["landform"] = body["landform"]
    entrance = body.get("entrance")
    if entrance is not None:
        if not isinstance(entrance, dict) or not isinstance(entrance.get("door"), dict):
            raise ToolFailure("invalid_parameters", "entrance needs a door.")
        spec["entrance"] = {
            k: entrance[k] for k in ("door", "arrive", "angle", "back") if entrance.get(k) is not None
        }
    guards = body.get("guards")
    if guards is not None:
        if not isinstance(guards, list) or not all(isinstance(g, dict) for g in guards):
            raise ToolFailure("invalid_parameters", "guards is a list of {set, at}.")
        spec["guards"] = [
            {k: g[k] for k in ("set", "at", "radius", "any_hour", "cell") if g.get(k) is not None}
            for g in guards
        ]
    for key, default in (
        ("uv_repeat", 8.0),
        ("spacing", 540.0),
        ("max_slope", 1.0),
        ("walkable", 0.45),
        ("bridge_distance", 6000.0),
        ("slope", 0.6),
    ):
        value = body.get(key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            raise ToolFailure("invalid_parameters", f"{key} is a finite number.")
        spec[key] = float(value)
    entries = body.get("layout_entries")
    if entries is not None:
        if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries):
            raise ToolFailure("invalid_parameters", "layout_entries are entry names.")
        spec["layout_entries"] = entries
    layouts = body.get("layouts")
    if layouts is not None:
        if not isinstance(layouts, list) or len(layouts) > 16:
            raise ToolFailure("invalid_parameters", "layouts is a list.")
        clean = []
        for item in layouts:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("cell"), str)
                or not isinstance(item.get("donor"), str)
            ):
                raise ToolFailure("invalid_parameters", "A layout names its cell and donor.")
            names = item.get("entries")
            if names is not None and (
                not isinstance(names, list) or not all(isinstance(e, str) for e in names)
            ):
                raise ToolFailure("invalid_parameters", "Layout entries are entry names.")
            clean.append(
                {
                    "cell": item["cell"],
                    "donor": item["donor"],
                    "entries": names,
                    "keep_set_numbers": item.get("keep_set_numbers") is True,
                }
            )
        spec["layouts"] = clean
    props = body.get("props")
    if props is not None:
        if not isinstance(props, list) or len(props) > 16:
            raise ToolFailure("invalid_parameters", "props is a list.")
        for item in props:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("cell"), str)
                or not isinstance(item.get("donor"), str)
            ):
                raise ToolFailure("invalid_parameters", "A props entry names its cell and donor.")
        spec["props"] = [{"cell": item["cell"], "donor": item["donor"]} for item in props]
    if not all(isinstance(spec[k], str) for k in ("cell", "donor_cell")) or (
        spec["layout_donor"] is not None and not isinstance(spec["layout_donor"], str)
    ):
        raise ToolFailure("invalid_parameters", "Cells are given as text like 48m48n.")
    if not all(type(spec[k]) is int for k in ("cells_m", "cells_n")):
        raise ToolFailure("invalid_parameters", "The block size is whole numbers.")
    blend = spec["edge_blend"]
    if not isinstance(blend, (int, float)) or isinstance(blend, bool):
        raise ToolFailure("invalid_parameters", "edge_blend is a number.")
    name = body.get("name")
    with LOCK:
        CONFIG.require_development()
        if name is not None:
            candidate_record_path(RECORDS, name)
        assets = Assets(CONFIG, Artifacts(CONFIG))
        result = new_land(assets, CONFIG, spec)
        result["record"] = None
        if name:
            save_candidate_record(
                RECORDS,
                name,
                {"stage": 100, "archives": result["archives"]},
                f"New land from {spec['cell']}, {spec['cells_m']} by {spec['cells_n']} cells (viewer).",
            )
            result["record"] = name
    print(f"new land built: {len(result['archives'])} archives")
    return result


APP = None


def trial_app():
    """The application object whose journaled profiles and save backups put a candidate into the game."""
    global APP
    if APP is None:
        from ddda_mcp.server import Application

        APP = Application(CONFIG)
    return APP


def trial_request(path, body):
    from ddda_mcp import map_candidates

    CONFIG.require_development()
    app = trial_app()
    if path == "/api/trial/restore":
        return map_candidates.restore(CONFIG, app.mods, app.saves)
    name = body.get("name") if isinstance(body, dict) else None
    if not isinstance(name, str):
        raise ToolFailure("invalid_parameters", "Expected a candidate name.")
    if path == "/api/trial/check":
        return map_candidates.check(CONFIG, app.assets, name)
    return map_candidates.apply(CONFIG, app.assets, app.mods, app.saves, name=name)


def monster_request(path, body):
    """Save a monster definition, or build a pack of one and save it as a candidate."""
    from ddda_mcp import map_candidates, monsters

    CONFIG.require_development()
    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    assets = Assets(CONFIG, Artifacts(CONFIG))
    if path == "/api/monster/create":
        allowed = {"scale", "hp", "attack", "defence", "magic", "magic_defence", "experience", "sense"}
        changes = {key: body.get(key) for key in allowed}
        return monsters.create(
            CONFIG,
            assets,
            body.get("name"),
            body.get("source"),
            body.get("record"),
            body.get("cell"),
            **changes,
        )
    key = body.get("save_as")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,23}", key):
        raise ToolFailure("invalid_parameters", "save as is a name of letters, digits and _ (at most 24).")
    at = body.get("at")
    full = monsters.spawn(
        assets,
        CONFIG,
        body.get("name"),
        at,
        body.get("count", 1),
        body.get("spacing", 300.0),
        body.get("any_hour") is not False,
    )
    pairs = [{"target": a["target"], "archive_id": a["repacked_archive_id"]} for a in full["archives"]]
    note = map_candidates.save(
        CONFIG, assets, key, 100, pairs, f"{full['count']} x monster {full['monster']} at {at}"
    )
    return {
        "monster": full["monster"],
        "count": full["count"],
        "set": full["set"],
        "positions": full["positions"],
        "warnings": full["warnings"],
        "candidate": note,
    }


def load_examples():
    """The example specs the form can be filled from."""
    from ddda_mcp.map_examples import EXAMPLES

    return {key: item["spec"] for key, item in EXAMPLES.items()}


def relief_request(body):
    """A shaded picture of the ground a land form would have: base height, hills and a generated landform."""
    import base64

    from ddda_mcp.landforms import relief, relief_image

    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    sea = body.get("sea")
    shape = relief(
        body.get("cell"),
        body.get("cells_m", 1),
        body.get("cells_n", 1),
        body.get("base_height") or 0.0,
        body.get("hills") or [],
        body.get("landform") if isinstance(body.get("landform"), dict) else None,
        sea,
    )
    w, h, pixels = relief_image(shape, sea)
    del shape["grid"]
    shape["png"] = base64.b64encode(png(w, h, pixels)).decode()
    if shape["land_share"] is None:
        shape["land_share"] = 1.0
    return shape


def scenery_area_request(body):
    """Rebuild scenery cells as a new area from the page's form and hills."""
    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    hills = body.get("hills") or []
    if not isinstance(hills, list) or not all(isinstance(h, dict) for h in hills) or len(hills) > 32:
        raise ToolFailure("invalid_parameters", "Hills are up to 32 objects.")
    spec = {
        "cell": body.get("cell"),
        "cells_m": body.get("cells_m", 1),
        "cells_n": body.get("cells_n", 1),
        "hills": [{k: h.get(k) for k in ("x", "z", "height", "radius")} for h in hills],
    }
    if body.get("base_height") is not None:
        spec["base_height"] = body["base_height"]
    if body.get("materials") == "auto":
        spec["materials"] = "auto"
    spec["map"] = body.get("map") is True
    spec["far_view"] = body.get("far_view") is True
    if body.get("grass") is True or isinstance(body.get("grass"), dict):
        spec["grass"] = body["grass"]
    if isinstance(body.get("forest"), dict):
        spec["forest"] = body["forest"]
    if isinstance(body.get("towers"), list):
        spec["towers"] = body["towers"]
    if isinstance(body.get("scenery"), list):
        spec["scenery"] = body["scenery"]
    if isinstance(body.get("landform"), dict):
        spec["landform"] = body["landform"]
    if isinstance(body.get("ground_from"), str) and body["ground_from"].strip():
        spec["ground_from"] = body["ground_from"].strip()
    if isinstance(body.get("place_name"), str) and body["place_name"].strip():
        spec["name"] = body["place_name"]
    props = body.get("props")
    if props is not None:
        if not isinstance(props, list) or not all(
            isinstance(p, dict) and isinstance(p.get("cell"), str) and isinstance(p.get("donor"), str)
            for p in props
        ):
            raise ToolFailure("invalid_parameters", "A props entry names its cell and donor.")
        spec["props"] = [{"cell": p["cell"], "donor": p["donor"]} for p in props]
    for key, default in (("edge_blend", 2500.0), ("uv_repeat", 8.0), ("slope", 0.6)):
        value = body.get(key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            raise ToolFailure("invalid_parameters", f"{key} is a finite number.")
        spec[key] = float(value)
    entrance = body.get("entrance")
    if entrance is not None:
        if not isinstance(entrance, dict) or not isinstance(entrance.get("door"), dict):
            raise ToolFailure("invalid_parameters", "entrance needs a door.")
        spec["entrance"] = {
            k: entrance[k] for k in ("door", "arrive", "angle", "back") if entrance.get(k) is not None
        }
    guards = body.get("guards")
    if guards is not None:
        if not isinstance(guards, list) or not all(isinstance(g, dict) for g in guards):
            raise ToolFailure("invalid_parameters", "guards is a list of {set, at}.")
        spec["guards"] = [
            {k: g[k] for k in ("set", "at", "radius", "any_hour", "cell") if g.get(k) is not None}
            for g in guards
        ]
    name = body.get("name")
    with LOCK:
        CONFIG.require_development()
        if name is not None:
            candidate_record_path(RECORDS, name)
        assets = Assets(CONFIG, Artifacts(CONFIG))
        result = scenery_area(assets, CONFIG, spec)
        result["record"] = None
        if name:
            save_candidate_record(
                RECORDS,
                name,
                {"stage": 100, "archives": result["archives"]},
                f"Scenery area on {', '.join(result['cells'])} (viewer).",
            )
            result["record"] = name
    print(f"scenery area built: {len(result['archives'])} archives")
    return result


def new_region(body):
    """Build a world-region candidate from the page's cell block and hills over the current ground."""
    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    m_range, n_range, name = body.get("m_range"), body.get("n_range"), body.get("name")
    if not all(
        isinstance(r, list) and len(r) == 2 and all(type(v) is int for v in r) for r in (m_range, n_range)
    ):
        raise ToolFailure("invalid_parameters", "Expected m_range and n_range as two whole numbers each.")
    hills = body.get("hills") or []
    if not isinstance(hills, list) or not all(isinstance(h, dict) for h in hills):
        raise ToolFailure("invalid_parameters", "Hills are objects.")
    blend = body.get("edge_blend") or 0.0
    if not isinstance(blend, (int, float)) or isinstance(blend, bool):
        raise ToolFailure("invalid_parameters", "edge_blend is a number.")
    with LOCK:
        CONFIG.require_development()
        if name is not None:
            candidate_record_path(RECORDS, name)
        assets = Assets(CONFIG, Artifacts(CONFIG))
        if not (0 <= m_range[0] <= m_range[1] <= 99 and 0 <= n_range[0] <= n_range[1] <= 99):
            raise ToolFailure("invalid_parameters", "Cell ranges are [first, last] within 0..99.")
        if m_range[1] - m_range[0] > 3 or n_range[1] - n_range[0] > 3:
            raise ToolFailure("invalid_parameters", "A region is at most 4 by 4 cells.")
        heights, _stats = region_heights(CONFIG, m_range, n_range, hills)
        result = replace_world_region(
            assets,
            CONFIG,
            {
                "m_range": m_range,
                "n_range": n_range,
                "heights": heights,
                "edge_blend": blend,
                "drape_waypoints": True,
                "reseat_placements": True,
                "snap_start_points": True,
            },
        )
        result["record"] = None
        if name:
            save_candidate_record(
                RECORDS,
                name,
                {"stage": 100, "archives": result["archives"]},
                f"World region m {m_range}, n {n_range} (viewer).",
            )
            result["record"] = name
    print(f"region built: {len(result['archives'])} archives")
    return result


def sculpt(body):
    """Build private sculpt archives from the page's brushes; optionally record them under a name."""
    stage, brushes, name = body.get("stage"), body.get("brushes"), body.get("name")
    if not isinstance(stage, int) or not 0 <= stage <= 999 or not isinstance(brushes, list):
        raise ToolFailure("invalid_parameters", "Expected a stage number and a brushes list.")
    if not 1 <= len(brushes) <= 32 or not all(isinstance(b, dict) for b in brushes):
        raise ToolFailure("invalid_parameters", "Give 1-32 brushes.")
    allowed = {"x", "z", "radius", "height", "level", "strength", "inner_radius", "min_y", "max_y"}
    brushes = [{k: v for k, v in b.items() if k in allowed and v is not None} for b in brushes]
    with LOCK:
        CONFIG.require_development()
        if name is not None:
            sculpt_record_path(RECORDS, name)
        assets = Assets(CONFIG, Artifacts(CONFIG))
        result = sculpt_report(assets, CONFIG, stage, brushes)
        result["record"] = None
        if name and result["consistent"]:
            save_sculpt_record(RECORDS, name, result, brushes)
            result["record"] = name
    print(f"sculpt built: {[a['repacked_archive_id'] for a in result['archives']]}")
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, content_type="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        """Refuse requests whose Host is not this loopback server (DNS rebinding)."""
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def do_GET(self):  # noqa: N802 (stdlib API name)
        if not self.local_host():
            return self.send(403, b'{"error":"forbidden"}')
        try:
            if self.path == "/":
                page = PAGE.replace("__TOKEN__", TOKEN)
                return self.send(200, page.encode(), "text/html; charset=utf-8")
            match = re.fullmatch(
                r"/api/candidate_points\?ids=([0-9a-f]{32}(?:,[0-9a-f]{32}){0,31})", self.path
            )
            if match:
                with LOCK:
                    assets = Assets(CONFIG, Artifacts(CONFIG))
                    found = candidate_points(assets, match.group(1).split(","))
                return self.send(200, json.dumps(found).encode())
            if self.path == "/api/trial/status":
                from ddda_mcp import map_candidates

                app = trial_app()
                return self.send(
                    200, json.dumps(map_candidates.status(CONFIG, app.mods, app.saves), default=str).encode()
                )
            match = re.fullmatch(r"/api/trial/list\?offset=(\d{1,6})&query=([A-Za-z0-9_]{0,24})", self.path)
            if match:
                from ddda_mcp import map_candidates

                found = map_candidates.listing(CONFIG, None, False, match.group(2), int(match.group(1)), 25)
                return self.send(200, json.dumps(found).encode())
            match = re.fullmatch(r"/api/monster/bases(?:/([0-9]{2}m[0-9]{2}n))?", self.path)
            if match:
                from ddda_mcp import monsters

                with LOCK:
                    found = monsters.bases(CONFIG, Assets(CONFIG, Artifacts(CONFIG)), match.group(1))
                return self.send(200, json.dumps(found).encode())
            if self.path == "/api/monster/list":
                from ddda_mcp import monsters

                return self.send(200, json.dumps(monsters.listing(CONFIG)).encode())
            if self.path == "/api/examples":
                return self.send(200, json.dumps(load_examples()).encode())
            if self.path == "/api/world_cells":
                return self.send(200, json.dumps(world_cells(CONFIG)).encode())
            match = re.fullmatch(r"/api/lot_entries/([0-9]{2}m[0-9]{2}n)", self.path)
            if match:
                return self.send(200, json.dumps(layout_entries(CONFIG, match.group(1))).encode())
            if self.path == "/3d" or self.path.startswith("/3d?"):
                return self.send(200, PAGE3D.encode(), "text/html; charset=utf-8")
            match = re.fullmatch(
                r"/api/mesh/(\d{1,3})\?layer=(model|h|e)&extent=(\d{1,8})(?:&above=(-?\d{1,8}))?(?:&cell=(\d{1,3}m\d{1,3}n))?(?:&candidate=([0-9a-f]{32}(?:(?:,|%2C)[0-9a-f]{32}){0,31}))?",
                self.path,
            )
            if match:
                stage, layer, extent, above, cell, candidate = match.groups()
                candidate = re.findall(r"[0-9a-f]{32}", candidate) if candidate else None
                with LOCK:
                    assets = Assets(CONFIG, Artifacts(CONFIG))
                    body, stats = stage_triangles(
                        CONFIG,
                        assets,
                        int(stage),
                        layer,
                        candidate,
                        float(extent),
                        above=None if above is None else float(above),
                        cell=cell,
                    )
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(body)))
                self.send_header(
                    "X-Preview-Stats", json.dumps({k: v for k, v in stats.items() if k != "sources"})
                )
                self.end_headers()
                self.wfile.write(body)
                return None
            if self.path == "/api/stages":
                return self.send(200, json.dumps(list_stages()).encode())
            match = re.fullmatch(r"/api/scene/(\d{1,3})", self.path)
            if match:
                stage = int(match.group(1))
                with LOCK:
                    if stage not in SCENES:
                        SCENES[stage] = build_scene(CONFIG, stage)
                        print(f"scene {stage}: {scene_summary(SCENES[stage])}")
                return self.send(200, json.dumps(SCENES[stage]).encode())
            match = re.fullmatch(r"/api/geometry/(\d{1,3})", self.path)
            if match:
                stage = int(match.group(1))
                key = ("geometry", stage)
                with LOCK:
                    if key not in TILES:
                        TILES[key] = json.dumps(stage_geometry(CONFIG, stage)).encode()
                return self.send(200, TILES[key])
            match = re.fullmatch(r"/api/ground/(\d{1,3})(?:\?cell=(\d{1,3}m\d{1,3}n))?", self.path)
            if match:
                with LOCK:
                    result = ground_options(CONFIG, int(match.group(1)), match.group(2))
                return self.send(200, json.dumps(result).encode())
            match = re.fullmatch(r"/api/navigation/(\d{1,3})", self.path)
            if match:
                stage = int(match.group(1))
                key = ("navigation", stage)
                with LOCK:
                    if key not in TILES:
                        TILES[key] = json.dumps(stage_navigation(CONFIG, stage)).encode()
                return self.send(200, TILES[key])
            match = re.fullmatch(r"/api/collision/(\d{1,3})", self.path)
            if match:
                stage = int(match.group(1))
                key = ("collision", stage)
                with LOCK:
                    if key not in TILES:
                        TILES[key] = json.dumps(stage_collision(CONFIG, stage)).encode()
                return self.send(200, TILES[key])
            match = re.fullmatch(r"/api/height/(\d{1,3})\?x=(-?\d{1,8})&z=(-?\d{1,8})", self.path)
            if match:
                stage, x, z = (int(g) for g in match.groups())
                with LOCK:
                    result = ground_heights(CONFIG, stage, float(x), float(z), GROUND)
                return self.send(200, json.dumps(result).encode())
            match = re.fullmatch(r"/api/tile/(\d{1,3})/(\d{1,3})/(\d{1,3})\.png", self.path)
            if match:
                key = tuple(int(g) for g in match.groups())
                with LOCK:
                    if key not in TILES:
                        w, h, rgba = minimap_tile(CONFIG, *key)
                        TILES[key] = png(w, h, rgba)
                return self.send(200, TILES[key], "image/png")
            return self.send(404, b'{"error":"not_found"}')
        except ToolFailure as exc:
            return self.send(404, json.dumps({"error": exc.code, "message": str(exc)}).encode())
        except Exception as exc:  # pragma: no cover - surface errors to the page
            return self.send(500, json.dumps({"error": "internal", "message": str(exc)[:200]}).encode())

    def do_POST(self):  # noqa: N802 (stdlib API name)
        # The page embeds a per-run token; other origins cannot read it, so they cannot post.
        if (
            not self.local_host()
            or self.path
            not in (
                "/api/candidate",
                "/api/sculpt",
                "/api/new_ground",
                "/api/new_region",
                "/api/new_land",
                "/api/relief",
                "/api/trial/check",
                "/api/trial/apply",
                "/api/trial/restore",
                "/api/monster/create",
                "/api/monster/spawn",
                "/api/scenery_area",
            )
            or not secrets.compare_digest(self.headers.get("X-Viewer-Token", ""), TOKEN)
        ):
            return self.send(403, b'{"error":"forbidden"}')
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 2 <= length <= 1_000_000:
                return self.send(
                    400, b'{"error":"invalid_parameters","message":"Body size is out of bounds."}'
                )
            body = json.loads(self.rfile.read(length))
            if self.path == "/api/sculpt":
                return self.send(200, json.dumps(sculpt(body)).encode())
            if self.path == "/api/new_ground":
                return self.send(200, json.dumps(new_ground(body)).encode())
            if self.path == "/api/new_region":
                return self.send(200, json.dumps(new_region(body)).encode())
            if self.path == "/api/scenery_area":
                return self.send(200, json.dumps(scenery_area_request(body)).encode())
            if self.path.startswith("/api/trial/"):
                with LOCK:
                    return self.send(200, json.dumps(trial_request(self.path, body), default=str).encode())
            if self.path.startswith("/api/monster/"):
                with LOCK:
                    return self.send(200, json.dumps(monster_request(self.path, body)).encode())
            if self.path == "/api/relief":
                return self.send(200, json.dumps(relief_request(body)).encode())
            if self.path == "/api/new_land":
                return self.send(200, json.dumps(new_land_request(body)).encode())
            moves, copies = body.get("moves"), body.get("copies", [])
            if not isinstance(moves, list) or not isinstance(copies, list):
                return self.send(
                    400, b'{"error":"invalid_parameters","message":"Expected moves and copies lists."}'
                )
            with LOCK:
                CONFIG.require_development()
                assets = Assets(CONFIG, Artifacts(CONFIG))
                result = build_move_candidate(assets, GameParameters(assets), moves, copies)
            print(f"candidate built: {[a['repacked_archive_id'] for a in result['archives']]}")
            return self.send(200, json.dumps(result).encode())
        except ToolFailure as exc:
            return self.send(400, json.dumps({"error": exc.code, "message": str(exc)}).encode())
        except (ValueError, AttributeError, TypeError) as exc:
            return self.send(
                400, json.dumps({"error": "invalid_parameters", "message": str(exc)[:200]}).encode()
            )
        except Exception as exc:  # pragma: no cover - surface errors to the page
            return self.send(500, json.dumps({"error": "internal", "message": str(exc)[:200]}).encode())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"stage viewer: http://127.0.0.1:{args.port}/ (private candidates only; Ctrl+C stops)")
    server.serve_forever()


if __name__ == "__main__":
    main()
