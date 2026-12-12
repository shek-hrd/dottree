# DotTree native engine — plain-JVM check

The Android app's embedded engine (`DotTreeEngine.kt` + the `DotStreamEncoder`
half of `DotStream.kt`) has **no Android dependencies** — only `org.json`.
This tool compiles it with the **real Kotlin compiler** on a plain JVM,
against a minimal `org.json` stub, and drives it end-to-end. No Android SDK
is involved, so the engine is proven long before it reaches a device.

## What `EngineCheck.kt` covers (42 checks)

- address grammar: labels, indices, numeric values, quoted segments, `..` and
  empty-segment rejection, unknown-address errors
- choice semantics: `screen.on.true` switches, state reads as booleans,
  defaults, reserved extensions are read-only, values must terminate at leaves
- reserved extensions: `.meta .schema .status .events .acl`
- wildcards (`radio.*.on`) and relative scope resolution
- the full device tree: pixel grid by index, vec objects, stream config
- terminal slots: `engine.term()` shift, parity with the web terminal
- a complete `DeviceSimulator -> DotStreamEncoder -> DotStreamDecoder` run:
  JSON round trip on the wire, keyframes + deltas, one deliberately
  late-delivered packet that is dropped and triggers a resync keyframe,
  quantized colors, terminal text objects streamed as `vec.obj.8..15`,
  stream stats written back into the tree (`frames`, `deltas`, `dropped`,
  `resyncs`, `ratio`), and direct (non-stream) animation in `mode = off`
- the `DotTreeEngine` facade: `read` / `write` with value quoting

The harness is deterministic: the simulator's self-inflicted late delivery is
injectable (`lateChance = 0.0`) and the check delivers exactly one packet late.

## Run

```bash
# 1. a JDK (17+)
# 2. Kotlin compiler: kotlin-compiler-*.zip from
#    https://github.com/JetBrains/kotlin/releases
APP=android-app/app/src/main/java/net/jones/dottree
kotlinc $APP/DotTreeEngine.kt $APP/DotStream.kt \
        tools/kotlin-check/OrgJsonStub.kt tools/kotlin-check/EngineCheck.kt \
        -include-runtime -d engine-check.jar
java -jar engine-check.jar
```

Expected output: `ALL PASS` (42 `ok` lines). Verified with
kotlinc 2.1.20 on Temurin JDK 17.

`MainActivity.kt` itself is not part of this harness — it binds real Android
UI classes and compiles only via Gradle/Android Studio on a machine with the
SDK. `OrgJsonStub.kt` is a check-only substitute for Android's `org.json` and
is not part of the app build.
