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
<title>DDDA stage viewer</title>
<style>
 body { margin:0; font:13px system-ui; background:#14161a; color:#d8dce2; display:flex; height:100vh; }
 #side { width:320px; padding:10px; overflow-y:auto; background:#1c1f26; border-right:1px solid #30343d; }
 #wrap { flex:1; position:relative; }
 canvas { position:absolute; inset:0; width:100%; height:100%; }
 select,label { width:100%; margin-bottom:6px; }
 .k { color:#8a93a3; }
 #detail div { padding:1px 0; }
 .legend span { display:inline-block; width:10px; height:10px; border-radius:5px; margin-right:4px; }
 h3 { margin:8px 0 4px; font-size:13px; }
 #status { color:#8a93a3; margin:6px 0; }
</style>
<div id="side">
 <h3>DDDA stage viewer</h3>
 <select id="stage"></select>
 <div><a id="open3d" href="/3d" target="_blank" style="color:#7ee0ff">open 3D preview</a></div>
 <label><input type="checkbox" id="tiles" checked> minimap tiles (st100)</label>
 <label><input type="checkbox" id="geom"> geometry footprint</label>
 <label><input type="checkbox" id="coll"> collision footprint</label>
 <label><input type="checkbox" id="nav"> navmesh</label>
 <label><input type="checkbox" id="starts" checked> start positions</label>
 <label><input type="checkbox" id="areas" checked> place areas</label>
 <div class="legend">
  <div><span style="background:#e5484d"></span>enemy</div>
  <div><span style="background:#46a758"></span>npc</div>
  <div><span style="background:#4f8cff"></span>placeable</div>
  <div><span style="background:#f5d90a"></span>light</div>
  <div><span style="background:#8a93a3"></span>target-only</div>
  <div><span style="background:#fff;border-radius:0;transform:rotate(45deg)"></span>start position (entry, autosave, restart)</div>
 </div>
 <div id="status">loading…</div>
 <h3>Selection</h3>
 <div id="detail">click a placement</div>
 <div id="mover" style="display:none">
  <div>x <input id="mx" size="9"> y <input id="my" size="9"></div>
  <div>z <input id="mz" size="9"> <button id="queue">queue move</button></div>
  <label><input type="checkbox" id="dragmode"> drag selected placement (x/z)</label>
  <div><button id="copyat">copy to next map click</button></div>
 </div>
 <h3>Queued moves and copies <span id="qcount">0</span></h3>
 <div><button id="build">build private candidate</button> <button id="clear">clear</button></div>
 <div id="result" class="k"></div>
 <h3>Terrain brushes <span id="bcount">0</span></h3>
 <label><input type="checkbox" id="brushmode"> brush mode: click the map to add a brush</label>
 <div><select id="bkind" style="width:auto"><option value="height">raise / lower by</option>
  <option value="level">level to height</option></select> <input id="bh" size="7" value="200"></div>
 <div>radius <input id="br" size="7" value="1500"></div>
 <div>flat top radius <input id="bi" size="7" value="0"></div>
 <div>only between y <input id="bmin" size="6" placeholder="any"> and <input id="bmax" size="6" placeholder="any"></div>
 <div id="ground" class="k"></div>
 <div id="brushes"></div>
 <div>name <input id="bname" size="9" placeholder="optional"></div>
 <div><button id="sculpt">build sculpt candidate</button> <button id="bclear">clear</button></div>
 <div id="sresult" class="k"></div>
 <h3>New ground</h3>
 <div><button id="gload">load stage parts</button> <input id="gcell" size="7" placeholder="cell (st100)"></div>
 <div id="gparts" class="k"></div>
 <div>model <select id="gmodel" style="width:auto"></select></div>
 <div>material from mesh <select id="gtemplate" style="width:auto"></select></div>
 <div class="k">remove meshes</div><div id="gremove"></div>
 <div class="k">add to collision</div><div id="gcoll"></div>
 <div>map clicks <select id="gmode" style="width:auto"><option value="off">do nothing here</option>
  <option value="area">drag the ground area</option><option value="hill">add a hill</option>
  <option value="newcell">pick the new-land cell</option>
  <option value="door">new land: put the way-in door here</option>
  <option value="arrive">new land: arrive here</option>
  <option value="back">new land: put the way back here</option>
  <option value="guard">new land: put the enemies here</option></select></div>
 <div>grid <select id="gside" style="width:auto"><option>17</option><option selected>33</option>
  <option>65</option></select> base height <input id="gbase" size="6" value="0"></div>
 <div>hill height <input id="ghh" size="6" value="200"> radius <input id="ghr" size="6" value="500"></div>
 <div id="ghills"></div>
 <div>texture repeats <input id="guv" size="6" placeholder="auto"></div>
 <div>blend into old ground over <input id="gblend" size="6" placeholder="0"> units at the edge</div>
 <label><input type="checkbox" id="gcut" checked> cut the old floor inside the area</label>
 <label><input type="checkbox" id="gtouch"> also floor triangles that only reach into it (large floors)</label>
 <label><input type="checkbox" id="gnav"> regenerate navmesh, wall inset <input id="ginset" size="4" value="30"></label>
 <label><input type="checkbox" id="greseat" checked> move placements onto the new ground</label>
 <label><input type="checkbox" id="gsnap" checked> move start positions onto the new ground</label>
 <label><input type="checkbox" id="gdrape" checked> open world: move AI waypoints onto the new ground</label>
 <label><input type="checkbox" id="gmap" checked> draw it on the map screen (stages with a measured map)</label>
 <div>name <input id="gname" size="9" placeholder="optional"></div>
 <div><button id="gbuild">build new ground candidate</button> <button id="gclear">clear</button></div>
 <div id="gresult" class="k"></div>
 <h3>World region (stage 100)</h3>
 <div>cells m <input id="rm0" size="3"> to <input id="rm1" size="3">, n <input id="rn0" size="3"> to <input id="rn1" size="3"></div>
 <div class="k">starts from the current ground; the hills above are added; at most 4 by 4 cells</div>
 <div>blend into old ground over <input id="rblend" size="6" value="1500"> name <input id="rname" size="9" placeholder="optional"></div>
 <div><button id="rbuild">build region candidate</button></div>
 <div id="rresult" class="k"></div>
 <h3>New land (stage 100, empty cells)</h3>
 <div class="k">for registered cells that ship no terrain; <button id="lcells">list them</button></div>
 <div>first cell <input id="lcell" size="6" placeholder="48m48n"> block <input id="lcm" size="2" value="1"> by <input id="lcn" size="2" value="1"></div>
 <div>material from <input id="ldonor" size="6" placeholder="49m48n"> height <input id="lbase" size="7" placeholder="auto"></div>
 <div>shape copied from <input id="lshape" size="6" placeholder="flat"> <span class="k">(a cell with land; good with its objects)</span></div>
 <div>fit to the land around over <input id="lblend" size="6" value="3000"></div>
 <div class="k">map clicks "pick the new-land cell" (New ground above) choose the first cell; the "new land:" choices there fill the door, arrival, way back and enemy fields below;
  <label title="Orange dashes: empty cells beside land, for new land. Blue dots: scenery cells, for a scenery area"><input type="checkbox" id="lshow" checked> show empty and scenery cells on the map</label></div>
 <div>texture repeats <input id="luv" size="4" value="8"> <label><input type="checkbox" id="lamb" checked> ambient sound and effects</label></div>
 <div><label><input type="checkbox" id="lmat" checked> grass and rock</label> rock above slope <input id="lrock" size="4" value="0.6"></div>
 <div><label title="Without grass and rock: use the donor cell's ground material instead of the neighbouring cell's"><input type="checkbox" id="lgdonor"> one material: the donor's</label></div>
 <div class="k">in the game so far: ground, materials, objects, doors and the world map work; enemies do not appear and the minimap stays blank</div>
 <div>enemies from <input id="llot" size="6" placeholder="optional"> onto <input id="llotto" size="6" placeholder="first cell"> <button id="llist">list groups</button></div>
 <div id="lgroups" class="k"></div>
 <div>objects from <input id="lprop" size="6" placeholder="optional"> onto <input id="lpropto" size="6" placeholder="first cell"></div>
 <div class="k">trees, rocks, buildings and lights of that cell, moved onto the new ground; 50m46n and 63m53n have many</div>
 <div><label><input type="checkbox" id="lkeep"> keep their set numbers</label></div>
 <div><label><input type="checkbox" id="lway" checked> waypoints</label> every <input id="lsp" size="4" value="540">
  max slope <input id="lslope" size="3" value="1"></div>
 <div><label><input type="checkbox" id="lmini" checked> minimap</label> walkable up to slope <input id="lwalk" size="4" value="0.45"></div>
 <div><label><input type="checkbox" id="llink" checked> join to the tiles around</label>
  <label><input type="checkbox" id="lbridge"> also across old ground</label> within <input id="lbd" size="5" value="6000"></div>
 <div>call it <input id="lplace" size="14" placeholder="optional place name"> <label><input type="checkbox" id="lmap"> draw on the world map</label> <label><input type="checkbox" id="lfar"> seen from afar</label> <label><input type="checkbox" id="lgrass"> grass</label> above <input id="lgrassmin" size="6" placeholder="any height"></div>
 <div title="A forest scatters the trees of a shipped cell over the area; a tower is a round shaft with a ramp winding up to its top">forest like <input id="lforest" size="6" placeholder="cell"> trees a cell <input id="ltrees" size="4" value="120"> &nbsp; tower at x <input id="ltx" size="7" placeholder="none"> z <input id="ltz" size="7"> height <input id="lth" size="6" value="30000"> stone of <input id="ltscell" size="6" placeholder="rock" title="A shipped cell whose terrain has the wanted material, such as 50m61n"> <input id="ltstex" size="7" placeholder="texture" title="A word of the texture name that material binds, such as stone10"></div>
 <div title="A box the player walks into, in any stage; the party is taken to the arrival spot on the new land">way in: door in stage <input id="ldstage" size="3" value="100"> at x <input id="ldx" size="7" placeholder="none"> y <input id="ldy" size="6"> z <input id="ldz" size="7"> size <input id="ldsize" size="4" value="600"></div>
 <div>arrive at x <input id="lax" size="7" placeholder="centre"> z <input id="laz" size="7" placeholder="of first cell"> <span class="k">(a cell next to shipped land)</span></div>
 <div title="A second box, on the new land, leading to an existing entry point of a stage">way back: at x <input id="lbx" size="7" placeholder="none"> z <input id="lbz" size="7"> to stage <input id="lbstage" size="3" value="100"> entry <input id="lbentry" size="3" value="7"></div>
 <div title="A copy of a stage-wide enemy set, placed on shipped ground next to the new land; the game sets no enemy on the new land itself">enemies at the border: set <input id="lgset" size="3" placeholder="none"> of cell <input id="lgcell" size="6" placeholder="stage-wide" title="Leave empty for a stage-wide set (25 is goblins); or a cell and one of its enemy set numbers, as list groups shows them"> at x <input id="lgx" size="7"> z <input id="lgz" size="7"> <label><input type="checkbox" id="lghour" checked> any hour</label> <span class="k">(shipped ground; set 25 is goblins)</span></div>
 <div>name <input id="lname" size="9" placeholder="optional"> <button id="lbuild">build new land</button></div>
 <div class="k">the hills above are added; at most 4 by 4 cells; at most 32 archives in one candidate</div>
 <div title="For a scenery cell: a shipped cell with terrain that nothing walks on. Its ground is rebuilt, and enemies placed on it are set by the game."><button id="sbuild">build scenery area</button>
  <span class="k">on shipped scenery cells ("list them" names them), at most four: uses first cell, block, height, hills, fit, texture repeats, grass and rock, "material from" (that cell's grass and rock instead of the area's own), "seen from afar" (a coarse copy of the ground in the distant-terrain models), "grass" (grass tufts on the new ground, above the given height), "objects from", "call it", "draw on the world map", way in, way back and the enemy set, which here stands on the area itself</span></div>
 <div id="lresult" class="k"></div>
 <p class="k">Structural view of serialized LOT layouts; runtime loading and
 set selection are not verified. Positions are serialized values.</p>
</div>
<div id="wrap"><canvas id="c"></canvas></div>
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
  for (const p of scene.placements){
    if (p.position[0] === null) continue;
    const [sx, sz] = worldToScreen(p.position[0], p.position[2]);
    if (sx < -8 || sz < -8 || sx > canvas.width+8 || sz > canvas.height+8) continue;
    ctx.fillStyle = colors[p.group] || '#fff';
    ctx.beginPath(); ctx.arc(sx, sz, p === selected ? 6 : 3, 0, 7); ctx.fill();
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
  if (['door', 'arrive', 'back', 'guard'].includes(groundMode()) && scene){ pickLandSpot(groundMode(), ...screenToWorld(e.offsetX, e.offsetY)); return; }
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
const LAND_SPOTS = {door: ['ldx', 'ldz', 'way in'], arrive: ['lax', 'laz', 'arrive'], back: ['lbx', 'lbz', 'way back'], guard: ['lgx', 'lgz', 'enemies']};
async function pickLandSpot(kind, x, z){
  const out = document.getElementById('lresult'), [fx, fz] = LAND_SPOTS[kind];
  document.getElementById(fx).value = Math.round(x); document.getElementById(fz).value = Math.round(z);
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
    ctx.strokeStyle = ctx.fillStyle = kind === 'guard' ? '#ff5d5d' : '#7ee0ff'; ctx.lineWidth = 2;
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
  document.getElementById('lcell').value = name;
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
  if (text('ltx') && text('ltz')) body.towers = [{at: [gnum('ltx'), gnum('ltz')], height: gnum('lth') ?? 30000, ...(text('ltscell') && text('ltstex') ? {stone: {cell: text('ltscell'), texture: text('ltstex')}} : {})}];
  if (!/^[0-9][0-9]m[0-9][0-9]n$/.test(body.cell)){ out.textContent = 'give the first cell, like 52m61n'; return; }
  if (text('lgset') && text('lgx') && text('lgz')) body.guards = [{set: parseInt(text('lgset')), at: [gnum('lgx'), gnum('lgz')], any_hour: document.getElementById('lghour').checked, cell: text('lgcell') || null}];
  if (text('ldx')){
    const size = gnum('ldsize') ?? 600;
    const door = {stage: parseInt(text('ldstage')) || 100, center: [gnum('ldx'), gnum('ldy'), gnum('ldz')], size: [size, size], height: 600};
    if (door.center.some(v => v === null || v === undefined)){ out.textContent = 'the way in needs x, y and z of the door (y is the floor there)'; return; }
    body.entrance = {door};
    if (text('lax') && text('laz')) body.entrance.arrive = [gnum('lax'), gnum('laz')];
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
  if (document.getElementById('lfar').checked) body.far_view = true;
  if (document.getElementById('lgrass').checked) body.grass = gnum('lgrassmin') == null ? true : {min_height: gnum('lgrassmin')};
  if (text('lforest')) body.forest = {like: text('lforest'), trees: parseInt(text('ltrees')) || 120};
  if (text('ltx') && text('ltz')) body.towers = [{at: [gnum('ltx'), gnum('ltz')], height: gnum('lth') ?? 30000, ...(text('ltscell') && text('ltstex') ? {stone: {cell: text('ltscell'), texture: text('ltstex')}} : {})}];
  if (text('lgset') && text('lgx') && text('lgz')) body.guards = [{set: parseInt(text('lgset')), at: [gnum('lgx'), gnum('lgz')], any_hour: document.getElementById('lghour').checked, cell: text('lgcell') || null}];
  if (text('ldx')){
    const size = gnum('ldsize') ?? 600;
    const door = {stage: parseInt(text('ldstage')) || 100, center: [gnum('ldx'), gnum('ldy'), gnum('ldz')], size: [size, size], height: 600};
    if (door.center.some(v => v === null || v === undefined)){ out.textContent = 'the way in needs x, y and z of the door (y is the floor there)'; return; }
    body.entrance = {door};
    if (text('lax') && text('laz')) body.entrance.arrive = [gnum('lax'), gnum('laz')];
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
    option.value = s; option.textContent = 'stage ' + s;
    sel.appendChild(option);
  }
  sel.onchange = () => load(parseInt(sel.value));
  document.getElementById('tiles').onchange = () => draw();
  document.getElementById('starts').onchange = () => draw();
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
  if (stages.length) { sel.value = stages.includes(700) ? 700 : stages[0]; load(parseInt(sel.value)); }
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
    numbers = [body.get(k) for k in ("size_x", "size_z", "uv_repeat", "wall_inset")] + list(body.get("origin") or [None])
    if len(body.get("origin") or []) != 2 or not all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in numbers
    ):
        raise ToolFailure("invalid_parameters", "Expected numeric size_x, size_z, origin [x, z], uv_repeat, wall_inset.")
    if not all(abs(v) <= 1e7 for v in body["origin"]):
        raise ToolFailure("invalid_parameters", "origin is out of bounds.")
    if not (0 < body["size_x"] <= 1e6 and 0 < body["size_z"] <= 1e6 and 0 < body["uv_repeat"] <= 1000 and 0 <= body["wall_inset"] <= 1000):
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
        "cut_regions": [{"x_min": x0, "x_max": x0 + body["size_x"], "z_min": z0, "z_max": z0 + body["size_z"]}]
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
        "far_view": body.get("far_view") is True,
    }
    entrance = body.get("entrance")
    if entrance is not None:
        if not isinstance(entrance, dict) or not isinstance(entrance.get("door"), dict):
            raise ToolFailure("invalid_parameters", "entrance needs a door.")
        spec["entrance"] = {k: entrance[k] for k in ("door", "arrive", "angle", "back") if entrance.get(k) is not None}
    guards = body.get("guards")
    if guards is not None:
        if not isinstance(guards, list) or not all(isinstance(g, dict) for g in guards):
            raise ToolFailure("invalid_parameters", "guards is a list of {set, at}.")
        spec["guards"] = [{k: g[k] for k in ("set", "at", "radius", "any_hour", "cell") if g.get(k) is not None} for g in guards]
    for key, default in (("uv_repeat", 8.0), ("spacing", 540.0), ("max_slope", 1.0), ("walkable", 0.45), ("bridge_distance", 6000.0), ("slope", 0.6)):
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
            if not isinstance(item, dict) or not isinstance(item.get("cell"), str) or not isinstance(item.get("donor"), str):
                raise ToolFailure("invalid_parameters", "A layout names its cell and donor.")
            names = item.get("entries")
            if names is not None and (not isinstance(names, list) or not all(isinstance(e, str) for e in names)):
                raise ToolFailure("invalid_parameters", "Layout entries are entry names.")
            clean.append({"cell": item["cell"], "donor": item["donor"], "entries": names, "keep_set_numbers": item.get("keep_set_numbers") is True})
        spec["layouts"] = clean
    props = body.get("props")
    if props is not None:
        if not isinstance(props, list) or len(props) > 16:
            raise ToolFailure("invalid_parameters", "props is a list.")
        for item in props:
            if not isinstance(item, dict) or not isinstance(item.get("cell"), str) or not isinstance(item.get("donor"), str):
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
                RECORDS, name, {"stage": 100, "archives": result["archives"]}, f"New land from {spec['cell']}, {spec['cells_m']} by {spec['cells_n']} cells (viewer)."
            )
            result["record"] = name
    print(f"new land built: {len(result['archives'])} archives")
    return result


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
    if isinstance(body.get("ground_from"), str) and body["ground_from"].strip():
        spec["ground_from"] = body["ground_from"].strip()
    if isinstance(body.get("place_name"), str) and body["place_name"].strip():
        spec["name"] = body["place_name"]
    props = body.get("props")
    if props is not None:
        if not isinstance(props, list) or not all(isinstance(p, dict) and isinstance(p.get("cell"), str) and isinstance(p.get("donor"), str) for p in props):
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
        spec["entrance"] = {k: entrance[k] for k in ("door", "arrive", "angle", "back") if entrance.get(k) is not None}
    guards = body.get("guards")
    if guards is not None:
        if not isinstance(guards, list) or not all(isinstance(g, dict) for g in guards):
            raise ToolFailure("invalid_parameters", "guards is a list of {set, at}.")
        spec["guards"] = [{k: g[k] for k in ("set", "at", "radius", "any_hour", "cell") if g.get(k) is not None} for g in guards]
    name = body.get("name")
    with LOCK:
        CONFIG.require_development()
        if name is not None:
            candidate_record_path(RECORDS, name)
        assets = Assets(CONFIG, Artifacts(CONFIG))
        result = scenery_area(assets, CONFIG, spec)
        result["record"] = None
        if name:
            save_candidate_record(RECORDS, name, {"stage": 100, "archives": result["archives"]}, f"Scenery area on {', '.join(result['cells'])} (viewer).")
            result["record"] = name
    print(f"scenery area built: {len(result['archives'])} archives")
    return result


def new_region(body):
    """Build a world-region candidate from the page's cell block and hills over the current ground."""
    if not isinstance(body, dict):
        raise ToolFailure("invalid_parameters", "Expected an object.")
    m_range, n_range, name = body.get("m_range"), body.get("n_range"), body.get("name")
    if not all(isinstance(r, list) and len(r) == 2 and all(type(v) is int for v in r) for r in (m_range, n_range)):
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
            save_candidate_record(RECORDS, name, {"stage": 100, "archives": result["archives"]}, f"World region m {m_range}, n {n_range} (viewer).")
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
            match = re.fullmatch(r"/api/candidate_points\?ids=([0-9a-f]{32}(?:,[0-9a-f]{32}){0,31})", self.path)
            if match:
                with LOCK:
                    assets = Assets(CONFIG, Artifacts(CONFIG))
                    found = candidate_points(assets, match.group(1).split(","))
                return self.send(200, json.dumps(found).encode())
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
                self.send_header("X-Preview-Stats", json.dumps({k: v for k, v in stats.items() if k != "sources"}))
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
        if not self.local_host() or self.path not in ("/api/candidate", "/api/sculpt", "/api/new_ground", "/api/new_region", "/api/new_land", "/api/scenery_area") or not secrets.compare_digest(
            self.headers.get("X-Viewer-Token", ""), TOKEN
        ):
            return self.send(403, b'{"error":"forbidden"}')
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 2 <= length <= 1_000_000:
                return self.send(400, b'{"error":"invalid_parameters","message":"Body size is out of bounds."}')
            body = json.loads(self.rfile.read(length))
            if self.path == "/api/sculpt":
                return self.send(200, json.dumps(sculpt(body)).encode())
            if self.path == "/api/new_ground":
                return self.send(200, json.dumps(new_ground(body)).encode())
            if self.path == "/api/new_region":
                return self.send(200, json.dumps(new_region(body)).encode())
            if self.path == "/api/scenery_area":
                return self.send(200, json.dumps(scenery_area_request(body)).encode())
            if self.path == "/api/new_land":
                return self.send(200, json.dumps(new_land_request(body)).encode())
            moves, copies = body.get("moves"), body.get("copies", [])
            if not isinstance(moves, list) or not isinstance(copies, list):
                return self.send(400, b'{"error":"invalid_parameters","message":"Expected moves and copies lists."}')
            with LOCK:
                CONFIG.require_development()
                assets = Assets(CONFIG, Artifacts(CONFIG))
                result = build_move_candidate(assets, GameParameters(assets), moves, copies)
            print(f"candidate built: {[a['repacked_archive_id'] for a in result['archives']]}")
            return self.send(200, json.dumps(result).encode())
        except ToolFailure as exc:
            return self.send(400, json.dumps({"error": exc.code, "message": str(exc)}).encode())
        except (ValueError, AttributeError, TypeError) as exc:
            return self.send(400, json.dumps({"error": "invalid_parameters", "message": str(exc)[:200]}).encode())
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
