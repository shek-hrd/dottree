#!/usr/bin/env python3
"""
apkg.py -- fully independent, pure-Python Android APK packer (no Android SDK).

Everything is written from scratch on the Python standard library only:

  * AXML      binary AndroidManifest.xml encoder + decoder (ResXMLTree,
              UTF-8 string pool, resource map with framework attr ids)
  * DEX       a Dalvik bytecode writer producing classes.dex for a minimal
              launcher activity (WebView shell around the bundled engine)
  * CRYPTO    RSA-2048 key generation (Miller-Rabin), PKCS#1 v1.5 signing,
              RSASSA-PSS signing (EMSA-PSS + MGF1), a DER encoder, a
              self-signed X.509 certificate and a PKCS#7 detached
              SignedData -- the v1 (JAR) signature scheme
  * V2        APK Signature Scheme v2: the whole-file signature. Chunked
              content digests (1 MB chunks, 0xa5/0x5a framing), the APK
              Signing Block container, PSS + PKCS#1 signatures over the
              signed data, and full independent verification
  * PACK      zip assembly + META-INF/MANIFEST.MF + CERT.SF + CERT.RSA

The resulting APK carries no external server dependency: assets/ holds this
repository's whole live system (index.html + dottree.js + showcase.js +
tests.js + wiki.html), so installing and opening the app runs the entire
DotTree device simulation on the phone itself, fully offline.

Commands:
    python3 apkg.py build [out.apk]     assemble and v1+v2-sign the APK
    python3 apkg.py build dot-tree.apk --key dot-tree.keystore.json
                                        sign with a stable identity so
                                        rebuilds install as updates
    python3 apkg.py verify <apk>        full structural + signature audit
    python3 apkg.py manifest [apk]      print the decoded binary manifest
"""

import hashlib
import os
import struct
import sys
import zlib

# ======================================================================
# 1. shared helpers
# ======================================================================


def uleb(value):
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def align(data, boundary):
    pad = (-len(data)) % boundary
    return data + b"\x00" * pad


def b64(data):
    import base64
    return base64.b64encode(data).decode()


def sha256(data):
    return hashlib.sha256(data).digest()


def _der_read(data, pos):
    tag = data[pos]
    length, start = _der_len(data, pos + 1)
    return data[start:start + length], start + length


def _der_full(data, pos):
    length, start = _der_len(data, pos + 1)
    return data[pos:start + length], start + length


def _der_len(data, pos):
    length = data[pos]
    if length < 0x80:
        return length, pos + 1
    n = length & 0x7F
    return int.from_bytes(data[pos + 1: pos + 1 + n], "big"), pos + 1 + n


# ======================================================================
# 2. AXML -- binary AndroidManifest.xml
# ======================================================================

RES_STRING_POOL_TYPE = 0x0001
RES_XML_RESOURCE_MAP_TYPE = 0x0180
RES_XML_START_NAMESPACE_TYPE = 0x0100
RES_XML_END_NAMESPACE_TYPE = 0x0101
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_TYPE = 0x0003

UTF8_FLAG = 0x100
ANDROID_NS = "http://schemas.android.com/apk/res/android"

# framework attribute resource ids, verified against AOSP
# (android-9.0.0_r1 core/res/res/values/public.xml). The manifest "package"
# attribute is intentionally absent from the map: PackageParser reads it by
# name with a null namespace (getAttributeValue(null, "package")).
ATTR_IDS = {
    "label": 0x01010001,
    "name": 0x01010003,
    "exported": 0x01010010,
    "minSdkVersion": 0x0101020C,
    "versionCode": 0x0101021B,
    "versionName": 0x0101021C,
    "targetSdkVersion": 0x01010270,
}

TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_BOOLEAN = 0x12


class El:
    def __init__(self, tag, attrs=(), children=()):
        self.tag = tag
        self.attrs = list(attrs)          # (ns, name, kind, value)
        self.children = list(children)


def manifest_tree():
    return El("manifest", [
        (None, "package", "str", "net.jones.dottree"),
        (ANDROID_NS, "versionCode", "int", 5),
        (ANDROID_NS, "versionName", "str", "0.5"),
    ], [
        El("uses-sdk", [
            (ANDROID_NS, "minSdkVersion", "int", 21),
            (ANDROID_NS, "targetSdkVersion", "int", 30),
        ]),
        El("application", [
            (ANDROID_NS, "label", "str", "DotTree"),
        ], [
            El("activity", [
                (ANDROID_NS, "name", "str", "net.jones.dottree.MainActivity"),
                (ANDROID_NS, "exported", "bool", True),
            ], [
                El("intent-filter", [], [
                    El("action", [(ANDROID_NS, "name", "str",
                                   "android.intent.action.MAIN")]),
                    El("category", [(ANDROID_NS, "name", "str",
                                     "android.intent.category.LAUNCHER")]),
                ]),
            ]),
        ]),
    ])


def build_spki(key):
    """SubjectPublicKeyInfo (X.509) for an RSA key, as DER."""
    return der(0x30,
               der(0x30, der_oid(OID_RSA) + der(0x05, b"")) +
               der(0x03, b"\x00" + der(0x30, der_int(key["n"]) +
                                       der_int(key["e"]))))


def _pool_len(value):
    if value < 0x80:
        return bytes([value])
    return bytes([0x80 | (value >> 8), value & 0xFF])


