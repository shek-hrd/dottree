import re
import time

ROOT_LABELS = {"com", "net", "org", "io", "gov", "edu"}
RESERVED = {"meta", "schema", "status", "events", "acl"}
LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
NUM_PREFIX = re.compile(r"^[0-9]+(?:\.[0-9]+)*")


class DotTreeError(Exception):
    pass


class _NoMatch(Exception):
    pass


def parse(address):
    if not isinstance(address, str):
        raise DotTreeError("address must be a string")
    s = address.strip()
    if not s:
        raise DotTreeError("empty address")
    if s.startswith(".") or s.endswith(".") or ".." in s:
        raise DotTreeError("empty segment in %r" % address)
    segments = []
    rest = s
    while rest:
        if rest[0] == '"':
            end = rest.find('"', 1)
            if end < 0:
                raise DotTreeError("unterminated quoted segment in %r" % address)
            content = rest[1:end]
            tail = rest[end + 1:]
            if tail == "":
                segments.append(("value", content))
                rest = ""
            elif tail[0] == ".":
                segments.append(("label", content))
                rest = tail[1:]
            else:
                raise DotTreeError("unexpected characters after quoted segment in %r" % address)
            continue
        m = NUM_PREFIX.match(rest)
        if m:
            num = m.group(0)
            tail = rest[len(num):]
            if tail == "":
                segments.append(("value", num))
                rest = ""
            elif tail[0] == ".":
                for piece in num.split("."):
                    segments.append(("index", piece))
                rest = tail[1:]
            else:
                raise DotTreeError("invalid address %r" % address)
            continue
        dot = rest.find(".")
        part = rest if dot < 0 else rest[:dot]
        rest = "" if dot < 0 else rest[dot + 1:]
        if part == "*":
            segments.append(("wild", part))
        elif LABEL_RE.match(part):
            segments.append(("label", part))
        else:
            raise DotTreeError("invalid segment %r in %r" % (part, address))
    return segments


def convert(raw):
    if re.fullmatch(r"[0-9]+", raw):
        return int(raw)
    return raw


def is_absolute(address):
    segments = parse(address)
    return bool(segments) and segments[0][0] == "label" and segments[0][1].lower() in ROOT_LABELS


def _valid_name(name):
    if name in RESERVED:
        raise DotTreeError("%r is a reserved extension" % name)
    if not LABEL_RE.match(name):
        raise DotTreeError("invalid node name %r" % name)
    return name


class Node:
    kind = "container"

    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = {}
        self.meta = {}
        self.acl = {"read": [], "write": []}
        self.events = []
        self.last_seen = time.time()

    @property
    def address(self):
        parts = []
        node = self
        while node is not None and node.name:
            parts.append(node.name)
            node = node.parent
        return ".".join(reversed(parts))

    def branch(self, name):
        self.children[_valid_name(name)] = child = Node(name, self)
        return child

    def choice(self, name, states, default=None):
        self.children[_valid_name(name)] = child = Choice(name, self, states, default)
        return child

    def leaf(self, name, schema=None):
        self.children[_valid_name(name)] = child = Leaf(name, self, schema)
        return child

    def log(self, value):
        self.last_seen = time.time()
        self.events.append({"ts": round(time.time(), 3), "address": self.address, "value": value})


class State(Node):
    kind = "state"


class Choice(Node):
    kind = "choice"

    def __init__(self, name, parent, states, default=None):
        super().__init__(name, parent)
        if not states:
            raise DotTreeError("choice %r needs at least one state" % name)
        self.default = default or states[0]
        if self.default not in states:
            raise DotTreeError("default %r not in states" % self.default)
        for state in states:
            self.children[state] = State(state, self)
        self.active = self.default

    def activate(self, state):
        if state not in self.children:
            raise DotTreeError("unknown state %r for %s" % (state, self.address))
        self.active = state
        self.log(state)


class Leaf(Node):
    kind = "leaf"

    def __init__(self, name, parent, schema=None):
        super().__init__(name, parent)
        self.value = None
        self.schema_hint = schema

    def set(self, value):
        self.value = value
        self.log(value)


class VObject(Node):
    kind = "vobject"

    def add(self, node):
        self.children[node.name] = node
        return node


