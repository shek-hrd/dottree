import json
import threading
import time
import unittest
import urllib.request

from android import Simulator, build_phone
from dottree import Resolver
from server import Handler, Hub
from stream import DotStream, DotStreamDecoder, DotStreamEncoder
from http.server import ThreadingHTTPServer


P = "net.jones.phone"


def wire_bytes(packet):
    return len(json.dumps(packet, separators=(",", ":")).encode("utf-8"))


class EncoderTests(unittest.TestCase):
    def test_first_frame_is_keyframe(self):
        enc = DotStreamEncoder()
        packet = enc.encode({"0": {"at": "16.9", "shape": "circle"}}, 1000)
        self.assertEqual(packet["k"], 1)
        self.assertEqual(packet["t"], 1000)
        self.assertIn("0", packet["d"])

    def test_dot_tuple_becomes_dimension_list(self):
        enc = DotStreamEncoder()
        packet = enc.encode({"0": {"at": "16.9", "color": "255.80.0"}}, 1000)
        self.assertEqual(packet["d"]["0"]["at"], [16, 9])
        self.assertEqual(packet["d"]["0"]["color"], [255, 80, 0])

    def test_non_finite_and_empty_parts_stay_text(self):
        # "nan"/"inf" float-parse but are not geometry: int(round(nan)) used
        # to raise inside encode() and silently freeze the device simulator's
        # tick loop; empty parts ("5.") used to become a zero dimension in the
        # JS port. All of it must pass through as opaque text.
        enc = DotStreamEncoder()
        packet = enc.encode({"0": {"text": "nan.nan"}}, 1000)
        self.assertEqual(packet["d"]["0"]["text"], "nan.nan")
        packet = enc.encode({"0": {"text": "inf.inf"}}, 1010)
        self.assertEqual(packet["d"]["0"]["text"], "inf.inf")
        packet = enc.encode({"0": {"text": "5."}}, 1020)
        self.assertEqual(packet["d"]["0"]["text"], "5.")
        packet = enc.encode({"0": {"text": "..."}}, 1030)
        self.assertEqual(packet["d"]["0"]["text"], "...")

    def test_device_tree_survives_hostile_terminal_text(self):
        r = Resolver()
        build_phone(r)
        r.write(P + '.terminal.line.1."nan.nan"')
        sim = Simulator(r)
        frame, _, _ = sim._frame(1.0)
        enc = DotStreamEncoder()
        packet = enc.encode(frame, 1000)   # must not raise
        self.assertIsNotNone(packet)

    def test_delta_carries_only_changes(self):
        enc = DotStreamEncoder()
        enc.encode({"0": {"at": "16.9", "r": "5", "shape": "circle"}}, 1000)
        packet = enc.encode({"0": {"at": "17.9", "r": "5", "shape": "circle"}}, 1030)
        self.assertEqual(packet["k"], 0)
        self.assertEqual(set(packet["d"]["0"]), {"at"})

    def test_unchanged_frame_sends_nothing(self):
        enc = DotStreamEncoder()
        frame = {"0": {"at": "16.9", "r": "5"}}
        enc.encode(frame, 1000)
        self.assertIsNone(enc.encode(frame, 1030))

    def test_delta_smaller_than_keyframe(self):
        enc = DotStreamEncoder(key_interval=1000)
        full = {"0": {"shape": "circle", "color": "255.80.0", "width": "2",
                      "z": "1", "visible": "true", "at": "16.9", "r": "5"}}
        key = enc.encode(full, 1000)
        moved = {"0": dict(full["0"])}
        moved["0"]["at"] = "17.9"
        delta = enc.encode(moved, 1030)
        self.assertLess(wire_bytes(delta), wire_bytes(key))

    def test_keyframe_forced_at_interval(self):
        enc = DotStreamEncoder(key_interval=3)
        for i, t in enumerate((1000, 1010, 1020, 1030)):
            packet = enc.encode({"0": {"at": "%d.9" % (16 + i)}}, t)
            self.assertEqual(packet["k"], 1 if i in (0, 3) else 0, i)

    def test_quantization_steps_dimensions(self):
        enc = DotStreamEncoder(quantize=5)
        packet = enc.encode({"0": {"at": "17.9"}}, 1000)
        self.assertEqual(packet["d"]["0"]["at"], [3, 2])

    def test_quantization_rounds_half_up(self):
        # .5 boundaries must round half up (Math.round in the JS port and the
        # Kotlin engine), not Python's banker's rounding -- otherwise the same
        # frame quantizes to different packets per runtime.
        enc = DotStreamEncoder(quantize=2)
        packet = enc.encode({"0": {"at": "157.145"}}, 1000)  # 78.5 / 72.5
        self.assertEqual(packet["d"]["0"]["at"], [79, 73])
        enc = DotStreamEncoder(quantize=4)
        packet = enc.encode({"0": {"at": "10.6"}}, 1000)     # 2.5 / 1.5
        self.assertEqual(packet["d"]["0"]["at"], [3, 2])


