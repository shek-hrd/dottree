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


class TestPss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = apkg.gen_rsa()
        cls.pub = {"n": cls.key["n"], "e": cls.key["e"]}

    def test_round_trip(self):
        digest = apkg.sha256(b"pss payload")
        sig = apkg.pss_sign(self.key, digest)
        self.assertEqual(len(sig), 256)
        self.assertTrue(apkg.pss_verify(self.pub, sig, digest))
        self.assertFalse(apkg.pss_verify(self.pub, sig, apkg.sha256(b"x")))

    def test_salt_is_random(self):
        digest = apkg.sha256(b"pss payload")
        self.assertNotEqual(apkg.pss_sign(self.key, digest),
                            apkg.pss_sign(self.key, digest))

    def test_modulus_full_width(self):
        self.assertEqual(self.key["n"].bit_length(), 2048)

    @unittest.skipUnless(HAVE_OPENSSL, "openssl not available")
    def test_openssl_interop(self):
        key_der = apkg.der(0x30,
                           apkg.der_int(0) + apkg.der_int(self.key["n"]) +
                           apkg.der_int(self.key["e"]) +
                           apkg.der_int(self.key["d"]) +
                           apkg.der_int(self.key["p"]) +
                           apkg.der_int(self.key["q"]) +
                           apkg.der_int(self.key["d"] % (self.key["p"] - 1)) +
                           apkg.der_int(self.key["d"] % (self.key["q"] - 1)) +
                           apkg.der_int(pow(self.key["q"], -1, self.key["p"])))
        spki = apkg.build_spki(self.key)
        content = b"openssl pss interop content"
        digest = apkg.sha256(content)
        mine = apkg.pss_sign(self.key, digest)
        with tempfile.TemporaryDirectory() as d:
            kpath, spath, cpath, mpath, opath = (
                os.path.join(d, n) for n in
                ("key.der", "spki.der", "content.bin", "mine.sig",
                 "ossl.sig"))
            for path, blob in ((kpath, key_der), (spath, spki),
                               (cpath, content), (mpath, mine)):
                with open(path, "wb") as fh:
                    fh.write(blob)
            pem = subprocess.run(
                ["openssl", "pkey", "-inform", "DER", "-in", kpath],
                capture_output=True)
            self.assertEqual(pem.returncode, 0, pem.stderr)
            with open(os.path.join(d, "key.pem"), "wb") as fh:
                fh.write(pem.stdout)
            pub = subprocess.run(
                ["openssl", "pkey", "-pubin", "-inform", "DER", "-in",
                 spath, "-out", os.path.join(d, "pub.pem")],
                capture_output=True)
            self.assertEqual(pub.returncode, 0, pub.stderr)
            theirs = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign",
                 os.path.join(d, "key.pem"), "-sigopt",
                 "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32",
                 "-sigopt", "rsa_mgf1_md:sha256", "-out", opath, cpath],
                capture_output=True)
            self.assertEqual(theirs.returncode, 0, theirs.stderr)
            check = subprocess.run(
                ["openssl", "dgst", "-sha256", "-verify",
                 os.path.join(d, "pub.pem"), "-sigopt",
                 "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32",
                 "-sigopt", "rsa_mgf1_md:sha256", "-signature", mpath,
                 cpath], capture_output=True)
            self.assertEqual(check.returncode, 0, check.stderr)
            with open(opath, "rb") as fh:
                self.assertTrue(apkg.pss_verify(self.pub, fh.read(), digest),
                                "openssl PSS signature rejected by apkg")


