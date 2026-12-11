"""
DotTree — single-file deliverable
================================

A worldwide dotted addressing architecture for everything discoverable, readable,
and controllable. One character (the dot), one tree rooted in public root labels,
three node kinds (container / choice / leaf) plus states and vobjects, values as
part of the address, relative scopes, wildcards, and five reserved extensions
(.meta .schema .status .events .acl).

This file contains the complete system:

  - Resolver core          parse / resolve / read / write  (SPEC.md semantics)
  - Android device tree    screen (pixel + vector) / cam / audio / sensor / radio /
                           power / android.perms, plus a live device simulator
  - DotWire protocol       line protocol over TCP (SCOPE / READ / WRITE / BYE)
  - HTTP showcase          serves the interactive web page and a /dot + /log API
                           with a console feed of every web- and device-side write
  - Self-test              end-to-end checks across all layers

Usage:
    python3 dottree_all.py selftest          run the built-in end-to-end checks
    python3 dottree_all.py serve [port]      showcase on http://127.0.0.1:8765

Address examples:
    net.jones.phone.screen.pixel.10.5.color.255.80.0     set one pixel
    net.jones.phone.screen.pixel.*.*.color.0.0.0         clear the screen
    net.jones.phone.screen.vec.obj.7.at.16.9             move a vector object
    net.jones.phone.cam.back.capture.photo               take a photo (a state)
    net.jones.phone.android.perms.app."com.instagram".cam.granted.true
"""

import json
import math
import random
import re
import socket
import threading
import time
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs


