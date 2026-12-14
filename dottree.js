/*
 * DotTree core — JavaScript port of dottree.py + stream.py
 * ========================================================
 * Same semantics as the Python reference implementation:
 * dotted addresses only, values as part of the address, choices with
 * mutually exclusive states, relative scopes, wildcards, five reserved
 * extensions (.meta .schema .status .events .acl), and DotStream
 * multidimensional vector delta compression with drop-late timing.
 *
 * Runs in the browser (window.DotTree) and in Node (module.exports).
 */
(function (root) {
  "use strict";

  const ROOT_LABELS = new Set(["com", "net", "org", "io", "gov", "edu"]);
  const RESERVED = new Set(["meta", "schema", "status", "events", "acl"]);
  const LABEL_RE = /^[A-Za-z][A-Za-z0-9_-]*$/;
  const NUM_PREFIX = /^[0-9]+(?:\.[0-9]+)*/;

  class DotTreeError extends Error {}
  class NoMatch extends Error {}

  function parse(address) {
    if (typeof address !== "string") throw new DotTreeError("address must be a string");
    const s = address.trim();
    if (!s) throw new DotTreeError("empty address");
    if (s.startsWith(".") || s.endsWith(".") || s.includes(".."))
      throw new DotTreeError("empty segment in " + JSON.stringify(address));
    const segments = [];
    let rest = s;
    while (rest) {
      if (rest[0] === '"') {
        const end = rest.indexOf('"', 1);
        if (end < 0) throw new DotTreeError("unterminated quoted segment in " + JSON.stringify(address));
        const content = rest.slice(1, end);
        const tail = rest.slice(end + 1);
        if (tail === "") { segments.push({ type: "value", value: content }); rest = ""; }
        else if (tail[0] === ".") { segments.push({ type: "label", value: content }); rest = tail.slice(1); }
        else throw new DotTreeError("unexpected characters after quoted segment in " + JSON.stringify(address));
        continue;
      }
      const m = NUM_PREFIX.exec(rest);
      if (m) {
        const num = m[0];
        const tail = rest.slice(num.length);
        if (tail === "") { segments.push({ type: "value", value: num }); rest = ""; }
        else if (tail[0] === ".") {
          for (const piece of num.split(".")) segments.push({ type: "index", value: piece });
          rest = tail.slice(1);
        } else throw new DotTreeError("invalid address " + JSON.stringify(address));
        continue;
      }
      const dot = rest.indexOf(".");
      const part = dot < 0 ? rest : rest.slice(0, dot);
      rest = dot < 0 ? "" : rest.slice(dot + 1);
      if (part === "*") segments.push({ type: "wild", value: part });
      else if (LABEL_RE.test(part)) segments.push({ type: "label", value: part });
      else throw new DotTreeError("invalid segment " + JSON.stringify(part) + " in " + JSON.stringify(address));
    }
    return segments;
  }

  function convert(raw) {
    if (/^[0-9]+$/.test(raw)) return parseInt(raw, 10);
    return raw;
  }

  function isAbsolute(address) {
    const segments = parse(address);
    return segments.length > 0 && segments[0].type === "label" && ROOT_LABELS.has(segments[0].value.toLowerCase());
  }

  function validName(name) {
    if (RESERVED.has(name)) throw new DotTreeError(JSON.stringify(name) + " is a reserved extension");
    if (!LABEL_RE.test(name)) throw new DotTreeError("invalid node name " + JSON.stringify(name));
    return name;
  }

  function render(segments) {
    return segments.map(s => s.value).join(".");
  }

  // Mirror of dottree.py's _descend_chain: a dotted numeric chain binds as
  // indices while the parent is a container and as ONE tuple value once the
  // parent is a leaf. Returns [node, ext] or null.
  function descendChain(node, chain) {
    const pieces = chain.split(".");
    let cur = node;
    for (let j = 0; j < pieces.length; j++) {
      const child = cur.children[pieces[j]];
      if (child === undefined) return null;
      if (child.kind === "leaf") {
        const rest = pieces.slice(j + 1).join(".");
        return rest ? [child, { type: "value", value: rest }]
                    : [child, null];
      }
      cur = child;
    }
    return [cur, null];
  }

  class Node {
    constructor(name, parent = null) {
      this.kind = "container";
      this.name = name;
      this.parent = parent;
      // null prototype: `children["constructor"]` and friends must resolve to
      // nothing, exactly like a Python dict — inherited Object.prototype
      // members used to leak into address resolution
      this.children = Object.create(null);
      this.meta = {};
      this.acl = { read: [], write: [] };
      this.events = [];
      this.lastSeen = Date.now() / 1000;
    }
    get address() {
      const parts = [];
      let n = this;
      while (n !== null && n.name) { parts.push(n.name); n = n.parent; }
      return parts.reverse().join(".");
    }
    branch(name) {
      const child = new Node(validName(name), this);
      this.children[name] = child;
      return child;
    }
    choice(name, states, defaultState = null) {
      const child = new Choice(name, this, states, defaultState);
      this.children[name] = child;
      return child;
    }
    leaf(name, schema = null) {
      const child = new Leaf(name, this, schema);
      this.children[name] = child;
      return child;
    }
    log(value) {
      this.lastSeen = Date.now() / 1000;
      this.events.push({ ts: Math.round(Date.now() / 100) / 10, address: this.address, value: value });
    }
  }

  class State extends Node { constructor(name, parent) { super(name, parent); this.kind = "state"; } }

  class Choice extends Node {
    constructor(name, parent, states, defaultState = null) {
      super(name, parent);
      this.kind = "choice";
      if (!states.length) throw new DotTreeError("choice needs at least one state");
      this.default = defaultState || states[0];
      if (!states.includes(this.default)) throw new DotTreeError("default " + this.default + " not in states");
      for (const state of states) this.children[state] = new State(state, this);
      this.active = this.default;
    }
    activate(state) {
      if (!(state in this.children)) throw new DotTreeError("unknown state " + state + " for " + this.address);
      this.active = state;
      this.log(state);
    }
  }

  class Leaf extends Node {
    constructor(name, parent, schema = null) {
      super(name, parent);
      this.kind = "leaf";
      this.value = null;
      this.schemaHint = schema;
    }
    set(value) { this.value = value; this.log(value); }
  }

  class VObject extends Node {
    constructor(name, parent) { super(name, parent); this.kind = "vobject"; }
    add(node) { this.children[node.name] = node; return node; }
  }

  class Resolver {
    constructor() {
      this.roots = {};
      for (const tld of ROOT_LABELS) this.roots[tld] = new Node(tld);
    }
    root(tld) {
      tld = tld.toLowerCase();
      if (!(tld in this.roots)) throw new DotTreeError("unknown root label " + JSON.stringify(tld));
      return this.roots[tld];
    }
    node(address, scope = null) {
      const [pairs, wild] = this.resolveSegs(parse(address), scope);
      if (wild || pairs.length !== 1 || pairs[0][1] !== null)
        throw new DotTreeError("address " + JSON.stringify(address) + " does not name exactly one node");
      return pairs[0][0];
    }
    read(address, scope = null) {
      const [pairs, wild] = this.resolveSegs(parse(address), scope);
      if (wild) {
        const out = {};
        for (const [nd, ext] of pairs) out[nd.address] = this.readOne(nd, ext);
        return out;
      }
      const [node, ext] = pairs[0];
      return this.readOne(node, ext);
    }
    write(address, scope = null) {
      const [pairs, wild] = this.resolveSegs(parse(address), scope);
      const results = {};
      for (const [node, ext] of pairs) results[node.address] = this.applyWrite(node, ext);
      if (wild) return results;
      return results[pairs[0][0].address];
    }
    resolveSegs(segments, scope) {
      if (segments.length && segments[0].type === "label" && ROOT_LABELS.has(segments[0].value.toLowerCase())) {
        try {
          return this.walk([this.roots[segments[0].value.toLowerCase()]], segments.slice(1));
        } catch (e) {
          if (e instanceof NoMatch) throw new DotTreeError("cannot resolve " + JSON.stringify(render(segments)));
          throw e;
        }
      }
      if (!scope || !scope.length)
        throw new DotTreeError("relative address " + JSON.stringify(render(segments)) + " without scope");
      for (const start of scope) {
        try { return this.walk([start], segments); }
        catch (e) { if (!(e instanceof NoMatch)) throw e; }
      }
      throw new DotTreeError("cannot resolve " + JSON.stringify(render(segments)) + " from scope");
    }
    walk(starts, segments) {
      let pairs = starts.map(n => [n, null]);
      let wild = false;
      let i = 0;
      const n = segments.length;
      while (i < n) {
        const seg = segments[i];
        if (seg.type === "wild") {
          wild = true;
          const seen = {};
          for (const [node] of pairs)
            for (const child of Object.values(node.children)) seen[child.address] = child;
          const keys = Object.keys(seen);
          if (!keys.length) throw new NoMatch();
          pairs = keys.map(k => [seen[k], null]);
          i += 1;
          continue;
        }
        if (seg.type === "index" || seg.type === "value") {
          const trailing = segments.slice(i).every(s => s.type === "index" || s.type === "value");
          const nxt = [];
          for (const [node, ext] of pairs) {
            if (ext !== null) throw new NoMatch();
            if (node.kind === "leaf") {
              if (!trailing) throw new DotTreeError("value must terminate the address");
              const chain = segments.slice(i).map(s => s.value).join(".");
              nxt.push([node, { type: "value", value: chain }]);
              continue;
            }
            const child = node.children[seg.value];
            if (child !== undefined) { nxt.push([child, null]); continue; }
            if (trailing && seg.value.includes(".")) {
              const landed = descendChain(node, seg.value);
              if (landed !== null) nxt.push(landed);
            }
          }
          if (!nxt.length) throw new NoMatch();
          pairs = nxt;
          // a leaf that took the whole remaining chain is done; a container
          // descent always steps one segment forward so the following
          // index/value segments still apply (the old `trailing ? n` shortcut
          // swallowed them: `terminal.line.1."hello"` failed and `line.1.2`
          // was unresolvable)
          const done = pairs.every(([, ext]) => ext !== null);
          i = done ? n : i + 1;
          continue;
        }
        const nxt = [];
        for (const [node, ext] of pairs) {
          if (ext !== null) throw new NoMatch();
          if (RESERVED.has(seg.value) && i === n - 1) { nxt.push([node, seg.value]); continue; }
          const child = node.children[seg.value];
          if (child !== undefined) nxt.push([child, null]);
        }
        if (!nxt.length) throw new NoMatch();
        pairs = nxt;
        i += 1;
      }
      return [pairs, wild];
    }
    readOne(node, ext) {
      if (ext !== null && typeof ext === "object") return node.value === convert(ext.value);
      if (ext === "meta") return Object.assign({ address: node.address, kind: node.kind }, node.meta);
      if (ext === "schema") return this.schema(node);
      if (ext === "status") return { address: node.address, reachable: true, last_seen_s: Math.round((Date.now() / 1000 - node.lastSeen) * 1000) / 1000 };
      if (ext === "events") return node.events.slice();
      if (ext === "acl") return { read: node.acl.read.slice(), write: node.acl.write.slice() };
      if (node.kind === "leaf") return node.value;
      if (node.kind === "choice") return node.active;
      if (node.kind === "state") return node.parent.active === node.name;
      if (node.kind === "vobject") {
        const out = {};
        for (const name of Object.keys(node.children).sort()) out[name] = this.readOne(node.children[name], null);
        return out;
      }
      return Object.keys(node.children).sort();
    }
    schema(node) {
      if (node.kind === "choice") {
        const data = { kind: "choice", states: Object.keys(node.children).sort(), active: node.active, default: node.default };
        return data;
      }
      if (node.kind === "leaf") {
        const data = { kind: "leaf", value: node.value };
        if (node.schemaHint !== null) data.range = node.schemaHint;
        return data;
      }
      return { kind: node.kind, children: Object.keys(node.children).sort() };
    }
    applyWrite(node, ext) {
      if (ext !== null && typeof ext === "object") {
        if (node.kind !== "leaf")
          throw new DotTreeError("cannot write a value to " + node.kind + " " + node.address);
        const value = convert(ext.value);
        node.set(value);
        return value;
      }
      if (ext !== null) throw new DotTreeError("reserved extension " + ext + " is read-only");
      if (node.kind === "state") { node.parent.activate(node.name); return node.parent.active; }
      if (node.kind === "choice") { node.activate(node.default); return node.active; }
      throw new DotTreeError("cannot write to " + node.kind + " " + node.address);
    }
  }

  function addChild(parent, name) {
    const child = new Node(name, parent);
    parent.children[name] = child;
    return child;
  }

  function buildPhone(resolver, owner = "jones") {
    const net = resolver.root("net");
    const ownerNode = net.children[owner] || addChild(net, owner);
    const phone = ownerNode.children.phone || addChild(ownerNode, "phone");

    const screen = addChild(phone, "screen");
    screen.choice("on", ["true", "false"], "true");
    screen.leaf("brightness", [0, 100]).set(80);
    screen.choice("rotation", ["auto", "portrait", "landscape"], "auto");
    screen.choice("darkmode", ["true", "false"], "false");
    screen.leaf("refresh", [30, 120]).set(60);
    screen.leaf("width").set(32);
    screen.leaf("height").set(18);
    screen.leaf("density").set(160);
    screen.acl = { read: ["*"], write: ["net.jones.phone", "android.systemui"] };
    const grid = addChild(screen, "pixel");
    for (let x = 0; x < 32; x++) {
      const col = addChild(grid, String(x));
      for (let y = 0; y < 18; y++) addChild(col, String(y)).leaf("color").set("16.16.20");
    }

    const vec = addChild(screen, "vec");
    const objs = addChild(vec, "obj");
    for (let i = 0; i < 16; i++) {
      const obj = new VObject(String(i), objs);
      objs.children[String(i)] = obj;
      obj.add(obj.choice("shape", ["none", "line", "rect", "circle", "text"], "none"));
      obj.add(obj.leaf("at")).set("0.0");
      obj.add(obj.leaf("size")).set("10.10");
      obj.add(obj.leaf("r")).set(8);
      obj.add(obj.leaf("from")).set("0.0");
      obj.add(obj.leaf("to")).set("10.10");
      obj.add(obj.leaf("text")).set("DotTree");
      obj.add(obj.leaf("color")).set("255.210.70");
      obj.add(obj.leaf("width")).set(2);
      obj.add(obj.leaf("z")).set(1);
      obj.add(obj.choice("visible", ["true", "false"], "false"));
    }

    const stream = addChild(vec, "stream");
    stream.choice("mode", ["live", "off"], "live");
    stream.leaf("fps", [1, 60]).set(2);
    stream.leaf("ttl").set(120);
    stream.leaf("quantize").set(1);
    stream.branch("key").leaf("interval").set(30);
    stream.choice("resync", ["request"], "request");
    const stats = stream.branch("stats");
    for (const name of ["frames", "deltas", "dropped", "resyncs"]) stats.leaf(name).set(0);
    stats.branch("bytes").leaf("raw").set(0);
    stats.children["bytes"].leaf("wire").set(0);
    stats.leaf("ratio").set(1);

    const cam = addChild(phone, "cam");
    const back = addChild(cam, "back");
    back.choice("on", ["true", "false"], "false");
    back.choice("torch", ["true", "false"], "false");
    back.leaf("zoom", [1.0, 8.0]).set(1.0);
    back.leaf("fps", [1, 60]).set(30);
    back.branch("focus").choice("mode", ["auto", "macro", "continuous"], "auto");
    const capture = back.branch("capture");
    capture.choice("photo", ["start"], "start");
    capture.branch("last").leaf("data");
    const front = addChild(cam, "front");
    front.choice("on", ["true", "false"], "false");
    back.meta = { sensor: "12MP", flash: true };
    front.meta = { sensor: "8MP", flash: false };

    const audio = addChild(phone, "audio");
    const mic = addChild(audio, "mic");
    mic.choice("mute", ["true", "false"], "false");
    mic.leaf("gain", [0, 100]).set(70);
    mic.leaf("level").set(0.0);
    const speaker = addChild(audio, "speaker");
    speaker.leaf("volume", [0, 100]).set(60);
    audio.choice("route", ["earpiece", "speaker", "bluetooth"], "speaker");

    const sensor = addChild(phone, "sensor");
    const accel = addChild(sensor, "accel");
    accel.leaf("reading").set("0.00.0.00.-9.81");
    accel.leaf("rate", [1, 200]).set(50);
    const gyro = addChild(sensor, "gyro");
    gyro.leaf("reading").set("0.0.0");
    gyro.leaf("rate", [1, 200]).set(50);
    addChild(sensor, "proximity").leaf("cm").set(8);
    addChild(sensor, "light").leaf("lux").set(120);
    addChild(sensor, "pressure").leaf("hpa").set(1013.25);
    addChild(sensor, "orientation").leaf("reading").set("0.0.0");
    const gps = addChild(sensor, "gps");
    gps.choice("on", ["true", "false"], "true");
    addChild(gps, "location").leaf("lat").set(52.3712);
    gps.children["location"].leaf("lon").set(4.8951);

    const radio = addChild(phone, "radio");
    const wifi = addChild(radio, "wifi");
    wifi.choice("on", ["true", "false"], "true");
    const homeNet = addChild(wifi, "home-5g");
    homeNet.choice("connected", ["true", "false"], "true");
    homeNet.meta = { ssid: "home-5g", band: "5GHz" };
    const bt = addChild(radio, "bt");
    bt.choice("on", ["true", "false"], "true");
    bt.choice("connected", ["true", "false"], "false");
    bt.meta = { transport: "BLE" };
    const nfc = addChild(radio, "nfc");
    nfc.choice("on", ["true", "false"], "false");
    nfc.meta = { mode: "reader" };

    const telephony = addChild(phone, "telephony");
    telephony.choice("state", ["idle", "ringing", "offhook"], "idle");
    telephony.leaf("signal", [0, 4]).set(3);
    telephony.choice("data", ["on", "off"], "on");

    const haptic = addChild(phone, "haptic");
    haptic.leaf("intensity", [0, 100]).set(50);
    haptic.choice("vibrate", ["start"], "start");

    const notif = addChild(phone, "notif");
    notif.leaf("count").set(0);
    notif.choice("sound", ["on", "off"], "on");
    notif.choice("clear", ["start"], "start");

    const userInput = addChild(phone, "input");
    const touch = addChild(userInput, "touch");
    touch.leaf("x").set(0);
    touch.leaf("y").set(0);
    touch.choice("down", ["true", "false"], "false");
    userInput.choice("back", ["press"], "press");

    addChild(phone, "clipboard").leaf("text").set("");

    const terminal = addChild(phone, "terminal");
    terminal.leaf("prompt").set("dottree>");
    const termLine = addChild(terminal, "line");
    for (let i = 1; i <= 8; i++) termLine.leaf(String(i)).set("");

    const power = addChild(phone, "power");
    power.branch("battery").leaf("level", [0, 100]).set(87);
    power.choice("charging", ["fast", "slow", "off"], "off");
    power.choice("saver", ["true", "false"], "false");
    power.choice("usb", ["connected", "disconnected"], "disconnected");

    const android = addChild(phone, "android");
    const apps = addChild(addChild(android, "perms"), "app");
    for (const pkg of ["com.instagram", "com.spotify", "com.maps"]) {
      const app = addChild(apps, pkg);
      app.branch("cam").choice("granted", ["true", "false"], "false");
      app.branch("mic").choice("granted", ["true", "false"], "false");
      app.branch("location").choice("granted", ["true", "false"], "false");
      app.acl = { read: ["*"], write: ["app:" + pkg] };
    }
    return phone;
  }

  function buildHome(resolver, owner = "jones") {
    const net = resolver.root("net");
    const ownerNode = net.children[owner] || net.branch(owner);
    const home = ownerNode.children.home || ownerNode.branch("home");
    const ground = home.children.ground || home.branch("ground");
    const room = ground.children.livingroom || ground.branch("livingroom");
    const light = room.children.light || room.branch("light");
    const ceiling = light.children.ceiling || light.branch("ceiling");
    ceiling.meta = { type: "light.dimmable", firmware: "2.4.1" };
    if (!ceiling.children.on) ceiling.choice("on", ["true", "false"], "true");
    if (!ceiling.children.brightness) ceiling.leaf("brightness", [0, 100]);
    return room;
  }

  const DEFAULT_TTL_MS = 120;
  const DEFAULT_KEY_INTERVAL = 30;
  const DEFAULT_QUANTIZE = 1;

  function byteLen(s) {
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(s).length;
    return Buffer.byteLength(s, "utf8");
  }

  function packBytes(payload) { return byteLen(JSON.stringify(payload)); }

  function dimsOf(value) {
    const parts = String(value).split(".");
    const dims = [];
    for (const p of parts) {
      if (p.trim() === "") return null;        // "5." / "..." are text, not geometry
      const d = Number(p);
      if (!Number.isFinite(d)) return null;    // NaN / Infinity are text, matching dottree.py
      dims.push(d);
    }
    if (dims.some(d => d < 0)) return null;
    return dims;
  }

  function fmtDim(d) {
    if (Math.abs(d - Math.round(d)) < 1e-9) return String(Math.round(d));
    return parseFloat(d.toFixed(2)).toString();
  }

  function joinDims(dims) { return dims.map(fmtDim).join("."); }

  class StreamStats {
    constructor() {
      this.frames = 0; this.keys = 0; this.deltas = 0; this.dropped = 0;
      this.resyncs = 0; this.bytesRaw = 0; this.bytesWire = 0;
    }
    get ratio() {
      if (this.bytesRaw === 0) return 1.0;
      return Math.round((this.bytesWire / this.bytesRaw) * 1000) / 1000;
    }
    asDict() {
      return { frames: this.frames, keys: this.keys, deltas: this.deltas, dropped: this.dropped,
               resyncs: this.resyncs, bytes_raw: this.bytesRaw, bytes_wire: this.bytesWire, ratio: this.ratio };
    }
  }

  function valuesEqual(a, b) {
    if (Array.isArray(a) && Array.isArray(b))
      return a.length === b.length && a.every((v, i) => v === b[i]);
    return a === b;
  }

  class DotStreamEncoder {
    constructor({ keyInterval = DEFAULT_KEY_INTERVAL, ttlMs = DEFAULT_TTL_MS, quantize = DEFAULT_QUANTIZE } = {}) {
      this.keyInterval = Math.max(1, Math.floor(keyInterval));
      this.ttlMs = Math.max(1, Math.floor(ttlMs));
      this.quantize = Math.max(1, Math.floor(quantize));
      this.state = Object.create(null);
      this.framesSinceKey = 0;
      this.stats = new StreamStats();
      this.requestKey = false;
    }
    configure({ keyInterval = null, ttlMs = null, quantize = null } = {}) {
      if (keyInterval !== null) this.keyInterval = Math.max(1, Math.floor(keyInterval));
      if (ttlMs !== null) this.ttlMs = Math.max(1, Math.floor(ttlMs));
      if (quantize !== null) this.quantize = Math.max(1, Math.floor(quantize));
    }
    normalize(frame) {
      const out = {};
      for (const obj of Object.keys(frame)) {
        const norm = {};
        for (const prop of Object.keys(frame[obj])) {
          const value = frame[obj][prop];
          const dims = dimsOf(value);
          if (dims !== null && dims.length > 1) norm[prop] = dims.map(d => Math.round(d / this.quantize));
          else norm[prop] = value;
        }
        out[String(obj)] = norm;
      }
      return out;
    }
    encode(frame, nowMs) {
      const full = this.normalize(frame);
      const raw = Object.create(null);
      for (const obj of Object.keys(full)) raw[obj] = Object.assign(Object.create(null), full[obj]);
      this.stats.frames += 1;
      this.stats.bytesRaw += packBytes(raw);

      this.framesSinceKey += 1;
      const forceKey = this.requestKey || Object.keys(this.state).length === 0 || this.framesSinceKey >= this.keyInterval;
      this.requestKey = false;

      let payload, key;
      if (forceKey) {
        payload = full;
        key = 1;
        this.stats.keys += 1;
        this.framesSinceKey = 0;
      } else {
        payload = {};
        for (const obj of Object.keys(full)) {
          const old = this.state[obj];
          if (old === undefined) { payload[obj] = full[obj]; continue; }
          const changed = {};
          for (const p of Object.keys(full[obj])) if (!valuesEqual(old[p], full[obj][p])) changed[p] = full[obj][p];
          if (Object.keys(changed).length) payload[obj] = changed;
        }
        if (Object.keys(payload).length === 0) { this.state = raw; return null; }
        key = 0;
        this.stats.deltas += 1;
      }

      const packet = { t: Math.floor(nowMs), ttl: this.ttlMs, k: key, d: payload };
      this.stats.bytesWire += packBytes(packet);
      this.state = raw;
      return packet;
    }
  }

  class DotStreamDecoder {
    constructor({ quantize = DEFAULT_QUANTIZE } = {}) {
      this.quantize = Math.max(1, Math.floor(quantize));
      this.state = Object.create(null);
      this.stats = new StreamStats();
      this.requestKey = false;
    }
    decode(packet, nowMs) {
      if (packet === null || packet === undefined) return null;
      if (Math.floor(nowMs) > packet.t + packet.ttl) {
        this.stats.dropped += 1;
        this.requestKey = true;
        this.stats.resyncs += 1;
        return null;
      }
      this.stats.frames += 1;
      if (packet.k === 1) {
        this.state = Object.create(null);
        for (const obj of Object.keys(packet.d)) this.state[obj] = this.restore(packet.d[obj]);
      } else {
        for (const obj of Object.keys(packet.d)) {
          if (!(obj in this.state)) this.state[obj] = Object.create(null);
          Object.assign(this.state[obj], this.restore(packet.d[obj]));
        }
      }
      return this.state;
    }
    restore(payload) {
      const out = {};
      for (const prop of Object.keys(payload)) {
        const value = payload[prop];
        if (Array.isArray(value)) out[prop] = joinDims(value.map(d => d * this.quantize));
        else out[prop] = value;
      }
      return out;
    }
  }

  class DotStream {
    constructor(opts = {}) {
      this.encoder = new DotStreamEncoder(opts);
      this.decoder = new DotStreamDecoder(opts);
    }
    configure(opts) {
      this.encoder.configure(opts);
      if (opts && opts.quantize !== null && opts.quantize !== undefined)
        this.decoder.quantize = Math.max(1, Math.floor(opts.quantize));
    }
    send(frame, nowMs) {
      const packet = this.encoder.encode(frame, nowMs);
      this.decoder.requestKey = this.decoder.requestKey || this.encoder.requestKey;
      return packet;
    }
    receive(packet, nowMs) {
      const state = this.decoder.decode(packet, nowMs);
      if (this.decoder.requestKey) {
        this.encoder.requestKey = true;
        this.decoder.requestKey = false;
      }
      this.adapt();
      return state;
    }
    adapt() {
      const enc = this.encoder.stats;
      const dec = this.decoder.stats;
      if (enc.frames >= 20 && dec.dropped / enc.frames > 0.1) {
        this.encoder.keyInterval = Math.max(2, Math.floor(this.encoder.keyInterval / 2));
        enc.frames = 0;
        dec.dropped = 0;
      }
    }
    stats() { return { send: this.encoder.stats.asDict(), recv: this.decoder.stats.asDict() }; }
  }

  const api = {
    DotTreeError, parse, convert, isAbsolute, Node, State, Choice, Leaf, VObject,
    Resolver, buildPhone, buildHome, addChild,
    DotStream, DotStreamEncoder, DotStreamDecoder, StreamStats,
    ROOT_LABELS: [...ROOT_LABELS], RESERVED: [...RESERVED],
    DEFAULT_TTL_MS, DEFAULT_KEY_INTERVAL, DEFAULT_QUANTIZE,
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.DotTree = api;
})(typeof window !== "undefined" ? window : globalThis);
