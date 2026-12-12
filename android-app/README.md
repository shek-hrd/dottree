# DotTree Android test app

A valid Android Gradle project that exercises the whole DotTree address space
against **real device APIs** and a DotTree gateway.

## What it does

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
- Addresses the app cannot serve locally (pixel grid, vec objects, stream
  config, permissions) are relayed to the gateway with the same addresses.
- `DotStream.kt` decodes the gateway's real-time vector feed and
  `VectorView` renders it as a remote display; packets past their TTL are
  dropped and a keyframe is requested.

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

On the machine running the showcase (`python3 dottree_all.py serve` or
`python3 server.py`), the app defaults its gateway to `http://10.0.2.2:8765`
(emulator loopback). For a physical phone, set the gateway field to your
machine's LAN IP, e.g. `http://192.168.1.20:8765` - `server.py` binds to
loopback only, so tunnel or adapt the bind address for LAN testing.

Requires JDK 17, Android SDK 34 (AGP 8.5.2, Kotlin 1.9.24). No third-party
dependencies.

## SDK-free alternative

For a build with **no Android SDK at all**, the repo root ships `apkg.py`, a
pure-Python APK packer written from scratch (AXML manifest encoder, DEX writer,
RSA/X.509/PKCS#7 signing, v1 + v2 whole-file signatures, verifier). It produces
`dot-tree.apk` — a signed WebView shell bundling the whole live system offline
in `assets/`, targeting SDK 30 with a full APK Signature Scheme v2 signature.
See the parent README and the wiki, section 17.
