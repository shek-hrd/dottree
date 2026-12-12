/*
 * Page smoke test — runs the real inline script of index.html headless.
 * A minimal fake DOM + fake clock + captured timers stand in for the browser;
 * assertions go through window.__dotree (the shared Showcase instance) and the
 * fake elements themselves.
 */
"use strict";

const fs = require("fs");
const path = require("path");

/* ---------- fake clock + captured timers ---------- */
const clock = { now: 1700000000000 };
const realDateNow = Date.now;
Date.now = () => clock.now;

const intervalFns = [];
let timeoutQueue = [];
global.setInterval = (fn) => { intervalFns.push(fn); return intervalFns.length; };
global.setTimeout = (fn) => { timeoutQueue.push(fn); return timeoutQueue.length; };
global.clearInterval = () => {};
function flushTimeouts() { const q = timeoutQueue; timeoutQueue = []; q.forEach(fn => fn()); }

/* ---------- fake DOM ---------- */
function makeCtx() {
  const store = {};
  return new Proxy(store, {
    get(t, k) {
      if (k === "__calls") return t.__calls || [];
      if (k in t) return t[k];
      return function (...args) { (t.__calls = t.__calls || []).push([k, args]); };
    },
    set(t, k, v) { t[k] = v; return true; },
  });
}

// A real HTMLCollection: indexable + length, but NO array methods (no .map/.filter/...).
// This keeps the fake DOM honest — page code must use Array.from()/spread like in a browser.
function makeChildren(kids) {
  return new Proxy(kids, {
    get(t, k) {
      if (typeof k === "string" && ["map", "filter", "forEach", "some", "every", "find", "findIndex", "indexOf", "includes", "slice", "reduce", "concat", "join", "sort", "reverse"].includes(k)) return undefined;
      return t[k];
    },
  });
}

function makeEl(tag) {
  const el = {
    tagName: String(tag || "div").toUpperCase(),
    _kids: [], style: {}, dataset: {}, handlers: {}, value: "",
    get children() { return makeChildren(el._kids); },
    scrollTop: 0, scrollHeight: 0, parentNode: null, _text: "", _html: null,
    _set: new Set(), _q: null, _ctx: null, _onclick: null,
    classList: {
      add(...c) { c.forEach(x => el._set.add(x)); el._className = [...el._set].join(" "); },
      remove(...c) { c.forEach(x => el._set.delete(x)); el._className = [...el._set].join(" "); },
      contains(c) { return el._set.has(c); },
    },
    addEventListener(type, fn) { (el.handlers[type] = el.handlers[type] || []).push(fn); },
    appendChild(c) { el._kids.push(c); c.parentNode = el; return c; },
    removeChild(c) { const i = el._kids.indexOf(c); if (i >= 0) el._kids.splice(i, 1); return c; },
    querySelector(sel) {
      if (!el._q) el._q = {};
      if (!el._q[sel]) el._q[sel] = makeEl("span");
      return el._q[sel];
    },
    getContext() { if (!el._ctx) el._ctx = makeCtx(); return el._ctx; },
    getBoundingClientRect() { return { left: 0, top: 0, width: 32, height: 18 }; },
    get firstChild() { return el.children[0] || null; },
    get className() { return el._className || ""; },
    set className(v) { el._className = String(v); el._set = new Set(el._className.split(/\s+/).filter(Boolean)); },
    get textContent() { return el._text; },
    set textContent(v) { el._text = String(v); el._html = null; },
    get innerHTML() { return el._html !== null ? el._html : el._text; },
    set innerHTML(v) { el._html = String(v); el._kids = []; },
    get onclick() { return el._onclick; },
    set onclick(fn) { el._onclick = fn; el.handlers.click = [fn]; },
  };
  return el;
}

const byId = {};
const created = [];
const shapeButtons = ["line", "rect", "circle", "text"].map(s => {
  const b = makeEl("button");
  b.dataset.shape = s;
  return b;
});
global.document = {
  getElementById(id) { if (!byId[id]) byId[id] = makeEl("div"); return byId[id]; },
  createElement(tag) { const e = makeEl(tag); created.push(e); return e; },
  querySelectorAll(sel) {
    if (sel === "button[data-shape]") return shapeButtons;
    if (sel === ".sw") return created.filter(e => e.classList.contains("sw"));
    return [];
  },
};
global.window = globalThis;

/* ---------- load the page's scripts ---------- */
const D = require("./dottree.js");
const S = require("./showcase.js");
const T = require("./tests.js");

