// Cross-runtime conformance runner (JS side): executes the shared
// scenarios.txt against the browser-site engine (dottree.js) and prints
// one canonical result per line, byte-identical to the Python and Kotlin
// runners. Invoked by conformance.py.
"use strict";
const fs = require("fs");
const path = require("path");
const DT = require(path.join(__dirname, "..", "..", "dottree.js"));

function q(s) {
  return "\"" + s.replace(/\\/g, "\\\\").replace(/"/g, "\\\"") + "\"";
}

function fmt(v) {
  if (v === null || v === undefined) return "null";
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "number") {
    const s = String(v);
    return s.endsWith(".0") ? s.slice(0, -2) : s;
  }
  if (typeof v === "string") return q(v);
  if (Array.isArray(v)) return "[" + v.map(fmt).join(", ") + "]";
  const keys = Object.keys(v).sort();
  return "{" + keys.map(k => k + "=" + fmt(v[k])).join(", ") + "}";
}

function valueSegment(text) {
  if (/^[0-9]+(\.[0-9]+)*$/.test(text) || /^[A-Za-z][A-Za-z0-9_-]*$/.test(text)) return text;
  return "\"" + text.replace(/"/g, "'") + "\"";
}

const resolver = new DT.Resolver();
DT.buildPhone(resolver, "jones");
const phone = resolver.node("net.jones.phone");

const lines = fs.readFileSync(process.argv[2], "utf8").split("\n");
for (const raw of lines) {
  const line = raw.trim();
  if (!line || line.startsWith("#")) continue;
  const first = line.indexOf(" ");
  const op = line.slice(0, first);
  let rest = line.slice(first + 1);
  let value = null;
  if (op === "wv") {
    const second = rest.indexOf(" ");
    value = rest.slice(second + 1);
    rest = rest.slice(0, second);
  }
  let out;
  try {
    switch (op) {
      case "read": out = fmt(resolver.read(rest)); break;
      case "write": out = fmt(resolver.write(rest)); break;
      case "wv": out = fmt(resolver.write(rest + "." + valueSegment(value))); break;
      case "scoped": out = fmt(resolver.read(rest, [phone])); break;
      case "writescoped": out = fmt(resolver.write(rest, [phone])); break;
      case "node": out = resolver.node(rest).address; break;
      default: out = "ERR";
    }
  } catch (e) {
    out = "ERR";
  }
  console.log(out);
}
