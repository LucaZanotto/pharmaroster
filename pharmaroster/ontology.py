"""Ontology explorer: the graph schema first (entity types and relationship types read from the
Relate store), then the instances of a type on click, then the connections of an instance on click.

Everything is computed from the store with Cypher and rendered in one self-contained HTML page
(vis-network is bundled in pharmaroster/static, so it works offline).
"""
from __future__ import annotations

import json
from pathlib import Path

from .db import DEFAULT_DB, connect, rows
from .graphview import COLORS

STATIC = Path(__file__).resolve().parent / "static"

DESCRIPTIONS = {
    "Region": "Italian region. Staff are never sent across regions.",
    "City": "City where the chain has pharmacies.",
    "Pharmacy": "A store of the chain, with its location. NEAR links stores within 25 km in the same region.",
    "Employee": "A person on the staff, with a home store, a role and contract hours.",
    "Role": "Pharmacist or Clerk. HAS_ROLE.registered tells if a pharmacist is registered with the Order (albo).",
    "Day": "A day of January 2027. Sundays and holidays only the rota pharmacy opens.",
    "Shift": "A morning or afternoon slot to cover in one pharmacy. REQUIRES says how many people per role.",
    "Absence": "Holiday, sick leave or personal leave of an employee.",
    "Strike": "A declared strike; JOINS links the employees who take part.",
    "Rule": "A planning rule. It carries its own Cypher check, so rules are data.",
    "Issue": "A problem found by validating the plan: VIOLATES a rule, ABOUT a shift, person or pharmacy.",
    "PlanVersion": "A version of the monthly plan. Each change creates a new one derived from the previous.",
}


def _caption(label: str, p: dict) -> str:
    if label == "Pharmacy":
        return p.get("name", "").replace("Farmacia ", "")
    if label in ("Employee", "City", "Region", "Role"):
        return p.get("name", "")
    if label == "Shift":
        return f"{p.get('date', '')[5:]} {p.get('slot', '')}"
    if label == "Day":
        return p.get("date", "")
    if label == "Absence":
        return f"{p.get('type', '')} {p.get('start', '')[5:]}"
    if label == "Rule":
        return p.get("code", "")
    if label == "Issue":
        return p.get("rule", "")
    return str(p.get("id") or p.get("name") or label)


def export(plan: str | None, db=DEFAULT_DB) -> dict:
    """Schema + instances of the store, restricted to one plan version for plan-specific data."""
    with connect(db, read_only=True) as c:
        nodes = rows(c, """
            MATCH (n)
            WHERE NOT (n:Issue OR n:PlanVersion) OR n.plan = $plan OR n.id = $plan
            RETURN elementId(n) AS id, labels(n)[0] AS label, properties(n) AS props""", {"plan": plan})
        rels = rows(c, """
            MATCH (a)-[r]->(b)
            WHERE (type(r) <> 'ASSIGNED' OR r.plan = $plan)
              AND NOT ((a:Issue OR a:PlanVersion) AND coalesce(a.plan, a.id) <> $plan)
              AND NOT ((b:Issue OR b:PlanVersion) AND coalesce(b.plan, b.id) <> $plan)
            RETURN elementId(a) AS s, elementId(b) AS t, type(r) AS type, properties(r) AS props""",
                    {"plan": plan})
    keep = {n["id"] for n in nodes}
    rels = [r for r in rels if r["s"] in keep and r["t"] in keep]
    label_of = {n["id"]: n["label"] for n in nodes}
    counts: dict[str, int] = {}
    for n in nodes:
        counts[n["label"]] = counts.get(n["label"], 0) + 1
        n["caption"] = _caption(n["label"], n["props"])
        if "check" in n["props"]:
            n["props"]["check"] = n["props"]["check"].strip()
    edges: dict[tuple, int] = {}
    for r in rels:
        k = (label_of[r["s"]], r["type"], label_of[r["t"]])
        edges[k] = edges.get(k, 0) + 1
    schema = {
        "types": [{"label": k, "count": v, "color": COLORS.get(k, "#ced4da"), "desc": DESCRIPTIONS.get(k, "")}
                  for k, v in sorted(counts.items())],
        "edges": [{"from": a, "type": t, "to": b, "count": n} for (a, t, b), n in sorted(edges.items())],
    }
    return {"schema": schema, "nodes": nodes, "rels": rels, "plan": plan}


