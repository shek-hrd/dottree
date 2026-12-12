"""Assembles dottree_all.py from the verified modules."""

HEADER = '''"""
DotTree \u2014 single-file deliverable
================================

A worldwide dotted addressing architecture for everything discoverable, readable,
and controllable. One character (the dot), one tree rooted in public root labels,
three node kinds (container / choice / leaf) plus states and vobjects, values as
part of the address, relative scopes, wildcards, and five reserved extensions
(.meta .schema .status .events .acl).

This file contains the complete system:

  - Resolver core          parse / resolve / read / write  (SPEC.md semantics)
  - DotStream              multidimensional vector delta compression with
                           keyframes and drop-late timing (PROTOCOL.md \u00a76)
  - Android device tree    screen (pixel + vector + stream) / cam / audio /
                           sensor / radio / telephony / haptic / notif / input /
                           power / android.perms, plus a live device simulator
  - DotWire protocol       line protocol over TCP (SCOPE / READ / WRITE / BYE)
  - HTTP showcase          serves the interactive web page and a /dot + /log +
                           /stream API with a console feed of every web- and
                           device-side operation
  - Self-test              end-to-end checks across all layers

The matching Android test app lives in android-app/ (see its README).

Usage:
    python3 dottree_all.py selftest          run the built-in end-to-end checks
    python3 dottree_all.py serve [port]      showcase on http://127.0.0.1:8765
    python3 dottree_all.py demo              light demo transcript

Address examples:
    net.jones.phone.screen.pixel.10.5.color.255.80.0     set one pixel
    net.jones.phone.screen.pixel.*.*.color.0.0.0         clear the screen
    net.jones.phone.screen.vec.obj.7.at.16.9             move a vector object
    net.jones.phone.screen.vec.stream.stats.dropped      stream statistics
    net.jones.phone.cam.back.capture.photo               take a photo (a state)
    net.jones.phone.android.perms.app."com.instagram".cam.granted.true
"""

import json
import math
import random
import re
import socket
import threading
import time
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
'''

SECTION_MARKERS = {
    "dottree": "1. Resolver core",
    "stream": "2. DotStream \u2014 real-time vector streaming",
    "android": "3. Android device tree + simulator",
    "wire": "4. DotWire protocol",
    "server": "5. HTTP showcase",
}

CROSS_IMPORTS = (
    "from dottree import",
    "from stream import",
    "from android import",
    "from wire import",
    "from server import",
)

STREAM_TEST = '''
    def test_vector_streaming():
        r = Resolver()
        build_phone(r)
        assert r.read(P + ".screen.vec.stream.mode") == "live"
        sim = Simulator(r)
        sim.stream = DotStream(ttl_ms=1000)
        frame, _, _ = sim._frame(100.0)
        now = int(time.time() * 1000)
        packet = sim.stream.send(frame, now)
        assert packet["k"] == 1
        sim._deliver(packet, now + 10)
        obj = r.read(P + ".screen.vec.obj.0")
        assert obj["visible"] == "true" and obj["shape"] == "circle"
        sim._tick(sim._config())
        assert int(r.read(P + ".screen.vec.stream.stats.frames")) >= 1
        dropped_addr = P + ".screen.vec.stream.stats.dropped"
        assert r.read(dropped_addr) is not None
'''

NEW_CHECK = '    check("vector streaming", test_vector_streaming)\n'


def module_body(path, strip_main=False):
    out = []
    with open(path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    if strip_main:
        idx = next(i for i, l in enumerate(lines) if l.startswith('if __name__'))
        lines = lines[:idx]
    for line in lines:
        if line.startswith(CROSS_IMPORTS):
            continue
        out.append(line)
    while out and out[0].strip() == "":
        out.pop(0)
    while out and out[-1].strip() == "":
        out.pop()
    return "\n".join(out)


def old_cli_section(path):
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    for marker in ("# ======================================================================\n# 6. Self-test",
                   "# ======================================================================\n# 5. Self-test"):
        if marker in text:
            return text[text.index(marker):]
    raise ValueError("self-test section not found in " + path)


def main():
    import os
    base = os.path.dirname(os.path.abspath(__file__))

    parts = [HEADER]

    with open(os.path.join(base, "web", "index.html"), "r", encoding="utf-8") as f:
        page = f.read().rstrip("\n")
    parts.append('\n\nPAGE_HTML = r"""\n%s\n"""\n' % page)

    order = ["dottree", "stream", "android", "wire", "server"]
    for i, name in enumerate(order, start=1):
        body = module_body(
            os.path.join(base, name + ".py"),
            strip_main=(name == "server"),
        )
        parts.append(
            "\n\n# ======================================================================\n"
            "# %s\n# ======================================================================\n\n%s\n"
            % (SECTION_MARKERS[name], body)
        )

    cli = old_cli_section(os.path.join(base, "dottree_all.py"))
    cli = cli.replace(
        '    check("parse invariants", test_parse_invariants)',
        STREAM_TEST + "\n" + NEW_CHECK + '    check("parse invariants", test_parse_invariants)',
        1,
    )
    old_head = "# 5. Self-test, demo, CLI"
    new_head = "# 6. Self-test, demo, CLI"
    if old_head in cli:
        cli = cli.replace(old_head, new_head, 1)
    parts.append("\n\n" + cli)

    out_path = os.path.join(base, "dottree_all.py")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    print("wrote", out_path, os.path.getsize(out_path), "bytes")


if __name__ == "__main__":
    main()
