import unittest

from android import build_phone
from dottree import Choice, DotTreeError, Resolver, is_absolute, parse


def build():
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
    heating = livingroom.branch("heating")
    heating.leaf("target", schema=(-10, 30))
    heating.choice("mode", ("auto", "heat", "off"), default="auto")
    kitchen = ground.branch("kitchen")
    machine = kitchen.branch("coffee").branch("machine")
    machine.branch("program").choice("espresso", ("start", "stop"), default="start")
    return {
        "resolver": resolver,
        "home": home,
        "ground": ground,
        "livingroom": livingroom,
        "ceiling": ceiling,
    }


class ParseTests(unittest.TestCase):
    def test_rejects_empty_segments(self):
        for bad in ["", "..", "a..b", ".a", "a."]:
            with self.assertRaises(DotTreeError):
                parse(bad)

    def test_value_only_last(self):
        w = build()
        with self.assertRaises(DotTreeError):
            w["resolver"].write("net.jones.home.ground.livingroom.light.ceiling.brightness.45.x")

    def test_indices_parse_mid_address(self):
        self.assertEqual(
            parse("screen.pixel.540.960.color"),
            [("label", "screen"), ("label", "pixel"), ("index", "540"),
             ("index", "960"), ("label", "color")])

    def test_dot_decimal_value_is_one_segment_at_end(self):
        self.assertEqual(parse("21.5"), [("value", "21.5")])
        self.assertEqual(parse("255.0.0"), [("value", "255.0.0")])

    def test_quoted_label_mid_address(self):
        self.assertEqual(
            parse('android.perms.app."com.instagram".cam.granted.true'),
            [("label", "android"), ("label", "perms"), ("label", "app"),
             ("label", "com.instagram"), ("label", "cam"), ("label", "granted"),
             ("label", "true")])

    def test_quoted_value_may_contain_dots(self):
        self.assertEqual(parse('log.message."1.2.3"')[-1], ("value", "1.2.3"))

    def test_is_absolute(self):
        self.assertTrue(is_absolute("net.jones.home"))
        self.assertFalse(is_absolute("light.ceiling.on"))


class ResolutionTests(unittest.TestCase):
    def test_absolute_read_and_write(self):
        w = build()
        r = w["resolver"]
        addr = "net.jones.home.ground.livingroom.light.ceiling.on"
        self.assertEqual(r.read(addr), "true")
        self.assertEqual(r.write(addr + ".false"), "false")
        self.assertEqual(r.read(addr), "false")

    def test_relative_from_room_scope(self):
        w = build()
        r = w["resolver"]
        scope = [w["livingroom"]]
        self.assertEqual(r.read("light.ceiling.on", scope), "true")
        r.write("light.ceiling.brightness.45", scope)
        self.assertEqual(r.read("light.ceiling.brightness", scope), 45)

    def test_relative_from_light_scope(self):
        w = build()
        r = w["resolver"]
        scope = [w["ceiling"]]
        self.assertEqual(r.read("on", scope), "true")
        r.write("on.false", scope)
        self.assertEqual(r.read("on", scope), "false")

    def test_relative_walks_upward(self):
        w = build()
        r = w["resolver"]
        scope = [w["livingroom"], w["ground"], w["home"]]
        r.write("kitchen.coffee.machine.program.espresso", scope)
        self.assertEqual(r.read("kitchen.coffee.machine.program.espresso", scope), "start")

    def test_relative_never_matches_unknown_head(self):
        w = build()
        r = w["resolver"]
        scope = [w["livingroom"], w["ground"], w["home"]]
        with self.assertRaises(DotTreeError):
            r.read("boiler.on", scope)

    def test_group_read_and_write(self):
        w = build()
        r = w["resolver"]
        scope = [w["livingroom"]]
        r.write("light.*.on.false", scope)
        result = r.read("light.*.on", scope)
        self.assertEqual(sorted(result.values()), ["false", "false"])


class IndexChainTests(unittest.TestCase):
    """Regression: the walk's trailing shortcut used to swallow every segment
    that followed a matched index — `terminal.line.1."hello"` failed with
    "cannot write to leaf" and `terminal.line.1.2` was unresolvable. Per
    SPEC §2.2 a number is an index while its parent is a container and binds
    as ONE tuple value only at a leaf."""

    def setUp(self):
        self.resolver = Resolver()
        build_phone(self.resolver)
        self.p = "net.jones.phone"

    def test_quoted_value_after_index(self):
        p = self.p
        self.assertEqual(
            self.resolver.write(p + '.terminal.line.1."hello world"'),
            "hello world")
        self.assertEqual(self.resolver.read(p + ".terminal.line.1"),
                         "hello world")

    def test_numeric_chain_binds_to_leaf(self):
        p = self.p
        self.assertEqual(self.resolver.write(p + ".terminal.line.2.42"), 42)
        self.assertEqual(self.resolver.read(p + ".terminal.line.2"), 42)

    def test_index_chain_descends_containers(self):
        p = self.p
        self.assertEqual(self.resolver.read(p + ".screen.pixel.10.5"), ["color"])
        self.assertEqual(
            self.resolver.write(p + ".screen.pixel.10.5.color.1.2.3"), "1.2.3")
        self.assertEqual(
            self.resolver.read(p + ".screen.pixel.10.5.color"), "1.2.3")

    def test_value_must_still_terminate(self):
        with self.assertRaises(DotTreeError):
            self.resolver.read(self.p + ".screen.brightness.80.color")

    def test_unknown_chain_still_errors(self):
        with self.assertRaises(DotTreeError):
            self.resolver.read(self.p + ".screen.pixel.99.99.255.0.0")

    def test_empty_choice_states_rejected(self):
        with self.assertRaises(DotTreeError):
            Choice("broken", self.resolver.root("net"), [])


