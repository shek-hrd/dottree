import math
import random
import threading
import time

from dottree import Node, Resolver, VObject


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
