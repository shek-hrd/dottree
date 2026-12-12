# DotTree

A worldwide dotted addressing architecture for everything discoverable, readable,
and controllable. One character — the dot. One tree rooted in public root labels.
Values are part of the address; reading and writing use the identical address.

```
net.jones.phone.screen.pixel.10.5.color.255.80.0            set one pixel
net.jones.phone.screen.pixel.*.*.color.0.0.0                clear the screen
net.jones.phone.screen.vec.obj.7.at.16.9                    move a vector object
net.jones.phone.cam.back.capture.photo                      take a photo (a state)
net.jones.phone.android.perms.app."com.instagram".cam.granted.true
net.jones.phone.telephony.signal.4                          set signal bars
net.jones.phone.haptic.vibrate                              fire the vibrator
```

## How it works

- **Three node kinds:** container (groups children), choice (mutually exclusive
  states — writing to a child asserts it and de-asserts siblings), leaf (holds a
  value, always the last segment).
- **Indices:** numbers mid-address are coordinates / frames / timestamps
  (`pixel.<x>.<y>`); a trailing numeric chain on a leaf is one verbatim value
  (`color.255.0.0`).
- **Quoted segments** allow opaque names with dots: `app."com.instagram"`.
- **Scopes:** relative addresses resolve nearest-first against the requester's
  scope and walk upward; they can never resolve into a foreign subtree.
- **Wildcards** ride the tree and make group writes the batch API.
- **Reserved extensions on every node:** `.meta`, `.schema`, `.status`,
  `.events`, `.acl` — everything is self-describing; no API docs needed.
- **No draw API, no command API:** a property write *is* the render instruction;
  a command is just a transient state. Device-driven and user-driven changes are
  indistinguishable in `.events`.
- **DotStream — real-time vector streaming:** the display list (and any remote
  input/output flow) is streamed with change-based multidimensional delta
  compression, keyframes, and drop-late timing: packets carry `t` + `ttl`, late
  packets are discarded and a keyframe is requested instead of rendering stale
  geometry. The stream config and its statistics are ordinary addresses under
  `screen.vec.stream.*`.

Full rules: [SPEC.md](SPEC.md) · wire protocol: [PROTOCOL.md](PROTOCOL.md)

## Quickstart

```bash
python3 dottree_all.py selftest   # end-to-end checks across all layers
python3 dottree_all.py demo       # light demo transcript
python3 dottree_all.py serve      # interactive showcase on http://127.0.0.1:8765
```

The single file `dottree_all.py` contains the whole system. The modular layout:

| File | Role |
|---|---|
| `dottree.py` | Resolver core: grammar, resolution, read/write semantics |
| `android.py` | Android device tree (pixel + vector screen, cam, audio, sensors, radio, power, permissions) + live device simulator |
| `wire.py` | DotWire line protocol over TCP: `SCOPE` / `READ` / `WRITE` / `BYE` |
| `server.py` | HTTP showcase backend: page + `/dot` + `/log` + `/stream` console feed |
| `stream.py` | DotStream: multidimensional vector delta compression, keyframes, TTL drops |
| `web/index.html` | Interactive page: pixel canvas, vector tools, camera, mic, permissions, stream stats, live console |
| `index.html` + `dottree.js` + `tests.js` | GitHub Pages live test site: browser-side JS port of the resolver and DotStream with the test suite and an address playground |
| `showcase.html` + `showcase.js` | Full interactive showcase, entirely client-side: simulated phone streaming through DotStream, pixel canvas, vector display, live console |
| `android-app/` | Android APK project binding the same addresses to real device APIs |

Open the showcase and click around — every click becomes a plain dotted address
write, and the phone's own simulator activity (including its DotStream frames)
appears in the same console.

## Live test site (GitHub Pages)

The repo root is published as a static site: it loads `dottree.js`, a 1:1
JavaScript port of the resolver core and DotStream codec, runs the 16-test
suite live in the visitor's browser, and offers an interactive playground
against an in-memory `net.jones.home` + `net.jones.phone` tree. The same
suite runs headless with `node tests.js`. `showcase.html` is the complete
device showcase (simulator + DotStream + console) running fully client-side.

## Android test app

`android-app/` is a valid Gradle project (AGP 8.5.2, Kotlin, no dependencies)
whose manifest requests the full permission set; the app maps the same relative
addresses onto real Android APIs (`AudioManager`, `CameraManager` torch,
`SensorManager`, `BatteryManager`, `TelephonyManager`, `Vibrator`, clipboard,
Wi-Fi/Bluetooth/NFC state) and renders the gateway's DotStream feed as a remote
display. Build: `cd android-app && ./gradlew assembleDebug`.

## Tests

```bash
python3 -m unittest test_dottree test_e2e test_stream   # 67 tests, all layers
node tests.js                                           # 16 browser-site tests
```

Loopback only: the showcase server binds `127.0.0.1` and never exposes anything
publicly.
