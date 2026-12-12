"""Tests for apkg.py -- the pure-Python, from-scratch APK packer."""

import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile

import apkg

HAVE_OPENSSL = shutil.which("openssl") is not None


class TestAxml(unittest.TestCase):
    def test_round_trip(self):
        axml = apkg.AxmlBuilder(apkg.manifest_tree()).encode()
        tree = apkg.decode_axml(axml)
        self.assertEqual(tree.tag, "manifest")
        pkg = [v for ns, n, k, v in tree.attrs if n.split("|")[0] == "package"]
        self.assertEqual(pkg, ["net.jones.dottree"])

    def test_attr_resource_ids(self):
        axml = apkg.AxmlBuilder(apkg.manifest_tree()).encode()
        tree = apkg.decode_axml(axml)
        ids = {}
        for ns, n, k, v in tree.attrs:
            if "|" in n:
                name, rid = n.split("|")
                ids[name] = rid
        self.assertEqual(ids["versionCode"], "0x0101021b")
        self.assertEqual(ids["versionName"], "0x0101021c")
        uses_sdk = tree.children[0]
        for ns, n, k, v in uses_sdk.attrs:
            name, rid = n.split("|")
            self.assertEqual(rid, "0x0101020c" if name == "minSdkVersion"
                             else "0x01010270")
        app = tree.children[1]
        activity = app.children[0]
        names = {n.split("|")[0]: (v, n.split("|")[1])
                 for ns, n, k, v in activity.attrs}
        self.assertEqual(names["exported"][1], "0x01010010")

    def test_walk_is_contiguous(self):
        axml = apkg.AxmlBuilder(apkg.manifest_tree()).encode()
        total = struct.unpack_from("<I", axml, 4)[0]
        self.assertEqual(total, len(axml))
        pos = 8
        while pos < total:
            _, hsize, csize = struct.unpack_from("<HHI", axml, pos)
            self.assertGreaterEqual(csize, hsize)
            pos += csize
        self.assertEqual(pos, total)

    def test_string_pool_utf8(self):
        axml = apkg.AxmlBuilder(apkg.manifest_tree()).encode()
        pool = apkg._decode_pool(axml[8:8 + struct.unpack_from(
            "<I", axml, 12)[0]])
        self.assertIn("android.intent.action.MAIN", pool)
        self.assertIn("net.jones.dottree.MainActivity", pool)


class TestDex(unittest.TestCase):
    def setUp(self):
        self.dex = apkg.Dex().emit()

    def test_header(self):
        self.assertEqual(self.dex[:8], b"dex\n035\x00")
        size = struct.unpack_from("<I", self.dex, 0x20)[0]
        self.assertEqual(size, len(self.dex))
        import hashlib
        import zlib
        self.assertEqual(struct.unpack_from("<I", self.dex, 0x08)[0],
                         zlib.adler32(self.dex[0x0C:]) & 0xFFFFFFFF)
        self.assertEqual(hashlib.sha1(self.dex[0x20:]).digest(),
                         self.dex[0x0C:0x20])

    def test_audit(self):
        apkg._audit_dex(self.dex)

    def test_strings_sorted(self):
        n = struct.unpack_from("<I", self.dex, 0x38)[0]
        offs = struct.unpack_from("<%dI" % n, self.dex,
                                  struct.unpack_from("<I", self.dex, 0x3C)[0])
        strings = []
        for off in offs:
            v, p = apkg._dex_uleb(self.dex, off)
            _n8, p2 = apkg._dex_uleb(self.dex, p)
            strings.append(self.dex[p2:p2 + v].decode("utf-8"))
        self.assertEqual(strings, sorted(strings))
        self.assertIn(apkg.URL, strings)

    def test_bytecode_shape(self):
        apkg._audit_dex(self.dex)
        class_def_off = struct.unpack_from("<I", self.dex, 0x64)[0]
        class_data_off = struct.unpack_from("<I", self.dex,
                                            class_def_off + 24)[0]
        invoke_ops = (apkg.OP_INVOKE_VIRTUAL, apkg.OP_INVOKE_SUPER,
                      apkg.OP_INVOKE_DIRECT)

        def read_item(pos):
            code_off, pos = apkg._dex_uleb_pos(self.dex, pos)
            size = struct.unpack_from("<I", self.dex, code_off + 12)[0]
            units = struct.unpack_from("<%dH" % size, self.dex, code_off + 16)
            return units, pos

        p = class_data_off
        for _ in range(6):
            _, p = apkg._dex_uleb_pos(self.dex, p)
        init_units, p = read_item(p)
        for _ in range(2):
            _, p = apkg._dex_uleb_pos(self.dex, p)
        create_units, p = read_item(p)

        init_inv = [u for u in init_units if (u & 0xFF) in invoke_ops]
        self.assertEqual(len(init_inv), 1)
        self.assertEqual(init_units[-1], apkg.OP_RETURN_VOID)
        self.assertIn(apkg.OP_INVOKE_DIRECT, [u & 0xFF for u in init_units])

        create_inv = [u for u in create_units if (u & 0xFF) in invoke_ops]
        self.assertEqual(len(create_inv), 6)
        self.assertEqual(create_units[-1], apkg.OP_RETURN_VOID)
        self.assertIn((create_inv[0] & 0xFF), invoke_ops)
        self.assertIn(apkg.OP_CONST_STRING,
                      [u & 0xFF for u in create_units])