class Resolver:
    def __init__(self):
        self.roots = {tld: Node(tld) for tld in ROOT_LABELS}

    def root(self, tld):
        tld = tld.lower()
        if tld not in self.roots:
            raise DotTreeError("unknown root label %r" % tld)
        return self.roots[tld]

    def node(self, address, scope=None):
        pairs, wild = self._resolve_segs(parse(address), scope)
        if wild or len(pairs) != 1 or pairs[0][1] is not None:
            raise DotTreeError("address %r does not name exactly one node" % address)
        return pairs[0][0]

    def read(self, address, scope=None):
        pairs, wild = self._resolve_segs(parse(address), scope)
        if wild:
            return {nd.address: self._read_one(nd, ext) for nd, ext in pairs}
        node, ext = pairs[0]
        return self._read_one(node, ext)

    def write(self, address, scope=None):
        pairs, wild = self._resolve_segs(parse(address), scope)
        results = {}
        for node, ext in pairs:
            results[node.address] = self._apply_write(node, ext)
        if wild:
            return results
        return results[pairs[0][0].address]

    def _resolve_segs(self, segments, scope):
        if segments and segments[0][0] == "label" and segments[0][1].lower() in ROOT_LABELS:
            try:
                return self._walk([self.roots[segments[0][1].lower()]], segments[1:])
            except _NoMatch:
                raise DotTreeError("cannot resolve %r" % _render(segments))
        if not scope:
            raise DotTreeError("relative address %r without scope" % _render(segments))
        for start in scope:
            try:
                return self._walk([start], segments)
            except _NoMatch:
                continue
        raise DotTreeError("cannot resolve %r from scope" % _render(segments))

    def _walk(self, starts, segments):
        pairs = [(node, None) for node in starts]
        wild = False
        i = 0
        n = len(segments)
        while i < n:
            typ, val = segments[i]
            if typ == "wild":
                wild = True
                seen = {}
                for node, _ in pairs:
                    for child in node.children.values():
                        seen[child.address] = child
                if not seen:
                    raise _NoMatch()
                pairs = [(child, None) for child in seen.values()]
                i += 1
                continue
            if typ in ("index", "value"):
                trailing = all(segments[k][0] in ("index", "value") for k in range(i, n))
                nxt = []
                for node, ext in pairs:
                    if ext is not None:
                        raise _NoMatch()
                    if node.kind == "leaf":
                        if not trailing:
                            raise DotTreeError("value must terminate the address")
                        chain = ".".join(segments[k][1] for k in range(i, n))
                        nxt.append((node, ("value", chain)))
                        continue
                    child = node.children.get(val)
                    if child is not None:
                        nxt.append((child, None))
                        continue
                    if trailing and "." in val:
                        landed = _descend_chain(node, val)
                        if landed is not None:
                            nxt.append(landed)
                if not nxt:
                    raise _NoMatch()
                pairs = nxt
                # a leaf that took the whole remaining chain is done; a
                # container descent always steps one segment forward so the
                # following index/value segments still apply — the old
                # "i = n if trailing" shortcut swallowed them, which made
                # `terminal.line.1."hello"` fail and `line.1.2` unresolvable
                done = all(ext is not None for _, ext in pairs)
                i = n if done else i + 1
                continue
            nxt = []
            for node, ext in pairs:
                if ext is not None:
                    raise _NoMatch()
                if val in RESERVED and i == n - 1:
                    nxt.append((node, val))
                    continue
                child = node.children.get(val)
                if child is not None:
                    nxt.append((child, None))
            if not nxt:
                raise _NoMatch()
            pairs = nxt
            i += 1
        return pairs, wild

    def _read_one(self, node, ext):
        if isinstance(ext, tuple) and ext[0] == "value":
            return node.value == convert(ext[1])
        if ext == "meta":
            return dict({"address": node.address, "kind": node.kind}, **node.meta)
        if ext == "schema":
            return self._schema(node)
        if ext == "status":
            return {"address": node.address, "reachable": True,
                    "last_seen_s": round(time.time() - node.last_seen, 3)}
        if ext == "events":
            return list(node.events)
        if ext == "acl":
            return dict(node.acl)
        if node.kind == "leaf":
            return node.value
        if node.kind == "choice":
            return node.active
        if node.kind == "state":
            return node.parent.active == node.name
        if node.kind == "vobject":
            return {name: self._read_one(child, None)
                    for name, child in sorted(node.children.items())}
        return sorted(node.children)

    def _schema(self, node):
        if node.kind == "choice":
            return {"kind": "choice", "states": sorted(node.children),
                    "active": node.active, "default": node.default}
        if node.kind == "leaf":
            data = {"kind": "leaf", "value": node.value}
            if node.schema_hint is not None:
                data["range"] = node.schema_hint
            return data
        return {"kind": node.kind, "children": sorted(node.children)}

    def _apply_write(self, node, ext):
        if isinstance(ext, tuple) and ext[0] == "value":
            if node.kind != "leaf":
                raise DotTreeError("cannot write a value to %s %s" % (node.kind, node.address))
            value = convert(ext[1])
            node.set(value)
            return value
        if ext is not None:
            raise DotTreeError("reserved extension %r is read-only" % ext)
        if node.kind == "state":
            node.parent.activate(node.name)
            return node.parent.active
        if node.kind == "choice":
            node.activate(node.default)
            return node.active
        raise DotTreeError("cannot write to %s %s" % (node.kind, node.address))


def _descend_chain(node, chain):
    """Descend a dotted numeric chain ("10.5" or "1.2") below a container.

    Per SPEC §2.2 a number binds as an index while its parent is a container
    and as ONE tuple value once the parent is a leaf. Returns either
    (node, None) after a full container descent, (leaf, ("value", rest)) when
    the chain lands on a leaf with pieces left over, or None on no match.
    """
    pieces = chain.split(".")
    cur = node
    for j, piece in enumerate(pieces):
        child = cur.children.get(piece)
        if child is None:
            return None
        if child.kind == "leaf":
            rest = ".".join(pieces[j + 1:])
            return (child, ("value", rest)) if rest else (child, None)
        cur = child
    return (cur, None)


def _render(segments):
    return ".".join(val for _, val in segments)