const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
if (inline.length !== 1) throw new Error("expected exactly one inline <script> in index.html, got " + inline.length);
require("vm").runInThisContext(inline[0], { filename: "index.html:inline" });

/* ---------- assertions ---------- */
const P = "net.jones.phone";
const show = global.__dotree;
const read = a => show.resolver.read(a);
const el = id => global.document.getElementById(id);

let failed = 0;
let total = 0;
function step(name, fn) {
  total++;
  try { fn(); console.log("  ok   " + name); }
  catch (e) { failed++; console.log("  FAIL " + name + " -> " + e.message); }
}
function assert(cond, msg) { if (!cond) throw new Error(msg || "assertion failed"); }
assert.equal2 = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error((m || "not equal") + ": " + JSON.stringify(a) + " !== " + JSON.stringify(b)); };

step("boot: shared showcase instance exposed as window.__dotree", () => {
  assert(show instanceof S.Showcase, "window.__dotree is not a Showcase");
});

step("boot: hello-pixel write landed (pixel.16.9.color = 255.210.70)", () => {
  assert.equal2(read(P + ".screen.pixel.16.9.color"), "255.210.70");
});

step("boot: live test suite ran and passed in full", () => {
  flushTimeouts();
  const s = el("summary").textContent;
  assert(s.includes("ALL TESTS PASSED"), "summary was: " + s);
  assert(el("summary").className === "pass", "summary class not pass");
});

step("boot: console received the boot write", () => {
  assert(el("log").children.length > 0, "console empty");
  assert(Array.from(el("log").children).some(c => String(c.innerHTML).includes(P + ".screen.pixel.16.9.color")), "boot write not in console");
});

step("simulator: pump ticks stream frames and stats reach the tree", () => {
  const pump = intervalFns[0];
  for (let i = 0; i < 60; i++) { clock.now += 100; pump(); }
  const frames = parseInt(read(P + ".screen.vec.stream.stats.frames"), 10);
  assert(Number.isFinite(frames) && frames > 0, "no frames streamed, stats.frames=" + frames);
  const dropped = parseInt(read(P + ".screen.vec.stream.stats.dropped"), 10);
  assert(Number.isFinite(dropped) && dropped >= 0, "stats.dropped missing");
});

step("simulator: render() updates readouts and drains device events into the console", () => {
  const render = intervalFns[1];
  render();
  assert(el("mic").textContent.includes("dB"), "mic readout: " + el("mic").textContent);
  assert(el("batt").textContent.includes("%"), "battery readout missing");
  assert(el("streamstats").textContent.includes("frames="), "stream stats readout: " + el("streamstats").textContent);
  assert(el("streamstats").textContent.includes("ratio="), "stream ratio readout missing");
  const deviceLines = Array.from(el("log").children).filter(c => String(c.innerHTML).includes(">device<"));
  assert(deviceLines.length > 0, "no device-side lines in console");
});

step("screen.on button toggles the choice", () => {
  const before = read(P + ".screen.on");
  el("scrbtn").onclick();
  assert.equal2(read(P + ".screen.on"), before === "true" ? "false" : "true", "screen.on did not toggle");
  intervalFns[1]();
  assert.equal2(el("scrbtn").className, read(P + ".screen.on") === "true" ? "on" : "", "button class not synced");
  el("scrbtn").onclick();
  assert.equal2(read(P + ".screen.on"), before, "screen.on did not toggle back");
});

step("brightness slider writes screen.brightness", () => {
  el("bri").value = "50";
  el("bri").handlers.change[0]();
  assert.equal2(String(read(P + ".screen.brightness")), "50", "brightness not applied");
  assert.equal2(el("brival").textContent, "50", "brival readout not updated");
});

step("canvas click paints the selected palette color at the right pixel", () => {
  el("scr").handlers.click[0]({ clientX: 5.5, clientY: 2.5, target: el("scr") });
  assert.equal2(read(P + ".screen.pixel.5.2.color"), "255.80.80", "pixel 5.2 not painted");
  const swatches = created.filter(e => e.classList.contains("sw"));
  assert.equal2(swatches.length, 6, "palette should have 6 swatches");
  swatches[1].onclick();
  el("scr").handlers.click[0]({ clientX: 20.5, clientY: 10.5, target: el("scr") });
  assert.equal2(read(P + ".screen.pixel.20.10.color"), "110.220.120", "palette switch not applied");
});