PAGE_HTML = r"""
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>DotTree · Android showcase</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; font-family: ui-monospace, Menlo, Consolas, monospace; background:#0b0d12; color:#cfd6e4; }
  header { padding:10px 16px; border-bottom:1px solid #232838; font-size:13px; color:#8b93a7; }
  header b { color:#e8ecf5; }
  main { display:flex; gap:16px; padding:16px; align-items:flex-start; flex-wrap:wrap; }
  .panel { background:#11141d; border:1px solid #232838; border-radius:10px; padding:14px; }
  .phone { width:360px; }
  .screen { background:#000; border:2px solid #2c3347; border-radius:14px; padding:8px; }
  canvas { display:block; width:320px; height:180px; image-rendering:pixelated; border-radius:6px; cursor:crosshair; }
  .row { display:flex; align-items:center; gap:8px; margin-top:10px; flex-wrap:wrap; }
  button { background:#1b2233; color:#cfd6e4; border:1px solid #2c3347; border-radius:6px;
           padding:5px 9px; font-family:inherit; font-size:12px; cursor:pointer; }
  button:hover { background:#243049; }
  button.on { background:#1d3a2a; border-color:#2f6b47; }
  input[type=range] { flex:1; }
  .label { font-size:11px; color:#8b93a7; min-width:74px; }
  .val { font-size:12px; color:#e8ecf5; min-width:150px; }
  .palette { display:flex; gap:6px; margin-top:10px; }
  .sw { width:22px; height:22px; border-radius:5px; border:2px solid #2c3347; cursor:pointer; }
  .sw.sel { border-color:#e8ecf5; }
  .console { width:560px; }
  .console h2 { margin:0 0 8px; font-size:13px; color:#8b93a7; font-weight:normal; }
  #log { height:520px; overflow-y:auto; font-size:11px; line-height:1.55; }
  .line { white-space:pre-wrap; word-break:break-all; }
  .t { color:#5b6274; }
  .src-web { color:#6ea8ff; }
  .src-device { color:#e0a458; }
  .op { color:#e8ecf5; }
  .ok { color:#6fbf8f; }
  .err { color:#e06c75; }
  .addr { color:#c0c7d8; }
</style>
</head>
<body>
<header>DotTree Android showcase — device root <b>net.jones.phone</b> — every interaction below is a plain dotted address</header>
<main>
  <section class="panel phone">
    <div class="screen"><canvas id="scr" width="32" height="18"></canvas></div>
    <div class="palette" id="palette"></div>
    <div class="row"><span class="label">screen.brightness</span>
      <input type="range" id="bri" min="0" max="100" value="80"><span class="val" id="brival">80</span></div>
    <div class="row">
      <button id="scrbtn">screen.on</button>
      <button id="fill">pixel.*.* → 0.0.0</button>
      <button id="rot">rotation</button>
    </div>
    <div class="row">
      <span class="label">vec mode</span>
      <button data-shape="line">line</button>
      <button data-shape="rect">rect</button>
      <button data-shape="circle">circle</button>
      <button data-shape="text">text</button>
      <button id="vechide">obj.*.visible → false</button>
    </div>
    <div class="row">
      <canvas id="photo" width="64" height="36" style="width:128px;height:72px;"></canvas>
      <div>
        <button id="capture">cam.back.capture.photo</button>
        <button id="torch">cam.back.torch</button>
        <button id="camon">cam.back.on</button>
      </div>
    </div>
    <div class="row"><span class="label">audio.mic.level</span><span class="val" id="mic">–</span>
      <button id="mute">audio.mic.mute</button></div>
    <div class="row"><span class="label">audio.route</span><span class="val" id="route">–</span>
      <button id="routenext">next route</button></div>
    <div class="row"><span class="label">power.battery</span><span class="val" id="batt">–</span></div>
    <div class="row"><span class="label">sensor.accel</span><span class="val" id="accel">–</span></div>
    <div class="row"><span class="label">perm instagram</span><span class="val" id="permig">–</span>
      <button id="permtoggle">grant / revoke cam</button></div>
  </section>

  <section class="panel console">
    <h2>console — what happens in the background (web = your clicks · device = the phone itself)</h2>
    <div id="log"></div>
  </section>
</main>
<script>
const P = "net.jones.phone";
const W = 32, H = 18;
const PALETTE = [[255,80,80],[110,220,120],[90,140,255],[255,210,70],[240,240,240],[0,0,0]];
let color = PALETTE[0];
let lastSeq = 0;
let vecShape = null;
let vecList = {};

const ctx = document.getElementById("scr").getContext("2d");
const pctx = document.getElementById("photo").getContext("2d");

async function dot(op, address) {
  const r = await fetch("/dot", {method:"POST", headers:{"Content-Type":"application/json"},
    body: JSON.stringify({op, address})});
  return r.json();
}
const read  = a => dot("READ", a);
const write = a => dot("WRITE", a);

function drawScreen(map) {
  ctx.fillStyle = "#000"; ctx.fillRect(0,0,W,H);
  for (const [addr, val] of Object.entries(map || {})) {
    const seg = addr.split(".");
    const x = +seg[seg.length-2], y = +seg[seg.length-1];
    const rgb = String(val).split(".");
    if (rgb.length >= 3 && x < W && y < H) {
      ctx.fillStyle = `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;
      ctx.fillRect(x, y, 1, 1);
    }
  }
  drawVector();
}

function xy(s) { const p = String(s).split("."); return [+p[0] || 0, +p[1] || 0]; }

function drawVector() {
  const objs = Object.entries(vecList)
    .map(([addr, o]) => [ +(addr.split(".").pop()), o ])
    .filter(([, o]) => o && o.visible === "true" && o.shape && o.shape !== "none")
    .sort((a, b) => (+a[1].z || 0) - (+b[1].z || 0));
  for (const [, o] of objs) {
    const rgb = String(o.color || "255.255.255").split(".");
    ctx.strokeStyle = ctx.fillStyle = `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;
    ctx.lineWidth = Math.max(1, +o.width || 1);
    const [ax, ay] = xy(o.at);
    if (o.shape === "circle") {
      ctx.beginPath(); ctx.arc(ax, ay, Math.max(1, +o.r || 1), 0, Math.PI * 2); ctx.stroke();
    } else if (o.shape === "rect") {
      const [w, h] = xy(o.size);
      ctx.strokeRect(ax - w/2, ay - h/2, w, h);
    } else if (o.shape === "line") {
      const [tx, ty] = xy(o.to);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(tx, ty); ctx.stroke();
    } else if (o.shape === "text") {
      ctx.font = "6px monospace";
      ctx.fillText(String(o.text || ""), ax, ay);
    }
  }
}

function drawPhoto(data) {
  let seed = 0;
  for (const c of String(data)) seed = (seed * 31 + c.charCodeAt(0)) >>> 0;
  let s = seed || 1;
  const rnd = () => (s = (s * 1103515245 + 12345) >>> 0) / 4294967296;
  for (let x = 0; x < 64; x++) for (let y = 0; y < 36; y++) {
    const v = rnd();
    pctx.fillStyle = `rgb(${40+v*180|0},${60+v*160|0},${90+v*150|0})`;
    pctx.fillRect(x, y, 1, 1);
  }
}

function esc(s) { const d = document.createElement("div"); d.textContent = String(s); return d.innerHTML; }

function logLine(e) {
  const el = document.createElement("div");
  el.className = "line";
  const res = e.result;
  const resText = (res !== null && typeof res === "object") ? JSON.stringify(res) : esc(res);
  const cls = String(res).startsWith("ERR") ? "err" : "ok";
  el.innerHTML = `<span class="t">${e.ts}</span> <span class="src-${e.source}">${e.source}</span> `
    + `<span class="op">${e.op}</span> <span class="addr">${esc(e.address)}</span> → <span class="${cls}">${resText}</span>`;
  const log = document.getElementById("log");
  log.appendChild(el);
  while (log.children.length > 400) log.removeChild(log.firstChild);
  log.scrollTop = log.scrollHeight;
}

async function pollLog() {
  const r = await fetch("/log?since=" + lastSeq);
  const data = await r.json();
  for (const e of data.events) { lastSeq = Math.max(lastSeq, e.seq); logLine(e); }
}

const routes = ["earpiece", "speaker", "bluetooth"];

async function loop() {
  try {
    const px = await read(P + ".screen.pixel.*.*.color");
    if (px.ok) drawScreen(px.result);
    const vec = await read(P + ".screen.vec.obj.*");
    if (vec.ok) vecList = vec.result;
    const mic = await read(P + ".audio.mic.level");
    if (mic.ok) document.getElementById("mic").textContent = mic.result + " dB";
    const batt = await read(P + ".power.battery.level");
    if (batt.ok) document.getElementById("batt").textContent = batt.result + " %";
    const acc = await read(P + ".sensor.accel.reading");
    if (acc.ok) document.getElementById("accel").textContent = String(acc.result);
    const route = await read(P + ".audio.route");
    if (route.ok) document.getElementById("route").textContent = route.result;
    const perm = await read(P + '.android.perms.app."com.instagram".cam.granted');
    if (perm.ok) document.getElementById("permig").textContent = "granted = " + perm.result;
    const scr = await read(P + ".screen.on");
    document.getElementById("scrbtn").className = scr.ok && scr.result === "true" ? "on" : "";
    await pollLog();
  } catch (e) {}
}

document.getElementById("scr").addEventListener("click", async (ev) => {
  const rect = ev.target.getBoundingClientRect();
  const x = Math.min(W-1, Math.floor((ev.clientX - rect.left) / rect.width * W));
  const y = Math.min(H-1, Math.floor((ev.clientY - rect.top) / rect.height * H));
  if (vecShape) { await vecPlace(x, y); return; }
  await write(`${P}.screen.pixel.${x}.${y}.color.${color.join(".")}`);
});

async function vecPlace(x, y) {
  const id = Object.keys(vecList).map(a => +a.split(".").pop())
    .filter(i => i > 0 && (!vecList[`${P}.screen.vec.obj.${i}`] || vecList[`${P}.screen.vec.obj.${i}`].visible !== "true"))
    .sort((a, b) => a - b)[0];
  if (id === undefined) return;
  const base = `${P}.screen.vec.obj.${id}`;
  await write(`${base}.shape.${vecShape}`);
  await write(`${base}.color.${color.join(".")}`);
  if (vecShape === "circle") { await write(`${base}.at.${x}.${y}`); await write(`${base}.r.6`); }
  if (vecShape === "rect")   { await write(`${base}.at.${x}.${y}`); await write(`${base}.size.12.8`); }
  if (vecShape === "line")   { await write(`${base}.from.${x}.${y}`); await write(`${base}.to.${Math.min(W-1,x+9)}.${Math.min(H-1,y+5)}`); }
  if (vecShape === "text")   { await write(`${base}.at.${x}.${y}`); }
  await write(`${base}.visible.true`);
}

document.querySelectorAll("button[data-shape]").forEach(btn => {
  btn.onclick = () => {
    if (vecShape === btn.dataset.shape) { vecShape = null; btn.className = ""; return; }
    vecShape = btn.dataset.shape;
    document.querySelectorAll("button[data-shape]").forEach(b => b.className = "");
    btn.className = "on";
  };
});

document.getElementById("vechide").onclick = () => write(`${P}.screen.vec.obj.*.visible.false`);

const bri = document.getElementById("bri");
bri.addEventListener("change", async () => {
  await write(`${P}.screen.brightness.${bri.value}`);
  document.getElementById("brival").textContent = bri.value;
});

document.getElementById("fill").onclick = () => write(`${P}.screen.pixel.*.*.color.0.0.0`);

document.getElementById("scrbtn").onclick = async () => {
  const cur = await read(P + ".screen.on");
  await write(P + ".screen.on." + (cur.result === "true" ? "false" : "true"));
};

document.getElementById("rot").onclick = async () => {
  const cur = await read(P + ".screen.rotation");
  const i = routes.indexOf(cur.result);
  const states = ["auto", "portrait", "landscape"];
  await write(P + ".screen.rotation." + states[(i + 1) % states.length]);
};

document.getElementById("capture").onclick = async () => {
  const r = await write(P + ".cam.back.capture.photo");
  if (r.ok) {
    const shot = await read(P + ".cam.back.capture.last.data");
    if (shot.ok) drawPhoto(shot.result);
  }
};

const toggle = (addr) => async () => {
  const cur = await read(addr);
  if (cur.ok) await write(addr + "." + (cur.result === "true" ? "false" : "true"));
};
document.getElementById("torch").onclick = toggle(P + ".cam.back.torch");
document.getElementById("camon").onclick = toggle(P + ".cam.back.on");
document.getElementById("mute").onclick = toggle(P + ".audio.mic.mute");

document.getElementById("routenext").onclick = async () => {
  const cur = await read(P + ".audio.route");
  const i = routes.indexOf(cur.result);
  await write(P + ".audio.route." + routes[(i + 1) % routes.length]);
};

document.getElementById("permtoggle").onclick = async () => {
  const addr = P + '.android.perms.app."com.instagram".cam.granted';
  const cur = await read(addr);
  if (cur.ok) await write(addr + "." + (cur.result === "true" ? "false" : "true"));
};

const pal = document.getElementById("palette");
PALETTE.forEach((c, i) => {
  const sw = document.createElement("div");
  sw.className = "sw" + (i === 0 ? " sel" : "");
  sw.style.background = `rgb(${c.join(",")})`;
  sw.onclick = () => { color = c; document.querySelectorAll(".sw").forEach(s => s.classList.remove("sel")); sw.classList.add("sel"); };
  pal.appendChild(sw);
});

(async () => {
  await write(P + ".screen.pixel.16.9.color.255.210.70");
  await loop();
  setInterval(loop, 600);
})();
</script>
</body>
</html>
"""