class AxmlBuilder:
    """Encodes an element tree into the binary ResXMLTree format."""

    def __init__(self, root):
        self.root = root
        self.strings = []
        self.index = {}

    def s(self, text):
        if text not in self.index:
            self.index[text] = len(self.strings)
            self.strings.append(text)
        return self.index[text]

    def collect(self):
        # attribute-name strings must occupy pool indices 0..N-1: the
        # resource map chunk maps string index -> framework attr id
        for name in ATTR_IDS:
            self.s(name)
        self.s("android")
        self.ns_uri_idx = self.s(ANDROID_NS)

        def walk(el):
            self.s(el.tag)
            for ns, name, kind, value in el.attrs:
                if name not in self.index:
                    self.s(name)
                if kind == "str":
                    self.s(str(value))
            for child in el.children:
                walk(child)
        walk(self.root)

    def value_of(self, kind, value):
        if kind == "int":
            return TYPE_INT_DEC, int(value), 0xFFFFFFFF
        if kind == "bool":
            return TYPE_INT_BOOLEAN, 0xFFFFFFFF if value else 0, 0xFFFFFFFF
        idx = self.s(str(value))
        return TYPE_STRING, idx, idx

    def encode(self):
        self.collect()
        pool = self.s

        def chunk(ctype, ext):
            return struct.pack("<HHIII", ctype, 16, 16 + len(ext), 1,
                               0xFFFFFFFF) + ext

        start_ns = chunk(RES_XML_START_NAMESPACE_TYPE,
                         struct.pack("<II", self.index["android"],
                                     self.ns_uri_idx))
        end_ns = chunk(RES_XML_END_NAMESPACE_TYPE,
                       struct.pack("<II", self.index["android"],
                                   self.ns_uri_idx))

        body = bytearray()

        def ns_of(el):
            return self.ns_uri_idx if any(ns == ANDROID_NS
                                          for ns, _, _, _ in el.attrs) else 0xFFFFFFFF

        def walk(el):
            name_idx = self.index[el.tag]
            attrs = bytearray()
            for ns, name, kind, value in el.attrs:
                ns_idx = self.ns_uri_idx if ns == ANDROID_NS else 0xFFFFFFFF
                dtype, data, raw = self.value_of(kind, value)
                attrs += struct.pack("<IIIHBBI", ns_idx, self.index[name],
                                     raw, 8, 0, dtype, data)
            ext = struct.pack("<IIHHHHHH", ns_of(el), name_idx, 20, 20,
                              len(el.attrs), 0, 0, 0) + bytes(attrs)
            body.extend(chunk(RES_XML_START_ELEMENT_TYPE, ext))
            for child in el.children:
                walk(child)
            body.extend(chunk(RES_XML_END_ELEMENT_TYPE,
                              struct.pack("<II", ns_of(el), name_idx)))

        walk(self.root)

        strings = bytearray()
        offsets = []
        for text in self.strings:
            offsets.append(len(strings))
            raw = text.encode("utf-8")
            strings += _pool_len(len(text)) + _pool_len(len(raw)) + raw + b"\x00"
        strings = align(bytes(strings), 4)
        strings_start = 28 + 4 * len(self.strings)
        pool_chunk = struct.pack("<HHIIIIII", RES_STRING_POOL_TYPE, 28,
                                 strings_start + len(strings),
                                 len(self.strings), 0, UTF8_FLAG,
                                 strings_start, 0)
        pool_chunk += struct.pack("<%dI" % len(offsets), *offsets) + strings

        res_map = struct.pack("<HHI", RES_XML_RESOURCE_MAP_TYPE, 8,
                              8 + 4 * len(ATTR_IDS))
        res_map += struct.pack("<%dI" % len(ATTR_IDS), *ATTR_IDS.values())

        content = start_ns + bytes(body) + end_ns
        total = 8 + len(pool_chunk) + len(res_map) + len(content)
        out = struct.pack("<HHI", RES_XML_TYPE, 8, total)
        return out + pool_chunk + res_map + content


def decode_axml(data):
    """Decodes binary AXML back into an element tree (auditing)."""
    ctype, _, total = struct.unpack_from("<HHI", data, 0)
    assert ctype == RES_XML_TYPE, "not a binary XML chunk: 0x%04x" % ctype
    pool = None
    res_map = ()
    stack = []
    root = None
    pos = 8
    while pos < total:
        ctype, hsize, csize = struct.unpack_from("<HHI", data, pos)
        if ctype == RES_STRING_POOL_TYPE:
            pool = _decode_pool(data[pos:pos + csize])
        elif ctype == RES_XML_RESOURCE_MAP_TYPE:
            count = (csize - hsize) // 4
            res_map = struct.unpack_from("<%dI" % count, data, pos + hsize)
        elif ctype == RES_XML_START_ELEMENT_TYPE:
            ns, name_idx = struct.unpack_from("<II", data, pos + hsize)
            attr_start, attr_size, attr_count = struct.unpack_from(
                "<HHH", data, pos + hsize + 8)
            attrs = []
            base = pos + hsize + attr_start
            for i in range(attr_count):
                ans, aname, raw, _vsize, _res0, dtype, vdata = \
                    struct.unpack_from("<IIIHBBI", data, base + i * attr_size)
                ns_text = None if ans == 0xFFFFFFFF else pool[ans]
                name_text = pool[aname]
                if ans != 0xFFFFFFFF and aname < len(res_map):
                    name_text += "|0x%08x" % res_map[aname]
                if dtype == TYPE_STRING:
                    value, kind = pool[vdata], "str"
                elif dtype == TYPE_INT_DEC:
                    value, kind = vdata, "int"
                elif dtype == TYPE_INT_BOOLEAN:
                    value, kind = (vdata == 0xFFFFFFFF), "bool"
                else:
                    value, kind = vdata, "0x%02x" % dtype
                attrs.append((ns_text, name_text, kind, value))
            el = El(pool[name_idx], attrs)
            if stack:
                stack[-1].children.append(el)
            else:
                root = el
            stack.append(el)
        elif ctype == RES_XML_END_ELEMENT_TYPE:
            stack.pop()
        pos += csize
    return root


def _decode_pool(chunk):
    count, _styles, flags, strings_start = struct.unpack_from("<IIII",
                                                              chunk, 8)
    offsets = struct.unpack_from("<%dI" % count, chunk, 28)
    out = []
    for off in offsets:
        p = strings_start + off
        if flags & UTF8_FLAG:
            n16, c1 = _read_pool_len(chunk, p)
            n8, c2 = _read_pool_len(chunk, p + c1)
            out.append(chunk[p + c1 + c2: p + c1 + c2 + n8].decode("utf-8"))
        else:
            n16, c1 = _read_pool_len(chunk, p)
            out.append(chunk[p + c1: p + c1 + n16 * 2].decode("utf-16-le"))
    return out


def _read_pool_len(data, pos):
    b = data[pos]
    if b < 0x80:
        return b, 1
    return ((b & 0x7F) << 8) | data[pos + 1], 2


# ======================================================================
# 3. DEX -- classes.dex written from scratch
# ======================================================================

ACC_PUBLIC = 0x1
ACC_PROTECTED = 0x4
ACC_CONSTRUCTOR = 0x10000

OP_RETURN_VOID = 0x0E
OP_MOVE_RESULT_OBJECT = 0x0C
OP_CONST_STRING = 0x1A
OP_CONST_4 = 0x12
OP_NEW_INSTANCE = 0x22
OP_INVOKE_VIRTUAL = 0x6E
OP_INVOKE_SUPER = 0x6F
OP_INVOKE_DIRECT = 0x70

URL = "file:///android_asset/index.html"


def shorty_of(proto):
    ret, params = proto
    def letter(t):
        return {"V": "V", "Z": "Z"}.get(t, "L")
    return letter(ret) + "".join(letter(p) for p in params)


