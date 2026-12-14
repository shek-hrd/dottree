# Independent verification with the official Android verifier

This directory validates `dot-tree.apk` against **apksig** — Google's official
APK signature verification library, the same code path Android's package
installer uses — on a plain JDK. No Android SDK needed, just a JDK 11+.

## Run

```bash
# one-time: fetch the verifier (any recent version works)
python3 -c "import urllib.request; open('apksig.jar','wb').write(urllib.request.urlopen('https://dl.google.com/dl/android/maven2/com/android/tools/build/apksig/8.5.2/apksig-8.5.2.jar').read())"

javac -cp apksig.jar Verify.java PssProvider.java
java -cp .:apksig.jar Verify ../../dot-tree.apk        # API 21..34
```

`PssProvider` exists only because apksig names v2 algorithm 0x0101 by its
Android (Conscrypt) JCA name `SHA256withRSA/PSS`; the provider aliases that
name onto the JDK's standard `RSASSA-PSS`.

## Result (apksig 8.5.2, OpenJDK 21)

Re-verified after every rebuild of `dot-tree.apk`. Since 0.5 the build signs
with the stable dev identity (`dot-tree.keystore.json` via
`apkg.py build --key`), so consecutive artifacts share one certificate and
install as updates. Latest run (versionCode 5, 0.5):

```
platform range  = API 21 .. 34
verified        = true
v1 scheme       = true
v2 scheme       = true
v3 scheme       = false
signer          = CN=DotTree
sig alg         = SHA256withRSA
```

Zero errors, across API 21 (Android 5) through 34 (Android 14). A
deliberately byte-flipped copy of the same APK is rejected with exit code 1
(verified = false).

Note on the 0.5 fix pass: the resolver walk fix and the DotStream
non-finite guard were applied to all three engines. The Python reference and
the JS port were re-run through the 143-scenario conformance file after the
fix (byte-identical). The Kotlin engine got the identical patch but the
plain-JVM harness (42 checks + the Kotlin leg of the conformance run) must be
re-compiled and re-run wherever a Kotlin compiler is available
(`tools/kotlin-check/README.md`).

This means the only thing left unproven about the "install test" checklist
item is the physical sideload itself — the package-format and signature checks
the device would run have already passed with Google's own implementation.
