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

## Result (apksig 8.5.2, Temurin 17)

```
verified        = true
v1 scheme       = true
v2 scheme       = true
signer          = CN=DotTree
```

Zero errors, zero warnings, across API 21 (Android 5) through 34 (Android 14).
A deliberately byte-flipped copy of the same APK is rejected with exit code 1.

This means the only thing left unproven about the "install test" checklist
item is the physical sideload itself — the package-format and signature checks
the device would run have already passed with Google's own implementation.