# ======================================================================
# 1. Resolver core
# ======================================================================

import re
import time

ROOT_LABELS = {"com", "net", "org", "io", "gov", "edu"}
RESERVED = {"meta", "schema", "status", "events", "acl"}
LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
NUM_PREFIX = re.compile(r"^[0-9]+(?:\.[0-9]+)*")


class DotTreeError(Exception):
    pass


class _NoMatch(Exception):
    pass


def parse(address):
    if not isinstance(address, str):
        raise DotTreeError("address must be a string")
    s = address.strip()
    if not s:
        raise DotTreeError("empty address")
    if s.startswith(".") or s.endswith(".") or ".." in s:
        raise DotTreeError("empty segment in %r" % address)
    segments = []
    rest = s
    while rest:
        if rest[0] == '"':
            end = rest.find('"', 1)
            if end < 0:
                raise DotTreeError("unterminated quoted segment in %r" % address)
            content = rest[1:end]
            tail = rest[end + 1:]
            if tail == "":
                segments.append(("value", content))
                rest = ""
            elif tail[0] == ".":
                segments.append(("label", content))
                rest = tail[1:]
            else:
                raise DotTreeError("unexpected characters after quoted segment in %r" % address)
            continue
        m = NUM_PREFIX.match(rest)
        if m:
            num = m.group(0)
            tail = rest[len(num):]
            if tail == "":
                segments.append(("value", num))
                rest = ""
            elif tail[0] == ".":
                for piece in num.split("."):
                    segments.append(("index", piece))
                rest = tail[1:]
            else:
                raise DotTreeError("invalid address %r" % address)
            continue
        dot = rest.find(".")
        part = rest if dot < 0 else rest[:dot]
        rest = "" if dot < 0 else rest[dot + 1:]
        if part == "*":
            segments.append(("wild", part))
        elif LABEL_RE.match(part):
            segments.append(("label", part))
        else:
            raise DotTreeError("invalid segment %r in %r" % (part, address))
    return segments