class DecoderTests(unittest.TestCase):
    def test_roundtrip_restores_dot_tuples(self):
        s = DotStream(ttl_ms=500)
        packet = s.send({"0": {"at": "16.9", "r": "5", "shape": "circle"}}, 1000)
        state = s.receive(packet, 1005)
        self.assertEqual(state["0"]["at"], "16.9")
        self.assertEqual(state["0"]["r"], "5")
        self.assertEqual(state["0"]["shape"], "circle")

    def test_delta_merges_into_state(self):
        s = DotStream(ttl_ms=500)
        s.receive(s.send({"0": {"at": "16.9", "r": "5"}}, 1000), 1001)
        state = s.receive(s.send({"0": {"at": "17.9", "r": "5"}}, 1020), 1021)
        self.assertEqual(state["0"]["at"], "17.9")
        self.assertEqual(state["0"]["r"], "5")

    def test_late_packet_is_dropped(self):
        s = DotStream(ttl_ms=100)
        packet = s.send({"0": {"at": "16.9"}}, 1000)
        self.assertIsNone(s.receive(packet, 1000 + 100 + 1))
        self.assertEqual(s.decoder.stats.dropped, 1)

    def test_drop_triggers_resync_keyframe(self):
        s = DotStream(ttl_ms=100, key_interval=1000)
        packet = s.send({"0": {"at": "16.9"}}, 1000)
        self.assertIsNone(s.receive(packet, 1200))
        nxt = s.send({"0": {"at": "17.9"}}, 1300)
        self.assertEqual(nxt["k"], 1)

    def test_keyframe_replaces_whole_state(self):
        s = DotStream(ttl_ms=500, key_interval=2)
        s.receive(s.send({"0": {"at": "16.9"}, "1": {"at": "3.3"}}, 1000), 1001)
        s.receive(s.send({"0": {"at": "16.9"}, "1": {"at": "3.3"}}, 1010), 1011)
        state = s.receive(s.send({"0": {"at": "17.9"}}, 1020), 1021)
        self.assertNotIn("1", state)

    def test_quantized_roundtrip(self):
        s = DotStream(quantize=5)
        packet = s.send({"0": {"at": "17.9"}}, 1000)
        state = s.receive(packet, 1001)
        self.assertEqual(state["0"]["at"], "15.10")


class AdaptiveTests(unittest.TestCase):
    def test_persistent_loss_shrinks_key_interval(self):
        s = DotStream(ttl_ms=50, key_interval=60)
        now = 1000
        for i in range(30):
            packet = s.send({"0": {"at": "%d.9" % i}}, now)
            s.receive(packet, now + s.encoder.ttl_ms + 10)
            now += 50
        s._adapt()
        self.assertLess(s.encoder.key_interval, 60)