class Dex:
    """Writer for a minimal launcher activity that opens assets/index.html."""

    CLASS = "Lnet/jones/dottree/MainActivity;"
    SUPER = "Landroid/app/Activity;"

    def __init__(self):
        self._strings = set()

    def string(self, text):
        self._strings.add(text)

    def emit(self):
        self.string(URL)
        descriptors = sorted([
            self.CLASS, self.SUPER,
            "Landroid/os/Bundle;", "Landroid/webkit/WebView;",
            "Landroid/webkit/WebSettings;", "Landroid/content/Context;",
            "Landroid/view/View;", "Ljava/lang/String;", "V", "Z",
        ])
        for d in descriptors:
            self.string(d)
        strings = sorted(self._strings)
        sidx = {s: i for i, s in enumerate(strings)}
        tidx = {d: i for i, d in enumerate(descriptors)}

        protos = [
            ("V", ()),
            ("V", ("Landroid/os/Bundle;",)),
            ("V", ("Landroid/content/Context;",)),
            ("Landroid/webkit/WebSettings;", ()),
            ("V", ("Z",)),
            ("V", ("Ljava/lang/String;",)),
            ("V", ("Landroid/view/View;",)),
        ]
        for ret, params in protos:
            self.string(shorty_of((ret, params)))
        strings = sorted(self._strings)
        sidx = {s: i for i, s in enumerate(strings)}
        protos.sort(key=lambda p: (tidx[p[0]], [tidx[x] for x in p[1]]))
        pidx = {p: i for i, p in enumerate(protos)}

        method_list = [
            (self.SUPER, "<init>", "V", ()),
            (self.SUPER, "onCreate", "V", ("Landroid/os/Bundle;",)),
            (self.SUPER, "setContentView", "V", ("Landroid/view/View;",)),
            ("Landroid/webkit/WebView;", "<init>", "V",
             ("Landroid/content/Context;",)),
            ("Landroid/webkit/WebView;", "getSettings",
             "Landroid/webkit/WebSettings;", ()),
            ("Landroid/webkit/WebSettings;", "setJavaScriptEnabled", "V", ("Z",)),
            ("Landroid/webkit/WebView;", "loadUrl", "V",
             ("Ljava/lang/String;",)),
            (self.CLASS, "<init>", "V", ()),
            (self.CLASS, "onCreate", "V", ("Landroid/os/Bundle;",)),
        ]
        for cls, name, _, _ in method_list:
            self.string(name)
        strings = sorted(self._strings)
        sidx = {s: i for i, s in enumerate(strings)}
        method_list.sort(key=lambda m: (tidx[m[0]], sidx[m[1]],
                                        pidx[(m[2], tuple(m[3]))]))
        midx = {m: i for i, m in enumerate(method_list)}

        m = {key: midx[key] for key in midx}

        def f35c(op, count, idx, *regs):
            last = 0
            for i, r in enumerate(regs):
                last |= r << (4 * i)
            return [(count << 12) | op, idx, last]

        init_units = (f35c(OP_INVOKE_DIRECT, 1, m[(self.SUPER, "<init>",
                                                   "V", ())], 1) +
                      [OP_RETURN_VOID])
        create_units = (
            f35c(OP_INVOKE_SUPER, 2,
                 m[(self.SUPER, "onCreate", "V", ("Landroid/os/Bundle;",))],
                 4, 5) +
            [(1 << 12) | OP_NEW_INSTANCE, tidx["Landroid/webkit/WebView;"]] +
            f35c(OP_INVOKE_DIRECT, 2,
                 m[("Landroid/webkit/WebView;", "<init>", "V",
                    ("Landroid/content/Context;",))], 1, 4) +
            f35c(OP_INVOKE_VIRTUAL, 1,
                 m[("Landroid/webkit/WebView;", "getSettings",
                    "Landroid/webkit/WebSettings;", ())], 1) +
            [(2 << 8) | OP_MOVE_RESULT_OBJECT] +
            [(1 << 12) | (3 << 8) | OP_CONST_4] +
            f35c(OP_INVOKE_VIRTUAL, 2,
                 m[("Landroid/webkit/WebSettings;", "setJavaScriptEnabled",
                    "V", ("Z",))], 2, 3) +
            [(3 << 8) | OP_CONST_STRING, sidx[URL]] +
            f35c(OP_INVOKE_VIRTUAL, 2,
                 m[("Landroid/webkit/WebView;", "loadUrl", "V",
                    ("Ljava/lang/String;",))], 1, 3) +
            f35c(OP_INVOKE_VIRTUAL, 2,
                 m[(self.SUPER, "setContentView", "V",
                    ("Landroid/view/View;",))], 4, 1) +
            [OP_RETURN_VOID]
        )

        def code_item(regs, ins, outs, units):
            return struct.pack("<HHHHII", regs, ins, outs, 0, 0,
                               len(units)) + b"".join(struct.pack("<H", u)
                                                      for u in units)

        code_init = code_item(2, 1, 1, init_units)
        code_create = code_item(6, 2, 2, create_units)

        own_init_idx = m[(self.CLASS, "<init>", "V", ())]
        own_create_idx = m[(self.CLASS, "onCreate", "V",
                            ("Landroid/os/Bundle;",))]

        # ---- linear layout ----
        sections = []
        pos = 0x70

        def place(data):
            nonlocal pos
            off = pos
            sections.append(data)
            pos += len(data)
            return off

        def place_aligned(data, boundary=4):
            nonlocal pos
            pad = (-pos) % boundary
            if pad:
                sections.append(b"\x00" * pad)
                pos += pad
            return place(data)

        blob = bytearray()
        rel = []
        for text in strings:
            pad = (-len(blob)) % 4
            if pad:
                blob += b"\x00" * pad
            rel.append(len(blob))
            raw = text.encode("utf-8")
            blob += uleb(len(text)) + uleb(len(raw)) + raw + b"\x00"

        slot = len(sections)
        string_ids_off = place(b"\x00" * (4 * len(strings)))
        string_data_off = place_aligned(bytes(blob), 4)
        sections[slot] = b"".join(struct.pack("<I", string_data_off + r)
                                  for r in rel)

        type_ids_off = place(struct.pack(
            "<%dI" % len(descriptors), *[sidx[d] for d in descriptors]))

        type_lists = {}
        for _ret, params in protos:
            if params and tuple(params) not in type_lists:
                type_lists[tuple(params)] = place_aligned(
                    struct.pack("<I", len(params)) +
                    b"".join(struct.pack("<H", tidx[t]) for t in params))

        proto_ids_off = place(b"".join(
            struct.pack("<III", sidx[shorty_of(p)], tidx[p[0]],
                        type_lists[tuple(p[1])] if p[1] else 0)
            for p in protos))

        method_ids_off = place(b"".join(
            struct.pack("<HHI", tidx[cls], pidx[(ret, tuple(params))],
                        sidx[name])
            for cls, name, ret, params in method_list))

        code_init_off = place_aligned(code_init, 4)
        code_create_off = place_aligned(code_create, 4)

        class_data = (uleb(0) + uleb(0) + uleb(2) + uleb(0) +
                      uleb(own_init_idx) + uleb(ACC_PUBLIC | ACC_CONSTRUCTOR) +
                      uleb(code_init_off) +
                      uleb(own_create_idx - own_init_idx) +
                      uleb(ACC_PUBLIC | ACC_PROTECTED) +
                      uleb(code_create_off))
        class_data_off = place(class_data)

        class_defs_off = place(struct.pack(
            "<8I", tidx[self.CLASS], ACC_PUBLIC, tidx[self.SUPER], 0,
            0xFFFFFFFF, 0, class_data_off, 0))

        map_off = (pos + 3) & ~3
        sections.append(b"\x00" * (map_off - pos))
        pos = map_off

        map_entries = [
            (0x0000, 1, 0),
            (0x0001, len(strings), string_ids_off),
            (0x0002, len(descriptors), type_ids_off),
            (0x0003, len(protos), proto_ids_off),
            (0x0004, len(method_list), method_ids_off),
            (0x0006, 1, class_defs_off),
            (0x2002, len(strings), string_data_off),
            (0x1001, len(type_lists), min(type_lists.values())),
            (0x2000, 1, class_data_off),
            (0x2001, 2, code_init_off),
        ]
        map_entries.sort(key=lambda e: e[2])
        map_blob = struct.pack("<I", len(map_entries)) + b"".join(
            struct.pack("<HHII", t, 0, s, o) for t, s, o in map_entries)
        place(map_blob)

        image = bytearray(0x70)
        image[0:8] = b"dex\n035\x00"
        for data in sections:
            image += data

        struct.pack_into("<I", image, 0x20, len(image))
        struct.pack_into("<I", image, 0x24, 0x70)
        struct.pack_into("<I", image, 0x28, 0x12345678)
        struct.pack_into("<I", image, 0x34, map_off)
        struct.pack_into("<I", image, 0x38, len(strings))
        struct.pack_into("<I", image, 0x3C, string_ids_off)
        struct.pack_into("<I", image, 0x40, len(descriptors))
        struct.pack_into("<I", image, 0x44, type_ids_off)
        struct.pack_into("<I", image, 0x48, len(protos))
        struct.pack_into("<I", image, 0x4C, proto_ids_off)
        struct.pack_into("<I", image, 0x58, len(method_list))
        struct.pack_into("<I", image, 0x5C, method_ids_off)
        struct.pack_into("<I", image, 0x60, 1)
        struct.pack_into("<I", image, 0x64, class_defs_off)
        struct.pack_into("<I", image, 0x68, len(image) - 0x70)
        struct.pack_into("<I", image, 0x6C, 0x70)

        image[0x0C:0x20] = hashlib.sha1(bytes(image[0x20:])).digest()
        struct.pack_into("<I", image, 0x08,
                         zlib.adler32(bytes(image[0x0C:])) & 0xFFFFFFFF)
        return bytes(image)


