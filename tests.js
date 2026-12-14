/*
 * DotTree live test suite — browser + Node
 * Ported from test_dottree.py / test_stream.py / dottree_all.py selftest.
 */
(function (root) {
  "use strict";

  const D = (typeof module !== "undefined" && module.exports) ? require("./dottree.js") : root.DotTree;
  const S = (typeof module !== "undefined" && module.exports) ? require("./showcase.js") : root.DotTreeShowcase;
  const P = "net.jones.phone";

  function assert(cond, message) { if (!cond) throw new Error(message || "assertion failed"); }
  function assertEqual(a, b, message) {
    const sa = JSON.stringify(a), sb = JSON.stringify(b);
    if (sa !== sb) throw new Error((message || "not equal") + ": " + sa + " !== " + sb);
  }
  function assertThrows(fn, message) {
    try { fn(); } catch (e) { if (e instanceof D.DotTreeError) return; throw new Error("wrong error type: " + e); }
    throw new Error(message || "expected DotTreeError");
  }

  const tests = [
    {
      name: "parse invariants",
      fn() {
        for (const bad of ["", "..", "a..b", ".a", "a."])
          assertThrows(() => D.parse(bad), "accepted " + JSON.stringify(bad));
        const segs = D.parse("screen.pixel.5.9.color");
        assertEqual(segs[segs.length - 2], { type: "index", value: "9" });
        assertEqual(D.parse("255.0.0"), [{ type: "value", value: "255.0.0" }]);
        const q = D.parse('android.perms.app."com.instagram".cam');
        assertEqual(q[3], { type: "label", value: "com.instagram" });
        assertEqual(D.parse("home.light.ceiling.on.true").map(s => s.value).join("."),
                    "home.light.ceiling.on.true");
      },
    },
    {
      name: "values are part of the address (no = sign)",
      fn() {
        const r = new D.Resolver();
        D.buildHome(r);
        const base = "net.jones.home.ground.livingroom.light.ceiling";
        assertEqual(r.read(base + ".on"), "true");
        assertEqual(r.write(base + ".on.false"), "false");
        assertEqual(r.read(base + ".on"), "false");
        assertEqual(r.write(base + ".on.true"), "true");
        assertEqual(r.write(base + ".brightness.45"), 45);
        assertEqual(r.read(base + ".brightness"), 45);
        assertEqual(r.read(base + ".on.true"), true);
        assertEqual(r.read(base + ".on.false"), false);
      },
    },
    {
      name: "choices: exclusive states, default on write",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        const route = P + ".audio.route";
        r.write(route + ".bluetooth");
        assertEqual(r.read(route + ".bluetooth"), true);
        assertEqual(r.read(route + ".speaker"), false);
        assertEqual(r.read(route), "bluetooth");
        r.write(route);
        assertEqual(r.read(route), "speaker");
        assertEqual(r.read(route + ".speaker"), true);
        assertThrows(() => r.write(route + ".satellite"));
      },
    },
    {
      name: "resolution + scopes + foreign subtrees",
      fn() {
        const r = new D.Resolver();
        const room = D.buildHome(r);
        assert(r.read("light.ceiling.on", [room]) === "true");
        r.write("light.ceiling.brightness.60", [room]);
        assertEqual(r.read("light.ceiling.brightness", [room]), 60);
        assertThrows(() => r.read("light.ceiling.on"));
        assertThrows(() => r.read("kitchen.light", [room]));
        assert(D.isAbsolute("net.jones.phone"));
        assert(!D.isAbsolute("screen.brightness"));
      },
    },
    {
      name: "wildcards address whole groups",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        assertEqual(Object.keys(r.write(P + ".screen.pixel.*.*.color.0.0.0")).length, 576);
        const all = r.read(P + ".screen.pixel.*.*.color");
        assertEqual(Object.keys(all).length, 576);
        assertEqual(all[P + ".screen.pixel.3.4.color"], "0.0.0");
        r.write(P + ".screen.vec.obj.*.visible.false");
        assertEqual(r.read(P + ".screen.vec.obj.5.visible"), "false");
      },
    },
    {
      name: "buildHome + buildPhone share one resolver safely",
      fn() {
        const r = new D.Resolver();
        D.buildHome(r);
        assertEqual(r.read("net.jones.home.ground.livingroom.light.ceiling.on"), "true");
        D.buildPhone(r);
        assertEqual(r.read("net.jones.home.ground.livingroom.light.ceiling.on"), "true",
          "home subtree lost after buildPhone");
        assertEqual(r.read(P + ".screen.on"), "true");
        r.write("net.jones.home.ground.livingroom.light.ceiling.on.false");
        D.buildHome(r);
        assertEqual(r.read("net.jones.home.ground.livingroom.light.ceiling.on"), "false",
          "home rebuild clobbered existing state");
        assertEqual(r.read(P + ".screen.on"), "true", "phone lost after home rebuild");
      },
    },
    {
      name: "pixel + vector object addressing",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        assertEqual(r.write(P + ".screen.pixel.10.5.color.255.80.0"), "255.80.0");
        assertEqual(r.read(P + ".screen.pixel.10.5.color"), "255.80.0");
        r.write(P + ".screen.vec.obj.7.shape.circle");
        r.write(P + ".screen.vec.obj.7.at.16.9");
        r.write(P + ".screen.vec.obj.7.r.6");
        r.write(P + ".screen.vec.obj.7.visible.true");
        const obj = r.read(P + ".screen.vec.obj.7");
        assertEqual(obj.shape, "circle");
        assertEqual(obj.at, "16.9");
        assertEqual(obj.r, 6);
      },
    },
    {
      name: "full Android address space",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        assertEqual(r.write(P + '.android.perms.app."com.instagram".cam.granted.true'), "true");
        assertEqual(r.read(P + '.android.perms.app."com.instagram".cam.granted'), "true");
        assertEqual(r.write(P + ".telephony.signal.4"), 4);
        assertEqual(r.write(P + ".haptic.vibrate"), "start");
        assertEqual(r.write(P + ".input.touch.x.120"), 120);
        assertEqual(r.write(P + '.clipboard.text."hello"'), "hello");
        assertEqual(r.read(P + ".sensor.pressure.hpa"), 1013.25);
        assertEqual(r.write(P + ".power.usb.connected"), "connected");
        assert(r.read(P + ".screen.acl").write.includes("android.systemui"));
        assertEqual(r.read(P + ".cam.back.meta").sensor, "12MP");
      },
    },
    {
      name: "reserved extensions are read-only",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        const meta = r.read(P + ".screen.meta");
        assertEqual(meta.kind, "container");
        const schema = r.read(P + ".audio.route.schema");
        assertEqual(schema.states.join(","), "bluetooth,earpiece,speaker");
        assert(typeof r.read(P + ".screen.status").last_seen_s === "number");
        assert(Array.isArray(r.read(P + ".screen.events")));
        assertThrows(() => r.write(P + ".screen.meta"));
        assertThrows(() => r.write(P + ".screen.schema"));
      },
    },
    {
      name: "DotStream: keyframes, deltas, unchanged frames",
      fn() {
        const s = new D.DotStream();
        const now = 1000;
        let packet = s.send({ "0": { shape: "circle", at: "16.9", color: "255.80.0" } }, now);
        assertEqual(packet.k, 1);
        assertEqual(packet.d["0"].at, [16, 9]);
        packet = s.send({ "0": { shape: "circle", at: "17.9", color: "255.80.0" } }, now + 10);
        assertEqual(packet.k, 0);
        assertEqual(packet.d["0"].at, [17, 9]);
        assertEqual(Object.keys(packet.d["0"]).length, 1);
        assertEqual(s.send({ "0": { shape: "circle", at: "17.9", color: "255.80.0" } }, now + 20), null);
      },
    },
    {
      name: "DotStream: drop-late timing + resync keyframe",
      fn() {
        const s = new D.DotStream({ ttlMs: 1000, keyInterval: 2 });
        let now = 1000;
        s.send({ "0": { at: "1.1" } }, now);
        const stale = s.send({ "0": { at: "2.2" } }, now + 100);
        assertEqual(stale.k, 0);
        assertEqual(s.receive(stale, now + 100 + 1001 + 5), null);
        assertEqual(s.stats().recv.dropped, 1);
        assertEqual(s.stats().recv.resyncs, 1);
        const key = s.send({ "0": { at: "3.3" } }, now + 200);
        assertEqual(key.k, 1);
        const state = s.receive(key, now + 205);
        assertEqual(state["0"].at, "3.3");
      },
    },
    {
      name: "DotStream: quantized roundtrip + adaptive key interval",
      fn() {
        const s = new D.DotStream({ quantize: 2 });
        const packet = s.send({ "0": { at: "15.10" } }, 1000);
        assertEqual(packet.d["0"].at, [8, 5]);
        const state = s.receive(packet, 1001);
        assertEqual(state["0"].at, "16.10");
        const lossy = new D.DotStream({ keyInterval: 60 });
        for (let i = 0; i < 30; i++) {
          const p = lossy.send({ "0": { at: i + ".1" } }, 1000 + i);
          lossy.receive(p, 1000 + i + lossy.encoder.ttlMs + 10);
        }
        assert(lossy.encoder.keyInterval < 60, "key interval did not adapt down");
      },
    },
    {
      name: "device streams the vector display end-to-end",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        assertEqual(r.read(P + ".screen.vec.stream.mode"), "live");
        const stream = new D.DotStream({ ttlMs: 1000 });
        const frame = { "0": { shape: "circle", color: "255.80.0", width: "2", z: "1",
                               visible: "true", at: "20.10", r: "5" } };
        const now = 1000;
        const packet = stream.send(frame, now);
        const state = stream.receive(packet, now + 10);
        for (const objId of Object.keys(state))
          for (const prop of Object.keys(state[objId]))
            r.write(P + ".screen.vec.obj." + objId + "." + prop + "." + state[objId][prop]);
        const obj = r.read(P + ".screen.vec.obj.0");
        assertEqual(obj.visible, "true");
        assertEqual(obj.shape, "circle");
        assertEqual(obj.at, "20.10");
      },
    },
    {
      name: "errors are typed, never silent",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        assertThrows(() => r.write(P + ".screen.pixel.99.99.color.0.0.0"));
        assertThrows(() => r.read(P + ".no.such.node"));
        assertThrows(() => r.write(P + ".screen.brightness.abc"));
        assertThrows(() => new D.Resolver().read("relative.without.scope"));
        let caught = null;
        try { r.read(P + ".no.such.node"); } catch (e) { caught = e; }
        assert(caught instanceof D.DotTreeError);
      },
    },
    {
      name: "index chains bind per SPEC 2.2 (no swallowed segments)",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        r.write(P + '.terminal.line.1."hello world"');
        assertEqual(r.read(P + ".terminal.line.1"), "hello world");
        r.write(P + ".terminal.line.2.42");
        assertEqual(r.read(P + ".terminal.line.2"), 42);
        assertEqual(r.read(P + ".screen.pixel.10.5"), ["color"]);
        r.write(P + ".screen.pixel.10.5.color.1.2.3");
        assertEqual(r.read(P + ".screen.pixel.10.5.color"), "1.2.3");
        assertThrows(() => r.read(P + ".screen.brightness.80.color"));
      },
    },
    {
      name: "prototype names never resolve; stream text stays text",
      fn() {
        const r = new D.Resolver();
        D.buildPhone(r);
        // Object.prototype members must behave exactly like a Python dict:
        // no inherited "constructor"/"toString" hiding in the children map
        for (const bad of ["toString", "constructor", "valueOf"])
          assertThrows(() => r.read(P + ".screen.brightness." + bad));
        assertThrows(() => r.write(P + ".audio.route.constructor"));
        const s = new D.DotStream();
        assertEqual(s.send({ "0": { text: "5." } }, 1000).d["0"].text, "5.");
        assertEqual(s.send({ "0": { text: "nan.nan" } }, 1010).d["0"].text, "nan.nan");
        assertEqual(s.send({ "0": { text: "..." } }, 1020).d["0"].text, "...");
      },
    },
  ];

  if (S) {
    tests.push(
      {
        name: "showcase: simulated phone streams into the tree",
        fn() {
          const s = new S.Showcase();
          assertEqual(s.resolver.read(P + ".screen.vec.stream.mode"), "live");
          s.pump(1000);
          s.pump(1100);
          s.pump(1600);
          const obj = s.resolver.read(P + ".screen.vec.obj.0");
          assertEqual(obj.visible, "true");
          assertEqual(obj.shape, "circle");
          const frames = parseInt(s.resolver.read(P + ".screen.vec.stream.stats.frames"), 10);
          assert(frames >= 1, "no frames streamed");
          const deviceEvents = s.since(0).filter(e => e.source === "device");
          assert(deviceEvents.length > 0, "no device events emitted");
        },
      },
      {
        name: "showcase: late delivery drops and resyncs",
        fn() {
          const s = new S.Showcase();
          const key = s.stream.send(s.frame(1.0).frame, 1000);
          assertEqual(key.k, 1);
          s.deliver(key, 1005);
          const delta = s.stream.send(s.frame(2.0).frame, 1100);
          assertEqual(delta.k, 0);
          s.deliver(delta, 1100 + delta.ttl + 10);
          assertEqual(s.stream.stats().recv.dropped, 1);
          s.pump(1700);
          const dropped = parseInt(s.resolver.read(P + ".screen.vec.stream.stats.dropped"), 10);
          assert(dropped >= 1, "late packet not accounted as dropped: " + dropped);
          const streamEvents = s.since(0).filter(e => e.op === "STREAM");
          assert(streamEvents.length >= 1, "drop not reported on the console feed");
        },
      },
      {
        name: "showcase: web operations, commands, console feed",
        fn() {
          const s = new S.Showcase();
          assertEqual(s.write(P + ".screen.pixel.10.5.color.255.80.0").result, "255.80.0");
          assertEqual(s.resolver.read(P + ".screen.pixel.10.5.color"), "255.80.0");
          assert(s.write(P + ".cam.back.capture.photo").ok);
          assert(String(s.resolver.read(P + ".cam.back.capture.last.data")).startsWith("seed:"));
          assert(s.write(P + ".screen.pixel.99.99.color.0.0.0").ok === false);
          const webEvents = s.since(0).filter(e => e.source === "web");
          assert(webEvents.some(e => String(e.result).startsWith("ERR")), "error not in console feed");
          assert(s.write(P + ".screen.vec.stream.mode.off").ok);
          s.pump(1000);
          s.pump(600);
          assertEqual(s.resolver.read(P + ".screen.vec.obj.0").visible, "true");
        },
      }
    );
  }

  function runAll(logger) {
    const results = [];
    for (const test of tests) {
      let ok = true, error = null;
      try { test.fn(); } catch (e) { ok = false; error = e; }
      results.push({ name: test.name, ok, error });
      if (logger) logger(results[results.length - 1], results.length, tests.length);
    }
    return results;
  }

  const api = { tests, runAll, assert, assertEqual, assertThrows };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
    if (require.main === module) {
      let failed = 0;
      const results = runAll(r => {
        if (r.ok) console.log("  ok   " + r.name);
        else { failed++; console.log("  FAIL " + r.name + " -> " + r.error); }
      });
      console.log("\n" + (failed ? "TESTS FAILED" : "ALL TESTS PASSED") +
                  " (" + (results.length - failed) + "/" + results.length + ")");
      process.exit(failed ? 1 : 0);
    }
  }
  if (root) root.DotTreeTests = api;
})(typeof window !== "undefined" ? window : globalThis);