def convert(raw):
    if re.fullmatch(r"[0-9]+", raw):
        return int(raw)
    return raw


def is_absolute(address):
    segments = parse(address)
    return bool(segments) and segments[0][0] == "label" and segments[0][1].lower() in ROOT_LABELS


def _valid_name(name):
    if name in RESERVED:
        raise DotTreeError("%r is a reserved extension" % name)
    if not LABEL_RE.match(name):
        raise DotTreeError("invalid node name %r" % name)
    return name


class Node:
    kind = "container"

    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = {}
        self.meta = {}
        self.acl = {"read": [], "write": []}
        self.events = []
        self.last_seen = time.time()

    @property
    def address(self):
        parts = []
        node = self
        while node is not None and node.name:
            parts.append(node.name)
            node = node.parent
        return ".".join(reversed(parts))

    def branch(self, name):
        self.children[_valid_name(name)] = child = Node(name, self)
        return child

    def choice(self, name, states, default=None):
        self.children[_valid_name(name)] = child = Choice(name, self, states, default)
        return child

    def leaf(self, name, schema=None):
        self.children[_valid_name(name)] = child = Leaf(name, self, schema)
        return child

    def log(self, value):
        self.last_seen = time.time()
        self.events.append({"ts": round(time.time(), 3), "address": self.address, "value": value})


class State(Node):
    kind = "state"


class Choice(Node):
    kind = "choice"

    def __init__(self, name, parent, states, default=None):
        super().__init__(name, parent)
        self.default = default or states[0]
        if self.default not in states:
            raise DotTreeError("default %r not in states" % self.default)
        for state in states:
            self.children[state] = State(state, self)
        self.active = self.default

    def activate(self, state):
        if state not in self.children:
            raise DotTreeError("unknown state %r for %s" % (state, self.address))
        self.active = state
        self.log(state)


class Leaf(Node):
    kind = "leaf"

    def __init__(self, name, parent, schema=None):
        super().__init__(name, parent)
        self.value = None
        self.schema_hint = schema

    def set(self, value):
        self.value = value
        self.log(value)


class VObject(Node):
    kind = "vobject"

    def add(self, node):
        self.children[node.name] = node
        return node