step("vector shape + canvas click places obj 1; hide-all clears visibility", () => {
  shapeButtons[2].onclick();
  assert.equal2(shapeButtons[2].className, "on", "circle button not marked on");
  el("scr").handlers.click[0]({ clientX: 10.5, clientY: 4.5, target: el("scr") });
  assert.equal2(read(P + ".screen.vec.obj.1.shape"), "circle", "obj 1 shape not set");
  assert.equal2(read(P + ".screen.vec.obj.1.at"), "10.4", "obj 1 not moved to click point");
  assert.equal2(String(read(P + ".screen.vec.obj.1.r")), "6", "obj 1 radius not set");
  assert.equal2(read(P + ".screen.vec.obj.1.visible"), "true", "obj 1 not visible");
  shapeButtons[2].onclick();
  assert.equal2(shapeButtons[2].className, "", "circle button not toggled off");
  el("vechide").onclick();
  assert.equal2(read(P + ".screen.vec.obj.1.visible"), "false", "obj.*.visible write failed");
});

step("fill button clears the whole grid", () => {
  el("fill").onclick();
  assert.equal2(read(P + ".screen.pixel.16.9.color"), "0.0.0", "pixel 16.9 not cleared");
  assert.equal2(read(P + ".screen.pixel.0.0.color"), "0.0.0", "pixel 0.0 not cleared");
});

step("capture button produces photo data (seed:...)", () => {
  el("capture").onclick();
  const data = String(read(P + ".cam.back.capture.last.data"));
  assert(data.startsWith("seed:"), "capture.last.data = " + data);
});

step("torch / cam.on / mute are toggles", () => {
  el("torch").onclick();
  assert.equal2(read(P + ".cam.back.torch"), "true", "torch not on");
  el("torch").onclick();
  assert.equal2(read(P + ".cam.back.torch"), "false", "torch not off");
  el("mute").onclick();
  assert.equal2(read(P + ".audio.mic.mute"), "true", "mic not muted");
  el("mute").onclick();
  assert.equal2(read(P + ".audio.mic.mute"), "false", "mic not unmuted");
});

step("route button cycles audio.route", () => {
  const routes = ["earpiece", "speaker", "bluetooth"];
  const before = read(P + ".audio.route");
  el("routenext").onclick();
  assert.equal2(read(P + ".audio.route"), routes[(routes.indexOf(before) + 1) % routes.length], "route did not advance");
});

step("rotation button cycles screen.rotation", () => {
  const states = ["auto", "portrait", "landscape"];
  const before = read(P + ".screen.rotation");
  el("rot").onclick();
  assert.equal2(read(P + ".screen.rotation"), states[(states.indexOf(before) + 1) % states.length], "rotation did not advance");
});

step("stream mode button flips live/off; off mode animates directly", () => {
  el("streammode").onclick();
  assert.equal2(read(P + ".screen.vec.stream.mode"), "off", "mode not off");
  const f0 = parseInt(read(P + ".screen.vec.stream.stats.frames"), 10);
  for (let i = 0; i < 20; i++) { clock.now += 100; intervalFns[0](); }
  const f1 = parseInt(read(P + ".screen.vec.stream.stats.frames"), 10);
  assert.equal2(f1, f0, "frames still streaming while mode=off");
  assert.equal2(read(P + ".screen.vec.obj.0.shape"), "circle", "direct animation not drawing obj 0");
  assert.equal2(read(P + ".screen.vec.obj.0.visible"), "true", "obj 0 not visible in off mode");
  el("streammode").onclick();
  assert.equal2(read(P + ".screen.vec.stream.mode"), "live", "mode not back to live");
  for (let i = 0; i < 20; i++) { clock.now += 100; intervalFns[0](); }
  const f2 = parseInt(read(P + ".screen.vec.stream.stats.frames"), 10);
  assert(f2 > f1, "streaming did not resume in live mode");
});

step("resync button requests a stream keyframe", () => {
  const node = show.resolver.node(P + ".screen.vec.stream.resync");
  const before = node.events.length;
  el("resync").onclick();
  assert(node.events.length > before, "resync.request not written");
});

step("permission button flips the instagram camera grant", () => {
  const addr = P + '.android.perms.app."com.instagram".cam.granted';
  const before = read(addr);
  el("permtoggle").onclick();
  assert.equal2(read(addr), before === "true" ? "false" : "true", "permission did not toggle");
});

step("playground READ renders a result", () => {
  el("addr").value = "net.jones.phone.screen.brightness";
  el("doRead").onclick();
  const out = el("result").textContent;
  assert(out.startsWith("READ"), "result should start with READ: " + out);
  assert(out.includes("50"), "result should contain the value 50: " + out);
});