class DeviceStreamingTests(unittest.TestCase):
    def setUp(self):
        self.r = Resolver()
        build_phone(self.r)

    def test_stream_subtree_is_addressable(self):
        p = P + ".screen.vec.stream"
        self.assertEqual(self.r.read(p + ".mode"), "live")
        self.assertEqual(self.r.read(p + ".ttl"), 120)
        self.assertEqual(self.r.read(p + ".key.interval"), 30)
        self.assertEqual(self.r.read(p + ".quantize"), 1)
        self.r.write(p + ".mode.off")
        self.assertEqual(self.r.read(p + ".mode"), "off")

    def test_simulator_streams_into_resolver(self):
        sim = Simulator(self.r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        packet = sim.stream.send(frame, 100000)
        sim._deliver(packet, 100000 + 10)
        obj = self.r.read(P + ".screen.vec.obj.0")
        self.assertEqual(obj["shape"], "circle")
        self.assertEqual(obj["visible"], "true")
        self.assertEqual(obj["color"], "255.80.0")

    def test_stats_leaves_update_after_tick(self):
        sim = Simulator(self.r)
        cfg = sim._config()
        sim._tick(cfg)
        frames = self.r.read(P + ".screen.vec.stream.stats.frames")
        self.assertGreaterEqual(int(frames), 1)
        raw = int(self.r.read(P + ".screen.vec.stream.stats.bytes.raw"))
        wire = int(self.r.read(P + ".screen.vec.stream.stats.bytes.wire"))
        self.assertGreater(raw, 0)
        self.assertGreater(wire, 0)

    def test_resync_address_forces_keyframe(self):
        sim = Simulator(self.r)
        self.r.write(P + ".screen.vec.stream.resync.request")
        sim._check_resync()
        self.assertTrue(sim.stream.encoder.request_key)

    def test_full_android_address_space(self):
        p = P
        for addr, expected in [
            (p + ".telephony.state", "idle"),
            (p + ".telephony.signal", 3),
            (p + ".radio.bt.on", "true"),
            (p + ".radio.nfc.on", "false"),
            (p + ".haptic.intensity", 50),
            (p + ".notif.count", 0),
            (p + ".input.touch.down", "false"),
            (p + ".clipboard.text", ""),
            (p + ".sensor.light.lux", 120),
            (p + ".sensor.proximity.cm", 8),
            (p + ".sensor.gyro.reading", "0.0.0"),
            (p + ".screen.width", 32),
            (p + ".screen.height", 18),
            (p + ".power.usb", "disconnected"),
        ]:
            self.assertEqual(self.r.read(addr), expected, addr)

    def test_commands_are_single_state_writes(self):
        p = P
        self.assertEqual(self.r.write(p + ".haptic.vibrate"), "start")
        self.assertEqual(self.r.write(p + ".notif.clear"), "start")
        self.assertEqual(self.r.write(p + ".input.back"), "press")
        self.assertEqual(self.r.write(p + ".radio.bt.connected.true"), "true")


class ShowcaseStreamTests(unittest.TestCase):
    def test_hub_receives_stream_and_serves_it(self):
        hub = Hub()
        try:
            sim = hub.simulator
            frame, _, _ = sim._frame(100.0)
            now = int(time.time() * 1000)
            packet = sim.stream.send(frame, now)
            hub.receive_stream(packet, now + 5)
            state = hub.stream.decoder.state
            self.assertIn("0", state)
            obj = hub.resolver.read(hub.simulator.prefix + ".screen.vec.obj.0")
            self.assertEqual(obj["visible"], "true")
            snap = hub.stream_snapshot()
            self.assertEqual(len(snap["packets"]), 1)
            self.assertIn("device", snap["stats"])
            self.assertIn("receiver", snap["stats"])
        finally:
            hub.stop()

    def test_http_stream_endpoint(self):
        hub = Hub()
        Handler.hub = hub
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            time.sleep(1.2)
            with urllib.request.urlopen("http://127.0.0.1:%d/stream" % port, timeout=5) as resp:
                data = json.load(resp)
            self.assertGreaterEqual(len(data["packets"]), 1)
            self.assertGreaterEqual(data["stats"]["device"]["frames"], 1)
            self.assertGreaterEqual(data["stats"]["receiver"]["frames"], 1)
            frames = int(hub.resolver.read(P + ".screen.vec.stream.stats.frames"))
            self.assertGreaterEqual(frames, 1)
        finally:
            httpd.shutdown()
            hub.stop()
            Handler.hub = None


if __name__ == "__main__":
    unittest.main()
