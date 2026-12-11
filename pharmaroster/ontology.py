"""Ontology explorer: the graph schema first (entity types and relationship types read from the
Relate store), then the instances of a type on click, then the connections of an instance on click.

Everything is computed from the store with Cypher and rendered in one self-contained HTML page
(vis-network is bundled in pharmaroster/static, so it works offline).
"""
from __future__ import annotations

import json
from pathlib import Path

from .db import DEFAULT_DB, connect, rows
from .graphview import COLORS, DOMAINS, ICONS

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
        return f"{str(p.get('id', ''))[:6]} · {p.get('date', '')[5:]} {p.get('slot', '')}"
    if label == "Day":
        return p.get("date", "")
    if label == "Absence":
        return f"{p.get('type', '')} {p.get('start', '')[5:]}"
    if label == "Rule":
        return p.get("code", "")
    if label == "Issue":
        msg = str(p.get("msg", "") or p.get("rule", ""))
        return msg if len(msg) <= 34 else msg[:33].rstrip() + "…"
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
        "types": [{"label": k, "count": v, "color": COLORS.get(k, "#64748B"), "icon": ICONS.get(k, "•"),
                   "desc": DESCRIPTIONS.get(k, ""),
                   "domain": next((d for d, ls in DOMAINS.items() if k in ls), "Other")}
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
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet">
<style>
  * {box-sizing: border-box;}
  html, body {margin:0; height:100%; font-family: Inter, "Segoe UI", system-ui, -apple-system, sans-serif; color:#E2E8F0; background:transparent;}
  #wrap {position:relative; height:__HEIGHT__px; border-radius:22px; overflow:hidden; border:1px solid #1E293B;
         background:
           radial-gradient(900px 420px at 12% -10%, rgba(20,184,166,.20), transparent 60%),
           radial-gradient(700px 380px at 100% 110%, rgba(99,102,241,.18), transparent 60%),
           radial-gradient(rgba(148,163,184,.13) 1px, transparent 1.2px) 0 0/24px 24px,
           #0A1020;
         box-shadow: 0 24px 60px -24px rgba(2,6,23,.55), inset 0 1px 0 rgba(255,255,255,.04);}
  #net {position:absolute; top:0; left:0; bottom:0; right:0; transition: right .25s ease;}
  #wrap.open #net {right: 344px;}
  #top {position:absolute; top:14px; left:16px; right:16px; display:flex; justify-content:space-between; align-items:flex-start;
        pointer-events:none; z-index:6;}
  #wrap.open #top {right: 360px;}
  #crumbs, .tools {pointer-events:auto; display:flex; gap:4px; align-items:center; background:rgba(15,23,42,.72);
        border:1px solid rgba(148,163,184,.16); border-radius:14px; padding:5px; box-shadow:0 8px 24px rgba(2,6,23,.35); backdrop-filter: blur(10px);}
  .crumb {border:0; background:transparent; font:600 13px Inter, system-ui, sans-serif; color:#94A3B8; padding:7px 11px;
          border-radius:9px; cursor:pointer; white-space:nowrap; max-width:260px; overflow:hidden; text-overflow:ellipsis;}
  .crumb:hover {background:rgba(148,163,184,.12); color:#F1F5F9;}
  .crumb.cur {color:#F8FAFC; background:linear-gradient(135deg, rgba(20,184,166,.28), rgba(99,102,241,.22)); cursor:default;}
  .sep {color:#475569; font-size:13px;}
  .tools button {border:0; background:transparent; width:34px; height:32px; border-radius:9px; cursor:pointer; font:600 16px Inter, sans-serif; color:#94A3B8;}
  .tools button:hover {background:rgba(148,163,184,.14); color:#F8FAFC;}
  #hint {position:absolute; left:16px; bottom:14px; z-index:5; display:flex; gap:8px; flex-wrap:wrap; align-items:center;
         font-size:12.5px; color:#94A3B8; pointer-events:none;}
  #wrap.open #hint {right: 360px;}
  .pill {background:rgba(15,23,42,.7); border:1px solid rgba(148,163,184,.16); border-radius:999px; padding:6px 12px; display:inline-flex; gap:7px; align-items:center; backdrop-filter: blur(8px);}
  .pill b {color:#5EEAD4;}
  .dot {width:9px; height:9px; border-radius:50%; display:inline-block; box-shadow:0 0 10px currentColor;}
  #side {position:absolute; top:12px; right:12px; bottom:12px; width:324px; background:rgba(15,23,42,.88); border:1px solid rgba(148,163,184,.16);
         border-radius:18px; box-shadow:0 20px 50px rgba(2,6,23,.5); transform: translateX(390px); transition: transform .25s ease; z-index:7;
         display:flex; flex-direction:column; overflow:hidden; backdrop-filter: blur(14px);}
  #wrap.open #side {transform:none;}
  #sideHead {padding:18px 18px 14px; border-bottom:1px solid rgba(148,163,184,.12); position:relative;}
  #sideBody {padding:12px 18px 18px; overflow:auto; flex:1;}
  #sideBody::-webkit-scrollbar {width:8px;} #sideBody::-webkit-scrollbar-thumb {background:#334155; border-radius:8px;}
  #close {position:absolute; top:14px; right:14px; border:0; background:rgba(148,163,184,.12); width:28px; height:28px; border-radius:8px; cursor:pointer; font-size:16px; color:#CBD5E1;}
  #close:hover {background:rgba(148,163,184,.22);}
  .kicker {display:inline-flex; align-items:center; gap:6px; font-size:11px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; padding:4px 10px; border-radius:999px;}
  h3 {margin:10px 0 4px; font: 700 20px/1.25 "Plus Jakarta Sans", Inter, sans-serif; color:#F8FAFC; padding-right:28px; letter-spacing:-.01em;}
  .muted {color:#94A3B8; font-size:13px; line-height:1.55; margin:4px 0;}
  .sec {margin:18px 0 8px; font-size:11px; font-weight:700; letter-spacing:.09em; color:#64748B; text-transform:uppercase;}
  .tags {display:flex; flex-wrap:wrap; gap:5px;}
  .tag {font-size:11.5px; background:rgba(148,163,184,.12); color:#CBD5E1; padding:3px 8px; border-radius:6px; font-family: ui-monospace, Menlo, monospace;}
  table {border-collapse:collapse; width:100%; font-size:13px;}
  td {border-top:1px solid rgba(148,163,184,.10); padding:7px 4px; vertical-align:top; word-break:break-word; color:#E2E8F0;}
  td.k {color:#94A3B8; width:40%;}
  .relrow {display:flex; align-items:center; gap:6px; font-size:13px; padding:7px 8px; border-radius:9px; cursor:pointer; color:#E2E8F0;}
  .relrow:hover {background:rgba(148,163,184,.10);}
  .reltype {font:600 11px ui-monospace, Menlo, monospace; color:#5EEAD4; background:rgba(20,184,166,.12); padding:2px 6px; border-radius:5px;}
  input {width:100%; padding:10px 12px; border:1px solid rgba(148,163,184,.2); background:rgba(2,6,23,.4); color:#F1F5F9; border-radius:11px; font:14px Inter, system-ui, sans-serif; outline:none;}
  input::placeholder {color:#64748B;}
  input:focus {border-color:#2DD4BF; box-shadow:0 0 0 3px rgba(45,212,191,.18);}
  .list {margin-top:8px;}
  .item {display:flex; gap:9px; align-items:center; padding:7px 8px; font-size:13.5px; cursor:pointer; border-radius:9px; color:#E2E8F0;}
  .item:hover {background:rgba(45,212,191,.10);}
  .item .sub {margin-left:auto; color:#64748B; font-size:12px; text-align:right;}
  .link {color:#5EEAD4; cursor:pointer; font-weight:500;}
  .link:hover {text-decoration:underline;}
  pre {white-space:pre-wrap; font-size:11.5px; background:rgba(2,6,23,.5); border:1px solid rgba(148,163,184,.12); color:#CBD5E1; padding:8px; border-radius:8px; margin:0;}
  .btn {display:inline-block; margin-top:16px; padding:9px 14px; border-radius:11px; border:0; color:#042F2E;
        background:linear-gradient(135deg,#5EEAD4,#2DD4BF); cursor:pointer; font:700 13px Inter, system-ui, sans-serif; box-shadow:0 6px 18px rgba(45,212,191,.25);}
  .btn:hover {filter:brightness(1.05);}
</style></head>
<body>
<div id="wrap">
  <div id="net"></div>
  <div id="top"><div id="crumbs"></div>
    <div class="tools"><button id="zin" title="Zoom in">+</button><button id="zout" title="Zoom out">−</button>
      <button id="fit" title="Fit to screen">⤢</button></div></div>
  <div id="hint"></div>
  <aside id="side"><div id="sideHead"></div><button id="close" title="Close">×</button><div id="sideBody"></div></aside>
</div>
<script>__VIS__</script>
<script>
const D = __DATA__, FOCUS = __FOCUS__;
const T = {}; D.schema.types.forEach(t => T[t.label] = t);
const byId = {}, byLabel = {};
D.nodes.forEach(n => { byId[n.id] = n; (byLabel[n.label] = byLabel[n.label] || []).push(n); });
Object.values(byLabel).forEach(l => l.sort((a, b) => String(a.caption).localeCompare(String(b.caption))));
const adj = {};
D.rels.forEach((r, i) => { (adj[r.s] = adj[r.s] || []).push(i); if (r.t !== r.s) (adj[r.t] = adj[r.t] || []).push(i); });
const FONT = 'Inter, "Segoe UI", system-ui, -apple-system, sans-serif';
const EMOJI = '"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt = n => Number(n).toLocaleString('en-US');
const BASE = [15, 23, 42];   // the dark canvas colour
const tint = (hex, a) => { const n = parseInt(hex.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255];
  return `rgb(${c.map((v, i) => Math.round(BASE[i] + (v - BASE[i]) * a)).join(',')})`; };   // solid colour, mixed with the canvas
const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
const HEAD = '"Plus Jakarta Sans", Inter, "Segoe UI", system-ui, sans-serif';
const wrap = document.getElementById('wrap'), sideHead = document.getElementById('sideHead'), sideBody = document.getElementById('sideBody');

function rr(ctx, x, y, w, h, r) { ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); }
function fitText(ctx, s, x, y, max) { s = String(s); if (ctx.measureText(s).width <= max) { ctx.fillText(s, x, y); return; }
  while (s.length > 1 && ctx.measureText(s + '…').width > max) s = s.slice(0, -1); ctx.fillText(s + '…', x, y); }
// A white card with a coloured accent, an icon and two lines of text, drawn on the canvas.
function card(o) {
  return ({ctx, x, y, state}) => {
    const w = o.w || 240, h = o.h || 76;
    return {nodeDimensions: {width: w, height: h}, drawNode() {
      ctx.save(); const L = x - w / 2, Tp = y - h / 2, on = state.hover || state.selected;
      ctx.shadowColor = on ? rgba(o.color, .6) : (o.big ? rgba(o.color, .32) : 'rgba(2,6,23,.55)'); ctx.shadowBlur = on ? 34 : (o.big ? 22 : 18); ctx.shadowOffsetY = on ? 0 : 6;
      rr(ctx, L, Tp, w, h, 18);
      const g = ctx.createLinearGradient(L, Tp, L + w, Tp + h); g.addColorStop(0, '#18233B'); g.addColorStop(1, '#0F172A');
      ctx.fillStyle = g; ctx.fill(); ctx.shadowColor = 'transparent';
      const sg = ctx.createLinearGradient(L, Tp, L + w, Tp + h); sg.addColorStop(0, rgba(o.color, on ? .95 : .55)); sg.addColorStop(1, 'rgba(148,163,184,.12)');
      ctx.lineWidth = state.selected ? 2.6 : (on ? 2 : 1.3); ctx.strokeStyle = sg; ctx.stroke();
      const r = Math.min(24, h / 2 - 10), cx = L + 20 + r;
      const ig = ctx.createRadialGradient(cx, y, 2, cx, y, r); ig.addColorStop(0, rgba(o.color, .38)); ig.addColorStop(1, rgba(o.color, .12));
      ctx.beginPath(); ctx.arc(cx, y, r, 0, Math.PI * 2); ctx.fillStyle = ig; ctx.fill();
      ctx.lineWidth = 1.2; ctx.strokeStyle = rgba(o.color, .6); ctx.stroke();
      ctx.font = `${Math.round(r * 0.95)}px ${EMOJI}`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = '#fff';
      ctx.fillText(o.icon, cx, y + 1);
      const tx = cx + r + 14, max = L + w - 16 - tx; ctx.textAlign = 'left';
      ctx.fillStyle = '#F8FAFC'; ctx.font = `700 ${o.big ? 25 : 21}px ${HEAD}`; fitText(ctx, o.title, tx, o.sub ? y - (o.big ? 13 : 12) : y, max);
      if (o.sub) { ctx.font = `500 ${o.big ? 18 : 15}px ${FONT}`; ctx.fillStyle = o.subColor || '#94A3B8'; fitText(ctx, o.sub, tx, y + (o.big ? 17 : 15), max); }
      ctx.restore(); }};
  };
}
const nodes = new vis.DataSet(), edges = new vis.DataSet();
const net = new vis.Network(document.getElementById('net'), {nodes, edges}, {
  physics: false, autoResize: true,
  layout: {improvedLayout: false},
  interaction: {hover: true, tooltipDelay: 120, dragNodes: true, zoomSpeed: 0.6, navigationButtons: false},
  nodes: {font: {face: FONT}},
  edges: {font: {face: FONT, size: 18, color: '#CBD5E1', background: 'rgba(10,16,32,0.94)', strokeWidth: 0},
          color: {color: 'rgba(148,163,184,0.42)', hover: '#5EEAD4', highlight: '#5EEAD4'}, arrows: {to: {enabled: true, scaleFactor: .65}},
          smooth: false, hoverWidth: 0.6, selectionWidth: 0.8, chosen: true},
});
let crumbs = [];
function setCrumbs(list) {
  crumbs = list; const el = document.getElementById('crumbs');
  el.innerHTML = list.map((c, i) => (i ? '<span class="sep">›</span>' : '') +
    `<button class="crumb${i === list.length - 1 ? ' cur' : ''}" data-i="${i}">${esc(c.title)}</button>`).join('');
  el.querySelectorAll('.crumb').forEach(b => b.onclick = () => { const c = crumbs[+b.dataset.i]; if (+b.dataset.i < crumbs.length - 1) c.go(); });
}
function openSide(head, body) { sideHead.innerHTML = head; sideBody.innerHTML = body; wrap.classList.add('open'); }
function closeSide() { wrap.classList.remove('open'); setTimeout(fit, 280); }
document.getElementById('close').onclick = closeSide;
function fit(maxZoom = 1.0, anim = false) {
  net.setSize('100%', '100%'); net.redraw();
  const el = document.getElementById('net'), W = el.clientWidth, H = el.clientHeight; let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  const pos = net.getPositions();
  nodes.get().forEach(n => { const p = pos[n.id]; if (!p) return;
    const w = (n.w || (n.widthConstraint && n.widthConstraint.maximum + 26) || 160) / 2, h = (n.h || 46) / 2;
    x0 = Math.min(x0, p.x - w); x1 = Math.max(x1, p.x + w); y0 = Math.min(y0, p.y - h); y1 = Math.max(y1, p.y + h); });
  if (x0 > x1) return;
  if (edges.get({filter: e => e.from === e.to}).length) { y0 -= 70; }
  const padX = 36, padTop = 74, padBot = 60;
  const scale = Math.min(maxZoom, (W - 2 * padX) / (x1 - x0), (H - padTop - padBot) / (y1 - y0));
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2 - ((padTop - padBot) / 2) / scale;
  net.moveTo({position: {x: cx, y: cy}, scale, animation: anim ? {duration: 300} : false});
}
function refit(maxZoom) { [30, 280, 700].forEach(ms => setTimeout(() => fit(maxZoom), ms)); }
function kicker(label) { const t = T[label]; return `<span class="kicker" style="background:${rgba(t.color, .16)};color:${tint(t.color, 1.25)};border:1px solid ${rgba(t.color, .35)}">${t.icon} ${label}</span>`; }
function reset() { nodes.clear(); edges.clear(); }

// ---------- 1. the ontology ----------
const POS0 = {Region: [-700, -400], City: [-260, -400], Pharmacy: [180, -400], Issue: [620, -400], PlanVersion: [1120, -400],
  Rule: [1120, -150], Strike: [-700, 60], Employee: [-260, 60], Shift: [620, 60], Absence: [-480, -170],
  Day: [180, 215], Role: [180, 540]};
const POS = Object.fromEntries(Object.entries(POS0).map(([k, [x, y]]) => [k, [x * 0.88, y]]));
const LOOP = {Employee: Math.PI / 2, Pharmacy: Math.PI / 2};
function schema() {
  reset(); closeSideQuiet();
  D.schema.types.forEach((t, i) => { const p = POS[t.label] || [1300, -400 + i * 120];
    nodes.add({id: 'T:' + t.label, x: p[0], y: p[1], w: 260, h: 84, shape: 'custom', kind: 'type', type: t.label,
      ctxRenderer: card({color: t.color, icon: t.icon, title: t.label, sub: `${fmt(t.count)} ${t.count === 1 ? 'node' : 'nodes'}`, w: 260, h: 84, big: true}),
      title: `${t.label}: ${t.desc}\nClick to open the ${fmt(t.count)} instances.`}); });
  const pair = {};
  D.schema.edges.forEach((e, i) => {
    const k = [e.from, e.to].sort().join('|'); const n = pair[k] = (pair[k] || 0) + 1;
    const self = e.from === e.to;
    edges.add({id: 'S' + i, from: 'T:' + e.from, to: 'T:' + e.to, label: `${e.type} · ${fmt(e.count)}`,
      width: 1.4 + Math.log10(e.count + 1) * 0.9,
      smooth: self ? false : (n > 1 ? {enabled: true, type: 'curvedCW', roundness: 0.16 * (n - 1)} : false),
      selfReference: self ? {size: 30, angle: LOOP[e.from] ?? Math.PI / 2, renderBehindTheNode: true} : undefined,
      title: `${e.from} -[${e.type}]-> ${e.to}: ${fmt(e.count)} links`});
  });
  setCrumbs([{title: 'Ontology', go: schema}]);
  const doms = {}; D.schema.types.forEach(t => (doms[t.domain] = doms[t.domain] || []).push(t));
  document.getElementById('hint').innerHTML =
    `<span class="pill"><b>${D.schema.types.length}</b> entity types · <b>${D.schema.edges.length}</b> relationship types · click a card to open it</span>`;
  refit(1.0);
}
function closeSideQuiet() { wrap.classList.remove('open'); }

// ---------- 2. one entity type and its instances ----------
const GRID_MAX = 24;
function openType(label, q) {
  reset();
  const t = T[label], all = byLabel[label] || [];
  nodes.add({id: 'C', x: 0, y: 0, w: 320, h: 88, shape: 'custom', kind: 'center', fixed: false,
    ctxRenderer: card({color: t.color, icon: t.icon, title: label, sub: `${fmt(all.length)} instances`, w: 320, h: 88, big: true})});
  // the instances, in a tidy grid below
  const shown = all.slice(0, GRID_MAX), cols = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(shown.length * 1.6)))), cw = 262, rh = 66;
  nodes.add({id: 'H', x: 0, y: 100, shape: 'text', label: all.length > GRID_MAX ? `First ${GRID_MAX} of ${fmt(all.length)} · search them all in the panel` : `All ${fmt(all.length)} instances`,
    font: {size: 16, color: '#64748B', face: FONT}, chosen: false});
  shown.forEach((n, k) => {
    const c = k % cols, r = Math.floor(k / cols);
    nodes.add({id: n.id, x: (c - (cols - 1) / 2) * cw, y: 160 + r * rh, shape: 'box', kind: 'instance',
      label: n.caption, title: `${label}: ${n.caption}\nClick to see its connections.`,
      color: {background: tint(t.color, .16), border: tint(t.color, .7), hover: {background: tint(t.color, .3), border: t.color},
              highlight: {background: tint(t.color, .34), border: t.color}},
      font: {size: 17, color: '#E2E8F0', face: FONT}, shadow: {enabled: true, color: 'rgba(2,6,23,.45)', size: 10, x: 0, y: 4}, margin: {top: 11, bottom: 11, left: 12, right: 12},
      widthConstraint: {minimum: 218, maximum: 218}, shapeProperties: {borderRadius: 12}, borderWidth: 1.2});
  });
  if (all.length > GRID_MAX) {
    const k = shown.length, c = k % cols, r = Math.floor(k / cols);
    nodes.add({id: 'MORE', x: (c - (cols - 1) / 2) * cw, y: 160 + r * rh, shape: 'box', kind: 'more', label: `+ ${fmt(all.length - GRID_MAX)} more`,
      color: {background: '#0F172A', border: '#334155'}, font: {size: 16, color: '#94A3B8', face: FONT},
      margin: 11, widthConstraint: {minimum: 218, maximum: 218}, shapeProperties: {borderRadius: 12, borderDashes: [5, 4]}});
  }
  setCrumbs([{title: 'Ontology', go: schema}, {title: label, go: () => openType(label)}]);
  document.getElementById('hint').innerHTML = `<span class="pill">Click an instance to see its connections · the panel lists its relationships</span>`;
  const keys = [...new Set(all.flatMap(n => Object.keys(n.props)))];
  openSide(`${kicker(label)}<h3>${fmt(all.length)} ${label} ${all.length === 1 ? 'instance' : 'instances'}</h3><p class="muted">${esc(t.desc)}</p>`,
    `<div class="sec">Properties</div><div class="tags">${keys.map(k => `<span class="tag">${esc(k)}</span>`).join('')}</div>
     <div class="sec">Relationships</div>` +
    D.schema.edges.filter(e => e.from === label || e.to === label).map(e => {
      const o = e.from === label ? e.to : e.from;
      return `<div class="relrow" data-type="${o}"><span>${e.from === label ? '' : T[o].icon + ' ' + o}</span>
        <span class="reltype">${e.from === label ? '' : '→ '}${e.type}${e.from === label ? ' →' : ''}</span>
        <span>${e.from === label ? T[o].icon + ' ' + o : ''}</span><span class="muted" style="margin-left:auto">${fmt(e.count)}</span></div>`;
    }).join('') +
    `<div class="sec">All instances</div><input id="q" placeholder="Search ${label.toLowerCase()}..." value="${esc(q || '')}"><div class="list" id="list"></div>`);
  sideBody.querySelectorAll('.relrow').forEach(el => el.onclick = () => openType(el.dataset.type));
  const draw = () => {
    const s = document.getElementById('q').value.toLowerCase();
    const hits = all.filter(n => !s || String(n.caption).toLowerCase().includes(s) || JSON.stringify(n.props).toLowerCase().includes(s));
    document.getElementById('list').innerHTML = hits.slice(0, 400).map(n =>
      `<div class="item" data-id="${n.id}"><span class="dot" style="background:${t.color};color:${t.color}"></span>${esc(n.caption)}</div>`).join('') ||
      '<p class="muted">No match.</p>';
    document.querySelectorAll('#list [data-id]').forEach(el => el.onclick = () => openInstance(el.dataset.id));
  };
  document.getElementById('q').oninput = draw; draw();
  refit(1.0);
}

// ---------- 3. one instance and its neighbours ----------
const PER_GROUP = 5;
let trail = [];
function openInstance(id, fromTrail) {
  const n = byId[id]; if (!n) return;
  reset();
  const t = T[n.label];
  nodes.add({id: 'C', x: 0, y: 0, w: 320, h: 92, shape: 'custom', kind: 'center',
    ctxRenderer: card({color: t.color, icon: t.icon, title: n.caption, sub: n.label, subColor: t.color, w: 320, h: 92, big: true})});
  const groups = {};
  (adj[id] || []).forEach(i => {
    const r = D.rels[i], out = r.s === id, other = byId[out ? r.t : r.s]; if (!other) return;
    const k = (out ? 'out|' : 'in|') + r.type + '|' + other.label;
    (groups[k] = groups[k] || {out, type: r.type, label: other.label, list: []}).list.push({r, other});
  });
  const sides = {out: [], in: []};
  Object.values(groups).sort((a, b) => a.type.localeCompare(b.type)).forEach(g => sides[g.out ? 'out' : 'in'].push(g));
  const HUB = 330, ITEM = 650, RH = 64, GG = 30;
  const all = [...sides.out, ...sides.in], sign = 1;
  const rowsOf = g => Math.min(g.list.length, PER_GROUP);
  const total = all.reduce((s, g) => s + rowsOf(g) * RH, 0) + Math.max(0, all.length - 1) * GG;
  let y = -total / 2;
  {
    all.forEach((g, gi) => { const sd = g.out ? 'out' : 'in';
      const rows = rowsOf(g), gy = y + (rows * RH) / 2 - RH / 2, hid = `HUB:${sd}:${gi}`, col = T[g.label].color;
      nodes.add({id: hid, x: sign * HUB, y: gy, shape: 'box', kind: 'hub', label: sd === 'out' ? `${g.type} →` : `← ${g.type}`,
        color: {background: '#0B1222', border: '#334155', hover: {background: '#111A2E', border: '#5EEAD4'}, highlight: {background: '#111A2E', border: '#5EEAD4'}},
        font: {size: 16, face: 'ui-monospace, Menlo, monospace', color: '#5EEAD4'}, margin: {top: 7, bottom: 7, left: 10, right: 10},
        shapeProperties: {borderRadius: 8}, title: `${sd === 'out' ? n.caption + ' -[' + g.type + ']-> ' + g.label : g.label + ' -[' + g.type + ']-> ' + n.caption} (${g.list.length})`});
      edges.add({from: sd === 'out' ? 'C' : hid, to: sd === 'out' ? hid : 'C', width: 1.8, color: {color: 'rgba(148,163,184,0.5)'}, arrows: {to: {enabled: sd === 'in', scaleFactor: .6}}});
      const show = g.list.length > PER_GROUP ? g.list.slice(0, PER_GROUP - 1) : g.list;
      show.forEach(({r, other}, k) => {
        const nid = 'I:' + other.id + ':' + hid;
        nodes.add({id: nid, ref: other.id, x: sign * ITEM, y: y + k * RH, shape: 'box', kind: 'instance',
          label: `${T[other.label].icon}  ${other.caption}`, title: `${other.label}: ${other.caption}` +
            (Object.keys(r.props).length ? '\n' + Object.entries(r.props).map(([a, b]) => a + ': ' + b).join(', ') : '') + '\nClick to move here.',
          color: {background: tint(col, .16), border: tint(col, .7), hover: {background: tint(col, .3), border: col}, highlight: {background: tint(col, .34), border: col}},
          font: {size: 17, color: '#E2E8F0', face: FONT}, shadow: {enabled: true, color: 'rgba(2,6,23,.45)', size: 10, x: 0, y: 4}, margin: {top: 10, bottom: 10, left: 12, right: 12},
          widthConstraint: {minimum: 300, maximum: 300}, shapeProperties: {borderRadius: 12}, borderWidth: 1.2});
        edges.add({from: sd === 'out' ? hid : nid, to: sd === 'out' ? nid : hid, width: 1.3, color: {color: tint(col, .6)},
          arrows: {to: {enabled: false}}});
      });
      if (g.list.length > PER_GROUP) {
        const mid = 'M:' + hid;
        nodes.add({id: mid, x: sign * ITEM, y: y + (PER_GROUP - 1) * RH, shape: 'box', kind: 'groupmore', owner: id, key: g,
          label: `+ ${fmt(g.list.length - PER_GROUP + 1)} more · see all`, title: 'Click to list them all',
          color: {background: '#0F172A', border: '#334155'}, font: {size: 15, color: '#94A3B8', face: FONT},
          margin: 10, widthConstraint: {minimum: 300, maximum: 300}, shapeProperties: {borderRadius: 12, borderDashes: [5, 4]}});
        edges.add({from: sd === 'out' ? hid : mid, to: sd === 'out' ? mid : hid, width: 1.1, dashes: [4, 4], color: {color: '#334155'}, arrows: {to: {enabled: false}}});
      }
      y += rows * RH + GG;
    });
  }
  if (!fromTrail) { trail = trail.filter(x => x !== id); trail.push(id); trail = trail.slice(-3); }
  setCrumbs([{title: 'Ontology', go: schema}, {title: n.label, go: () => openType(n.label)},
    ...trail.slice(0, -1).map(x => ({title: byId[x].caption, go: () => openInstance(x, true)})),
    {title: n.caption, go: () => {}}]);
  document.getElementById('hint').innerHTML = `<span class="pill">Arrows show the direction of each relationship · click any node to move there</span>`;
  const props = Object.entries(n.props).map(([k, v]) => `<tr><td class="k">${esc(k)}</td><td>${
      k === 'check' ? `<pre>${esc(v)}</pre>` : esc(typeof v === 'object' ? JSON.stringify(v) : v)}</td></tr>`).join('');
  openSide(`${kicker(n.label)}<h3>${esc(n.props.msg || n.caption)}</h3>`,
    `<div class="sec">Properties</div><table>${props}</table>` +
    Object.values(groups).map(g => `<div class="sec">${g.out ? '' : '← '}${esc(g.type)}${g.out ? ' →' : ''} · ${g.list.length} ${g.label}</div>` +
      g.list.slice(0, 40).map(({r, other}) => `<div class="item" data-id="${other.id}"><span class="dot" style="background:${T[other.label].color};color:${T[other.label].color}"></span>
        <span class="link">${esc(other.caption)}</span>${Object.keys(r.props).length ? `<span class="sub">${esc(Object.entries(r.props).map(([a, b]) => a + ': ' + b).join(', '))}</span>` : ''}</div>`).join('') +
      (g.list.length > 40 ? `<p class="muted">and ${g.list.length - 40} more</p>` : '')).join('') +
    `<span class="btn" id="alltype">See all ${esc(n.label)} instances</span>`);
  sideBody.querySelectorAll('[data-id]').forEach(el => el.onclick = () => openInstance(el.dataset.id));
  document.getElementById('alltype').onclick = () => openType(n.label);
  refit(1.0);
}
function openGroup(nd) {
  const g = nd.key, owner = byId[nd.owner];
  openSide(`${kicker(g.label)}<h3>${esc(owner.caption)}: ${esc(g.type)}</h3><p class="muted">${g.list.length} ${g.label} linked. Click one to move there.</p>`,
    `<input id="q" placeholder="Filter..."><div class="list" id="list"></div><span class="btn" id="backi">Back to ${esc(owner.caption)}</span>`);
  const draw = () => { const s = document.getElementById('q').value.toLowerCase();
    document.getElementById('list').innerHTML = g.list.filter(x => !s || String(x.other.caption).toLowerCase().includes(s))
      .map(x => `<div class="item" data-id="${x.other.id}"><span class="dot" style="background:${T[g.label].color};color:${T[g.label].color}"></span>${esc(x.other.caption)}</div>`).join('');
    document.querySelectorAll('#list [data-id]').forEach(el => el.onclick = () => openInstance(el.dataset.id)); };
  document.getElementById('q').oninput = draw; draw();
  document.getElementById('backi').onclick = () => openInstance(owner.id, true);
}

net.on('click', p => {
  if (!p.nodes.length) return;
  const nd = nodes.get(p.nodes[0]);
  if (nd.kind === 'type') openType(nd.type);
  else if (nd.kind === 'instance') openInstance(nd.ref || nd.id);
  else if (nd.kind === 'groupmore') openGroup(nd);
  else if (nd.kind === 'more') document.getElementById('q') && document.getElementById('q').focus();
});
net.on('hoverNode', p => { const nd = nodes.get(p.node); document.getElementById('net').style.cursor =
  ['type', 'instance', 'groupmore', 'more'].includes(nd.kind) ? 'pointer' : 'default'; });
net.on('blurNode', () => document.getElementById('net').style.cursor = 'default');
document.getElementById('fit').onclick = () => fit(1.0, true);
document.getElementById('zin').onclick = () => net.moveTo({scale: net.getScale() * 1.25, animation: {duration: 200}});
document.getElementById('zout').onclick = () => net.moveTo({scale: net.getScale() / 1.25, animation: {duration: 200}});
window.addEventListener('resize', () => fit());
let lastW = 0; new ResizeObserver(() => { const w = document.getElementById('net').clientWidth; if (Math.abs(w - lastW) > 4) { lastW = w; fit(); } })
  .observe(document.getElementById('net'));
if (document.fonts) document.fonts.ready.then(() => net.redraw());
schema();
if (FOCUS && byId[FOCUS]) setTimeout(() => openInstance(FOCUS), 150);
</script></body></html>
"""
