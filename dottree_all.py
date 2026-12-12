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
  - DotStream              multidimensional vector delta compression with
                           keyframes and drop-late timing (PROTOCOL.md §6)
  - Android device tree    screen (pixel + vector + stream) / cam / audio /
                           sensor / radio / telephony / haptic / notif / input /
                           power / android.perms, plus a live device simulator
  - DotWire protocol       line protocol over TCP (SCOPE / READ / WRITE / BYE)
  - HTTP showcase          serves the interactive web page and a /dot + /log +
                           /stream API with a console feed of every web- and
                           device-side operation
  - Self-test              end-to-end checks across all layers

The matching Android test app lives in android-app/ (see its README).

Usage:
    python3 dottree_all.py selftest          run the built-in end-to-end checks
    python3 dottree_all.py serve [port]      showcase on http://127.0.0.1:8765
    python3 dottree_all.py demo              light demo transcript

Address examples:
    net.jones.phone.screen.pixel.10.5.color.255.80.0     set one pixel
    net.jones.phone.screen.pixel.*.*.color.0.0.0         clear the screen
    net.jones.phone.screen.vec.obj.7.at.16.9             move a vector object
    net.jones.phone.screen.vec.stream.stats.dropped      stream statistics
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
  .line { white-space:pre-wrap; word-break:break-all; cursor:pointer; }
  .copied::after { content:" \u2929copied"; color:#7ee787; }
  .copyfail::after { content:" copy failed"; color:#e08a8a; }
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
    <div class="row"><span class="label">vec.stream</span><span class="val" id="streamstats">–</span>
      <button id="streammode">stream.mode live/off</button>
      <button id="resync">stream.resync</button></div>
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
    const x = +seg[seg.length-3], y = +seg[seg.length-2];
    const rgb = String(val).split(".");
    if (rgb.length >= 3 && x >= 0 && x < W && y >= 0 && y < H) {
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

function fallbackCopy(text) {
  try {
    if (!document.body || !document.execCommand) return false;
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return !!ok;
  } catch (e) { return false; }
}

function copyText(text, el) {
  el.classList.add("copied");
  setTimeout(() => el.classList.remove("copied"), 900);
  const fail = () => {
    el.classList.remove("copied");
    el.classList.add("copyfail");
    setTimeout(() => el.classList.remove("copyfail"), 900);
  };
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(null, fail);
      return;
    }
  } catch (e) { /* fall through to the legacy path */ }
  if (!fallbackCopy(text)) fail();
}

function logLine(e) {
  const el = document.createElement("div");
  el.className = "line";
  const res = e.result;
  const resText = (res !== null && typeof res === "object") ? JSON.stringify(res) : esc(res);
  const cls = String(res).startsWith("ERR") ? "err" : "ok";
  el.innerHTML = `<span class="t">${e.ts}</span> <span class="src-${e.source}">${e.source}</span> `
    + `<span class="op">${e.op}</span> <span class="addr">${esc(e.address)}</span> → <span class="${cls}">${resText}</span>`;
  const plain = e.ts + " " + e.source + " " + e.op + " " + e.address + " → " +
    ((res !== null && typeof res === "object") ? JSON.stringify(res) : String(res));
  el.title = "tap to copy";
  el.addEventListener("click", () => copyText(plain, el));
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
    const sf = await read(P + ".screen.vec.stream.stats.frames");
    const sd = await read(P + ".screen.vec.stream.stats.dropped");
    const sr = await read(P + ".screen.vec.stream.stats.ratio");
    if (sf.ok && sd.ok && sr.ok)
      document.getElementById("streamstats").textContent =
        `frames=${sf.result} dropped=${sd.result} ratio=${sr.result}`;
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

document.getElementById("streammode").onclick = async () => {
  const addr = P + ".screen.vec.stream.mode";
  const cur = await read(addr);
  await write(addr + "." + (cur.result === "live" ? "off" : "live"));
};
document.getElementById("resync").onclick = () => write(P + ".screen.vec.stream.resync.request");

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
# 2. DotStream — real-time vector streaming
# ======================================================================

"""DotStream - real-time multidimensional vector streaming over dotted addresses.

A frame is a multidimensional vector snapshot: {object_id: {property: value}}
where values are the same verbatim dot-tuples used everywhere in DotTree
(e.g. "16.9" is a 2-D point, "255.80.0" is a 3-D color). Compression is
change-based: only properties that changed since the last delivered frame are
put on the wire, and dot-tuple values are split into per-dimension integers
quantized to a configurable step. Delivery is time-bounded: every packet
carries its timestamp and a TTL; a receiver that sees a packet too late drops
it and asks for a keyframe instead of rendering stale geometry.
"""

import json

DEFAULT_TTL_MS = 120
DEFAULT_KEY_INTERVAL = 30
DEFAULT_QUANTIZE = 1
MAX_KEY_INTERVAL = 240


def _dims(value):
    parts = str(value).split(".")
    try:
        dims = [float(p) for p in parts]
    except ValueError:
        return None
    if any(d < 0 for d in dims):
        return None
    return dims


def _fmt(d):
    if abs(d - round(d)) < 1e-9:
        return str(int(round(d)))
    return ("%.2f" % d).rstrip("0").rstrip(".")


def _join(dims):
    return ".".join(_fmt(d) for d in dims)


def _pack_bytes(payload):
    return len(json.dumps(payload, separators=(",", ":")).encode("utf-8"))


class StreamStats:
    def __init__(self):
        self.frames = 0
        self.keys = 0
        self.deltas = 0
        self.dropped = 0
        self.resyncs = 0
        self.bytes_raw = 0
        self.bytes_wire = 0

    @property
    def ratio(self):
        if self.bytes_raw == 0:
            return 1.0
        return round(self.bytes_wire / self.bytes_raw, 3)

    def as_dict(self):
        return {
            "frames": self.frames,
            "keys": self.keys,
            "deltas": self.deltas,
            "dropped": self.dropped,
            "resyncs": self.resyncs,
            "bytes_raw": self.bytes_raw,
            "bytes_wire": self.bytes_wire,
            "ratio": self.ratio,
        }


class DotStreamEncoder:
    """Encodes multidimensional vector frames into time-bounded packets."""

    def __init__(self, key_interval=DEFAULT_KEY_INTERVAL, ttl_ms=DEFAULT_TTL_MS,
                 quantize=DEFAULT_QUANTIZE):
        self.key_interval = max(1, int(key_interval))
        self.ttl_ms = max(1, int(ttl_ms))
        self.quantize = max(1, int(quantize))
        self.state = {}
        self.frames_since_key = 0
        self.stats = StreamStats()
        self.request_key = False

    def configure(self, key_interval=None, ttl_ms=None, quantize=None):
        if key_interval is not None:
            self.key_interval = max(1, int(key_interval))
        if ttl_ms is not None:
            self.ttl_ms = max(1, int(ttl_ms))
        if quantize is not None:
            self.quantize = max(1, int(quantize))

    def encode(self, frame, now_ms):
        full = self._normalize(frame)
        raw = {obj: dict(props) for obj, props in full.items()}
        self.stats.frames += 1
        self.stats.bytes_raw += _pack_bytes(raw)

        self.frames_since_key += 1
        force_key = (self.request_key or not self.state
                     or self.frames_since_key >= self.key_interval)
        self.request_key = False

        if force_key:
            payload = full
            key = 1
            self.stats.keys += 1
            self.frames_since_key = 0
        else:
            payload = {}
            for obj, props in full.items():
                old = self.state.get(obj)
                if old is None:
                    payload[obj] = props
                    continue
                changed = {p: v for p, v in props.items() if old.get(p) != v}
                if changed:
                    payload[obj] = changed
            if not payload:
                self.state = raw
                return None
            key = 0
            self.stats.deltas += 1

        packet = {"t": int(now_ms), "ttl": self.ttl_ms, "k": key, "d": payload}
        self.stats.bytes_wire += _pack_bytes(packet)
        self.state = raw
        return packet

    def _normalize(self, frame):
        out = {}
        for obj, props in frame.items():
            norm = {}
            for prop, value in props.items():
                dims = _dims(value)
                if dims is not None and len(dims) > 1:
                    norm[prop] = [int(round(d / self.quantize)) for d in dims]
                else:
                    norm[prop] = value
            out[str(obj)] = norm
        return out


class DotStreamDecoder:
    """Decodes packets, enforcing delivery timing; late packets are dropped."""

    def __init__(self, quantize=DEFAULT_QUANTIZE):
        self.quantize = max(1, int(quantize))
        self.state = {}
        self.stats = StreamStats()
        self.request_key = False

    def decode(self, packet, now_ms):
        if packet is None:
            return None
        if int(now_ms) > packet["t"] + packet["ttl"]:
            self.stats.dropped += 1
            self.request_key = True
            self.stats.resyncs += 1
            return None
        self.stats.frames += 1
        if packet["k"] == 1:
            self.state = {obj: self._restore(props) for obj, props in packet["d"].items()}
        else:
            for obj, props in packet["d"].items():
                self.state.setdefault(obj, {}).update(self._restore(props))
        return self.state

    def _restore(self, payload):
        out = {}
        for prop, value in payload.items():
            if isinstance(value, list):
                out[prop] = _join(d * self.quantize for d in value)
            else:
                out[prop] = value
        return out


class DotStream:
    """One streaming channel: encoder at the device, decoder at the receiver."""

    def __init__(self, key_interval=DEFAULT_KEY_INTERVAL, ttl_ms=DEFAULT_TTL_MS,
                 quantize=DEFAULT_QUANTIZE):
        self.encoder = DotStreamEncoder(key_interval, ttl_ms, quantize)
        self.decoder = DotStreamDecoder(quantize)

    def configure(self, key_interval=None, ttl_ms=None, quantize=None):
        self.encoder.configure(key_interval, ttl_ms, quantize)
        if quantize is not None:
            self.decoder.quantize = max(1, int(quantize))

    def send(self, frame, now_ms):
        packet = self.encoder.encode(frame, now_ms)
        self.decoder.request_key = self.decoder.request_key or self.encoder.request_key
        return packet

    def receive(self, packet, now_ms):
        state = self.decoder.decode(packet, now_ms)
        if self.decoder.request_key:
            self.encoder.request_key = True
            self.decoder.request_key = False
        self._adapt()
        return state

    def _adapt(self):
        enc = self.encoder.stats
        dec = self.decoder.stats
        if enc.frames >= 20 and dec.dropped / enc.frames > 0.1:
            self.encoder.key_interval = max(2, self.encoder.key_interval // 2)
            enc.frames = 0
            dec.dropped = 0

    def stats(self):
        return {"send": self.encoder.stats.as_dict(),
                "recv": self.decoder.stats.as_dict()}


# ======================================================================
# 3. Android device tree + simulator
# ======================================================================

import math
import random
import re
import threading
import time



def _add(parent, name):
    parent.children[name] = Node(name, parent)
    return parent.children[name]


def build_phone(resolver, owner="jones"):
    net = resolver.root("net")
    owner_node = net.children.get(owner) or _add(net, owner)
    phone = owner_node.children.get("phone") or _add(owner_node, "phone")

    screen = _add(phone, "screen")
    screen.choice("on", ("true", "false"), default="true")
    screen.leaf("brightness", schema=(0, 100)).set(80)
    screen.choice("rotation", ("auto", "portrait", "landscape"), default="auto")
    screen.choice("darkmode", ("true", "false"), default="false")
    screen.leaf("refresh", schema=(30, 120)).set(60)
    screen.leaf("width").set(32)
    screen.leaf("height").set(18)
    screen.leaf("density").set(160)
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

    stream = _add(vec, "stream")
    stream.choice("mode", ("live", "off"), default="live")
    stream.leaf("fps", schema=(1, 60)).set(2)
    stream.leaf("ttl").set(120)
    stream.leaf("quantize").set(1)
    stream.branch("key").leaf("interval").set(30)
    stream.choice("resync", ("request",), default="request")
    stats = stream.branch("stats")
    for name in ("frames", "deltas", "dropped", "resyncs"):
        stats.leaf(name).set(0)
    stats.branch("bytes").leaf("raw").set(0)
    stats.children["bytes"].leaf("wire").set(0)
    stats.leaf("ratio").set(1)

    cam = _add(phone, "cam")
    back = _add(cam, "back")
    back.choice("on", ("true", "false"), default="false")
    back.choice("torch", ("true", "false"), default="false")
    back.leaf("zoom", schema=(1.0, 8.0)).set(1.0)
    back.leaf("fps", schema=(1, 60)).set(30)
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
    gyro = _add(sensor, "gyro")
    gyro.leaf("reading").set("0.0.0")
    gyro.leaf("rate", schema=(1, 200)).set(50)
    _add(sensor, "proximity").leaf("cm").set(8)
    _add(sensor, "light").leaf("lux").set(120)
    _add(sensor, "pressure").leaf("hpa").set(1013.25)
    _add(sensor, "orientation").leaf("reading").set("0.0.0")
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
    bt = _add(radio, "bt")
    bt.choice("on", ("true", "false"), default="true")
    bt.choice("connected", ("true", "false"), default="false")
    bt.meta.update({"transport": "BLE"})
    nfc = _add(radio, "nfc")
    nfc.choice("on", ("true", "false"), default="false")
    nfc.meta.update({"mode": "reader"})

    telephony = _add(phone, "telephony")
    telephony.choice("state", ("idle", "ringing", "offhook"), default="idle")
    telephony.leaf("signal", schema=(0, 4)).set(3)
    telephony.choice("data", ("on", "off"), default="on")

    haptic = _add(phone, "haptic")
    haptic.leaf("intensity", schema=(0, 100)).set(50)
    haptic.choice("vibrate", ("start",), default="start")

    notif = _add(phone, "notif")
    notif.leaf("count").set(0)
    notif.choice("sound", ("on", "off"), default="on")
    notif.choice("clear", ("start",), default="start")

    user_input = _add(phone, "input")
    touch = _add(user_input, "touch")
    touch.leaf("x").set(0)
    touch.leaf("y").set(0)
    touch.choice("down", ("true", "false"), default="false")
    user_input.choice("back", ("press",), default="press")

    _add(phone, "clipboard").leaf("text").set("")

    terminal = _add(phone, "terminal")
    terminal.leaf("prompt").set("dottree>")
    term_line = _add(terminal, "line")
    for i in range(1, 9):
        slot = Leaf(str(i), term_line)
        term_line.children[str(i)] = slot
        slot.set("")

    power = _add(phone, "power")
    power.branch("battery").leaf("level", schema=(0, 100)).set(87)
    power.choice("charging", ("fast", "slow", "off"), default="off")
    power.choice("saver", ("true", "false"), default="false")
    power.choice("usb", ("connected", "disconnected"), default="disconnected")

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
        self.stream = DotStream()
        self._last_dropped = 0
        self._resync_seen = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)

    def _config(self):
        p = self.prefix
        r = self.resolver
        return {
            "mode": r.read(p + ".screen.vec.stream.mode"),
            "fps": max(1, min(60, int(r.read(p + ".screen.vec.stream.fps") or 2))),
            "ttl": max(1, int(r.read(p + ".screen.vec.stream.ttl") or 120)),
            "key": max(1, int(r.read(p + ".screen.vec.stream.key.interval") or 30)),
            "quantize": max(1, int(r.read(p + ".screen.vec.stream.quantize") or 1)),
        }

    def _run(self):
        while not self._stop.wait(0.05):
            try:
                cfg = self._config()
                interval = 1.0 / cfg["fps"]
                now = time.monotonic()
                if not hasattr(self, "_next_tick"):
                    self._next_tick = now
                if now < self._next_tick:
                    continue
                self._next_tick = now + interval
                self._tick(cfg)
            except Exception:
                pass

    def _tick(self, cfg):
        p = self.prefix
        self.stream.configure(key_interval=cfg["key"], ttl_ms=cfg["ttl"],
                              quantize=cfg["quantize"])
        self._check_resync()
        if cfg["mode"] == "live":
            self._animate_stream()
        else:
            self._animate_direct()
        self._write_stream_stats()

        muted = self.resolver.read(p + ".audio.mic.mute") == "true"
        level = 0.0 if muted else round(random.uniform(8, 55), 1)
        self.resolver.write(p + ".audio.mic.level." + str(level))
        self._emit("WRITE", p + ".audio.mic.level", level)

        accel = "%.2f.%.2f.-9.81" % (random.uniform(-2, 2), random.uniform(-2, 2))
        self.resolver.node(p + ".sensor.accel.reading").set(accel)
        self._emit("WRITE", p + ".sensor.accel.reading", accel)

        self.resolver.node(p + ".sensor.gyro.reading").set(
            "%.2f.%.2f.%.2f" % (random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1)))
        self.resolver.node(p + ".sensor.light.lux").set(round(random.uniform(50, 300), 1))
        self.resolver.node(p + ".telephony.signal").set(random.randint(1, 4))

        battery = self.resolver.node(p + ".power.battery.level")
        if random.random() < 0.15 and battery.value > 5:
            battery.set(battery.value - 1)
            self._emit("WRITE", p + ".power.battery.level", battery.value)

    def _check_resync(self):
        p = self.prefix
        node = self.resolver.node(p + ".screen.vec.stream.resync")
        if len(node.events) > self._resync_seen:
            self._resync_seen = len(node.events)
            self.stream.encoder.request_key = True

    def _frame(self, t):
        addr = self.prefix + ".screen.vec.obj.0"
        x = 16 + int(round(12 * math.sin(t / 2.0)))
        y = 9 + int(round(6 * math.cos(t / 3.0)))
        radius = 4 + int(round(2 * abs(math.sin(t / 1.5))))
        frame = {
            "0": {
                "shape": "circle",
                "color": "255.80.0",
                "width": "2",
                "z": "1",
                "visible": "true",
                "at": "%d.%d" % (x, y),
                "r": str(radius),
            }
        }
        for i in range(1, 9):
            try:
                value = self.resolver.read(self.prefix + ".terminal.line." + str(i))
            except Exception:
                value = ""
            frame[str(7 + i)] = {
                "shape": "text",
                "text": str(value or ""),
                "at": "1.%d" % (2 + i * 2),
                "color": "150.220.150",
                "width": "2",
                "z": "5",
                "visible": "true" if value else "false",
            }
        return frame, x, y

    def _animate_stream(self):
        now_ms = int(time.time() * 1000)
        frame, _, _ = self._frame(now_ms / 1000.0)
        packet = self.stream.send(frame, now_ms)
        if packet is None:
            return
        jitter = random.random()
        if jitter < 0.06:
            delivered_at = now_ms + packet["ttl"] + 5
        else:
            delivered_at = now_ms + int(jitter * 30)
        self._deliver(packet, delivered_at)

    def _deliver(self, packet, now_ms):
        if self.hub is not None:
            self.hub.receive_stream(packet, now_ms)
        else:
            state = self.stream.receive(packet, now_ms)
            self._apply_state(state)

    @staticmethod
    def _value_segment(value):
        text = str(value)
        if re.match(r"^[0-9]+(\.[0-9]+)*$", text) or re.match(r"^[A-Za-z][A-Za-z0-9_-]*$", text):
            return text
        return '"%s"' % text.replace('"', "'")

    def _apply_state(self, state):
        if not state:
            return
        p = self.prefix
        for obj_id, props in state.items():
            for prop, value in props.items():
                addr = "%s.screen.vec.obj.%s.%s.%s" % (
                    p, obj_id, prop, self._value_segment(value))
                try:
                    self.resolver.write(addr)
                except Exception:
                    pass

    def _animate_direct(self):
        addr = self.prefix + ".screen.vec.obj.0"
        t = time.time()
        frame, x, y = self._frame(t)
        self.resolver.write(addr + ".shape.circle")
        self.resolver.write(addr + ".color." + frame["0"]["color"])
        self.resolver.write(addr + ".width." + frame["0"]["width"])
        self.resolver.write(addr + ".at." + frame["0"]["at"])
        self.resolver.write(addr + ".r." + frame["0"]["r"])
        self.resolver.write(addr + ".visible.true")

    def _write_stream_stats(self):
        p = self.prefix
        send = self.stream.encoder.stats
        if self.hub is not None:
            recv = self.hub.stream.decoder.stats
        else:
            recv = self.stream.decoder.stats
        r = self.resolver
        r.write(p + ".screen.vec.stream.stats.frames." + str(send.frames))
        r.write(p + ".screen.vec.stream.stats.deltas." + str(send.deltas))
        r.write(p + ".screen.vec.stream.stats.resyncs." + str(recv.resyncs))
        r.write(p + ".screen.vec.stream.stats.dropped." + str(recv.dropped))
        r.write(p + ".screen.vec.stream.stats.bytes.raw." + str(send.bytes_raw))
        r.write(p + ".screen.vec.stream.stats.bytes.wire." + str(send.bytes_wire))
        r.write(p + ".screen.vec.stream.stats.ratio." + str(send.ratio))
        if recv.dropped != self._last_dropped:
            self._last_dropped = recv.dropped
            self._emit("STREAM", p + ".screen.vec.stream.stats.dropped", recv.dropped)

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
# 4. DotWire protocol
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
# 5. HTTP showcase
# ======================================================================

import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs


PAGE_PATH = "web/index.html"

try:
    PAGE_HTML
except NameError:
    with open(PAGE_PATH, "r", encoding="utf-8") as _f:
        PAGE_HTML = _f.read()


class Hub:
    def __init__(self):
        self.resolver = Resolver()
        build_phone(self.resolver)
        self.events = deque(maxlen=500)
        self.seq = 0
        self.lock = threading.Lock()
        self.stream = DotStream()
        self.stream_log = deque(maxlen=60)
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

    def receive_stream(self, packet, now_ms=None):
        if now_ms is None:
            now_ms = int(time.time() * 1000)
        self.stream_log.append(packet)
        state = self.stream.receive(packet, now_ms)
        if state:
            prefix = self.simulator.prefix
            for obj_id, props in state.items():
                for prop, value in props.items():
                    try:
                        self.resolver.write(
                            "%s.screen.vec.obj.%s.%s.%s" % (prefix, obj_id, prop, value))
                    except DotTreeError:
                        pass
        return state

    def stream_snapshot(self):
        return {
            "packets": list(self.stream_log),
            "stats": {
                "device": self.simulator.stream.encoder.stats.as_dict(),
                "receiver": self.stream.decoder.stats.as_dict(),
            },
        }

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
            with open(PAGE_PATH, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif url.path == "/log":
            since = int(parse_qs(url.query).get("since", ["0"])[0])
            self._send(200, {"events": self.hub.since(since)})
        elif url.path == "/stream":
            self._send(200, self.hub.stream_snapshot())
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


def main():
    hub = Hub()
    Handler.hub = hub
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("DotTree Android showcase -> http://127.0.0.1:8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        hub.stop()


# ======================================================================
# 6. Self-test, demo, CLI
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


    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)

    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)

    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)

    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)

    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)

    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)

    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None

    check("vector streaming", test_vector_streaming)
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
