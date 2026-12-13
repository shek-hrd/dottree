"""DotStream - real-time multidimensional vector streaming over dotted addresses.

A frame is a multidimensional vector snapshot: {object_id: {property: value}}
where values are the same verbatim dot-tuples used everywhere in DotTree
(e.g. "16.9" is a 2-D point, "255.80.0" is a 3-D color). Compression is
change-based: only properties that changed since the last delivered frame are
put on the wire, and dot-tuple values are split into per-dimension integers
quantized to a configurable step. Delivery is time-bounded: every packet
carries its timestamp and a TTL; a receiver that sees a packet too late drops
it and asks for a keyframe instead of rendering stale geometry.
"""

import json
import math

DEFAULT_TTL_MS = 120
DEFAULT_KEY_INTERVAL = 30
DEFAULT_QUANTIZE = 1
MAX_KEY_INTERVAL = 240


def _dims(value):
    parts = str(value).split(".")
    try:
        dims = [float(p) for p in parts]
    except ValueError:
        return None
    if not all(math.isfinite(d) for d in dims):
        # "nan"/"inf" parse as floats but are not geometry; treat the value
        # as opaque text — int(round(nan)) used to raise and silently freeze
        # the device simulator's tick loop
        return None
    if any(d < 0 for d in dims):
        return None
    return dims


def _fmt(d):
    if abs(d - round(d)) < 1e-9:
        return str(int(round(d)))
    return ("%.2f" % d).rstrip("0").rstrip(".")


def _join(dims):
    return ".".join(_fmt(d) for d in dims)


def _pack_bytes(payload):
    return len(json.dumps(payload, separators=(",", ":")).encode("utf-8"))


class StreamStats:
    def __init__(self):
        self.frames = 0
        self.keys = 0
        self.deltas = 0
        self.dropped = 0
        self.resyncs = 0
        self.bytes_raw = 0
        self.bytes_wire = 0

    @property
    def ratio(self):
        if self.bytes_raw == 0:
            return 1.0
        return round(self.bytes_wire / self.bytes_raw, 3)

    def as_dict(self):
        return {
            "frames": self.frames,
            "keys": self.keys,
            "deltas": self.deltas,
            "dropped": self.dropped,
            "resyncs": self.resyncs,
            "bytes_raw": self.bytes_raw,
            "bytes_wire": self.bytes_wire,
            "ratio": self.ratio,
        }


class DotStreamEncoder:
    """Encodes multidimensional vector frames into time-bounded packets."""

    def __init__(self, key_interval=DEFAULT_KEY_INTERVAL, ttl_ms=DEFAULT_TTL_MS,
                 quantize=DEFAULT_QUANTIZE):
        self.key_interval = max(1, int(key_interval))
        self.ttl_ms = max(1, int(ttl_ms))
        self.quantize = max(1, int(quantize))
        self.state = {}
        self.frames_since_key = 0
        self.stats = StreamStats()
        self.request_key = False

    def configure(self, key_interval=None, ttl_ms=None, quantize=None):
        if key_interval is not None:
            self.key_interval = max(1, int(key_interval))
        if ttl_ms is not None:
            self.ttl_ms = max(1, int(ttl_ms))
        if quantize is not None:
            self.quantize = max(1, int(quantize))

    def encode(self, frame, now_ms):
        full = self._normalize(frame)
        raw = {obj: dict(props) for obj, props in full.items()}
        self.stats.frames += 1
        self.stats.bytes_raw += _pack_bytes(raw)

        self.frames_since_key += 1
        force_key = (self.request_key or not self.state
                     or self.frames_since_key >= self.key_interval)
        self.request_key = False

        if force_key:
            payload = full
            key = 1
            self.stats.keys += 1
            self.frames_since_key = 0
        else:
            payload = {}
            for obj, props in full.items():
                old = self.state.get(obj)
                if old is None:
                    payload[obj] = props
                    continue
                changed = {p: v for p, v in props.items() if old.get(p) != v}
                if changed:
                    payload[obj] = changed
            if not payload:
                self.state = raw
                return None
            key = 0
            self.stats.deltas += 1

        packet = {"t": int(now_ms), "ttl": self.ttl_ms, "k": key, "d": payload}
        self.stats.bytes_wire += _pack_bytes(packet)
        self.state = raw
        return packet

    def _normalize(self, frame):
        out = {}
        for obj, props in frame.items():
            norm = {}
            for prop, value in props.items():
                dims = _dims(value)
                if dims is not None and len(dims) > 1:
                    # round half up, matching Math.round in the JS port and
                    # the Kotlin engine (Python's round() is banker's, which
                    # produced different packets for .5 boundary values)
                    norm[prop] = [int(math.floor(d / self.quantize + 0.5))
                                  for d in dims]
                else:
                    norm[prop] = value
            out[str(obj)] = norm
        return out


class DotStreamDecoder:
    """Decodes packets, enforcing delivery timing; late packets are dropped."""

    def __init__(self, quantize=DEFAULT_QUANTIZE):
        self.quantize = max(1, int(quantize))
        self.state = {}
        self.stats = StreamStats()
        self.request_key = False

    def decode(self, packet, now_ms):
        if packet is None:
            return None
        if int(now_ms) > packet["t"] + packet["ttl"]:
            self.stats.dropped += 1
            self.request_key = True
            self.stats.resyncs += 1
            return None
        self.stats.frames += 1
        if packet["k"] == 1:
            self.state = {obj: self._restore(props) for obj, props in packet["d"].items()}
        else:
            for obj, props in packet["d"].items():
                self.state.setdefault(obj, {}).update(self._restore(props))
        return self.state

    def _restore(self, payload):
        out = {}
        for prop, value in payload.items():
            if isinstance(value, list):
                out[prop] = _join(d * self.quantize for d in value)
            else:
                out[prop] = value
        return out


class DotStream:
    """One streaming channel: encoder at the device, decoder at the receiver."""

    def __init__(self, key_interval=DEFAULT_KEY_INTERVAL, ttl_ms=DEFAULT_TTL_MS,
                 quantize=DEFAULT_QUANTIZE):
        self.encoder = DotStreamEncoder(key_interval, ttl_ms, quantize)
        self.decoder = DotStreamDecoder(quantize)

    def configure(self, key_interval=None, ttl_ms=None, quantize=None):
        self.encoder.configure(key_interval, ttl_ms, quantize)
        if quantize is not None:
            self.decoder.quantize = max(1, int(quantize))

    def send(self, frame, now_ms):
        packet = self.encoder.encode(frame, now_ms)
        self.decoder.request_key = self.decoder.request_key or self.encoder.request_key
        return packet

    def receive(self, packet, now_ms):
        state = self.decoder.decode(packet, now_ms)
        if self.decoder.request_key:
            self.encoder.request_key = True
            self.decoder.request_key = False
        self._adapt()
        return state

    def _adapt(self):
        enc = self.encoder.stats
        dec = self.decoder.stats
        if enc.frames >= 20 and dec.dropped / enc.frames > 0.1:
            self.encoder.key_interval = max(2, self.encoder.key_interval // 2)
            enc.frames = 0
            dec.dropped = 0

    def stats(self):
        return {"send": self.encoder.stats.as_dict(),
                "recv": self.decoder.stats.as_dict()}