class Resolver:
    def __init__(self):
        self.roots = {tld: Node(tld) for tld in ROOT_LABELS}

    def root(self, tld):
        tld = tld.lower()
        if tld not in self.roots:
            raise DotTreeError("unknown root label %r" % tld)
        return self.roots[tld]

    def node(self, address, scope=None):
        pairs, wild = self._resolve_segs(parse(address), scope)
        if wild or len(pairs) != 1 or pairs[0][1] is not None:
            raise DotTreeError("address %r does not name exactly one node" % address)
        return pairs[0][0]

    def read(self, address, scope=None):
        pairs, wild = self._resolve_segs(parse(address), scope)
        if wild:
            return {nd.address: self._read_one(nd, ext) for nd, ext in pairs}
        node, ext = pairs[0]
        return self._read_one(node, ext)

    def write(self, address, scope=None):
        pairs, wild = self._resolve_segs(parse(address), scope)
        results = {}
        for node, ext in pairs:
            results[node.address] = self._apply_write(node, ext)
        if wild:
            return results
        return results[pairs[0][0].address]

    def _resolve_segs(self, segments, scope):
        if segments and segments[0][0] == "label" and segments[0][1].lower() in ROOT_LABELS:
            try:
                return self._walk([self.roots[segments[0][1].lower()]], segments[1:])
            except _NoMatch:
                raise DotTreeError("cannot resolve %r" % _render(segments))
        if not scope:
            raise DotTreeError("relative address %r without scope" % _render(segments))
        for start in scope:
            try:
                return self._walk([start], segments)
            except _NoMatch:
                continue
        raise DotTreeError("cannot resolve %r from scope" % _render(segments))

    def _walk(self, starts, segments):
        pairs = [(node, None) for node in starts]
        wild = False
        i = 0
        n = len(segments)
        while i < n:
            typ, val = segments[i]
            if typ == "wild":
                wild = True
                seen = {}
                for node, _ in pairs:
                    for child in node.children.values():
                        seen[child.address] = child
                if not seen:
                    raise _NoMatch()
                pairs = [(child, None) for child in seen.values()]
                i += 1
                continue
            if typ in ("index", "value"):
                trailing = all(segments[k][0] in ("index", "value") for k in range(i, n))
                nxt = []
                for node, ext in pairs:
                    if ext is not None:
                        raise _NoMatch()
                    if node.kind == "leaf":
                        if not trailing:
                            raise DotTreeError("value must terminate the address")
                        chain = ".".join(segments[k][1] for k in range(i, n))
                        nxt.append((node, ("value", chain)))
                        continue
                    child = node.children.get(val)
                    if child is not None:
                        nxt.append((child, None))
                        continue
                    if trailing and "." in val:
                        cur = node
                        ok = True
                        for piece in val.split("."):
                            c = cur.children.get(piece)
                            if c is None:
                                ok = False
                                break
                            cur = c
                        if ok:
                            nxt.append((cur, None))
                if not nxt:
                    raise _NoMatch()
                pairs = nxt
                i = n if trailing else i + 1
                continue
            nxt = []
            for node, ext in pairs:
                if ext is not None:
                    raise _NoMatch()
                if val in RESERVED and i == n - 1:
                    nxt.append((node, val))
                    continue
                child = node.children.get(val)
                if child is not None:
                    nxt.append((child, None))
            if not nxt:
                raise _NoMatch()
            pairs = nxt
            i += 1
        return pairs, wild

    def _read_one(self, node, ext):
        if isinstance(ext, tuple) and ext[0] == "value":
            return node.value == convert(ext[1])
        if ext == "meta":
            return dict({"address": node.address, "kind": node.kind}, **node.meta)
        if ext == "schema":
            return self._schema(node)
        if ext == "status":
            return {"address": node.address, "reachable": True,
                    "last_seen_s": round(time.time() - node.last_seen, 3)}
        if ext == "events":
            return list(node.events)
        if ext == "acl":
            return dict(node.acl)
        if node.kind == "leaf":
            return node.value
        if node.kind == "choice":
            return node.active
        if node.kind == "state":
            return node.parent.active == node.name
        if node.kind == "vobject":
            return {name: self._read_one(child, None)
                    for name, child in sorted(node.children.items())}
        return sorted(node.children)

    def _schema(self, node):
        if node.kind == "choice":
            return {"kind": "choice", "states": sorted(node.children),
                    "active": node.active, "default": node.default}
        if node.kind == "leaf":
            data = {"kind": "leaf", "value": node.value}
            if node.schema_hint is not None:
                data["range"] = node.schema_hint
            return data
        return {"kind": node.kind, "children": sorted(node.children)}

    def _apply_write(self, node, ext):
        if isinstance(ext, tuple) and ext[0] == "value":
            if node.kind != "leaf":
                raise DotTreeError("cannot write a value to %s %s" % (node.kind, node.address))
            value = convert(ext[1])
            node.set(value)
            return value
        if ext is not None:
            raise DotTreeError("reserved extension %r is read-only" % ext)
        if node.kind == "state":
            node.parent.activate(node.name)
            return node.parent.active
        if node.kind == "choice":
            node.activate(node.default)
            return node.active
        raise DotTreeError("cannot write to %s %s" % (node.kind, node.address))


def _render(segments):
    return ".".join(val for _, val in segments)

# ======================================================================
# 2. Android device tree + simulator
# ======================================================================

import math
import random
import threading
import time



def _add(parent, name):
    parent.children[name] = Node(name, parent)
    return parent.children[name]