def find_element(label: str, key: str, value, db=DEFAULT_DB) -> str | None:
    with connect(db, read_only=True) as c:
        r = rows(c, f"MATCH (n:{label}) WHERE n.{key} = $v RETURN elementId(n) AS id LIMIT 1", {"v": value})
    return r[0]["id"] if r else None


def render(plan: str | None, focus: str | None = None, height: int = 680, db=DEFAULT_DB) -> str:
    data = export(plan, db)
    js = (STATIC / "vis-network.min.js").read_text(encoding="utf-8")
    payload = json.dumps(data, default=str).replace("</", "<\\/")
    return (TEMPLATE.replace("__VIS__", js)
            .replace("__DATA__", payload)
            .replace("__FOCUS__", json.dumps(focus))
            .replace("__HEIGHT__", str(height)))


TEMPLATE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
  * {box-sizing: border-box;}
  body {margin:0; font-family: "Source Sans Pro", system-ui, sans-serif; color:#1f2933;}
  #wrap {display:flex; height:__HEIGHT__px; border:1px solid #e3e8ec; border-radius:10px; overflow:hidden;}
  #netwrap {flex: 1 1 auto; position:relative; background:#fbfcfc;}
  #net {position:absolute; inset:0;}
  #side {width: 300px; border-left:1px solid #e3e8ec; padding:14px 16px; overflow:auto; background:#fff;}
  #bar {position:absolute; top:10px; left:10px; z-index:5; display:flex; gap:6px; flex-wrap:wrap;}
  #bar button {border:1px solid #cfd8dc; background:#fff; border-radius:8px; padding:5px 10px; font-size:13px; cursor:pointer;}
  #bar button:hover {border-color:#0b7a75; color:#0b7a75;}
  #crumb {position:absolute; bottom:10px; left:12px; font-size:12px; color:#6b7785; z-index:5;}
  h3 {margin:.1rem 0 .3rem; font-size:18px;}
  .muted {color:#6b7785; font-size:13px;}
  .chip {display:inline-block; padding:1px 8px; border-radius:999px; font-size:12px; font-weight:600; margin-right:4px;}
  table {border-collapse:collapse; width:100%; font-size:13px; margin-top:6px;}
  td {border-top:1px solid #f0f2f4; padding:4px 4px; vertical-align:top; word-break:break-word;}
  td.k {color:#6b7785; width:38%;}
  .list {max-height:330px; overflow:auto; margin-top:6px; border:1px solid #eef1f3; border-radius:8px;}
  .item {padding:5px 8px; font-size:13px; cursor:pointer; border-bottom:1px solid #f3f5f6;}
  .item:hover {background:#eefaf8;}
  input {width:100%; padding:6px 8px; border:1px solid #cfd8dc; border-radius:8px; font-size:13px; margin-top:8px;}
  .btn {display:inline-block; margin:8px 6px 0 0; padding:5px 10px; border-radius:8px; border:1px solid #0b7a75; color:#0b7a75;
        background:#fff; cursor:pointer; font-size:13px;}
  .btn.primary {background:#0b7a75; color:#fff;}
  .rel {margin-top:10px; font-size:13px;}
  .rel b {font-size:12px; letter-spacing:.03em; color:#5c3d99;}
  .link {color:#0b7a75; cursor:pointer; text-decoration:underline;}
  pre {white-space:pre-wrap; font-size:11px; background:#f6f8f9; padding:6px; border-radius:6px;}
</style></head>
<body>
<div id="wrap">
  <div id="netwrap"><div id="net"></div><div id="bar">
     <button id="reset">Back to the schema</button>
     <button id="collapse">Hide all instances</button>
     <button id="fit">Fit to screen</button>
  </div><div id="crumb"></div></div>
  <div id="side"></div>
</div>
<script>__VIS__</script>
<script>
const D = __DATA__;
const FOCUS = __FOCUS__;
const byId = {}; D.nodes.forEach(n => byId[n.id] = n);
const byLabel = {}; D.nodes.forEach(n => (byLabel[n.label] = byLabel[n.label] || []).push(n));
const color = {}; D.schema.types.forEach(t => color[t.label] = t.color);
const desc = {}; D.schema.types.forEach(t => desc[t.label] = t.desc);
const adj = {}; D.rels.forEach((r, i) => { (adj[r.s] = adj[r.s] || []).push(i); (adj[r.t] = adj[r.t] || []).push(i); });
const MAX_INSTANCES = 30, GROUP_OVER = 6;

const nodes = new vis.DataSet(), edges = new vis.DataSet();
const net = new vis.Network(document.getElementById('net'), {nodes, edges}, {
  physics: false,
  interaction: {hover: true, tooltipDelay: 150},
  edges: {arrows: {to: {enabled: true, scaleFactor: .5}}, font: {size: 11, color: '#5c6b77', strokeWidth: 3},
          color: {color: '#b8c4cc', highlight: '#0b7a75'}, smooth: {type: 'continuous'}},
});
const side = document.getElementById('side'), crumb = document.getElementById('crumb');
const esc = s => String(s ?? '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const typeId = l => 'T:' + l;

const POS = {Region: [-480, -200], City: [-290, -200], Pharmacy: [-70, -200], Role: [220, -200],
  Strike: [-390, -10], Employee: [-70, 20], Shift: [220, 20], Day: [470, 160], Absence: [-330, 190],
  PlanVersion: [-70, 290], Issue: [220, 290], Rule: [470, 290]};
function drawSchema() {
  nodes.clear(); edges.clear();
  D.schema.types.forEach((t, i) => nodes.add({id: typeId(t.label), label: `${t.label}\n${t.count}`, shape: 'box',
    x: (POS[t.label] || [700, i * 80])[0], y: (POS[t.label] || [700, i * 80])[1], fixed: true,
    color: {background: t.color, border: '#5f6b7a', highlight: {background: t.color, border: '#0b7a75'}},
    font: {size: 22, face: 'Source Sans Pro, Helvetica, Arial', multi: false}, margin: 16, borderWidth: 1.5,
    shapeProperties: {borderRadius: 8}, widthConstraint: {minimum: 130},
    title: `${t.label}: ${t.count} instances. Click to open them.`, kind: 'type', type: t.label}));
  const pairSeen = {};
  D.schema.edges.forEach((e, i) => { const pk = [e.from, e.to].sort().join('|'); pairSeen[pk] = (pairSeen[pk] || 0) + 1;
    e._round = 0.06 + 0.16 * (pairSeen[pk] - 1); });
  D.schema.edges.forEach((e, i) => edges.add({id: 'S' + i, from: typeId(e.from), to: typeId(e.to),
    label: `${e.type} (${e.count})`, width: 1 + Math.log10(e.count + 1), kind: 'schema',
    smooth: {type: 'curvedCW', roundness: e._round}, font: {size: 15, color: '#3d4a55', strokeWidth: 4}}));
  crumb.textContent = 'Schema: ' + D.schema.types.length + ' entity types, ' + D.schema.edges.length + ' relationship types';
  intro();
  [60, 300, 900].forEach(ms => setTimeout(() => net.fit({animation: false}), ms));
}

function intro() {
  side.innerHTML = `<h3>The ontology</h3>
   <p class="muted">Each box is an <b>entity type</b> stored in the Relate graph, with how many instances it has.
   Each arrow is a <b>relationship type</b>, with how many links exist.</p>
   <p class="muted"><b>Click a box</b> to open its instances.<br><b>Click an instance</b> to see its data and connections.</p>
   <div class="rel"><b>ENTITY TYPES</b></div>` +
   D.schema.types.map(t => `<div class="item" data-type="${t.label}"><span class="chip" style="background:${t.color}">&nbsp;</span>
     ${t.label} <span class="muted">(${t.count})</span></div>`).join('') +
   `<p class="muted" style="margin-top:10px">Plan version shown: ${esc(D.plan)}</p>`;
  side.querySelectorAll('[data-type]').forEach(el => el.onclick = () => openType(el.dataset.type));
}

function fade(keep) {
  // keep: set of type labels shown at full strength; everything else steps back
  nodes.update(D.schema.types.map(t => ({id: typeId(t.label), opacity: keep.has(t.label) ? 1 : 0.25})));
  edges.update(edges.get({filter: e => e.kind === 'schema'}).map(e => {
    const on = keep.has(e.from.slice(2)) && keep.has(e.to.slice(2)) && keep.size > 1;
    return {id: e.id, color: {color: on ? '#8a9aa6' : '#e6ebee'}, font: {color: on ? '#3d4a55' : '#c9d1d6', size: 15, strokeWidth: 4}};
  }));
}
function showSchema(on) {
  nodes.update(D.schema.types.map(t => ({id: typeId(t.label), hidden: !on})));
  edges.update(edges.get({filter: e => e.kind === 'schema' || e.kind === 'instanceOf'}).map(e => ({id: e.id, hidden: !on})));
}
function unfade() {
  nodes.update(D.schema.types.map(t => ({id: typeId(t.label), opacity: 1})));
  edges.update(edges.get({filter: e => e.kind === 'schema'}).map(e => ({id: e.id, color: {color: '#b8c4cc'},
    font: {color: '#3d4a55', size: 15, strokeWidth: 4}})));
}
function ring(cx, cy, k, total, r) {
  const a = -Math.PI / 2 + 2 * Math.PI * k / Math.max(total, 1);
  return {x: cx + r * Math.cos(a), y: cy + r * Math.sin(a)};
}
function addInstance(n, anchor, pos) {
  if (!nodes.get(n.id)) nodes.add({id: n.id, label: n.caption, shape: 'dot', size: 9, ...(pos || {}),
    color: {background: color[n.label], border: '#5f6b7a'}, font: {size: 12}, title: `${n.label}: ${n.caption}`,
    kind: 'instance'});
  if (anchor && !edges.get('I' + n.id)) edges.add({id: 'I' + n.id, from: n.id, to: anchor, dashes: true,
    arrows: {to: {enabled: false}}, color: {color: '#d5dde2'}, kind: 'instanceOf'});
}

function openType(label, filter) {
  const all = byLabel[label] || [];
  if (!nodes.get(typeId(label))) drawSchema();
  // show the first instances around the type box
  showSchema(true);
  nodes.remove(nodes.get({filter: x => x.kind !== 'type' && !(byId[x.id] && byId[x.id].label === label)}).map(x => x.id));
  edges.remove(edges.get({filter: e => e.kind !== 'schema' && (!nodes.get(e.from) || !nodes.get(e.to))}).map(e => e.id));
  const c = net.getPositions([typeId(label)])[typeId(label)];
  const shown = all.slice(0, MAX_INSTANCES), R = 150 + shown.length * 4;
  shown.forEach((n, k) => addInstance(n, typeId(label), nodes.get(n.id) ? null : ring(c.x, c.y, k, shown.length, R)));
  fade(new Set([label]));
  net.selectNodes([typeId(label)]);
  net.focus(typeId(label), {scale: 0.9, animation: {duration: 400}});
  crumb.textContent = `Schema > ${label}`;
  const outE = D.schema.edges.filter(e => e.from === label), inE = D.schema.edges.filter(e => e.to === label);
  const keys = [...new Set(all.flatMap(n => Object.keys(n.props)))];
  side.innerHTML = `<span class="chip" style="background:${color[label]}">${label}</span>
    <h3>${all.length} instances</h3><p class="muted">${esc(desc[label])}</p>
    ${all.length > MAX_INSTANCES ? `<p class="muted">The graph shows the first ${MAX_INSTANCES}; the list below has all of them.</p>` : ''}
    <div class="rel"><b>PROPERTIES</b><br>${keys.map(esc).join(', ')}</div>
    <div class="rel"><b>RELATIONSHIPS</b><br>${outE.map(e => `${label} -[${e.type}]-> ${e.to} (${e.count})`).join('<br>')}${outE.length ? '<br>' : ''}
      ${inE.filter(e => e.from !== label).map(e => `${e.from} -[${e.type}]-> ${label} (${e.count})`).join('<br>')}</div>
    <input id="q" placeholder="Search ${label.toLowerCase()} instances..." value="${esc(filter || '')}">
    <div class="list" id="list"></div>
    <span class="btn" id="hide">Hide these instances</span>`;
  const draw = () => {
    const q = document.getElementById('q').value.toLowerCase();
    const hits = all.filter(n => !q || n.caption.toLowerCase().includes(q) || JSON.stringify(n.props).toLowerCase().includes(q));
    document.getElementById('list').innerHTML = hits.slice(0, 300).map(n =>
      `<div class="item" data-id="${n.id}">${esc(n.caption)}</div>`).join('') || '<div class="item muted">No match</div>';
    document.querySelectorAll('#list [data-id]').forEach(el => el.onclick = () => openInstance(el.dataset.id));
  };
  document.getElementById('q').oninput = draw; draw();
  document.getElementById('hide').onclick = () => hideType(label);
}

function hideType(label) {
  nodes.remove(nodes.get({filter: n => n.kind === 'instance' && byId[n.id] && byId[n.id].label === label}).map(n => n.id));
  edges.remove(edges.get({filter: e => e.kind !== 'schema' && (!nodes.get(e.from) || !nodes.get(e.to))}).map(e => e.id));
  unfade(); intro();
}

function openInstance(id, expand = true) {
  const n = byId[id]; if (!n) return;
  if (!nodes.get(typeId(n.label))) drawSchema();
  addInstance(n, typeId(n.label));
  const groups = {};
  (adj[id] || []).forEach(i => {
    const r = D.rels[i], other = r.s === id ? r.t : r.s, dir = r.s === id ? 'out' : 'in';
    const k = (dir === 'out' ? '→ ' : '← ') + r.type;
    (groups[k] = groups[k] || []).push({r, i, other: byId[other]});
  });
  if (expand) {
    // focus: keep the schema boxes (faded), drop other instances, then lay out this node's neighbourhood
    nodes.remove(nodes.get({filter: x => x.kind !== 'type' && x.id !== id}).map(x => x.id));
    edges.remove(edges.get({filter: e => e.kind !== 'schema'}).map(e => e.id));
    addInstance(n, null);
    showSchema(false);
    const me = net.getPositions([id])[id];
    const items = [];   // one entry per neighbour node, or one per big group
    Object.entries(groups).forEach(([k, list]) => {
      const real = list.filter(x => x.other);
      if (real.length > GROUP_OVER) items.push({group: k, list: real});
      else real.forEach(x => items.push(x));
    });
    const R = 170 + items.length * 6;
    items.forEach((it, k) => {
      const pos = ring(me.x, me.y, k, items.length, R);
      if (it.group) {
        const gid = 'G:' + id + ':' + it.group, lab = it.list[0].other.label;
        nodes.add({id: gid, ...pos, shape: 'box', kind: 'group', key: it.group, owner: id,
          label: `${it.list.length} ${lab}`, color: {background: color[lab], border: '#5f6b7a'},
          shapeProperties: {borderRadius: 14}, font: {size: 13}, margin: 8,
          title: `${it.list.length} ${lab} via ${it.group}. Click to list them.`});
        const out = it.group.startsWith('→');
        edges.add({id: 'E' + gid, from: out ? id : gid, to: out ? gid : id, label: it.group.slice(2), kind: 'rel',
          color: {color: '#7f8c96'}});
      } else {
        const {r, i, other} = it;
        if (!nodes.get(other.id)) addInstance(other, null, pos);
        if (!edges.get('R' + i)) edges.add({id: 'R' + i, from: r.s, to: r.t, label: r.type, kind: 'rel',
          color: {color: '#7f8c96'}});
      }
    });
  }
  net.selectNodes([id]);
  net.focus(id, {scale: 1.0, animation: {duration: 400}});
  crumb.textContent = `Schema > ${n.label} > ${n.caption}   ·   click a neighbour to move to it, "Back to the schema" to start again`;
  const props = Object.entries(n.props).map(([k, v]) => `<tr><td class="k">${esc(k)}</td><td>${
      k === 'check' ? `<pre>${esc(v)}</pre>` : esc(typeof v === 'object' ? JSON.stringify(v) : v)}</td></tr>`).join('');
  side.innerHTML = `<span class="chip" style="background:${color[n.label]}">${n.label}</span>
    <h3>${esc(n.caption)}</h3><table>${props}</table>` +
    Object.entries(groups).map(([k, list]) => `<div class="rel"><b>${esc(k)}</b> <span class="muted">(${list.length})</span><br>` +
      list.slice(0, 60).map(({r, other}) => other ? `<span class="link" data-id="${other.id}">${esc(other.caption)}</span>` +
        (Object.keys(r.props).length ? ` <span class="muted">${esc(Object.entries(r.props).map(([a,b]) => a + ': ' + b).join(', '))}</span>` : '')
        : '').join('<br>') + (list.length > 60 ? `<br><span class="muted">and ${list.length - 60} more</span>` : '') + '</div>').join('') +
    `<span class="btn" id="back">Back to all ${n.label} instances</span>`;
  side.querySelectorAll('.link').forEach(el => el.onclick = () => openInstance(el.dataset.id));
  document.getElementById('back').onclick = () => openType(n.label);
}

function openGroup(nd) {
  const owner = byId[nd.owner];
  const list = (adj[owner.id] || []).map(i => D.rels[i]).filter(r =>
    ((r.s === owner.id ? '→ ' : '← ') + r.type) === nd.key).map(r => byId[r.s === owner.id ? r.t : r.s]).filter(Boolean);
  side.innerHTML = `<span class="chip" style="background:${color[owner.label]}">${owner.label}</span>
    <h3>${esc(owner.caption)} ${esc(nd.key)}</h3><p class="muted">${list.length} linked nodes. Click one to open it.</p>
    <input id="q" placeholder="Filter..."><div class="list" id="list"></div>
    <span class="btn" id="back">Back to ${esc(owner.caption)}</span>`;
  const draw = () => { const q = document.getElementById('q').value.toLowerCase();
    document.getElementById('list').innerHTML = list.filter(x => !q || x.caption.toLowerCase().includes(q))
      .map(x => `<div class="item" data-id="${x.id}">${esc(x.caption)}</div>`).join('');
    document.querySelectorAll('#list [data-id]').forEach(el => el.onclick = () => openInstance(el.dataset.id)); };
  document.getElementById('q').oninput = draw; draw();
  document.getElementById('back').onclick = () => openInstance(owner.id, false);
}
net.on('click', p => {
  if (!p.nodes.length) return;
  const nd = nodes.get(p.nodes[0]);
  if (nd.kind === 'type') openType(nd.type);
  else if (nd.kind === 'group') openGroup(nd);
  else openInstance(nd.id);
});
document.getElementById('reset').onclick = drawSchema;
document.getElementById('collapse').onclick = () => {
  nodes.remove(nodes.get({filter: n => n.kind === 'instance'}).map(n => n.id));
  edges.remove(edges.get({filter: e => e.kind !== 'schema'}).map(e => e.id)); showSchema(true); unfade(); intro();
  net.fit({animation: true});
};
document.getElementById('fit').onclick = () => net.fit({animation: true});
window.addEventListener('resize', () => net.fit());
drawSchema();
if (FOCUS && byId[FOCUS]) setTimeout(() => openInstance(FOCUS), 600);
</script></body></html>
"""
