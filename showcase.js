/*
 * DotTree interactive showcase engine — browser + Node
 * ====================================================
 * A 1:1 port of the Python showcase's device side (android.py Simulator +
 * server.py Hub): a simulated phone whose animation streams through DotStream
 * with network jitter and ~6% deliberately late delivery, config read from
 * addresses, stats written back to the tree, and a console event feed.
 * DOM-free: the page (showcase.html) renders it; tests run it headless.
 */
(function (root) {
  "use strict";

  const D = (typeof module !== "undefined" && module.exports) ? require("./dottree.js") : root.DotTree;
  const P = "net.jones.phone";

  function valueSegment(value) {
    const s = String(value);
    if (/^[0-9]+(\.[0-9]+)*$/.test(s) || /^[A-Za-z][A-Za-z0-9_-]*$/.test(s)) return s;
    return '"' + s.replace(/"/g, "'") + '"';
  }

  class Showcase {
    constructor() {
      this.resolver = new D.Resolver();
      D.buildHome(this.resolver);
      D.buildPhone(this.resolver);
      this.prefix = P;
      this.stream = new D.DotStream();
      this.events = [];
      this.seq = 0;
      this.lastDropped = 0;
      this.resyncSeen = 0;
      this.nextTick = null;
    }

    emit(source, op, address, result) {
      this.seq += 1;
      this.events.push({
        seq: this.seq,
        ts: Math.round(Date.now() / 100) / 10,
        source,
        op,
        address,
        result,
      });
      if (this.events.length > 500) this.events.shift();
    }

    since(seq) { return this.events.filter(e => e.seq > seq); }

    read(address) {
      try {
        const value = this.resolver.read(address);
        this.emit("web", "READ", address, value);
        return { ok: true, result: value };
      } catch (e) {
        this.emit("web", "READ", address, "ERR " + e.message);
        return { ok: false, error: e.message };
      }
    }

    write(address) {
      try {
        const value = this.resolver.write(address);
        this.emit("web", "WRITE", address, value);
        if (address === this.prefix + ".cam.back.capture.photo") this.takePhoto();
        return { ok: true, result: value };
      } catch (e) {
        this.emit("web", "WRITE", address, "ERR " + e.message);
        return { ok: false, error: e.message };
      }
    }

    devWrite(address) {
      try {
        const value = this.resolver.write(address);
        this.emit("device", "WRITE", address, value);
      } catch (e) { /* device never crashes the show */ }
    }

    config() {
      const p = this.prefix;
      const r = this.resolver;
      const num = (addr, fallback) => {
        const v = parseInt(r.read(addr), 10);
        return Number.isFinite(v) ? v : fallback;
      };
      return {
        mode: r.read(p + ".screen.vec.stream.mode"),
        fps: Math.max(1, Math.min(60, num(p + ".screen.vec.stream.fps", 2))),
        ttl: Math.max(1, num(p + ".screen.vec.stream.ttl", 120)),
        key: Math.max(1, num(p + ".screen.vec.stream.key.interval", 30)),
        quantize: Math.max(1, num(p + ".screen.vec.stream.quantize", 1)),
      };
    }

    pump(nowMs) {
      const cfg = this.config();
      if (this.nextTick === null) this.nextTick = nowMs;
      if (nowMs < this.nextTick) return false;
      this.nextTick = nowMs + 1000 / cfg.fps;
      this.tick(nowMs, cfg);
      return true;
    }

    tick(nowMs, cfg) {
      cfg = cfg || this.config();
      const p = this.prefix;
      this.stream.configure({ keyInterval: cfg.key, ttlMs: cfg.ttl, quantize: cfg.quantize });
      this.checkResync();
      if (cfg.mode === "live") this.animateStream(nowMs);
      else this.animateDirect();
      this.writeStreamStats();

      const muted = this.resolver.read(p + ".audio.mic.mute") === "true";
      const level = muted ? 0.0 : Math.round((8 + Math.random() * 47) * 10) / 10;
      this.devWrite(p + ".audio.mic.level." + String(level));

      const accel = (Math.random() * 4 - 2).toFixed(2) + "." + (Math.random() * 4 - 2).toFixed(2) + ".-9.81";
      this.resolver.node(p + ".sensor.accel.reading").set(accel);
      this.emit("device", "WRITE", p + ".sensor.accel.reading", accel);

      this.resolver.node(p + ".sensor.gyro.reading").set(
        (Math.random() * 2 - 1).toFixed(2) + "." + (Math.random() * 2 - 1).toFixed(2) + "." + (Math.random() * 2 - 1).toFixed(2));
      this.resolver.node(p + ".sensor.light.lux").set(Math.round((50 + Math.random() * 250) * 10) / 10);
      this.resolver.node(p + ".telephony.signal").set(1 + Math.floor(Math.random() * 4));

      const battery = this.resolver.node(p + ".power.battery.level");
      if (Math.random() < 0.15 && battery.value > 5) {
        battery.set(battery.value - 1);
        this.emit("device", "WRITE", p + ".power.battery.level", battery.value);
      }
    }

    checkResync() {
      const node = this.resolver.node(this.prefix + ".screen.vec.stream.resync");
      if (node.events.length > this.resyncSeen) {
        this.resyncSeen = node.events.length;
        this.stream.encoder.requestKey = true;
      }
    }

    frame(t) {
      const x = 16 + Math.round(12 * Math.sin(t / 2.0));
      const y = 9 + Math.round(6 * Math.cos(t / 3.0));
      const radius = 4 + Math.round(2 * Math.abs(Math.sin(t / 1.5)));
      const frame = {
        "0": {
          shape: "circle",
          color: "255.80.0",
          width: "2",
          z: "1",
          visible: "true",
          at: x + "." + y,
          r: String(radius),
        },
      };
      for (let i = 1; i <= 8; i++) {
        let text = "";
        try {
          text = String(this.resolver.read(P + ".terminal.line." + i) || "");
        } catch (e) { /* no terminal in tree */ }
        frame[String(7 + i)] = {
          shape: "text",
          text: text,
          at: "1." + (2 + i * 2),
          color: "150.220.150",
          width: "2",
          z: "5",
          visible: text ? "true" : "false",
        };
      }
      return { frame, x, y };
    }

    animateStream(nowMs) {
      const { frame } = this.frame(nowMs / 1000.0);
      const packet = this.stream.send(frame, nowMs);
      if (packet === null) return;
      const jitter = Math.random();
      const arrive = jitter < 0.06
        ? nowMs + packet.ttl + 5
        : nowMs + Math.floor(jitter * 30);
      this.deliver(packet, arrive);
    }

    deliver(packet, nowMs) {
      const state = this.stream.receive(packet, nowMs);
      this.applyState(state);
    }

    applyState(state) {
      if (!state) return;
      const p = this.prefix;
      for (const objId of Object.keys(state)) {
        for (const prop of Object.keys(state[objId])) {
          try {
            this.resolver.write(p + ".screen.vec.obj." + objId + "." + prop + "." +
              valueSegment(state[objId][prop]));
          } catch (e) { /* skip */ }
        }
      }
    }

    animateDirect() {
      const addr = this.prefix + ".screen.vec.obj.0";
      const { frame } = this.frame(Date.now() / 1000.0);
      const o = frame["0"];
      try {
        this.resolver.write(addr + ".shape.circle");
        this.resolver.write(addr + ".color." + o.color);
        this.resolver.write(addr + ".width." + o.width);
        this.resolver.write(addr + ".at." + o.at);
        this.resolver.write(addr + ".r." + o.r);
        this.resolver.write(addr + ".visible.true");
      } catch (e) { /* skip */ }
    }

    writeStreamStats() {
      const p = this.prefix;
      const send = this.stream.encoder.stats;
      const recv = this.stream.decoder.stats;
      const r = this.resolver;
      try {
        r.write(p + ".screen.vec.stream.stats.frames." + send.frames);
        r.write(p + ".screen.vec.stream.stats.deltas." + send.deltas);
        r.write(p + ".screen.vec.stream.stats.resyncs." + recv.resyncs);
        r.write(p + ".screen.vec.stream.stats.dropped." + recv.dropped);
        r.write(p + ".screen.vec.stream.stats.bytes.raw." + send.bytesRaw);
        r.write(p + ".screen.vec.stream.stats.bytes.wire." + send.bytesWire);
        r.write(p + ".screen.vec.stream.stats.ratio." + send.ratio);
      } catch (e) { /* skip */ }
      if (recv.dropped !== this.lastDropped) {
        this.lastDropped = recv.dropped;
        this.emit("device", "STREAM", p + ".screen.vec.stream.stats.dropped", recv.dropped);
      }
    }

    takePhoto() {
      const seed = 1000 + Math.floor(Math.random() * 9000);
      const data = "seed:" + seed + ":32x18";
      this.resolver.node(this.prefix + ".cam.back.capture.last.data").set(data);
      this.emit("device", "WRITE", this.prefix + ".cam.back.capture.last.data", data);
      return data;
    }
  }

  const api = { Showcase, PREFIX: P };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.DotTreeShowcase = api;
})(typeof window !== "undefined" ? window : globalThis);