def build_phone(resolver, owner="jones"):
    phone = _add(_add(resolver.root("net"), owner), "phone")

    screen = _add(phone, "screen")
    screen.choice("on", ("true", "false"), default="true")
    screen.leaf("brightness", schema=(0, 100)).set(80)
    screen.choice("rotation", ("auto", "portrait", "landscape"), default="auto")
    screen.choice("darkmode", ("true", "false"), default="false")
    screen.leaf("refresh", schema=(30, 120)).set(60)
    screen.acl = {"read": ["*"], "write": ["net.jones.phone", "android.systemui"]}
    grid = _add(screen, "pixel")
    for x in range(32):
        col = _add(grid, str(x))
        for y in range(18):
            _add(col, str(y)).leaf("color").set("16.16.20")

    vec = _add(screen, "vec")
    objs = _add(vec, "obj")
    for i in range(16):
        obj = VObject(str(i), objs)
        objs.children[str(i)] = obj
        obj.add(obj.choice("shape", ("none", "line", "rect", "circle", "text"), default="none"))
        obj.add(obj.leaf("at")).set("0.0")
        obj.add(obj.leaf("size")).set("10.10")
        obj.add(obj.leaf("r")).set(8)
        obj.add(obj.leaf("from")).set("0.0")
        obj.add(obj.leaf("to")).set("10.10")
        obj.add(obj.leaf("text")).set("DotTree")
        obj.add(obj.leaf("color")).set("255.210.70")
        obj.add(obj.leaf("width")).set(2)
        obj.add(obj.leaf("z")).set(1)
        obj.add(obj.choice("visible", ("true", "false"), default="false"))

    cam = _add(phone, "cam")
    back = _add(cam, "back")
    back.choice("on", ("true", "false"), default="false")
    back.choice("torch", ("true", "false"), default="false")
    back.leaf("zoom", schema=(1.0, 8.0)).set(1.0)
    back.branch("focus").choice("mode", ("auto", "macro", "continuous"), default="auto")
    capture = back.branch("capture")
    capture.choice("photo", ("start",), default="start")
    capture.branch("last").leaf("data")
    front = _add(cam, "front")
    front.choice("on", ("true", "false"), default="false")
    back.meta.update({"sensor": "12MP", "flash": True})
    front.meta.update({"sensor": "8MP", "flash": False})

    audio = _add(phone, "audio")
    mic = _add(audio, "mic")
    mic.choice("mute", ("true", "false"), default="false")
    mic.leaf("gain", schema=(0, 100)).set(70)
    mic.leaf("level").set(0.0)
    speaker = _add(audio, "speaker")
    speaker.leaf("volume", schema=(0, 100)).set(60)
    audio.choice("route", ("earpiece", "speaker", "bluetooth"), default="speaker")

    sensor = _add(phone, "sensor")
    accel = _add(sensor, "accel")
    accel.leaf("reading").set("0.00.0.00.-9.81")
    accel.leaf("rate", schema=(1, 200)).set(50)
    gps = _add(sensor, "gps")
    gps.choice("on", ("true", "false"), default="true")
    _add(gps, "location").leaf("lat").set(52.3712)
    gps.children["location"].leaf("lon").set(4.8951)

    radio = _add(phone, "radio")
    wifi = _add(radio, "wifi")
    wifi.choice("on", ("true", "false"), default="true")
    home_net = _add(wifi, "home-5g")
    home_net.choice("connected", ("true", "false"), default="true")
    home_net.meta.update({"ssid": "home-5g", "band": "5GHz"})

    power = _add(phone, "power")
    power.branch("battery").leaf("level", schema=(0, 100)).set(87)
    power.choice("charging", ("fast", "slow", "off"), default="off")
    power.choice("saver", ("true", "false"), default="false")

    android = _add(phone, "android")
    apps = _add(_add(android, "perms"), "app")
    for pkg in ("com.instagram", "com.spotify", "com.maps"):
        app = _add(apps, pkg)
        app.branch("cam").choice("granted", ("true", "false"), default="false")
        app.branch("mic").choice("granted", ("true", "false"), default="false")
        app.branch("location").choice("granted", ("true", "false"), default="false")
        app.acl = {"read": ["*"], "write": ["app:" + pkg]}
    return phone


class Simulator:
    def __init__(self, resolver, hub=None, prefix="net.jones.phone"):
        self.resolver = resolver
        self.hub = hub
        self.prefix = prefix
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)

    def _run(self):
        while not self._stop.wait(1.0):
            try:
                self._tick()
            except Exception:
                pass

    def _tick(self):
        p = self.prefix
        self._animate()
        muted = self.resolver.read(p + ".audio.mic.mute") == "true"
        level = 0.0 if muted else round(random.uniform(8, 55), 1)
        self.resolver.write(p + ".audio.mic.level." + str(level))
        self._emit("WRITE", p + ".audio.mic.level", level)

        accel = "%.2f.%.2f.-9.81" % (random.uniform(-2, 2), random.uniform(-2, 2))
        self.resolver.node(p + ".sensor.accel.reading").set(accel)
        self._emit("WRITE", p + ".sensor.accel.reading", accel)

        battery = self.resolver.node(p + ".power.battery.level")
        if random.random() < 0.15 and battery.value > 5:
            battery.set(battery.value - 1)
            self._emit("WRITE", p + ".power.battery.level", battery.value)

    def _animate(self):
        addr = self.prefix + ".screen.vec.obj.0"
        t = time.time()
        if not getattr(self, "_vec_init", False):
            self.resolver.write(addr + ".shape.circle")
            self.resolver.write(addr + ".color.255.80.0")
            self.resolver.write(addr + ".width.2")
            self._vec_init = True
        x = 16 + int(round(12 * math.sin(t / 2.0)))
        y = 9 + int(round(6 * math.cos(t / 3.0)))
        self.resolver.write(addr + ".at." + str(x) + "." + str(y))
        self._emit("WRITE", addr + ".at", "%d.%d" % (x, y))
        radius = 4 + int(round(2 * abs(math.sin(t / 1.5))))
        self.resolver.write(addr + ".r." + str(radius))
        self._emit("WRITE", addr + ".r", radius)
        self.resolver.write(addr + ".visible.true")

    def _emit(self, op, address, result):
        if self.hub is not None:
            self.hub.emit("device", op, address, result)

    def take_photo(self):
        seed = random.randint(1000, 9999)
        data = "seed:%d:32x18" % seed
        self.resolver.node(self.prefix + ".cam.back.capture.last.data").set(data)
        self._emit("WRITE", self.prefix + ".cam.back.capture.last.data", data)
        return data

