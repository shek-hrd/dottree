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
| `index.html` + `dottree.js` + `showcase.js` + `tests.js` | GitHub Pages one practical screen: browser-side JS port of the resolver and DotStream, live test suite, address playground, command terminal (addressable at `net.jones.phone.terminal.*`, mirrored onto the vector screen), simulated phone showcase, a shared background console (tap any console or terminal line to copy it), and a live APK test screen — a phone frame showing exactly what dot-tree.apk renders in its WebView (the same bundle in apk=1 mode) |
| `showcase.html` | Redirect stub to `index.html` (kept for old links) |
| `page_test.js` | Headless smoke test of the combined page: runs its real inline script against a fake DOM with real HTMLCollection semantics (DOM collections have no array methods — catches real-browser-only crashes) and drives every control, including pixel rendering and tap-to-copy |
| `apkg.py` | Independent APK runner toolkit, pure Python from scratch: AXML encoder, DEX writer, RSA/X.509/PKCS#7 crypto, v1 JAR signing, APK Signature Scheme v2 (PSS + PKCS#1 whole-file signature), zip assembly, verifier |
| `test_apkg.py` | 36 unit tests for the APK packer (AXML round trip, dex audit, crypto, PSS interop with openssl, signatures, tamper detection, stable signing key) |
| `dot-tree.apk` | The built deliverable: signed ~41 KB APK (v1 + v2 signatures, targetSdk 30) that runs the whole live system offline in a WebView |
| `tools/apksig-check/` | Validate `dot-tree.apk` with the official Android apksig verifier on a plain JDK |
| `tools/kotlin-check/` | Compile the app's embedded Kotlin engine with the real Kotlin compiler on a plain JVM: 42-check end-to-end harness plus a 143-scenario conformance file run identically through the Python, JS and Kotlin implementations (no Android SDK) |
| `android-app/` | Android APK project: embedded standalone Kotlin engine (no hub required) plus bindings to real device APIs |

Open the showcase and click around — every click becomes a plain dotted address
write, and the phone's own simulator activity (including its DotStream frames)
appears in the same console.

## Live test site (GitHub Pages)

The repo root is published as a static site: one practical screen combining
everything. It loads `dottree.js`, a 1:1 JavaScript port of the resolver core
and DotStream codec, runs the test suite live in the visitor's browser, offers
an interactive playground against an in-memory `net.jones.home` +
`net.jones.phone` tree, and shows the full device showcase (simulator +
DotStream + pixel canvas + vector display) — all sharing one console that logs
every web- and device-side operation in the background. The same suite runs
headless with `node tests.js`; the page itself is smoke-tested headless with
`node page_test.js` (33 checks driving the real inline script through a fake
DOM, including a regression check that the pixel grid is actually drawn on the
canvas and that tapping console/terminal lines copies them). The page also carries the full implementation checklist for the
independent APK runner.

## Independent APK runner (no Android SDK)

`apkg.py` builds, signs and verifies a complete installable APK with **zero
third-party tools and zero Android tooling** — pure Python standard library,
written from scratch (~1050 lines):

- binary `AndroidManifest.xml` (AXML: UTF-8 string pool, resource map with real
  AOSP attribute ids, namespace/element chunks)
- `classes.dex` written byte-by-byte, with hand-assembled Dalvik bytecode for a
  `MainActivity` WebView shell that loads the bundled site
- `assets/` containing the entire live system (`index.html`, `dottree.js`,
  `showcase.js`, `tests.js`, `wiki.html`) — the app runs the same showcase,
  console and test suite fully offline
- v1 JAR signing entirely from scratch: RSA-2048 keygen (Miller-Rabin),
  self-signed X.509, PKCS#7 detached signature — verified independently by
  `openssl smime -verify` ("Verification successful")
- APK Signature Scheme v2 from scratch: the APK Signing Block container,
  chunked content digests (1 MB chunks, 0xa5/0x5a framing per the spec) over
  entries + central directory + EOCD, RSASSA-PSS (0x0101) and PKCS#1
  (0x0103) signatures over the signed data, and the `X-Android-APK-Signed: 2`
  rollback attribute — `openssl dgst -verify` accepts both signatures

```bash
python3 apkg.py build dot-tree.apk   # build + self-verify (13 ok lines)
python3 apkg.py build dot-tree.apk --key dot-tree.keystore.json
                                     # stable signing identity: the key is
                                     # loaded from (or generated into) the
                                     # keystore file, so rebuilds are
                                     # upgrade-compatible
python3 apkg.py verify dot-tree.apk  # re-verify any APK
python3 apkg.py manifest dot-tree.apk # decode the binary manifest
adb install dot-tree.apk             # sideload; with the stable key, later
                                     # builds update in place (`adb install
                                     # -r`) instead of forcing an uninstall
```

Without `--key` every build gets a fresh identity (handy for tamper tests,
fatal for update installs — Android rejects a new build whose certificate
differs from the installed one). The committed `dot-tree.keystore.json` is
the dev/test identity: fine for sideloading and CI, **not** a Play release
key. The committed `dot-tree.apk` binary may lag the sources (the binary
refresh is its own push); the build command above regenerates it with the
same signing identity.

targetSdk 30 / minSdk 21: the v2 whole-file signature satisfies Android 11+'s
requirement, and v1 covers Android 6 and older.

**Verified with Google's own verifier.** `tools/apksig-check/` runs the APK
through apksig 8.5.2 — the official Android signature library, the same code
path the package installer uses — on a plain JDK:

```
verified = true   v1 scheme = true   v2 scheme = true   signer = CN=DotTree
```

Zero errors, across API 21 (Android 5) through 34 (Android 14); a
byte-flipped copy is rejected. The full remaining checklist (device install
test, hardware bindings, Play certification) lives on
the site's checklist panel and in the [wiki](wiki.html), section 17.

## Android test app

`android-app/` is a valid Gradle project (AGP 8.5.2, Kotlin, no dependencies)
whose manifest requests the full permission set. It runs **standalone**:
`DotTreeEngine.kt` embeds a Kotlin port of the resolver and device tree, a
simulator animates the vector display through a DotStream encoder, and the
app's log mirrors into `net.jones.phone.terminal.line.1-8` — leave the gateway
field empty and no hub is needed. With a gateway URL entered, the same app
relays to the hub. Real Android APIs (`AudioManager`, `CameraManager` torch,
`SensorManager`, `BatteryManager`, `TelephonyManager`, `Vibrator`, clipboard,
Wi-Fi/Bluetooth/NFC state) are bound to the same addresses via
`AndroidAddressSpace.kt`. Build: `cd android-app && ./gradlew assembleDebug`.
The engine itself is proven without any SDK:
`tools/kotlin-check` compiles it with the real Kotlin compiler on a plain JVM
and passes 42 end-to-end checks. For a build with no
SDK involved at all, use the SDK-free path above: `python3 apkg.py build
dot-tree.apk`.

## Tests

```bash
python3 -m unittest test_dottree test_e2e test_stream test_apkg  # 114 tests, all layers
node tests.js                                           # 19 browser-site tests
node page_test.js                                       # 33 combined-page smoke checks
python3 dottree_all.py selftest                         # single-file build checks
# tools/kotlin-check: 42-check plain-JVM harness for the embedded Kotlin engine,
# plus a 143-scenario cross-runtime conformance run (python = js = kotlin)
```

Loopback only: the showcase server binds `127.0.0.1` and never exposes anything
publicly.