# ======================================================================
# 4. crypto -- RSA, DER, X.509, PKCS#7 (all from scratch)
# ======================================================================

SMALL_PRIMES = [p for p in range(3, 1000, 2)
                if all(p % q for q in range(3, int(p ** 0.5) + 1, 2))]


def is_probable_prime(n, rounds=40):
    import random
    if n < 2:
        return False
    for p in SMALL_PRIMES:
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    rng = random.SystemRandom()
    for _ in range(rounds):
        a = rng.randrange(2, n - 1)
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def gen_prime(bits):
    import random
    rng = random.SystemRandom()
    while True:
        candidate = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if is_probable_prime(candidate):
            return candidate


def gen_rsa(bits=2048, e=65537):
    while True:
        p, q = gen_prime(bits // 2), gen_prime(bits // 2)
        if p == q:
            continue
        n = p * q
        if n.bit_length() != bits:
            continue          # keep the modulus full-width so every message
                              # encoded to k bytes is < n (PSS needs this)
        try:
            d = pow(e, -1, (p - 1) * (q - 1))
        except ValueError:
            continue
        return {"n": n, "e": e, "d": d, "p": p, "q": q}


SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def rsa_sign(key, digest):
    k = (key["n"].bit_length() + 7) // 8
    em = (b"\x00\x01" + b"\xff" * (k - len(SHA256_PREFIX) - len(digest) - 3) +
          b"\x00" + SHA256_PREFIX + digest)
    return pow(int.from_bytes(em, "big"), key["d"], key["n"]).to_bytes(k, "big")


def rsa_verify(pubkey, signature, digest):
    k = (pubkey["n"].bit_length() + 7) // 8
    em = pow(int.from_bytes(signature, "big"), pubkey["e"],
             pubkey["n"]).to_bytes(k, "big")
    expected = (b"\x00\x01" +
                b"\xff" * (k - len(SHA256_PREFIX) - len(digest) - 3) +
                b"\x00" + SHA256_PREFIX + digest)
    return em == expected


def der(tag, payload):
    if len(payload) < 0x80:
        return bytes([tag, len(payload)]) + payload
    length = len(payload).to_bytes((len(payload).bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(length)]) + length + payload


def der_int(value):
    if value == 0:
        return der(0x02, b"\x00")
    return der(0x02, value.to_bytes((value.bit_length() + 8) // 8, "big"))


def der_oid(dotted):
    parts = [int(x) for x in dotted.split(".")]
    body = bytearray([parts[0] * 40 + parts[1]])
    for value in parts[2:]:
        chunk = bytearray([value & 0x7F])
        value >>= 7
        while value:
            chunk.append(0x80 | (value & 0x7F))
            value >>= 7
        body += bytes(reversed(chunk))
    return der(0x06, bytes(body))


OID_CN = "2.5.4.3"
OID_SHA256_RSA = "1.2.840.113549.1.1.11"
OID_RSA = "1.2.840.113549.1.1.1"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
OID_DATA = "1.2.840.113549.1.7.1"
OID_SIGNED_DATA = "1.2.840.113549.1.7.2"


def der_name(cn):
    atav = der(0x30, der_oid(OID_CN) + der(0x0C, cn.encode()))
    return der(0x30, der(0x31, atav))


def build_certificate(key, cn="DotTree", serial=0x2A):
    spki = build_spki(key)
    alg = der(0x30, der_oid(OID_SHA256_RSA) + der(0x05, b""))
    tbs = der(0x30,
              der_int(serial) + alg + der_name(cn) +
              der(0x30, der(0x17, b"260101000000Z") +
                  der(0x17, b"360101000000Z")) +
              der_name(cn) + spki)
    signature = rsa_sign(key, sha256(tbs))
    return der(0x30, tbs + alg + der(0x03, b"\x00" + signature))


def build_pkcs7(key, cert, serial, content):
    signer = der(0x30,
                 der_int(1) +
                 der(0x30, der_name("DotTree") + der_int(serial)) +
                 der(0x30, der_oid(OID_SHA256)) +
                 der(0x30, der_oid(OID_RSA)) +
                 der(0x04, rsa_sign(key, sha256(content))))
    signed_data = der(0x30,
                      der_int(1) +
                      der(0x31, der(0x30, der_oid(OID_SHA256))) +
                      der(0x30, der_oid(OID_DATA)) +
                      der(0xA0, cert) +
                      der(0x31, signer))
    return der(0x30, der_oid(OID_SIGNED_DATA) + der(0xA0, signed_data))


# ======================================================================
# 4b. RSASSA-PSS (EMSA-PSS + MGF1, used by APK Signature Scheme v2)
# ======================================================================


def mgf1(seed, length):
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += sha256(seed + counter.to_bytes(4, "big"))
        counter += 1
    return bytes(out[:length])


def pss_sign(key, digest, salt=None):
    """RSASSA-PSS (RFC 8017): SHA-256 digest, SHA-256 MGF1 seeded with H,
    salt = digest length, trailer 0xbc."""
    h_len = len(digest)
    em_len = (key["n"].bit_length() - 1 + 7) // 8
    salt = salt if salt is not None else os.urandom(h_len)
    h = sha256(b"\x00" * 8 + digest + salt)
    db = b"\x00" * (em_len - h_len - len(salt) - 2) + b"\x01" + salt
    mask = mgf1(h, em_len - h_len - 1)
    masked = bytes([(a ^ b) for a, b in zip(db, mask)])
    masked = bytes([masked[0] & 0x7F]) + masked[1:]
    em = masked + h + b"\xbc"
    return pow(int.from_bytes(em, "big"), key["d"], key["n"]).to_bytes(em_len, "big")


def pss_verify(pubkey, signature, digest):
    h_len = len(digest)
    em_len = (pubkey["n"].bit_length() - 1 + 7) // 8
    if len(signature) != em_len:
        return False
    em = pow(int.from_bytes(signature, "big"), pubkey["e"],
             pubkey["n"]).to_bytes(em_len, "big")
    if em[-1] != 0xBC or em[0] & 0x80:
        return False
    masked = em[:em_len - h_len - 1]
    h = em[em_len - h_len - 1:-1]
    db = bytes([(a ^ b) for a, b in zip(masked, mgf1(h, len(masked)))])
    db = bytes([db[0] & 0x7F]) + db[1:]
    salt_len = len(db) - 1 - h_len
    if salt_len < 0 or db[:salt_len] != b"\x00" * salt_len or db[salt_len] != 0x01:
        return False
    salt = db[salt_len + 1:]
    return h == sha256(b"\x00" * 8 + digest + salt)


# ======================================================================
# 4c. APK Signature Scheme v2 -- whole-file signature
# ======================================================================

CHUNK_SIZE = 0x100000
V2_BLOCK_ID = 0x7109871A
V2_MAGIC = b"APK Sig Block 42"
ALG_RSA_PSS_SHA256 = 0x0101
ALG_RSA_PKCS1_SHA256 = 0x0103
V2_ALGORITHMS = (ALG_RSA_PSS_SHA256, ALG_RSA_PKCS1_SHA256)
V2_SF_ROLLBACK_ATTR = "X-Android-APK-Signed: 2"


def _u32(value):
    return struct.pack("<I", value)


def _u64(value):
    return struct.pack("<Q", value)


def _lp(data):
    """uint32 little-endian length prefix (v2 block framing)."""
    return _u32(len(data)) + data


def _lp_read(data, pos):
    length = struct.unpack_from("<I", data, pos)[0]
    return data[pos + 4:pos + 4 + length], pos + 4 + length


def chunked_digest(sections):
    """Two-level digest per the v2 spec: 1 MB chunks framed with 0xa5,
    top level framed with 0x5a over all chunk digests in APK order."""
    chunk_digests = bytearray()
    for section in sections:
        for start in range(0, len(section), CHUNK_SIZE):
            chunk = section[start:start + CHUNK_SIZE]
            chunk_digests += sha256(b"\xa5" + _u32(len(chunk)) + chunk)
    return sha256(b"\x5a" + _u32(len(chunk_digests) // 32) + chunk_digests)


def build_v2(key, cert, sections):
    """Build the v2 block value: PSS + PKCS#1 signatures over signed data.
    sections = [contents of zip entries, central directory, eocd-with-
    cd-offset-treated-as-signing-block]."""
    digest = chunked_digest(sections)
    digests = _lp(b"".join(_lp(_u32(a) + _lp(digest)) for a in V2_ALGORITHMS))
    certs = _lp(_lp(cert))
    attrs = _lp(b"")
    signed_data = digests + certs + attrs
    signatures = _lp(b"".join(
        _lp(_u32(a) + _lp(_v2_sign(key, a, signed_data)))
        for a in V2_ALGORITHMS))
    signer = _lp(_lp(signed_data) + signatures + _lp(build_spki(key)))
    return _lp(signer)


def _v2_sign(key, algorithm, signed_data):
    """Sign the signed-data content (no outer length prefix), per the
    apksig verifier: sig.update(signedData after its length prefix)."""
    digest = sha256(signed_data)
    if algorithm == ALG_RSA_PSS_SHA256:
        return pss_sign(key, digest)
    return rsa_sign(key, digest)


def _v2_verify(pubkey, algorithm, signature, digest):
    if algorithm == ALG_RSA_PSS_SHA256:
        return pss_verify(pubkey, signature, digest)
    if algorithm == ALG_RSA_PKCS1_SHA256:
        return rsa_verify(pubkey, signature, digest)
    return False


def build_signing_block(pairs):
    """pairs: [(id, value)] -> the APK signing block that sits immediately
    before the central directory: size | id-value pairs | size | magic."""
    body = b""
    for pair_id, value in pairs:
        body += _u64(4 + len(value)) + _u32(pair_id) + value
    size = len(body) + 8 + 16
    return _u64(size) + body + _u64(size) + V2_MAGIC


def _eocd_with_block_offset(eocd, offset):
    """EOCD with its central-directory-offset field set to `offset`
    (the v2 spec: treat the field as pointing at the signing block)."""
    return eocd[:16] + _u32(offset) + eocd[20:]


def _read_v2_value(raw):
    """Locate the signing block in raw APK bytes and return the v2 block
    value (the length-prefixed signer sequence)."""
    eocd_pos = raw.rfind(b"PK\x05\x06")
    cd_off = struct.unpack_from("<I", raw, eocd_pos + 16)[0]
    size = struct.unpack_from("<Q", raw, cd_off - 24)[0]
    block_start = cd_off - 8 - size
    pos, end = block_start + 8, block_start + 8 + size - 24
    while pos < end:
        plen = struct.unpack_from("<Q", raw, pos)[0]
        pid = struct.unpack_from("<I", raw, pos + 8)[0]
        if pid == V2_BLOCK_ID:
            return raw[pos + 12:pos + 8 + plen]
        pos += 8 + plen
    raise ValueError("no v2 block in signing block")


def _v2_cert_chain(v2_value):
    signers, _ = _lp_read(v2_value, 0)
    signer, _ = _lp_read(signers, 0)
    signed_data, p = _lp_read(signer, 0)
    signatures, p = _lp_read(signer, p)
    pubkey, _ = _lp_read(signer, p)
    digests, q = _lp_read(signed_data, 0)
    certs, q = _lp_read(signed_data, q)
    attrs, _ = _lp_read(signed_data, q)
    cert, _ = _lp_read(certs, 0)
    return signed_data, digests, signatures, pubkey, cert


def verify_v2(raw, path):
    """Verify the v2 whole-file signature of a raw APK byte string.
    Returns (ok, [(label, detail), ...])."""
    report = []
    ok = True

    eocd_pos = raw.rfind(b"PK\x05\x06")
    cd_off = struct.unpack_from("<I", raw, eocd_pos + 16)[0]
    if cd_off < 32 or raw[cd_off - 16:cd_off] != V2_MAGIC:
        return False, [("v2 signing block", False, "not found before CD")]
    size = struct.unpack_from("<Q", raw, cd_off - 24)[0]
    block_start = cd_off - 8 - size
    aligned = (struct.unpack_from("<Q", raw, block_start)[0] == size and
               block_start >= 0)
    report.append(("v2 signing block located", aligned,
                   "at offset %d, %d bytes, magic + sizes match" %
                   (block_start, size + 8) if aligned else "malformed"))
    ok &= aligned

    pos, end = block_start + 8, block_start + 8 + size - 24
    v2_value = None
    while aligned and pos < end:
        plen = struct.unpack_from("<Q", raw, pos)[0]
        pid = struct.unpack_from("<I", raw, pos + 8)[0]
        if pid == V2_BLOCK_ID:
            v2_value = raw[pos + 12:pos + 8 + plen]
        pos += 8 + plen

    if v2_value is None:
        report.append(("v2 signatures", False, "no v2 block in signing block"))
        return False, report

    signed_data, digests, signatures, pubkey, cert = _v2_cert_chain(v2_value)

    def entries(seq):
        out, p = [], 0
        while p < len(seq):
            item, p = _lp_read(seq, p)
            out.append(item)
        return out

    digest_list = entries(digests)
    signature_list = entries(signatures)
    dig_algs = [struct.unpack_from("<I", d, 0)[0] for d in digest_list]
    sig_algs = [struct.unpack_from("<I", s, 0)[0] for s in signature_list]
    order_ok = dig_algs == sig_algs
    report.append(("v2 algorithm order", order_ok,
                   "digests == signatures: " +
                   ", ".join("0x%04x" % a for a in sig_algs) if order_ok
                   else "digest/signature algorithm lists differ"))
    ok &= order_ok

    pub = {"n": 0, "e": 0}
    sig_ok = True
    detail = ""
    try:
        pub = _pubkey_from_spki(pubkey)
        signed_digest_of_data = sha256(signed_data)
        for item in signature_list:
            alg = struct.unpack_from("<I", item, 0)[0]
            sig, _ = _lp_read(item, 4)
            if not _v2_verify(pub, alg, sig, signed_digest_of_data):
                sig_ok = False
                detail = "algorithm 0x%04x invalid" % alg
                break
    except Exception as exc:
        sig_ok = False
        detail = repr(exc)
    names = {ALG_RSA_PSS_SHA256: "PSS", ALG_RSA_PKCS1_SHA256: "PKCS#1"}
    report.append(("v2 signatures over signed data", sig_ok,
                   " + ".join(names.get(a, hex(a)) for a in sig_algs) +
                   " verify ok" if sig_ok else detail or "BAD SIGNATURE"))
    ok &= sig_ok

    signed_digest = None
    for item in digest_list:
        alg = struct.unpack_from("<I", item, 0)[0]
        if alg == ALG_RSA_PKCS1_SHA256:
            signed_digest, _ = _lp_read(item, 4)
    apk_digest = chunked_digest([
        raw[:block_start],
        raw[cd_off:eocd_pos],
        _eocd_with_block_offset(raw[eocd_pos:], block_start),
    ])
    digest_ok = signed_digest == apk_digest
    report.append(("v2 chunked digest of APK contents", digest_ok,
                   "1 MB chunks over entries + CD + EOCD match" if digest_ok
                   else "MISMATCH"))
    ok &= digest_ok

    spki_ok = False
    try:
        spki_ok = _spki_from_cert(cert) == pubkey
    except Exception:
        pass
    report.append(("v2 signer identity", spki_ok,
                   "certificate SPKI == public key" if spki_ok
                   else "public key does not match certificate"))
    ok &= spki_ok
    return ok, report


def _pubkey_from_spki(spki):
    body, _ = _der_read(spki, 0)
    _, p = _der_read(body, 0)                    # algorithm id
    bits, _ = _der_read(body, p)                 # BIT STRING
    rsapub, _ = _der_read(bits, 1)               # strip unused-bits byte
    n_raw, q = _der_read(rsapub, 0)
    e_raw, _ = _der_read(rsapub, q)
    return {"n": int.from_bytes(n_raw, "big"),
            "e": int.from_bytes(e_raw, "big")}


def _spki_from_cert(cert):
    body, _ = _der_read(cert, 0)
    tbs, _ = _der_read(body, 0)
    _, p = _der_read(tbs, 0)                     # serial
    _, p = _der_read(tbs, p)                     # algorithm id
    _, p = _der_read(tbs, p)                     # issuer
    _, p = _der_read(tbs, p)                     # validity
    _, p = _der_read(tbs, p)                     # subject
    spki, _ = _der_full(tbs, p)
    return spki


# ======================================================================
# 5. v1 (JAR) signature
# ======================================================================

CRLF = "\r\n"


def _split_chunks(manifest):
    """Harmony-style MANIFEST.MF chunks: main section + one per entry."""
    chunks = []
    current = bytearray()
    for line in manifest.decode().split(CRLF)[:-1]:
        current += line.encode() + CRLF.encode()
        if line == "":
            chunks.append(bytes(current))
            current = bytearray()
    if current:
        chunks.append(bytes(current))
    return chunks


def build_v1(entries, key=None, serial=None):
    """entries: [(name, data)] excluding META-INF signature files.
    Returns (manifest, sf, pkcs7)."""
    lines = ["Manifest-Version: 1.0", "Created-By: 1.0 (apkg.py)", ""]
    for name, data in entries:
        lines += ["Name: " + name, "SHA-256-Digest: " + b64(sha256(data)), ""]
    manifest = CRLF.join(lines).encode()

    chunks = _split_chunks(manifest)
    sf_lines = ["Signature-Version: 1.0", "Created-By: 1.0 (apkg.py)",
                V2_SF_ROLLBACK_ATTR,
                "SHA-256-Digest-Manifest-Main-Attributes: " +
                b64(sha256(chunks[0])), ""]
    for i, (name, _data) in enumerate(entries, start=1):
        sf_lines += ["Name: " + name,
                     "SHA-256-Digest: " + b64(sha256(chunks[i])), ""]
    sf = CRLF.join(sf_lines).encode()

    if key is None:
        return manifest, sf, None
    rsa = build_pkcs7(key, build_certificate(key), serial, sf)
    return manifest, sf, rsa


# ======================================================================
# 6. APK assembly
# ======================================================================

ASSETS = ["index.html", "dottree.js", "showcase.js", "tests.js", "wiki.html"]

DEFAULT_KEY_PATH = "dot-tree.keystore.json"


def save_key(path, key, serial=0x2A):
    """Persist the signing key so rebuilds produce upgrade-compatible APKs.
    Android refuses to update an installed app whose new build is signed with
    a different certificate; a stable keystore file turns `adb install -r`
    from "uninstall first" into an in-place update. Dev/test use only."""
    import json
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"n": key["n"], "e": key["e"], "d": key["d"],
                   "p": key["p"], "q": key["q"], "serial": serial}, fh)


def load_key(path):
    import json
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return {"n": raw["n"], "e": raw["e"], "d": raw["d"],
            "p": raw["p"], "q": raw["q"]}, raw.get("serial", 0x2A)


def load_or_create_key(path):
    """Load the signing key from `path`, generating and saving a fresh one
    (RSA-2048, a few seconds) when the file does not exist yet."""
    if os.path.exists(path):
        return load_key(path)
    key = gen_rsa()
    save_key(path, key)
    return key, 0x2A


def build_apk(out_path="dot-tree.apk", base=None, key_path=None):
    import io
    import zipfile
    base = base or os.path.dirname(os.path.abspath(__file__))
    if key_path:
        key, serial = load_or_create_key(key_path)
    else:
        key = gen_rsa()          # fresh identity per build (legacy behavior)
        serial = 0x2A
    cert = build_certificate(key, serial=serial)

    entries = [("AndroidManifest.xml", AxmlBuilder(manifest_tree()).encode()),
               ("classes.dex", Dex().emit())]
    for name in ASSETS:
        with open(os.path.join(base, name), "rb") as fh:
            entries.append(("assets/" + name, fh.read()))

    manifest, sf, rsa = build_v1(entries, key, serial)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries + [("META-INF/MANIFEST.MF", manifest),
                                     ("META-INF/CERT.SF", sf),
                                     ("META-INF/CERT.RSA", rsa)]:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)

    # v2: splice the signing block in just before the central directory.
    raw = buf.getvalue()
    eocd_pos = raw.rfind(b"PK\x05\x06")
    cd_off = struct.unpack_from("<I", raw, eocd_pos + 16)[0]
    contents, cd, eocd = raw[:cd_off], raw[cd_off:eocd_pos], raw[eocd_pos:]
    v2_value = build_v2(key, cert,
                        [contents, cd, _eocd_with_block_offset(eocd, cd_off)])
    block = build_signing_block([(V2_BLOCK_ID, v2_value)])
    final = (contents + block + cd +
             _eocd_with_block_offset(eocd, cd_off + len(block)))

    with open(out_path, "wb") as fh:
        fh.write(final)
    return out_path


# ======================================================================
# 7. verification
# ======================================================================


def verify_apk(path):
    import zipfile
    report = []
    ok = True

    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        report.append(("zip integrity", bad is None, bad or "all CRCs valid"))
        ok &= bad is None
        names = zf.namelist()
        needed = (["AndroidManifest.xml", "classes.dex",
                   "META-INF/MANIFEST.MF", "META-INF/CERT.SF",
                   "META-INF/CERT.RSA"] +
                  ["assets/" + a for a in ASSETS])
        missing = [n for n in needed if n not in names]
        report.append(("required entries", not missing,
                       missing or "all present"))
        ok &= not missing
        data = {n: zf.read(n) for n in names}

    entries = [(n, data[n]) for n in names if not n.startswith("META-INF/")]
    rebuilt_m, rebuilt_s, _ = build_v1(entries)
    for label, actual, expected in (
            ("MANIFEST.MF digests", data["META-INF/MANIFEST.MF"], rebuilt_m),
            ("CERT.SF chunk digests", data["META-INF/CERT.SF"], rebuilt_s)):
        good = actual == expected
        report.append((label, good, "recomputed match" if good else "MISMATCH"))
        ok &= good

    rsa = data["META-INF/CERT.RSA"]
    v1_cert = None
    try:
        cert = _cert_from_pkcs7(rsa)
        v1_cert = cert
        sig = _pkcs7_signature(rsa)
        pubkey = _pubkey_from_cert(cert)
        good = rsa_verify(pubkey, sig, sha256(data["META-INF/CERT.SF"]))
        report.append(("PKCS#7 signature over CERT.SF", good,
                       "RSA verify ok" if good else "BAD SIGNATURE"))
        ok &= good
    except Exception as exc:
        report.append(("PKCS#7 signature over CERT.SF", False, repr(exc)))
        ok = False

    with open(path, "rb") as fh:
        raw = fh.read()
    v2_ok, v2_report = verify_v2(raw, path)
    for label, good, detail in v2_report:
        report.append((label, good, detail))
    ok &= v2_ok
    if v2_ok and v1_cert is not None:
        try:
            _, _, _, _, v2_cert = _v2_cert_chain(
                _read_v2_value(raw))
            same = v2_cert == v1_cert
            report.append(("v1/v2 signer identity", same,
                           "same certificate signs both schemes" if same
                           else "v1 and v2 certificates differ"))
            ok &= same
        except Exception as exc:
            report.append(("v1/v2 signer identity", False, repr(exc)))
            ok = False

    try:
        tree = decode_axml(data["AndroidManifest.xml"])
        pkg = [v for ns, n, k, v in tree.attrs if n == "package"][0]
        acts = _find(tree, "activity")
        report.append(("binary manifest decodes", True,
                       "package=%s activity=%s" % (pkg, acts)))
    except Exception as exc:
        report.append(("binary manifest decodes", False, repr(exc)))
        ok = False

    try:
        _audit_dex(data["classes.dex"])
        report.append(("classes.dex audit", True,
                       "checksums, tables, map, bytecode consistent"))
    except Exception as exc:
        report.append(("classes.dex audit", False, repr(exc)))
        ok = False

    return ok, report


def _find(el, tag):
    hits = []
    for child in el.children:
        if child.tag == tag:
            hits += [v for ns, n, k, v in child.attrs
                     if n.split("|")[0] == "name"]
        hits += _find(child, tag)
    return hits


def _signed_data(rsa):
    inner, _ = _der_read(rsa, 0)                 # ContentInfo content
    oid, p = _der_read(inner, 0)
    assert oid == bytes.fromhex("2a864886f70d010702"), "not signedData"
    assert inner[p] == 0xA0, "missing explicit SignedData"
    _, q = _der_len(inner, p + 1)
    sd, _ = _der_read(inner, q)
    return sd


def _cert_from_pkcs7(rsa):
    sd = _signed_data(rsa)
    _, p = _der_read(sd, 0)                      # version
    _, p = _der_read(sd, p)                      # digest algorithms
    _, p = _der_read(sd, p)                      # content info
    assert sd[p] == 0xA0, "no certificates in SignedData"
    _, cp = _der_len(sd, p + 1)
    cert, _ = _der_full(sd, cp)
    return cert


def _pkcs7_signature(rsa):
    sd = _signed_data(rsa)
    _, p = _der_read(sd, 0)
    _, p = _der_read(sd, p)
    _, p = _der_read(sd, p)
    length, p2 = _der_len(sd, p + 1)             # skip certificates [0]
    p = p2 + length
    assert sd[p] == 0x31, "no signer infos"
    si_tlv, _ = _der_read(sd, p)                 # SET content = SignerInfo TLV
    sib, _ = _der_read(si_tlv, 0)                # SignerInfo content
    _, q = _der_read(sib, 0)                     # version
    _, q = _der_read(sib, q)                     # issuer and serial
    _, q = _der_read(sib, q)                     # digest algorithm
    _, q = _der_read(sib, q)                     # digest encryption algorithm
    sig, _ = _der_read(sib, q)                   # encrypted digest
    return sig


def _pubkey_from_cert(cert):
    body, _ = _der_read(cert, 0)                 # Certificate content
    tbs, _ = _der_read(body, 0)                  # TBSCertificate content
    _, p = _der_read(tbs, 0)                     # serial
    _, p = _der_read(tbs, p)                     # algorithm id
    _, p = _der_read(tbs, p)                     # issuer
    _, p = _der_read(tbs, p)                     # validity
    _, p = _der_read(tbs, p)                     # subject
    spki, _ = _der_read(tbs, p)                  # subject public key info
    _, q = _der_read(spki, 0)                    # algorithm id
    bits, _ = _der_read(spki, q)                 # BIT STRING
    rsapub, _ = _der_read(bits, 1)               # strip unused-bits byte
    n_raw, q = _der_read(rsapub, 0)
    e_raw, _ = _der_read(rsapub, q)
    return {"n": int.from_bytes(n_raw, "big"),
            "e": int.from_bytes(e_raw, "big")}


def _audit_dex(dex):
    assert dex[:8] == b"dex\n035\x00", "bad dex magic"
    size = struct.unpack_from("<I", dex, 0x20)[0]
    assert size == len(dex), "file_size mismatch: %d != %d" % (size, len(dex))
    assert struct.unpack_from("<I", dex, 0x08)[0] == \
        (zlib.adler32(dex[0x0C:]) & 0xFFFFFFFF), "adler32 mismatch"
    assert hashlib.sha1(dex[0x20:]).digest() == dex[0x0C:0x20], "sha1 mismatch"

    n_strings = struct.unpack_from("<I", dex, 0x38)[0]
    string_offs = struct.unpack_from("<%dI" % n_strings, dex,
                                     struct.unpack_from("<I", dex, 0x3C)[0])
    strings = []
    for off in string_offs:
        n, p = _dex_uleb(dex, off)
        _n8, p2 = _dex_uleb(dex, p)
        strings.append(dex[p2: p2 + n].decode("utf-8"))
    assert strings == sorted(strings), "string pool unsorted"
    assert URL in strings, "asset URL missing from dex strings"

    map_off = struct.unpack_from("<I", dex, 0x34)[0]
    (map_count,) = struct.unpack_from("<I", dex, map_off)
    entries = [struct.unpack_from("<HHII", dex, map_off + 4 + i * 12)
               for i in range(map_count)]
    offsets = [e[3] for e in entries]
    assert offsets == sorted(offsets), "map_list not sorted by offset"
    assert all(o < len(dex) for o in offsets), "map offset past end"
    types = [e[0] for e in entries]
    for required in (0x0001, 0x0002, 0x0003, 0x0004, 0x0006, 0x2000, 0x2001):
        assert required in types, "map missing section 0x%04x" % required

    class_def_off = struct.unpack_from("<I", dex, 0x64)[0]
    class_data_off = struct.unpack_from("<I", dex, class_def_off + 24)[0]
    p = class_data_off
    for _ in range(4):
        _, p = _dex_uleb_pos(dex, p)
    idx1, p = _dex_uleb_pos(dex, p)
    _f1, p = _dex_uleb_pos(dex, p)
    code_off1, p = _dex_uleb_pos(dex, p)
    idx2, p = _dex_uleb_pos(dex, p)
    _f2, p = _dex_uleb_pos(dex, p)
    code_off2, p = _dex_uleb_pos(dex, p)
    assert idx2 == 1 and code_off2 > code_off1, \
        "class_data methods unordered: %d %d %d %d" % (idx1, idx2, code_off1, code_off2)
    insns_size = struct.unpack_from("<I", dex, code_off2 + 12)[0]
    assert insns_size > 0, "empty onCreate insns"
    last = struct.unpack_from("<H", dex,
                              code_off2 + 16 + 2 * (insns_size - 1))[0]
    assert last == OP_RETURN_VOID, "onCreate does not end in return-void"
    registers = struct.unpack_from("<HHH", dex, code_off2)[0]
    assert registers == 6, "unexpected register count"


def _dex_uleb(data, pos):
    value, shift = 0, 0
    while True:
        b = data[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, pos
        shift += 7


def _dex_uleb_pos(data, pos):
    value, end = _dex_uleb(data, pos)
    return value, end


# ======================================================================
# 8. CLI
# ======================================================================


def _print_report(report):
    for name, good, detail in report:
        print("  %s %-34s %s" % ("ok  " if good else "FAIL", name, detail))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "build"
    if cmd == "build":
        args = argv[2:]
        key_path = None
        if "--key" in args:
            i = args.index("--key")
            key_path = args[i + 1]
            del args[i:i + 2]
        out = args[0] if args else "dot-tree.apk"
        path = build_apk(out, key_path=key_path)
        ok, report = verify_apk(path)
        _print_report(report)
        print("wrote %s (%d bytes) -- %s%s" %
              (path, os.path.getsize(path),
               "verified" if ok else "VERIFICATION FAILED",
               " (stable key: %s)" % key_path if key_path else ""))
        return 0 if ok else 1
    if cmd == "verify":
        ok, report = verify_apk(argv[2] if len(argv) > 2 else "dot-tree.apk")
        _print_report(report)
        print("VERIFY " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1
    if cmd == "manifest":
        import zipfile
        with zipfile.ZipFile(argv[2] if len(argv) > 2 else "dot-tree.apk") as zf:
            tree = decode_axml(zf.read("AndroidManifest.xml"))

        def show(el, depth=0):
            attrs = " ".join(
                "%s%s=%r" % ((ns.split("/")[-1] + ":") if ns else "", n, v)
                for ns, n, _k, v in el.attrs)
            print("  " * depth + "<%s %s>" % (el.tag, attrs))
            for child in el.children:
                show(child, depth + 1)
        show(tree)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
