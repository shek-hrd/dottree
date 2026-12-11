# DotTree — A Worldwide Dotted Addressing Architecture
**Working name:** DotTree
**Status:** Draft v0.1
**Audience:** Any AI or engineer implementing or interacting with the system.

---

## 1. Summary

DotTree is a single, worldwide, hierarchical address space for **everything that can be
discovered, read, or changed**: devices, services, business objects, data, commands.
An address is a sequence of labels separated only by dots (`.`). No slashes, no query
strings, no key/value syntax, no other characters.

The value of a thing is part of its address: `…light.ceiling.on.true` asserts the state
"on". Reading and writing use the **identical address**. The whole system — discovery,
introspection, control — is done by naming.

The tree is rooted in DNS: the head of an absolute address is a public domain label
(`com`, `net`, `org`, …), written root-first, so ownership, delegation, and caching
reuse existing DNS infrastructure.

---

## 2. Core model

### 2.1 Node kinds (exactly three)

| Kind | Has children? | Holds a value? | Reading it returns |
|---|---|---|---|
| **Container** | yes | no | list of children |
| **Choice** | yes (mutually exclusive states) | no | name of the currently active child |
| **Leaf** | no | yes | its value |

- A **Choice**'s children are its possible states. Writing to one child makes it the
  active state and implicitly de-asserts all siblings.
- A boolean is a Choice with two children (`true` / `false`). Writing to the Choice
  itself sets its **affirmative default** child (the child named like the node's
  natural affirmative, e.g. `on` → `on.true`).
- A **Leaf**'s value is always the **last** segment of an address. Nothing exists
  below a value.

### 2.2 Address grammar (ABNF)

```abnf
address      = absolute / relative
absolute     = root-label 1*("." segment)        ; head is a public root label
relative     = segment *("." segment)
segment      = label / index / value / wildcard
label        = ALPHA *( ALPHA / DIGIT / "-" / "_" ) / quoted
index        = 1*DIGIT                            ; numeric mid-address: coordinates, frames, timestamps
value        = number / quoted                    ; terminates the address
number       = 1*DIGIT *( "." 1*DIGIT )          ; dot-decimal = ONE value (21.5, 49.90, 255.0.0)
                                                  ; stored verbatim — decimal vs tuple is the leaf schema's call
quoted       = %x22 *( chars-without-quote ) %x22 ; opaque segment, may contain dots ("com.instagram")
wildcard     = "*"
```

**Index vs value rule:** a number is a *value* only when it terminates the address
and its parent is a Leaf; everywhere else a number is an *index* (same role as a
label). A trailing numeric chain binds as ONE tuple value when the parent is a
Leaf (`color.255.0.0`), and as nested indices when the parent is a Container
(`pixel.540.960`).

### 2.3 Hard invariants

1. The dot is the **only** structural character. No `/`, `?`, `=`, `&`, `#`, spaces.
2. No empty segments — dots are never adjacent, never leading, never trailing.
3. A value terminates the address; nothing exists below it. Numbers elsewhere
   are indices, never values.
4. One namespace worldwide, rooted in public root labels.
5. Read address == write address. No separate command syntax.
6. Every node implements the reserved extensions (§5) — everything is self-describing.

---

## 3. Resolution

### 3.1 Absolute vs relative

- An address whose head is a **public root label** (`com`, `net`, `org`, `io`, …) is
  **absolute** and resolves from the tree root. Example:
  `net.jones.home.ground.livingroom.light.ceiling.on`
- Any other address is **relative** and resolves against the requester's **scope**.

### 3.2 Scope stack

A requester (app, wall panel, service) carries a scope: an address prefix it is
"inside of", e.g. `net.jones.home.ground.livingroom`.

Resolution of a relative address:

1. Try to match the head segment against children of the current scope.
2. If no match, move the scope **up one level** and retry.
3. If the root is reached without a match, the address **fails to resolve** —
   it can never accidentally address a foreign subtree.

### 3.3 Wildcards

`*` matches one segment at its position and rides the tree like any segment:

```
net.jones.home.*.light.on            all lights, all floors
light.*.on                           (scoped to a room) all lights in the room
light.*.on.false                     group write: every matched light off
```

---

## 4. Read / write semantics

| Operation | Address form | Meaning |
|---|---|---|
| Read | `…ceiling.on` | returns active child (`true`) |
| Write state | `…ceiling.on.true` | assert state; de-assert siblings |
| Write default | `…ceiling.on` (write) | assert the affirmative default |
| Write value | `…ceiling.brightness.45` | set leaf value |
| Group write | `…light.*.on.false` | write to every match |
| List | `…light` (read) | children |
| Command | `…coffee.program.espresso.start` | a transient state the target reacts to — same grammar as any state |