class TestV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.apk = os.path.join(cls.dir, "v2.apk")
        apkg.build_apk(cls.apk, base=os.path.dirname(
            os.path.abspath(__file__)))
        with open(cls.apk, "rb") as fh:
            cls.raw = fh.read()
        cls.v2_value = apkg._read_v2_value(cls.raw)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir)

    def test_chunked_digest_framing(self):
        chunk = b"x" * 5
        expected = apkg.sha256(
            b"\x5a" + struct.pack("<I", 1) +
            apkg.sha256(b"\xa5" + struct.pack("<I", 5) + chunk))
        self.assertEqual(apkg.chunked_digest([chunk, b""]), expected)
        data = b"y" * (apkg.CHUNK_SIZE + 1)
        expected = apkg.sha256(
            b"\x5a" + struct.pack("<I", 2) +
            apkg.sha256(b"\xa5" + struct.pack("<I", apkg.CHUNK_SIZE) +
                        data[:apkg.CHUNK_SIZE]) +
            apkg.sha256(b"\xa5" + struct.pack("<I", 1) + data[-1:]))
        self.assertEqual(apkg.chunked_digest([data]), expected)

    def test_signing_block_layout(self):
        eocd_pos = self.raw.rfind(b"PK\x05\x06")
        cd_off = struct.unpack_from("<I", self.raw, eocd_pos + 16)[0]
        size = struct.unpack_from("<Q", self.raw, cd_off - 24)[0]
        block_start = cd_off - 8 - size
        self.assertEqual(struct.unpack_from("<Q", self.raw, block_start)[0],
                         size)
        self.assertEqual(self.raw[cd_off - 16:cd_off], apkg.V2_MAGIC)
        pair_len = struct.unpack_from("<Q", self.raw, block_start + 8)[0]
        pair_id = struct.unpack_from("<I", self.raw, block_start + 16)[0]
        self.assertEqual(pair_id, apkg.V2_BLOCK_ID)
        self.assertEqual(pair_len, 4 + len(self.v2_value))
        self.assertEqual(size, pair_len + 8 + 8 + 16)
        self.assertEqual(block_start + 8 + size, cd_off)

    def test_verify_v2_passes(self):
        ok, report = apkg.verify_v2(self.raw, self.apk)
        self.assertTrue(ok, report)

    def test_zip_still_reads_after_block_insertion(self):
        with zipfile.ZipFile(self.apk) as zf:
            self.assertIsNone(zf.testzip())
            self.assertTrue(zf.read("assets/index.html"))

    def test_tamper_contents_detected(self):
        eocd_pos = self.raw.rfind(b"PK\x05\x06")
        cd_off = struct.unpack_from("<I", self.raw, eocd_pos + 16)[0]
        idx = cd_off // 2
        tampered = self.raw[:idx] + bytes([self.raw[idx] ^ 0x01]) + \
            self.raw[idx + 1:]
        ok, report = apkg.verify_v2(tampered, self.apk)
        self.assertFalse(ok, report)
        digest_checks = [good for name, good, _ in report
                         if "chunked digest" in name]
        self.assertEqual(digest_checks, [False])

    def test_tamper_central_directory_detected(self):
        eocd_pos = self.raw.rfind(b"PK\x05\x06")
        cd_off = struct.unpack_from("<I", self.raw, eocd_pos + 16)[0]
        idx = cd_off + (eocd_pos - cd_off) // 2
        tampered = self.raw[:idx] + bytes([self.raw[idx] ^ 0x01]) + \
            self.raw[idx + 1:]
        ok, report = apkg.verify_v2(tampered, self.apk)
        self.assertFalse(ok, report)

    def test_tamper_signed_data_detected(self):
        eocd_pos = self.raw.rfind(b"PK\x05\x06")
        cd_off = struct.unpack_from("<I", self.raw, eocd_pos + 16)[0]
        size = struct.unpack_from("<Q", self.raw, cd_off - 24)[0]
        block_start = cd_off - 8 - size
        idx = block_start + size - 40          # inside the signature bytes
        tampered = self.raw[:idx] + bytes([self.raw[idx] ^ 0x01]) + \
            self.raw[idx + 1:]
        ok, report = apkg.verify_v2(tampered, self.apk)
        self.assertFalse(ok, report)
        sig_checks = [good for name, good, _ in report
                      if "signatures over signed data" in name]
        self.assertEqual(sig_checks, [False])

    def test_rollback_attribute_in_sf(self):
        with zipfile.ZipFile(self.apk) as zf:
            sf = zf.read("META-INF/CERT.SF")
        self.assertIn(b"X-Android-APK-Signed: 2", sf)

    def test_manifest_target_sdk_30(self):
        with zipfile.ZipFile(self.apk) as zf:
            tree = apkg.decode_axml(zf.read("AndroidManifest.xml"))
        sdk = [child for child in tree.children if child.tag == "uses-sdk"][0]
        attrs = {n.split("|")[0]: v for _ns, n, _k, v in sdk.attrs}
        self.assertEqual(attrs["targetSdkVersion"], 30)
        self.assertEqual(attrs["minSdkVersion"], 21)

    def test_algorithms_both_present(self):
        signed_data, digests, signatures, pubkey, cert = \
            apkg._v2_cert_chain(self.v2_value)
        algs = []
        p = 0
        while p < len(signatures):
            item, p = apkg._lp_read(signatures, p)
            algs.append(struct.unpack_from("<I", item, 0)[0])
        self.assertEqual(algs, [apkg.ALG_RSA_PSS_SHA256,
                                apkg.ALG_RSA_PKCS1_SHA256])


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


class TestStableKey(unittest.TestCase):
    """A persisted signing key makes rebuilds upgrade-compatible: Android
    only accepts `adb install -r` when the certificate matches the installed
    build."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.keystore = os.path.join(self.dir, "dot-tree.keystore.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_key_round_trip(self):
        apkg.save_key(self.keystore, apkg.gen_rsa(), serial=0x2A)
        key, serial = apkg.load_key(self.keystore)
        self.assertEqual(serial, 0x2A)
        digest = apkg.sha256(b"payload")
        sig = apkg.rsa_sign(key, digest)
        self.assertTrue(apkg.rsa_verify(key, sig, digest))

    def test_load_or_create_is_stable(self):
        first, _ = apkg.load_or_create_key(self.keystore)
        second, _ = apkg.load_or_create_key(self.keystore)
        self.assertEqual(first["n"], second["n"])
        self.assertEqual(first["d"], second["d"])

    def test_rebuild_with_same_key_reuses_certificate(self):
        base = os.path.dirname(os.path.abspath(__file__))
        apk1 = os.path.join(self.dir, "one.apk")
        apk2 = os.path.join(self.dir, "two.apk")
        apkg.build_apk(apk1, base=base, key_path=self.keystore)
        apkg.build_apk(apk2, base=base, key_path=self.keystore)
        for apk in (apk1, apk2):
            ok, report = apkg.verify_apk(apk)
            self.assertTrue(ok, report)
        with zipfile.ZipFile(apk1) as z1, zipfile.ZipFile(apk2) as z2:
            cert1 = z1.read("META-INF/CERT.RSA")
            cert2 = z2.read("META-INF/CERT.RSA")
        self.assertEqual(cert1, cert2, "stable key must reproduce the certificate")


if __name__ == "__main__":
    unittest.main()