# ======================================================================
# 3. DotWire protocol
# ======================================================================

import json
import socket
import threading



def format_result(value):
    return json.dumps(value, sort_keys=True, default=str)


class DotWireServer:
    def __init__(self, resolver=None, host="127.0.0.1", port=0):
        self.resolver = resolver or Resolver()
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind((host, port))
        self._socket.listen(16)
        self.host, self.port = self._socket.getsockname()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._socket.close()
        self._thread.join(timeout=2)

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._socket.accept()
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn):
        session = {"scope": None}
        writer = conn.makefile("wb")
        try:
            for raw in conn.makefile("rb"):
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                response = self.handle(line, session)
                writer.write((response + "\n").encode("utf-8"))
                writer.flush()
                if response.startswith("BYE"):
                    break
        finally:
            conn.close()

    def handle(self, line, session):
        parts = line.split(None, 1)
        op = parts[0].upper()
        argument = parts[1].strip() if len(parts) > 1 else ""
        try:
            if op == "SCOPE":
                return self._scope(argument, session)
            if op == "READ":
                return "OK " + format_result(self.resolver.read(argument, session["scope"]))
            if op == "WRITE":
                return "OK " + format_result(self.resolver.write(argument, session["scope"]))
            if op == "BYE":
                return "BYE"
            return "ERR unknown operation %r" % op
        except DotTreeError as exc:
            return "ERR " + str(exc)

    def _scope(self, address, session):
        if not is_absolute(address):
            return "ERR scope must be an absolute address"
        node = self.resolver.node(address)
        chain = []
        current = node
        while current is not None and current.name:
            chain.append(current)
            current = current.parent
        session["scope"] = chain
        return "OK scope=" + node.address


class DotWireClient:
    def __init__(self, host="127.0.0.1", port=0):
        self._socket = socket.create_connection((host, port))
        self._reader = self._socket.makefile("rb")

    def send(self, line):
        self._socket.sendall((line + "\n").encode("utf-8"))
        return self._reader.readline().decode("utf-8").strip()

    def close(self):
        try:
            self.send("BYE")
        except OSError:
            pass
        self._socket.close()

# ======================================================================
# 4. HTTP showcase
# ======================================================================

import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs




class Hub:
    def __init__(self):
        self.resolver = Resolver()
        build_phone(self.resolver)
        self.events = deque(maxlen=500)
        self.seq = 0
        self.lock = threading.Lock()
        self.simulator = Simulator(self.resolver, self)
        self.simulator.start()

    def stop(self):
        self.simulator.stop()

    def emit(self, source, op, address, result):
        with self.lock:
            self.seq += 1
            self.events.append({
                "seq": self.seq,
                "ts": round(time.time(), 3),
                "source": source,
                "op": op,
                "address": address,
                "result": result,
            })

    def since(self, seq):
        with self.lock:
            return [e for e in self.events if e["seq"] > seq]

    def dot(self, op, address, source="web"):
        try:
            if op == "READ":
                result = self.resolver.read(address)
            elif op == "WRITE":
                result = self.resolver.write(address)
            else:
                raise DotTreeError("unsupported operation %r" % op)
            self.emit(source, op, address, result)
            return {"ok": True, "result": result}
        except DotTreeError as exc:
            self.emit(source, op, address, "ERR " + str(exc))
            return {"ok": False, "error": str(exc)}