Every write emits an event (§5 `.events`).

---

## 5. Reserved extensions (standard on every node)

| Extension | Returns |
|---|---|
| `.meta` | name, type, location, owner, firmware/version |
| `.schema` | legal children / states / value ranges |
| `.status` | reachability, health, last-seen |
| `.events` | recent state changes (each event addressable by timestamp path) |
| `.acl` | who may read / write this node (principals, app packages, scopes) |

These names are reserved and cannot be overridden by domain-specific children.

---

## 6. DNS mapping

An absolute address is written **root-first**; the resolver reverses the labels and
maps onto DNS delegation:

```
net.jones.home.ground.livingroom.light.ceiling
   → DNS name  ceiling.light.livingroom.ground.home.jones.net
```

State, schema, and control data ride in the zone's records; transport is an
implementation detail and never appears in an address.

---

## 7. Worked example — one light, complete life cycle

Full address: `net.jones.home.ground.livingroom.light.ceiling`

```
# discover (from anywhere on the internet)
…ceiling.meta      → { type: "light.dimmable", room: "livingroom", firmware: "2.4.1" }
…ceiling.schema    → { on: [true,false], brightness: 0–100, color: [warm,neutral,cool] }

# read
…ceiling.on        → true
…ceiling.brightness → 80

# control
…ceiling.on.false            turn off
…ceiling.on.true             turn on
…ceiling.brightness.45       dim to 45%

# relative, from a panel scoped to the room
light.ceiling.on             → true
light.ceiling.on.false       turn off
light.*.on.false             every light in the room off

# health
light.ceiling.status         → { reachable: true, last_seen: "2s ago" }
```

---

## 8. Hardware addressing — the Android profile

Every Android device publishes the same subtree skeleton, so any client can drive
any device from the name alone:

```
net.jones.phone
├ screen      on · brightness · rotation · darkmode · refresh
│             pixel.<x>.<y>.color.<R.G.B[.A]>     indices, not values
│             region / group ops via wildcards:   pixel.*.*.color.0.0.0
│   vec       vector display list, composited over the raster by the renderer
│             obj.<id> → shape · at · size · r · from · to · text
│                         color · width · z · visible
├ cam         back · front → on · torch · zoom · focus.mode
│             capture.photo (command) · capture.last.data · frames by timestamp index
├ audio       mic (mute · gain · level) · speaker.volume · route
├ sensor      accel.reading (x.y.z tuple) · gps.location · light · prox · fingerprint
├ radio       wifi (scan · net."ssid".connected) · bt · cellular · nfc
├ power       battery.level · charging · saver
└ android     perms.app."com.package".cam|mic|location.granted · doze · notif.count
```

- Colors are dot-decimal tuple values (`255.0.0`, with optional alpha `255.0.0.128`);
  named colors remain Choices (`…color.warm`).
- Timestamps and coordinates are index chains, so a frame, a sensor reading, or a
  log line is itself an address.
- Permissions are nodes: an app's scope is its package, and write access is
  checked against `.acl` — Android's permission model expressed as addresses.
- Continuous-value leaf writes are valid; a value-terminated read is a predicate
  (`…brightness.45` read → `true` iff brightness is 45).

### Vector display (`screen.vec`)

The screen has two compositing layers under one node: the raster
(`screen.pixel.<x>.<y>.color`) and the vector display list (`screen.vec.obj.<id>`).

- A vector object is a node whose kind is **`vobject`**; every property is a child
  address: `shape` (Choice: none/line/rect/circle/text), `at`, `size`, `r`, `from`,
  `to`, `text`, `color`, `width`, `z`, `visible`.
- **There is no draw API.** A property write *is* the render instruction: the
  renderer subscribes to `.events` (or polls) and recomposites. Editing one
  property of one object is one dotted write: `screen.vec.obj.7.at.16.9`.
- Reading a `vobject` returns a **flat property map** — one read feeds a renderer.
- Group ops are the batch API: `screen.vec.obj.*.visible.false` clears the
  display list; `obj.*.color.0.0.0` recolors everything.
- Object ids come from a fixed pool published via `.schema`; `z` orders compositing.
- Device-driven animation is just the device writing the same addresses — a
  bouncing circle and a user moving a shape are indistinguishable in `.events`.

## 9. Design test (applies to every future rule)

> A stranger with only the name must be able to reach the thing, and a local user
> must be able to say less because their context already knows — **without ever
> introducing a new character.**
