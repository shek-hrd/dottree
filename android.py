import math
import random
import re
import threading
import time

from dottree import Leaf, Node, Resolver, VObject
from stream import DotStream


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