class Handler(BaseHTTPRequestHandler):
    hub = None

    def _send(self, code, body, ctype="application/json"):
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            self._send(200, PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif url.path == "/log":
            since = int(parse_qs(url.query).get("since", ["0"])[0])
            self._send(200, {"events": self.hub.since(since)})
        elif url.path == "/snapshot":
            self._send(200, {"prefix": "net.jones.phone", "width": 32, "height": 18})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/dot":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        op = data.get("op", "").upper()
        address = data.get("address", "")
        out = self.hub.dot(op, address)
        if out["ok"] and op == "WRITE" and address.endswith("cam.back.capture.photo"):
            self.hub.simulator.take_photo()
        self._send(200, out)

    def log_message(self, *args):
        pass



# ======================================================================
# 5. Self-test, demo, CLI
# ======================================================================

def _selftest():
    failures = []

    def check(name, fn):
        try:
            fn()
            print("  ok   %s" % name)
        except Exception as exc:
            failures.append(name)
            print("  FAIL %s -> %s: %s" % (name, type(exc).__name__, exc))

    def test_parse_invariants():
        for bad in ["", "..", "a..b", ".a", "a."]:
            try:
                parse(bad)
                raise AssertionError("accepted %r" % bad)
            except DotTreeError:
                pass
        assert parse("screen.pixel.5.9.color")[-2] == ("index", "9")
        assert parse("255.0.0") == [("value", "255.0.0")]
        assert parse('android.perms.app."com.instagram".cam')[3] == ("label", "com.instagram")

    def test_resolution_and_lights():
        r = Resolver()
        net = r.root("net")
        home = net.branch("jones").branch("home")
        ground = home.branch("ground")
        room = ground.branch("livingroom")
        ceiling = room.branch("light").branch("ceiling")
        ceiling.choice("on", ("true", "false"), default="true")
        ceiling.leaf("brightness", schema=(0, 100))
        addr = "net.jones.home.ground.livingroom.light.ceiling.on"
        assert r.read(addr) == "true"
        r.write(addr + ".false")
        assert r.read(addr) == "false"
        assert r.write(addr) == "true"
        r.write("light.ceiling.brightness.45", [room])
        assert r.read("light.ceiling.brightness", [room]) == 45
        try:
            r.read("kitchen.light", [room])
            raise AssertionError("resolved foreign subtree")
        except DotTreeError:
            pass

    def test_phone_subsystems():
        r = Resolver()
        build_phone(r)
        assert r.write(P + ".screen.pixel.3.4.color.255.0.0") == "255.0.0"
        assert r.read(P + ".screen.pixel.3.4.color") == "255.0.0"
        assert len(r.write(P + ".screen.pixel.*.*.color.0.0.0")) == 576
        r.write(P + ".screen.vec.obj.9.shape.text")
        r.write(P + ".screen.vec.obj.9.at.10.8")
        r.write(P + ".screen.vec.obj.9.visible.true")
        obj = r.read(P + ".screen.vec.obj.9")
        assert obj["shape"] == "text" and obj["at"] == "10.8"
        assert r.write(P + '.android.perms.app."com.instagram".cam.granted.true') == "true"
        assert "android.systemui" in r.read(P + ".screen.acl")["write"]

    def test_camera_chain():
        r = Resolver()
        build_phone(r)
        sim = Simulator(r)
        assert r.write(P + ".cam.back.capture.photo") == "start"
        data = sim.take_photo()
        assert str(data).startswith("seed:")
        assert r.read(P + ".cam.back.capture.last.data") == data

    def test_wire_round_trip():
        r = Resolver()
        build_phone(r)
        server = DotWireServer(r)
        server.start()
        client = DotWireClient(server.host, server.port)
        try:
            assert client.send("SCOPE " + P + ".screen") == "OK scope=" + P + ".screen"
            assert client.send("READ brightness") == "OK 80"
            assert client.send("WRITE pixel.5.5.color.1.2.3") == 'OK "1.2.3"'
            assert client.send("READ pixel.5.5.color") == 'OK "1.2.3"'
            assert client.send("WRITE does.not.exist").startswith("ERR")
        finally:
            client.close()
            server.stop()

    def test_http_showcase():
        hub = Hub()
        Handler.hub = hub
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=5) as resp:
                assert b"<canvas" in resp.read()
            def dot(op, address):
                body = json.dumps({"op": op, "address": address}).encode()
                req = urllib.request.Request("http://127.0.0.1:%d/dot" % port, data=body,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return json.load(resp)
            assert dot("WRITE", P + ".screen.pixel.1.1.color.9.9.9")["result"] == "9.9.9"
            assert dot("READ", P + ".screen.pixel.1.1.color")["result"] == "9.9.9"
            time.sleep(1.3)
            with urllib.request.urlopen("http://127.0.0.1:%d/log?since=0" % port, timeout=5) as resp:
                events = json.load(resp)["events"]
            assert {e["source"] for e in events} >= {"web", "device"}
        finally:
            httpd.shutdown()
            hub.stop()
            Handler.hub = None

    check("parse invariants", test_parse_invariants)
    check("resolution + lights", test_resolution_and_lights)
    check("phone subsystems", test_phone_subsystems)
    check("camera chain", test_camera_chain)
    check("wire round trip", test_wire_round_trip)
    check("http showcase", test_http_showcase)
    print("\n%s (%d failures)" % ("SELFTEST PASSED" if not failures else "SELFTEST FAILED", len(failures)))
    return not failures


P = "net.jones.phone"


def _demo():
    resolver = Resolver()
    net = resolver.root("net")
    home = net.branch("jones").branch("home")
    ground = home.branch("ground")
    room = ground.branch("livingroom")
    ceiling = room.branch("light").branch("ceiling")
    ceiling.meta.update({"type": "light.dimmable", "firmware": "2.4.1"})
    ceiling.choice("on", ("true", "false"), default="true")
    ceiling.leaf("brightness", schema=(0, 100))
    base = "net.jones.home.ground.livingroom.light.ceiling"
    print("meta       ", resolver.read(base + ".meta"))
    print("schema     ", resolver.read(base + ".schema"))
    print("on?        ", resolver.read(base + ".on"))
    print("dim 45     ", resolver.write(base + ".brightness.45"))
    print("turn off   ", resolver.write(base + ".on.false"))
    print("on?        ", resolver.read(base + ".on"))
    print("room scope ", resolver.read("light.ceiling.on", [room]))
    print("all off    ", resolver.write("light.*.on.false", [room]))


def serve(port=8765):
    hub = Hub()
    Handler.hub = hub
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("DotTree Android showcase -> http://127.0.0.1:%d" % port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        hub.stop()


if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if mode == "selftest":
        sys.exit(0 if _selftest() else 1)
    elif mode == "demo":
        _demo()
    elif mode == "serve":
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    else:
        print("usage: dottree_all.py [selftest | demo | serve [port]]")
        sys.exit(2)