class WriteSemanticsTests(unittest.TestCase):
    def test_write_to_choice_asserts_default(self):
        w = build()
        r = w["resolver"]
        addr = "net.jones.home.ground.livingroom.light.ceiling.on"
        r.write(addr + ".false")
        self.assertEqual(r.write(addr), "true")

    def test_command_is_a_state(self):
        w = build()
        r = w["resolver"]
        addr = "net.jones.home.ground.kitchen.coffee.machine.program.espresso"
        self.assertEqual(r.write(addr), "start")

    def test_reserved_extensions_are_read_only(self):
        w = build()
        r = w["resolver"]
        with self.assertRaises(DotTreeError):
            r.write("net.jones.home.ground.livingroom.light.ceiling.meta")

    def test_numeric_tail_must_terminate(self):
        w = build()
        r = w["resolver"]
        with self.assertRaises(DotTreeError):
            r.write("net.jones.home.ground.livingroom.light.ceiling.brightness.45.9.x")

    def test_writes_emit_events(self):
        w = build()
        r = w["resolver"]
        addr = "net.jones.home.ground.livingroom.light.ceiling.on"
        before = len(r.read(addr + ".events"))
        r.write(addr + ".false")
        events = r.read(addr + ".events")
        self.assertEqual(len(events), before + 1)
        self.assertEqual(events[-1]["value"], "false")


class HardwareTests(unittest.TestCase):
    def setUp(self):
        self.resolver = Resolver()
        build_phone(self.resolver)
        self.p = "net.jones.phone"

    def test_pixel_write_and_read(self):
        r = self.resolver
        self.assertEqual(r.write(self.p + ".screen.pixel.5.9.color.255.0.0"), "255.0.0")
        self.assertEqual(r.read(self.p + ".screen.pixel.5.9.color"), "255.0.0")
        self.assertEqual(r.read(self.p + ".screen.pixel.5.9.color.255.0.0"), True)

    def test_pixel_coordinates_are_indices(self):
        r = self.resolver
        self.assertEqual(r.read(self.p + ".screen.pixel.5.9"), ["color"])

    def test_group_fill_clears_all_pixels(self):
        r = self.resolver
        r.write(self.p + ".screen.pixel.*.*.color.0.0.0")
        result = r.read(self.p + ".screen.pixel.*.*.color")
        self.assertEqual(len(result), 576)
        self.assertEqual(sorted(set(result.values())), ["0.0.0"])

    def test_camera_capture_produces_addressable_result(self):
        r = self.resolver
        self.assertEqual(r.write(self.p + ".cam.back.capture.photo"), "start")
        r.write(self.p + '.cam.back.capture.last.data."seed:1234:32x18"')
        self.assertEqual(r.read(self.p + ".cam.back.capture.last.data"), "seed:1234:32x18")

    def test_quoted_package_name_permission(self):
        r = self.resolver
        addr = self.p + '.android.perms.app."com.instagram".cam.granted'
        self.assertEqual(r.read(addr), "false")
        self.assertEqual(r.write(addr + ".true"), "true")
        self.assertEqual(r.read(addr), "true")

    def test_vector_object_flat_read(self):
        r = self.resolver
        base = self.p + ".screen.vec.obj.3"
        r.write(base + ".shape.circle")
        r.write(base + ".at.16.9")
        r.write(base + ".color.255.80.0")
        r.write(base + ".visible.true")
        obj = r.read(base)
        self.assertEqual(obj["shape"], "circle")
        self.assertEqual(obj["at"], "16.9")
        self.assertEqual(obj["color"], "255.80.0")
        self.assertEqual(obj["visible"], "true")

    def test_vector_group_hide_clears_display_list(self):
        r = self.resolver
        r.write(self.p + ".screen.vec.obj.1.shape.rect")
        r.write(self.p + ".screen.vec.obj.1.visible.true")
        r.write(self.p + ".screen.vec.obj.*.visible.false")
        result = r.read(self.p + ".screen.vec.obj.*.visible")
        self.assertEqual(sorted(set(result.values())), ["false"])

    def test_vector_single_property_edit_is_one_write(self):
        r = self.resolver
        r.write(self.p + ".screen.vec.obj.5.shape.line")
        r.write(self.p + ".screen.vec.obj.5.to.20.12")
        self.assertEqual(r.read(self.p + ".screen.vec.obj.5.to"), "20.12")

    def test_acl_extension(self):
        r = self.resolver
        acl = r.read(self.p + ".screen.acl")
        self.assertIn("android.systemui", acl["write"])

    def test_negative_tuple_written_by_device(self):
        r = self.resolver
        r.node(self.p + ".sensor.accel.reading").set("0.12.-9.81")
        self.assertEqual(r.read(self.p + ".sensor.accel.reading"), "0.12.-9.81")


class IntrospectionTests(unittest.TestCase):
    def test_meta(self):
        w = build()
        meta = w["resolver"].read("net.jones.home.ground.livingroom.light.ceiling.meta")
        self.assertEqual(meta["firmware"], "2.4.1")
        self.assertEqual(meta["kind"], "container")

    def test_schema(self):
        w = build()
        schema = w["resolver"].read(
            "net.jones.home.ground.livingroom.light.ceiling.color.schema")
        self.assertEqual(schema["states"], ["cool", "neutral", "warm"])
        self.assertEqual(schema["default"], "warm")

    def test_status(self):
        w = build()
        status = w["resolver"].read(
            "net.jones.home.ground.livingroom.light.ceiling.status")
        self.assertTrue(status["reachable"])


if __name__ == "__main__":
    unittest.main()
