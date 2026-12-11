import json

from dottree import Resolver
from wire import DotWireClient, DotWireServer


def build_world():
    resolver = Resolver()
    net = resolver.root("net")
    home = net.branch("jones").branch("home")
    ground = home.branch("ground")
    livingroom = ground.branch("livingroom")
    light = livingroom.branch("light")
    ceiling = light.branch("ceiling")
    ceiling.meta.update({"type": "light.dimmable", "room": "livingroom", "firmware": "2.4.1"})
    ceiling.choice("on", ("true", "false"), default="true")
    ceiling.leaf("brightness", schema=(0, 100))
    ceiling.choice("color", ("warm", "neutral", "cool"))
    lamp = light.branch("lamp")
    lamp.choice("on", ("true", "false"), default="false")
    kitchen = ground.branch("kitchen")
    kitchen.branch("coffee").branch("machine").branch("program").choice(
        "espresso", ("start", "stop"), default="start")
    return resolver, livingroom


def show(label, result):
    print("%-14s %s" % (label, json.dumps(result, sort_keys=True)))


def main():
    resolver, livingroom = build_world()

    print("=== 1. absolute: from anywhere on the internet ===")
    base = "net.jones.home.ground.livingroom.light.ceiling"
    show("meta", resolver.read(base + ".meta"))
    show("schema", resolver.read(base + ".schema"))
    show("on?", resolver.read(base + ".on"))
    show("dim 45", resolver.write(base + ".brightness.45"))
    show("brightness", resolver.read(base + ".brightness"))
    show("turn off", resolver.write(base + ".on.false"))
    show("on?", resolver.read(base + ".on"))

    print()
    print("=== 2. relative: panel scoped to the living room ===")
    scope = [livingroom]
    show("on?", resolver.read("light.ceiling.on", scope))
    show("all off", resolver.write("light.*.on.false", scope))
    show("lights", resolver.read("light.*.on", scope))

    print()
    print("=== 3. wire protocol round trip (loopback) ===")
    server = DotWireServer(resolver)
    server.start()
    client = DotWireClient(server.host, server.port)
    script = [
        "SCOPE net.jones.home.ground.livingroom",
        "READ light.ceiling.on",
        "WRITE light.ceiling.on.true",
        "WRITE light.ceiling.brightness.80",
        "READ light.*.on",
        "READ light.ceiling.schema",
        "WRITE light.ceiling.meta",
        "WRITE ground.kitchen.coffee.machine.program.espresso",
    ]
    for line in script:
        print(">> %s" % line)
        print("<< %s" % client.send(line))
    client.close()
    server.stop()


if __name__ == "__main__":
    main()
