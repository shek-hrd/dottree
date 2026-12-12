# DotWire — Wire Protocol for DotTree
**Status:** Draft v0.1 (companion to SPEC.md)
**Reference implementation:** `wire.py` (loopback TCP), core resolver: `dottree.py`

---

## 1. Principle

The address is pure DotTree — dots only, per SPEC.md §2. The protocol adds the
minimum framing needed to carry an address over a connection:

```
REQUEST   = OP SP ADDRESS CRLF
RESPONSE  = OK SP JSON CRLF / ERR SP REASON CRLF / BYE CRLF
```

The framing lives **outside** the address. No address ever contains a slash,
space, `=`, `?`, or `&`.

## 2. Operations

| Op | Argument | Effect |
|---|---|---|
| `SCOPE` | absolute DotTree address | sets session scope; enables relative addressing for this connection |
| `READ` | address (wildcards allowed) | resolves and returns value / active state / child list / reserved extension payload |
| `WRITE` | address (value or state terminated; wildcards allowed in parent segments) | asserts state / sets value / triggers command |
| `BYE` | — | closes session |

## 3. Session scope

- Without `SCOPE`, only **absolute** addresses resolve.
- `SCOPE net.jones.home.ground.livingroom` sets the scope stack (node plus all
  ancestors). Relative addresses then resolve nearest-first, walking upward
  (SPEC.md §3.2). Absolute addresses still work at any time.
- Scope is per connection; a client reconnects or re-`SCOPE`s to change context.

## 4. Semantics recap (normative, from SPEC.md)

- Read address == write address. `READ …ceiling.on` → `"true"`;
  `WRITE …ceiling.on.false` → asserts `false`, de-asserts siblings.
- `WRITE` to a Choice itself asserts its default state.
- A value is ever only the final segment; dot-decimal numbers are one segment.
- Reserved extensions (`.meta`, `.schema`, `.status`, `.events`) are read-only.
- Wildcard `*` matches one segment; a write with a wildcard is a **group write**
  applied to every match; the response is a map of `address → result`.
- Failed resolution is an `ERR`, never a silent miss — a relative address can
  never resolve into a foreign subtree.

## 5. Example transcript

```
>> SCOPE net.jones.home.ground.livingroom
<< OK scope=net.jones.home.ground.livingroom
>> READ light.ceiling.on
<< OK "true"
>> WRITE light.ceiling.on.true
<< OK "true"
>> WRITE light.ceiling.brightness.80
<< OK 80
>> READ light.*.on
<< OK {"net.jones.home.ground.livingroom.light.ceiling.on": "true", "...lamp.on": "false"}
>> WRITE light.ceiling.meta
<< ERR reserved extension 'meta' is read-only
>> BYE
<< BYE
```

## 6. DotStream — real-time vector transport

Interactive I/O (the vector display, telemetry-like inputs) uses **DotStream**,
change-based multidimensional compression with timing semantics. A packet is one
line of JSON and can ride any DotWire channel or the HTTP `/stream` feed:

```
{"t": 1700000000123, "ttl": 120, "k": 0, "d": {"0": {"at": [17, 9]}}}
```

| Field | Meaning |
|---|---|
| `t` | sender timestamp, ms |
| `ttl` | delivery deadline: receiver must apply before `t + ttl` |
| `k` | 1 = keyframe (full snapshot), 0 = delta (changed properties only) |
| `d` | `{object_id: {property: value}}`; dot-tuple values travel as per-dimension arrays |

Rules:

- **Late is dropped.** If a receiver sees a packet past its deadline it discards
  it and requests a keyframe — stale geometry is never rendered.
- **Keyframe cadence.** Every `screen.vec.stream.key.interval` frames, on
  `screen.vec.stream.resync`, or after any drop, the next packet is a keyframe.
- **Nothing changed → nothing sent.** Delta compression is against the last
  *delivered* frame.
- **Loss adaptation.** Under sustained loss the encoder halves the key interval.
- **Configuration and statistics are addresses** under `screen.vec.stream.*`
  (`mode`, `fps`, `ttl`, `key.interval`, `quantize`, `resync`, `stats.*`).

The same packet format carries any multidimensional remote input/output — the
vector display is the first consumer, not a special case.

## 7. DNS binding (worldwide deployment path)

The reference resolver service is authoritative for its zone. For internet-wide
deployment the root-first address maps onto DNS by label reversal:

```
net.jones.home.ground.livingroom.light.ceiling
   → ceiling.light.livingroom.ground.home.jones.net
```

- Ownership, delegation, and caching reuse DNS.
- Static aspects (`.meta`, `.schema`) can be published as TXT records.
- Dynamic state and writes go to the zone's resolver service; the transport
  remains invisible inside addresses.

## 7. Errors

`ERR` reasons are DotTree errors verbatim: unresolvable address, empty segment,
value not last, write to container, unknown state, reserved extension read-only.