step("playground WRITE applies and renders a result", () => {
  el("addr").value = "net.jones.phone.screen.pixel.3.3.color.1.2.3";
  el("doWrite").onclick();
  assert.equal2(read(P + ".screen.pixel.3.3.color"), "1.2.3", "write not applied");
  assert(el("result").textContent.includes("1.2.3"), "result missing value");
});

step("playground invalid address shows ERR, never crashes", () => {
  el("addr").value = "net.jones.phone.screen.pixel.99.99.color.0.0.0";
  el("doWrite").onclick();
  assert(el("result").textContent.includes("ERR"), "expected ERR in result: " + el("result").textContent);
});

step("playground Enter key reads", () => {
  el("addr").value = "net.jones.phone.screen.on";
  el("addr").handlers.keydown[0]({ key: "Enter" });
  assert(el("result").textContent.startsWith("READ"), "Enter did not trigger a read");
});

step("playground example chips drive ops through the shared console", () => {
  const chips = created.filter(e => e.classList.contains("chip"));
  assert.equal2(chips.length, 21, "expected 21 example chips");
  chips[0].onclick();
  assert.equal2(read("net.jones.home.ground.livingroom.light.ceiling.on"), "true", "light-on chip failed");
  assert(el("result").textContent.startsWith("WRITE"), "chip did not run a write");
  const lightLines = Array.from(el("log").children).filter(c =>
    String(c.innerHTML).includes("light.ceiling.on"));
  assert(lightLines.length > 0, "chip op not visible in the shared console");
});

step("console survives long sessions (log cap, repeated renders)", () => {
  for (let i = 0; i < 10; i++) intervalFns[1]();
  assert(el("log").children.length <= 400, "log cap exceeded");
});

step("terminal executes commands, echoes output, mirrors into the tree", () => {
  const before = el("term").children.length;
  el("termin").value = "read net.jones.phone.screen.on";
  el("termin").handlers.keydown[0]({ key: "Enter" });
  const lines = Array.from(el("term").children).map(c => c.textContent);
  assert(lines.length > before, "terminal did not echo anything");
  assert(lines.some(l => l.startsWith("> read net.jones.phone.screen.on")),
    "no command echo line");
  assert(lines.some(l => l.startsWith("READ net.jones.phone.screen.on")),
    "no result line: " + lines.join(" | "));
  assert(String(read(P + ".terminal.line.6")).includes("screen.on"),
    "terminal lines not mirrored into the tree: " + read(P + ".terminal.line.6"));
  const bad = el("termin");
  bad.value = "write net.jones.phone.screen.brightness.55";
  bad.handlers.keydown[0]({ key: "Enter" });
  assert.equal2(read(P + ".screen.brightness"), 55, "terminal write did not apply");
  assert(lines.some(l => l.startsWith("WRITE ")) ||
    Array.from(el("term").children).map(c => c.textContent).some(l => l.startsWith("WRITE ")),
    "write not echoed");
});

step("terminal reaches the remote screen through DotStream", () => {
  clock.now += 500;
  intervalFns[0]();
  clock.now += 500;
  intervalFns[0]();
  assert.equal2(read(P + ".screen.vec.obj.8.shape"), "text",
    "obj 8 is not a text object: " + read(P + ".screen.vec.obj.8.shape"));
  assert.equal2(read(P + ".screen.vec.obj.8.visible"), "true", "obj 8 not visible");
  assert(String(read(P + ".screen.vec.obj.8.text")).includes("read net.jones.phone.screen.on"),
    "obj 8 text wrong: " + read(P + ".screen.vec.obj.8.text"));
});

step("APK runner checklist present with done and pending items", () => {
  const block = html.match(/<div class="checklist"[\s\S]*?<\/ul>\s*<\/div>/);
  assert(block, "no checklist panel in index.html");
  assert(!block[0].includes("<details"), "checklist must be visible, not collapsed in a <details>");
  assert(block[0].includes("checkhead"), "checklist header missing");
  const items = (block[0].match(/<li /g) || []);
  assert(items.length >= 10, "checklist too short: " + items.length);
  const done = (block[0].match(/li class="done"/g) || []).length;
  const todo = (block[0].match(/li class="todo"/g) || []).length;
  assert(done >= 5 && todo >= 3, "bad checklist split: done=" + done + " todo=" + todo);
  for (const id of ["ck-axml", "ck-dex", "ck-crypto", "ck-install"])
    assert(block[0].includes('id="' + id + '"'), "checklist missing " + id);
});

