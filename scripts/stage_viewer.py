"""Local stage viewer with a placement move queue and terrain brushes (map editor M3/M9).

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
 </div>
 <h3>Queued moves <span id="qcount">0</span></h3>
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
let drag = null, moving = null, moved = false;
const queue = new Map();
const esc = v => String(v).replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
const keyOf = p => p.archive + '|' + p.entry + '|' + p.record;

function setPosition(p, x, y, z){
  if (![x, y, z].every(Number.isFinite)) return;
  if (!p.orig) p.orig = p.position.slice();
  p.position = [Math.fround(x), Math.fround(y), Math.fround(z)];
  if (p.position.every((v, i) => v === p.orig[i])){ queue.delete(keyOf(p)); delete p.orig; }
  else queue.set(keyOf(p), p);
  document.getElementById('qcount').textContent = queue.size;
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
  if (document.getElementById('dragmode').checked && selected && nearest(e.offsetX, e.offsetY) === selected)
    moving = selected;
  else drag = [e.offsetX, e.offsetY];
});
window.addEventListener('mouseup', () => { drag = null; if (moving){ moving = null; showSelection(); } });
canvas.addEventListener('mousemove', e => {
  if (moving){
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
  if (brushMode() && scene){ addBrush(...screenToWorld(e.offsetX, e.offsetY)); return; }
  selected = nearest(e.offsetX, e.offsetY);
  showSelection();
  draw();
});
document.getElementById('queue').onclick = () => {
  if (!selected) return;
  setPosition(selected, ...['mx','my','mz'].map(id => parseFloat(document.getElementById(id).value)));
  showSelection(); draw();
};
document.getElementById('clear').onclick = () => {
  for (const p of queue.values()){ p.position = p.orig; delete p.orig; }
  queue.clear(); document.getElementById('qcount').textContent = 0;
  document.getElementById('result').textContent = ''; showSelection(); draw();
};
document.getElementById('build').onclick = async () => {
  const out = document.getElementById('result');
  if (!queue.size){ out.textContent = 'no moves queued'; return; }
  out.textContent = 'building…';
  const moves = [...queue.values()].map(p => (
    {archive: p.archive, entry: p.entry, record: p.record, expected: p.orig, position: p.position}));
  const r = await fetch('/api/candidate', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Viewer-Token': '__TOKEN__'}, body: JSON.stringify({moves})});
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

async function load(stage){
  document.getElementById('status').textContent = 'loading stage ' + stage + '…';
  scene = null; images.clear(); selected = null; queue.clear(); brushes.length = 0; showBrushes();
  document.getElementById('qcount').textContent = 0; showSelection(); draw();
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

    def do_GET(self):  # noqa: N802 (stdlib API name)
        try:
            if self.path == "/":
                page = PAGE.replace("__TOKEN__", TOKEN)
                return self.send(200, page.encode(), "text/html; charset=utf-8")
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
        if self.path not in ("/api/candidate", "/api/sculpt") or not secrets.compare_digest(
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
            moves = body.get("moves")
            if not isinstance(moves, list):
                return self.send(400, b'{"error":"invalid_parameters","message":"Expected a moves list."}')
            with LOCK:
                assets = Assets(CONFIG, Artifacts(CONFIG))
                result = build_move_candidate(assets, GameParameters(assets), moves)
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
