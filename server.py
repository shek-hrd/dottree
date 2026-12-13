import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from android import Simulator, build_phone
from dottree import DotTreeError, Resolver
from stream import DotStream

PAGE_PATH = "web/index.html"

try:
    PAGE_HTML
except NameError:
    with open(PAGE_PATH, "r", encoding="utf-8") as _f:
        PAGE_HTML = _f.read()


class Hub:
    def __init__(self):
        self.resolver = Resolver()
        build_phone(self.resolver)
        self.events = deque(maxlen=500)
        self.seq = 0
        self.lock = threading.Lock()
        self.stream = DotStream()
        self.stream_log = deque(maxlen=60)
        self.simulator = Simulator(self.resolver, self)
        self.simulator.start()

    def stop(self):
        self.simulator.stop()

    def emit(self, source, op, address, result):
        with self.lock:
            self.seq += 1
            self.events.append({
                "seq": self.seq,
                "ts": round(time.time(), 3),
                "source": source,
                "op": op,
                "address": address,
                "result": result,
            })

    def since(self, seq):
        with self.lock:
            return [e for e in self.events if e["seq"] > seq]

    def receive_stream(self, packet, now_ms=None):
        if now_ms is None:
            now_ms = int(time.time() * 1000)
        self.stream_log.append(packet)
        state = self.stream.receive(packet, now_ms)
        if state:
            prefix = self.simulator.prefix
            for obj_id, props in state.items():
                for prop, value in props.items():
                    try:
                        self.resolver.write(
                            "%s.screen.vec.obj.%s.%s.%s" % (prefix, obj_id, prop, value))
                    except DotTreeError:
                        pass
        return state

    def stream_snapshot(self):
        return {
            "packets": list(self.stream_log),
            "stats": {
                "device": self.simulator.stream.encoder.stats.as_dict(),
                "receiver": self.stream.decoder.stats.as_dict(),
            },
        }

    def dot(self, op, address, source="web"):
        try:
            if op == "READ":
                result = self.resolver.read(address)
            elif op == "WRITE":
                result = self.resolver.write(address)
            else:
                raise DotTreeError("unsupported operation %r" % op)
            self.emit(source, op, address, result)
            return {"ok": True, "result": result}
        except DotTreeError as exc:
            self.emit(source, op, address, "ERR " + str(exc))
            return {"ok": False, "error": str(exc)}


class Handler(BaseHTTPRequestHandler):
    hub = None

    def _send(self, code, body, ctype="application/json"):
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            with open(PAGE_PATH, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif url.path == "/log":
            try:
                since = int(parse_qs(url.query).get("since", ["0"])[0])
            except ValueError:
                self._send(400, {"error": "since must be an integer"})
                return
            self._send(200, {"events": self.hub.since(since)})
        elif url.path == "/stream":
            self._send(200, self.hub.stream_snapshot())
        elif url.path == "/snapshot":
            self._send(200, {"prefix": "net.jones.phone", "width": 32, "height": 18})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/dot":
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self._send(400, {"error": "invalid Content-Length"})
            return
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"error": "request body must be valid JSON"})
            return
        if not isinstance(data, dict):
            self._send(400, {"error": "request body must be a JSON object"})
            return
        op = data.get("op", "").upper()
        address = data.get("address", "")
        out = self.hub.dot(op, address)
        if out["ok"] and op == "WRITE" and address.endswith("cam.back.capture.photo"):
            self.hub.simulator.take_photo()
        self._send(200, out)

    def log_message(self, *args):
        pass


def main():
    hub = Hub()
    Handler.hub = hub
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("DotTree Android showcase -> http://127.0.0.1:8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        hub.stop()


if __name__ == "__main__":
    main()
