import json
import socket
import threading

from dottree import DotTreeError, Resolver, is_absolute


def format_result(value):
    return json.dumps(value, sort_keys=True, default=str)


class DotWireServer:
    def __init__(self, resolver=None, host="127.0.0.1", port=0):
        self.resolver = resolver or Resolver()
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind((host, port))
        self._socket.listen(16)
        self.host, self.port = self._socket.getsockname()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._socket.close()
        self._thread.join(timeout=2)

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._socket.accept()
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn):
        session = {"scope": None}
        writer = conn.makefile("wb")
        try:
            for raw in conn.makefile("rb"):
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                response = self.handle(line, session)
                writer.write((response + "\n").encode("utf-8"))
                writer.flush()
                if response.startswith("BYE"):
                    break
        finally:
            conn.close()

    def handle(self, line, session):
        parts = line.split(None, 1)
        op = parts[0].upper()
        argument = parts[1].strip() if len(parts) > 1 else ""
        try:
            if op == "SCOPE":
                return self._scope(argument, session)
            if op == "READ":
                return "OK " + format_result(self.resolver.read(argument, session["scope"]))
            if op == "WRITE":
                return "OK " + format_result(self.resolver.write(argument, session["scope"]))
            if op == "BYE":
                return "BYE"
            return "ERR unknown operation %r" % op
        except DotTreeError as exc:
            return "ERR " + str(exc)
        except Exception as exc:
            # never let an unexpected error kill the handler thread with the
            # client left hanging on a read that will never answer
            return "ERR internal error: %s" % exc

    def _scope(self, address, session):
        if not is_absolute(address):
            return "ERR scope must be an absolute address"
        node = self.resolver.node(address)
        chain = []
        current = node
        while current is not None and current.name:
            chain.append(current)
            current = current.parent
        session["scope"] = chain
        return "OK scope=" + node.address


class DotWireClient:
    def __init__(self, host="127.0.0.1", port=0):
        self._socket = socket.create_connection((host, port))
        self._reader = self._socket.makefile("rb")

    def send(self, line):
        self._socket.sendall((line + "\n").encode("utf-8"))
        return self._reader.readline().decode("utf-8").strip()

    def close(self):
        try:
            self.send("BYE")
        except OSError:
            pass
        self._socket.close()