class TestCrypto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = apkg.gen_rsa()

    def test_sign_verify_round_trip(self):
        digest = apkg.sha256(b"DotTree")
        sig = apkg.rsa_sign(self.key, digest)
        pub = {"n": self.key["n"], "e": self.key["e"]}
        self.assertTrue(apkg.rsa_verify(pub, sig, digest))
        self.assertFalse(apkg.rsa_verify(pub, sig, apkg.sha256(b"other")))

    def test_prime_check(self):
        self.assertTrue(apkg.is_probable_prime(2 ** 127 - 1))
        self.assertFalse(apkg.is_probable_prime(2 ** 127 - 3))

    def test_certificate_parses_back(self):
        cert = apkg.build_certificate(self.key)
        self.assertEqual(cert[0], 0x30)
        pub = apkg._pubkey_from_cert(cert)
        self.assertEqual(pub["n"], self.key["n"])
        self.assertEqual(pub["e"], 65537)

    def test_pkcs7_round_trip(self):
        cert = apkg.build_certificate(self.key)
        content = b"signed content"
        rsa = apkg.build_pkcs7(self.key, cert, 0x2A, content)
        back = apkg._cert_from_pkcs7(rsa)
        self.assertEqual(back, cert)
        sig = apkg._pkcs7_signature(rsa)
        pub = apkg._pubkey_from_cert(back)
        self.assertTrue(apkg.rsa_verify(pub, sig, apkg.sha256(content)))

    @unittest.skipUnless(HAVE_OPENSSL, "openssl not available")
    def test_openssl_parses_certificate(self):
        cert = apkg.build_certificate(self.key)
        with tempfile.NamedTemporaryFile(suffix=".der", delete=False) as fh:
            fh.write(cert)
            path = fh.name
        try:
            out = subprocess.run(
                ["openssl", "x509", "-inform", "DER", "-in", path, "-noout",
                 "-subject", "-serial"],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("CN=DotTree", out.stdout)
            self.assertIn("serial=2A", out.stdout)
        finally:
            os.unlink(path)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl not available")
    def test_openssl_verifies_pkcs7(self):
        key = self.key
        cert = apkg.build_certificate(key)
        content = b"manifest bytes to sign"
        rsa = apkg.build_pkcs7(key, cert, 0x2A, content)
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(rsa)
            rsa_path = fh.name
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(content)
            content_path = fh.name
        try:
            out = subprocess.run(
                ["openssl", "smime", "-verify", "-inform", "DER",
                 "-in", rsa_path, "-content", content_path,
                 "-purpose", "any", "-noverify", "-out", os.devnull],
                capture_output=True, text=True, timeout=30)
            self.assertIn("Verification successful", out.stderr or out.stdout)
        finally:
            os.unlink(rsa_path)
            os.unlink(content_path)


class TestV1Signature(unittest.TestCase):
    def test_chunks_cover_manifest(self):
        entries = [("a.txt", b"one"), ("b.txt", b"two")]
        manifest, sf, _ = apkg.build_v1(entries)
        chunks = apkg._split_chunks(manifest)
        self.assertEqual(len(chunks), 1 + len(entries))
        self.assertEqual(b"".join(chunks), manifest)

    def test_tampered_entry_detected(self):
        entries = [("a.txt", b"one")]
        manifest, sf, _ = apkg.build_v1(entries)
        tampered, _, _ = apkg.build_v1([("a.txt", b"ONE")])
        self.assertNotEqual(manifest, tampered)


class TestApk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.apk = os.path.join(cls.dir, "test.apk")
        apkg.build_apk(cls.apk, base=os.path.dirname(
            os.path.abspath(__file__)))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir)

    def test_verify_passes(self):
        ok, report = apkg.verify_apk(self.apk)
        self.assertTrue(ok, report)

    def test_zip_contents(self):
        with zipfile.ZipFile(self.apk) as zf:
            names = zf.namelist()
            self.assertIn("AndroidManifest.xml", names)
            self.assertIn("classes.dex", names)
            for asset in apkg.ASSETS:
                self.assertIn("assets/" + asset, names)
            self.assertIn("META-INF/MANIFEST.MF", names)
            self.assertIn("META-INF/CERT.SF", names)
            self.assertIn("META-INF/CERT.RSA", names)

    def test_tamper_detected(self):
        tampered = os.path.join(self.dir, "tampered.apk")
        with zipfile.ZipFile(self.apk) as zin, \
                zipfile.ZipFile(tampered, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "assets/index.html":
                    data = data + b"<!-- tampered -->"
                zout.writestr(item, data)
        ok, report = apkg.verify_apk(tampered)
        self.assertFalse(ok)
        digests_ok = [good for name, good, _ in report
                      if "MANIFEST" in name]
        self.assertEqual(digests_ok, [False])


if __name__ == "__main__":
    unittest.main()
