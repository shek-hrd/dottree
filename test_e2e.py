import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from android import build_phone
from dottree import Resolver
from server import Handler, Hub
from wire import DotWireClient, DotWireServer

P = "net.jones.phone"


def build():
    resolver = Resolver()
    build_phone(resolver)
    return resolver


def http_request(port, path, body=None):
    url = "http://127.0.0.1:%d%s" % (port, path)
    if body is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            if r.headers.get("Content-Type", "").startswith("application/json"):
                return r.status, json.loads(raw)
            return r.status, raw
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


class WireProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = DotWireServer(build())
        self.server.start()
        self.client = DotWireClient(self.server.host, self.server.port)

    def tearDown(self):
        self.client.close()
        self.server.stop()

    def test_scope_then_relative_ops(self):
        self.assertEqual(self.client.send("SCOPE " + P + ".screen"),
                         "OK scope=" + P + ".screen")
        self.assertEqual(self.client.send("READ brightness"), "OK 80")
        self.assertEqual(self.client.send("WRITE pixel.5.5.color.1.2.3"), "OK \"1.2.3\"")
        self.assertEqual(self.client.send("READ pixel.5.5.color"), "OK \"1.2.3\"")

    def test_relative_fails_without_scope(self):
        self.assertTrue(self.client.send("READ brightness").startswith("ERR"))

    def test_error_is_explicit(self):
        self.client.send("SCOPE " + P)
        self.assertTrue(self.client.send("WRITE does.not.exist").startswith("ERR"))
        self.assertTrue(self.client.send("WRITE screen.meta").startswith("ERR"))

    def test_unknown_operation_and_malformed_input_answer(self):
        # the handler must always answer, never die on the client
        self.assertTrue(self.client.send("BOGUS whatever").startswith("ERR"))
        self.assertTrue(self.client.send("READ").startswith("ERR"))
        self.assertTrue(
            self.client.send("READ " + P + ".screen.brightness").startswith("OK"))

    def test_group_write_over_wire(self):
        self.client.send("SCOPE " + P + ".screen.vec")
        response = self.client.send("WRITE obj.*.visible.false")
        self.assertTrue(response.startswith("OK {"))


class ShowcaseIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hub = Handler.hub = Hub()
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.hub.stop()
        Handler.hub = None

    def dot(self, op, address):
        status, data = http_request(self.port, "/dot", {"op": op, "address": address})
        self.assertEqual(status, 200)
        return data

    def test_page_and_snapshot(self):
        status, page = http_request(self.port, "/")
        self.assertEqual(status, 200)
        self.assertIn(b"<canvas", page)
        status, snap = http_request(self.port, "/snapshot")
        self.assertEqual(status, 200)
        self.assertEqual(snap["prefix"], P)

    def test_pixel_subsystem(self):
        self.dot("WRITE", P + ".screen.pixel.3.4.color.255.0.0")
        self.assertEqual(self.dot("READ", P + ".screen.pixel.3.4.color")["result"], "255.0.0")
        fill = self.dot("WRITE", P + ".screen.pixel.*.*.color.0.0.0")["result"]
        self.assertEqual(len(fill), 576)

    def test_vector_subsystem(self):
        self.dot("WRITE", P + ".screen.vec.obj.9.shape.text")
        self.dot("WRITE", P + ".screen.vec.obj.9.at.10.8")
        self.dot("WRITE", P + ".screen.vec.obj.9.visible.true")
        obj = self.dot("READ", P + ".screen.vec.obj.9")["result"]
        self.assertEqual(obj["shape"], "text")
        self.assertEqual(obj["at"], "10.8")
        self.assertEqual(obj["visible"], "true")

    def test_camera_capture_chain(self):
        self.assertEqual(self.dot("WRITE", P + ".cam.back.capture.photo")["result"], "start")
        time.sleep(0.3)
        data = self.dot("READ", P + ".cam.back.capture.last.data")["result"]
        self.assertTrue(str(data).startswith("seed:"))

    def test_audio_mute_affects_device_simulation(self):
        self.dot("WRITE", P + ".audio.mic.mute.true")
        time.sleep(1.5)
        self.assertEqual(float(self.dot("READ", P + ".audio.mic.level")["result"]), 0.0)
        self.dot("WRITE", P + ".audio.mic.mute.false")

    def test_sensor_tuple_is_verbatim(self):
        reading = str(self.dot("READ", P + ".sensor.accel.reading")["result"])
        self.assertTrue(reading.endswith("-9.81"), reading)

    def test_permissions_quoted_package(self):
        addr = P + '.android.perms.app."com.spotify".mic.granted'
        self.assertEqual(self.dot("WRITE", addr + ".true")["result"], "true")
        self.assertEqual(self.dot("READ", addr)["result"], "true")

    def test_introspection_everywhere(self):
        for aspect in ("meta", "schema", "status", "events", "acl"):
            out = self.dot("READ", "%s.cam.back.%s" % (P, aspect))
            self.assertTrue(out["ok"], aspect)

    def test_unknown_address_errors_cleanly(self):
        out = self.dot("WRITE", P + ".screen.does.not.exist")
        self.assertFalse(out["ok"])

    def test_console_log_records_both_sources(self):
        self.dot("WRITE", P + ".screen.brightness.55")
        time.sleep(1.3)
        _, log = http_request(self.port, "/log?since=0")
        sources = {e["source"] for e in log["events"]}
        self.assertIn("web", sources)
        self.assertIn("device", sources)

    def test_malformed_requests_get_clean_400s(self):
        # invalid JSON, a non-object body and a bad ?since= must answer with
        # 400 instead of dropping the connection with an unhandled exception
        base = "http://127.0.0.1:%d" % self.port
        req = urllib.request.Request(base + "/dot", data=b"{not json",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                status = r.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        self.assertEqual(status, 400)

        status, _ = http_request(self.port, "/dot", ["not", "an", "object"])
        self.assertEqual(status, 400)

        status, _ = http_request(self.port, "/log?since=abc")
        self.assertEqual(status, 400)

        # the server must still be healthy afterwards
        self.assertEqual(self.dot("READ", P + ".screen.on")["result"], "true")


if __name__ == "__main__":
    unittest.main()
