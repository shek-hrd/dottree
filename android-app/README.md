# DotTree Android test app

A valid Android Gradle project that exercises the whole DotTree address space
against **real device APIs** — and runs **standalone** with no gateway at all.

## What it does

- **Standalone by default** — leave the gateway field empty and the embedded
  engine takes over:
  - `DotTreeEngine.kt` is a 1:1 Kotlin port of the resolver: the dotted
    grammar with quoted segments, exclusive choice states, wildcards, relative
    scopes and the five reserved extensions (`.meta .schema .status .events
    .acl`), plus the full device tree (pixel grid, vec objects, terminal line
    slots, per-app permissions).
  - A device simulator animates the vector display through a DotStream
    **encoder** (keyframes, deltas, TTL) and feeds mic level, accelerometer,
    gyro, lux, telephony signal and battery drain into the tree.
  - READ/WRITE results mirror into `net.jones.phone.terminal.line.1-8`, so the
    app's own log streams onto the vector screen as text objects — the same
    parity as the web terminal.
  - `VectorView` renders the locally encoded stream on a 32x18 canvas; late
    packets are dropped and a keyframe is requested.
- Requests every dangerous permission the address space covers at launch
  (camera, microphone, location, phone state, notifications, Bluetooth,
  activity recognition, body sensors) and logs each grant/denial.
- `AndroidAddressSpace.kt` binds dotted addresses to real Android APIs, e.g.
  - `audio.speaker.volume` -> `AudioManager`
  - `cam.back.torch.true` -> `CameraManager.setTorchMode`
  - `sensor.accel.reading` -> `SensorManager` (live values)
  - `power.battery.level` -> `BatteryManager`
  - `radio.wifi.on` / `radio.bt.on` -> `WifiManager` / `BluetoothAdapter`
  - `telephony.state` -> `TelephonyManager`
  - `haptic.vibrate` -> `Vibrator`
  - `clipboard.text` -> `ClipboardManager`
- Device reads/writes win when the API is available; everything else is
  answered by the engine (standalone) or relayed to the gateway (relay mode).
- `DotStream.kt` decodes the real-time vector feed (local encoder or gateway)
  and `VectorView` renders it as a remote display; packets past their TTL are
  dropped and a keyframe is requested.
- Typing a gateway URL switches the same app to hub relay mode with unchanged
  behavior from earlier revisions.

## Build

```bash
cd android-app
gradle wrapper            # once, or open in Android Studio
./gradlew assembleDebug   # -> app/build/outputs/apk/debug/app-debug.apk
```

Install and run:

```bash
adb install app/build/outputs/apk/debug/app-debug.apk
```

Standalone needs nothing else. To relay to the machine running the showcase
(`python3 dottree_all.py serve` or `python3 server.py`), set the gateway field
to `http://10.0.2.2:8765` on the emulator, or your machine's LAN IP on a
physical phone, e.g. `http://192.168.1.20:8765` - `server.py` binds to
loopback only, so tunnel or adapt the bind address for LAN testing.

## Engine proof without the SDK

The embedded engine has no Android dependencies. `tools/kotlin-check`
compiles `DotTreeEngine.kt` + `DotStream.kt` with the real Kotlin compiler on
a plain JVM (minimal `org.json` stub) and runs a 42-check end-to-end harness:
grammar, choice semantics, terminal slots, and a full simulator -> encoder ->
decoder run with drop-late delivery, resync and stream stats. Last result:
`ALL PASS` (kotlinc 2.1.20, Temurin JDK 17).

Requires JDK 17, Android SDK 34 (AGP 8.5.2, Kotlin 1.9.24). No third-party
dependencies.

## SDK-free alternative

For a build with **no Android SDK at all**, the repo root ships `apkg.py`, a
pure-Python APK packer written from scratch (AXML manifest encoder, DEX writer,
RSA/X.509/PKCS#7 signing, v1 + v2 whole-file signatures, verifier). It produces
`dot-tree.apk` — a signed WebView shell bundling the whole live system offline
in `assets/`, targeting SDK 30 with a full APK Signature Scheme v2 signature.
Since 0.5, `apkg.py build dot-tree.apk --key dot-tree.keystore.json` signs
with the stable dev identity so consecutive builds install as updates
(`adb install -r`) instead of forcing an uninstall; Gradle debug builds from
this directory use Android's default debug keystore and remain a separate
identity. See the parent README and the wiki, section 17.
