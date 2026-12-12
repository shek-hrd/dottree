#!/usr/bin/env python3
"""Cross-runtime conformance check for DotTree.

Executes tools/kotlin-check/scenarios.txt through all three implementations
of the same spec and requires byte-identical canonical output:

  1. the Python reference (dottree.py + the android.py device tree)
  2. the browser-site JS port (dottree.js) via conformance_js.js
  3. the embedded Kotlin engine (DotTreeEngine.kt) via EngineCheck.jar
     built by tools/kotlin-check (run `java -jar EngineCheck.jar conform
     scenarios.txt`)

Usage:
    python3 tools/kotlin-check/conformance.py scenarios.txt EngineCheck.jar

Exit code 0 = all three runtimes agree on every scenario.
"""

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from dottree import Resolver, DotTreeError  # noqa: E402
from android import build_phone  # noqa: E402


def value_segment(text):
    if re.fullmatch(r"[0-9]+(\.[0-9]+)*", text) or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", text):
        return text
    return '"%s"' % text.replace('"', "'")


def fmt(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        s = str(v)
        return s[:-2] if s.endswith(".0") else s
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, dict):
        return "{" + ", ".join("%s=%s" % (k, fmt(v[k])) for k in sorted(v)) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(fmt(x) for x in v) + "]"
    return str(v)


def run_python(path):
    resolver = Resolver()
    phone = build_phone(resolver, "jones")
    out = []
    for raw in open(path, encoding="utf-8"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(" ", 2)
        try:
            if parts[0] == "read":
                out.append(fmt(resolver.read(parts[1])))
            elif parts[0] == "write":
                out.append(fmt(resolver.write(parts[1])))
            elif parts[0] == "wv":
                out.append(fmt(resolver.write(parts[1] + "." + value_segment(parts[2]))))
            elif parts[0] == "scoped":
                out.append(fmt(resolver.read(parts[1], scope=[phone])))
            elif parts[0] == "writescoped":
                out.append(fmt(resolver.write(parts[1], scope=[phone])))
            elif parts[0] == "node":
                out.append(resolver.node(parts[1]).address)
            else:
                out.append("ERR")
        except Exception:
            out.append("ERR")
    return out


def run_js(path):
    result = subprocess.run(
        ["node", os.path.join(HERE, "conformance_js.js"), path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("JS runner failed:\n" + result.stderr)
        sys.exit(2)
    return result.stdout.splitlines()


def run_kotlin(path, jar):
    java = os.path.join(os.environ.get("JAVA_HOME", ""), "bin", "java")
    if not os.path.exists(java):
        java = "java"
    result = subprocess.run(
        [java, "-jar", jar, "conform", path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("Kotlin runner failed:\n" + result.stderr)
        sys.exit(2)
    return result.stdout.splitlines()


def main():
    scenarios = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "scenarios.txt")
    jar = sys.argv[2] if len(sys.argv) > 2 else "EngineCheck.jar"

    scenarios_abs = scenarios if os.path.isabs(scenarios) else os.path.abspath(scenarios)
    py = run_python(scenarios_abs)
    js = run_js(scenarios_abs)
    kt = run_kotlin(scenarios_abs, jar)

    total = len(py)
    failures = 0
    for i, (a, b, c) in enumerate(zip(py, js, kt)):
        if a == b == c:
            continue
        failures += 1
        print("MISMATCH on scenario %d:" % (i + 1))
        print("  python: %s" % a)
        print("  js:     %s" % b)
        print("  kotlin: %s" % c)

    if len(js) != total or len(kt) != total:
        print("LINE COUNT MISMATCH: python=%d js=%d kotlin=%d" % (total, len(js), len(kt)))
        failures += 1

    if failures:
        print("CONFORMANCE FAILED (%d mismatches over %d scenarios)" % (failures, total))
        sys.exit(1)
    print("CONFORMANCE PASSED: %d scenarios identical across python, js and kotlin" % total)


if __name__ == "__main__":
    main()