step("screen render: the pixel grid is actually drawn (boot pixel 16,9 hits the canvas)", () => {
  intervalFns[1]();
  const calls = el("scr")._ctx.__calls;
  const painted = calls.some(([k, a]) => k === "fillRect" && a[0] === 16 && a[1] === 9 && a[2] === 1 && a[3] === 1);
  assert(painted, "no fillRect(16, 9, 1, 1) on the screen canvas; calls=" +
    calls.filter(([k]) => k === "fillRect").length + " fillRects");
});

const clipWrites = [];
try {
  Object.defineProperty(globalThis, "navigator", {
    value: { clipboard: { writeText: t => { clipWrites.push(String(t)); return Promise.resolve(); } } },
    configurable: true,
  });
} catch (e) { globalThis.navigator = { clipboard: { writeText: t => { clipWrites.push(String(t)); return Promise.resolve(); } } }; }

step("tap to copy: clicking a console line copies its plain text", () => {
  const line = Array.from(el("log").children).find(c => String(c.innerHTML).includes("screen.pixel.16.9.color"));
  assert(line, "boot-write console line not found");
  assert(line.handlers.click && line.handlers.click.length === 1, "console line has no click handler");
  line.handlers.click[0]();
  assert(clipWrites.length === 1, "nothing written to the clipboard");
  assert(clipWrites[0].includes("web WRITE net.jones.phone.screen.pixel.16.9.color"),
    "clipboard text missing address: " + JSON.stringify(clipWrites[0]));
  assert(clipWrites[0].endsWith("255.210.70"), "clipboard text missing result: " + JSON.stringify(clipWrites[0]));
  assert(line.classList.contains("copied"), "no copied feedback on the line");
});

step("tap to copy: clicking a terminal line copies its exact text", () => {
  const line = el("term").children[0];
  assert(line, "terminal empty");
  line.handlers.click[0]();
  assert(clipWrites.length === 2, "terminal line not copied");
  assert(clipWrites[1] === line.textContent, "copied text differs from the line: " + JSON.stringify(clipWrites[1]));
  assert(line.classList.contains("copied"), "no copied feedback on the terminal line");
});

step("tap to copy: the copied flash reverts and a failed copy says so", () => {
  flushTimeouts();
  const line = el("term").children[0];
  assert(!line.classList.contains("copied"), "copied class did not revert");
  const before = clipWrites.length;
  navigator.clipboard.writeText = () => ({ then: (ok, err) => { err(new Error("denied")); } });
  el("term").children[1].handlers.click[0]();
  const failedLine = el("term").children[1];
  assert(failedLine.classList.contains("copyfail"), "failed copy shows no copyfail state");
  assert(!failedLine.classList.contains("copied"), "failed copy still shows copied");
  navigator.clipboard.writeText = t => { clipWrites.push(String(t)); return Promise.resolve(); };
  flushTimeouts();
  assert(clipWrites.length === before, "failed copy must not reach the clipboard");
});

step("re-run button reruns the full suite to green", () => {
  el("rerun").onclick();
  flushTimeouts();
  const fails = Array.from(el("tests").children)
    .filter(c => String(c.className).includes("fail"))
    .map(c => c.querySelector(".name").textContent + " " + c.querySelector(".msg").textContent);
  assert(el("summary").textContent.includes("ALL TESTS PASSED"),
    "summary after rerun: " + el("summary").textContent + (fails.length ? " | failed: " + fails.join(" ; ") : ""));
});

step("APK test screen: real WebView preview of the bundle", () => {
  assert(html.includes('id="apkframe"'), "no APK WebView iframe on the page");
  assert(html.includes('src="index.html?apk=1"'), "APK iframe must load the same site in apk=1 mode");
  assert(html.includes('classList.add("apk")'), "apk=1 mode bootstrap missing");
  assert(html.includes("html.apk .console") && html.includes('html.apk .testpanel'),
    "apk=1 mode must hide the desktop panels (WebView shows the phone screen only)");
  assert(html.includes('html.apk .apkpanel'), "apk=1 mode must hide the APK panel itself (no iframe recursion)");
  assert(html.includes("net.jones.dottree") && html.includes("versionCode 4"),
    "APK metadata line missing or wrong");
});

console.log("\n" + (failed ? "PAGE TESTS FAILED" : "ALL PAGE TESTS PASSED") +
            " (" + (total - failed) + "/" + total + ")");
process.exit(failed ? 1 : 0);
