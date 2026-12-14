package net.jones.dottree

import org.json.JSONObject

/**
 * DotTree native engine — Kotlin port of dottree.py / dottree.js.
 *
 * Lets the Android app run standalone: dotted addresses only, values as
 * part of the address, choices with mutually exclusive states, relative
 * scopes, wildcards, five reserved extensions (.meta .schema .status
 * .events .acl), the full showcase device tree, and a device simulator
 * that feeds the vector display through DotStream — no gateway required.
 */
class Seg(val type: String, val value: String)

class DotTreeError(message: String) : Exception(message)
class NoMatch : Exception()

sealed class Ext
class ReservedExt(val name: String) : Ext()
class ValueExt(val value: String) : Ext()

object DotGrammar {
    val ROOT_LABELS = setOf("com", "net", "org", "io", "gov", "edu")
    val RESERVED = setOf("meta", "schema", "status", "events", "acl")
    val LABEL_RE = Regex("^[A-Za-z][A-Za-z0-9_-]*$")
    val NUM_PREFIX = Regex("^[0-9]+(?:\\.[0-9]+)*")
    private val PURE_INT = Regex("^[0-9]+$")
    private val NUMERIC = Regex("^[0-9]+(\\.[0-9]+)*$")

    fun parse(address: String): List<Seg> {
        val s = address.trim()
        if (s.isEmpty()) throw DotTreeError("empty address")
        if (s.startsWith(".") || s.endsWith(".") || s.contains(".."))
            throw DotTreeError("empty segment in \"$address\"")
        val segments = ArrayList<Seg>()
        var rest = s
        while (rest.isNotEmpty()) {
            if (rest[0] == '"') {
                val end = rest.indexOf('"', 1)
                if (end < 0) throw DotTreeError("unterminated quoted segment in \"$address\"")
                val content = rest.substring(1, end)
                val tail = rest.substring(end + 1)
                if (tail.isEmpty()) {
                    segments.add(Seg("value", content)); rest = ""
                } else if (tail[0] == '.') {
                    segments.add(Seg("label", content)); rest = tail.substring(1)
                } else {
                    throw DotTreeError("unexpected characters after quoted segment in \"$address\"")
                }
                continue
            }
            val m = NUM_PREFIX.find(rest)
            if (m != null) {
                val num = m.value
                val tail = rest.substring(num.length)
                if (tail.isEmpty()) {
                    segments.add(Seg("value", num)); rest = ""
                } else if (tail[0] == '.') {
                    for (piece in num.split(".")) segments.add(Seg("index", piece))
                    rest = tail.substring(1)
                } else {
                    throw DotTreeError("invalid address \"$address\"")
                }
                continue
            }
            val dot = rest.indexOf(".")
            val part = if (dot < 0) rest else rest.substring(0, dot)
            rest = if (dot < 0) "" else rest.substring(dot + 1)
            if (part == "*") segments.add(Seg("wild", part))
            else if (LABEL_RE.matches(part)) segments.add(Seg("label", part))
            else throw DotTreeError("invalid segment \"$part\" in \"$address\"")
        }
        return segments
    }

    fun convert(raw: String): Any =
        if (PURE_INT.matches(raw)) raw.toInt() else raw

    fun isAbsolute(address: String): Boolean {
        val segments = parse(address)
        return segments.isNotEmpty() && segments[0].type == "label" &&
            ROOT_LABELS.contains(segments[0].value.lowercase())
    }

    fun validName(name: String): String {
        if (RESERVED.contains(name)) throw DotTreeError("\"$name\" is a reserved extension")
        if (!LABEL_RE.matches(name)) throw DotTreeError("invalid node name \"$name\"")
        return name
    }

    fun render(segments: List<Seg>): String =
        segments.joinToString(".") { it.value }

    fun valueSegment(value: String): String {
        if (NUMERIC.matches(value) || LABEL_RE.matches(value)) return value
        return "\"" + value.replace("\"", "'") + "\""
    }
}

open class DotNode(val name: String, val parent: DotNode?) {
    var kind = "container"
    val children = LinkedHashMap<String, DotNode>()
    val meta = LinkedHashMap<String, Any?>()
    var aclRead: List<String> = emptyList()
    var aclWrite: List<String> = emptyList()
    val events = ArrayList<String>()
    var lastSeen = System.currentTimeMillis() / 1000.0

    val address: String
        get() {
            val parts = ArrayList<String>()
            var n: DotNode? = this
            while (n != null && n.name.isNotEmpty()) { parts.add(n.name); n = n.parent }
            parts.reverse()
            return parts.joinToString(".")
        }

    fun add(node: DotNode): DotNode {
        children[node.name] = node
        return node
    }

    fun branch(name: String): DotNode = add(DotNode(DotGrammar.validName(name), this))

    fun choice(name: String, states: List<String>, defaultState: String? = null): ChoiceNode {
        val child = ChoiceNode(DotGrammar.validName(name), this, states, defaultState)
        children[name] = child
        return child
    }

    fun leaf(name: String, schema: String? = null): LeafNode {
        val child = LeafNode(name, this, schema)
        children[name] = child
        return child
    }

    fun log(value: Any?) {
        lastSeen = System.currentTimeMillis() / 1000.0
        events.add((System.currentTimeMillis() / 100).toString() + " " + address + " " + value)
        if (events.size > 64) events.removeAt(0)
    }
}

class StateNode(name: String, parent: DotNode) : DotNode(name, parent) {
    init { kind = "state" }
}

class ChoiceNode(
    name: String,
    parent: DotNode,
    states: List<String>,
    defaultState: String?
) : DotNode(name, parent) {
    var default: String
    var active: String

    init {
        kind = "choice"
        if (states.isEmpty()) throw DotTreeError("choice \"$name\" needs at least one state")
        default = defaultState ?: states[0]
        if (!states.contains(default)) throw DotTreeError("default $default not in states")
        for (state in states) children[state] = StateNode(state, this)
        active = default
    }

    fun activate(state: String) {
        if (!children.containsKey(state)) throw DotTreeError("unknown state $state for $address")
        active = state
        log(state)
    }
}

class LeafNode(name: String, parent: DotNode, val schemaHint: String? = null) : DotNode(name, parent) {
    var value: Any? = null

    init { kind = "leaf" }

    fun set(value: Any?) {
        this.value = value
        log(value)
    }
}

class VObjectNode(name: String, parent: DotNode) : DotNode(name, parent) {
    init { kind = "vobject" }
}

class EngineResolver {
    val roots = LinkedHashMap<String, DotNode>()

    init {
        for (tld in DotGrammar.ROOT_LABELS) roots[tld] = DotNode(tld, null)
    }

    fun root(tld: String): DotNode {
        val t = tld.lowercase()
        return roots[t] ?: throw DotTreeError("unknown root label \"$tld\"")
    }

    fun node(address: String, scope: List<DotNode>? = null): DotNode {
        val (pairs, wild) = resolveSegs(DotGrammar.parse(address), scope)
        if (wild || pairs.size != 1 || pairs[0].second != null)
            throw DotTreeError("address \"$address\" does not name exactly one node")
        return pairs[0].first
    }

    fun read(address: String, scope: List<DotNode>? = null): Any? {
        val (pairs, wild) = resolveSegs(DotGrammar.parse(address), scope)
        if (wild) {
            val out = LinkedHashMap<String, Any?>()
            for ((nd, ext) in pairs) out[nd.address] = readOne(nd, ext)
            return out
        }
        val (node, ext) = pairs[0]
        return readOne(node, ext)
    }

    fun write(address: String, scope: List<DotNode>? = null): Any? {
        val (pairs, wild) = resolveSegs(DotGrammar.parse(address), scope)
        val results = LinkedHashMap<String, Any?>()
        for ((nd, ext) in pairs) results[nd.address] = applyWrite(nd, ext)
        if (wild) return results
        return results[pairs[0].first.address]
    }

    fun resolveSegs(segments: List<Seg>, scope: List<DotNode>?): Pair<List<Pair<DotNode, Ext?>>, Boolean> {
        if (segments.isNotEmpty() && segments[0].type == "label" &&
            DotGrammar.ROOT_LABELS.contains(segments[0].value.lowercase())) {
            try {
                return walk(listOf(roots[segments[0].value.lowercase()]!!), segments.subList(1, segments.size))
            } catch (e: NoMatch) {
                throw DotTreeError("cannot resolve " + DotGrammar.render(segments))
            }
        }
        if (scope == null || scope.isEmpty())
            throw DotTreeError("relative address " + DotGrammar.render(segments) + " without scope")
        for (start in scope) {
            try {
                return walk(listOf(start), segments)
            } catch (e: NoMatch) {
            }
        }
        throw DotTreeError("cannot resolve " + DotGrammar.render(segments) + " from scope")
    }

    // Mirror of dottree.py's _descend_chain: a dotted numeric chain binds as
    // indices while the parent is a container and as ONE tuple value once the
    // parent is a leaf. Returns the landed pair, or null on no match.
    private fun descendChain(node: DotNode, chain: String): Pair<DotNode, Ext?>? {
        val pieces = chain.split(".")
        var cur: DotNode = node
        for (j in pieces.indices) {
            val child = cur.children[pieces[j]] ?: return null
            if (child.kind == "leaf") {
                val rest = pieces.subList(j + 1, pieces.size).joinToString(".")
                return if (rest.isNotEmpty()) Pair(child, ValueExt(rest) as Ext) else Pair(child, null)
            }
            cur = child
        }
        return Pair(cur, null)
    }

    fun walk(starts: List<DotNode>, segments: List<Seg>): Pair<List<Pair<DotNode, Ext?>>, Boolean> {
        var pairs: List<Pair<DotNode, Ext?>> = starts.map { Pair(it, null as Ext?) }
        var wild = false
        var i = 0
        val n = segments.size
        while (i < n) {
            val seg = segments[i]
            if (seg.type == "wild") {
                wild = true
                val seen = LinkedHashMap<String, DotNode>()
                for ((node, _) in pairs)
                    for (child in node.children.values) seen[child.address] = child
                if (seen.isEmpty()) throw NoMatch()
                pairs = seen.values.map { Pair(it, null as Ext?) }
                i += 1
                continue
            }
            if (seg.type == "index" || seg.type == "value") {
                val trailing = segments.subList(i, segments.size)
                    .all { it.type == "index" || it.type == "value" }
                val nxt = ArrayList<Pair<DotNode, Ext?>>()
                for ((node, ext) in pairs) {
                    if (ext != null) throw NoMatch()
                    if (node.kind == "leaf") {
                        if (!trailing) throw DotTreeError("value must terminate the address")
                        val chain = segments.subList(i, segments.size).joinToString(".") { it.value }
                        nxt.add(Pair(node, ValueExt(chain) as Ext))
                        continue
                    }
                    val child = node.children[seg.value]
                    if (child != null) { nxt.add(Pair(child, null)); continue }
                    if (trailing && seg.value.contains(".")) {
                        val landed = descendChain(node, seg.value)
                        if (landed != null) nxt.add(landed)
                    }
                }
                if (nxt.isEmpty()) throw NoMatch()
                pairs = nxt
                // a leaf that took the whole remaining chain is done; a
                // container descent always steps one segment forward so the
                // following index/value segments still apply (the old
                // `if (trailing) n` shortcut swallowed them)
                val done = pairs.all { it.second != null }
                i = if (done) n else i + 1
                continue
            }
            val nxt = ArrayList<Pair<DotNode, Ext?>>()
            for ((node, ext) in pairs) {
                if (ext != null) throw NoMatch()
                if (DotGrammar.RESERVED.contains(seg.value) && i == n - 1) {
                    nxt.add(Pair(node, ReservedExt(seg.value) as Ext))
                    continue
                }
                val child = node.children[seg.value]
                if (child != null) nxt.add(Pair(child, null))
            }
            if (nxt.isEmpty()) throw NoMatch()
            pairs = nxt
            i += 1
        }
        return Pair(pairs, wild)
    }

    fun readOne(node: DotNode, ext: Ext?): Any? {
        if (ext is ValueExt) return (node as? LeafNode)?.value == DotGrammar.convert(ext.value)
        if (ext is ReservedExt) {
            return when (ext.name) {
                "meta" -> {
                    val out = LinkedHashMap<String, Any?>()
                    out["address"] = node.address
                    out["kind"] = node.kind
                    for ((k, v) in node.meta) out[k] = v
                    out
                }
                "schema" -> schema(node)
                "status" -> {
                    val now = System.currentTimeMillis() / 1000.0
                    linkedMapOf<String, Any?>(
                        "address" to node.address,
                        "reachable" to true,
                        "last_seen_s" to Math.round((now - node.lastSeen) * 1000) / 1000.0
                    )
                }
                "events" -> node.events.toList()
                "acl" -> linkedMapOf<String, Any?>("read" to node.aclRead, "write" to node.aclWrite)
                else -> null
            }
        }
        return when (node.kind) {
            "leaf" -> (node as LeafNode).value
            "choice" -> (node as ChoiceNode).active
            "state" -> (node.parent as ChoiceNode).active == node.name
            "vobject" -> {
                val out = LinkedHashMap<String, Any?>()
                for (name in node.children.keys.sorted()) out[name] = readOne(node.children[name]!!, null)
                out
            }
            else -> ArrayList(node.children.keys.sorted())
        }
    }

    fun schema(node: DotNode): Map<String, Any?> {
        return when (node.kind) {
            "choice" -> {
                val c = node as ChoiceNode
                linkedMapOf(
                    "kind" to "choice",
                    "states" to ArrayList(c.children.keys.sorted()),
                    "active" to c.active,
                    "default" to c.default
                )
            }
            "leaf" -> {
                val l = node as LeafNode
                val out = LinkedHashMap<String, Any?>()
                out["kind"] = "leaf"
                out["value"] = l.value
                if (l.schemaHint != null) out["range"] = l.schemaHint
                out
            }
            else -> linkedMapOf("kind" to node.kind, "children" to ArrayList(node.children.keys.sorted()))
        }
    }

    fun applyWrite(node: DotNode, ext: Ext?): Any? {
        if (ext is ValueExt) {
            if (node.kind != "leaf")
                throw DotTreeError("cannot write a value to " + node.kind + " " + node.address)
            val value = DotGrammar.convert(ext.value)
            (node as LeafNode).set(value)
            return value
        }
        if (ext is ReservedExt) throw DotTreeError("reserved extension " + ext.name + " is read-only")
        return when (node.kind) {
            "state" -> {
                val choice = node.parent as ChoiceNode
                choice.activate(node.name)
                choice.active
            }
            "choice" -> {
                val choice = node as ChoiceNode
                choice.activate(choice.default)
                choice.active
            }
            else -> throw DotTreeError("cannot write to " + node.kind + " " + node.address)
        }
    }
}

fun fmtAny(v: Any?): String = when (v) {
    null -> "null"
    is Map<*, *> -> v.entries.joinToString(" ") { it.key.toString() + "=" + fmtAny(it.value) }
    is List<*> -> v.joinToString(" ") { fmtAny(it) }
    else -> v.toString()
}

fun buildPhone(resolver: EngineResolver, owner: String = "jones", device: String = "phone"): DotNode {
    val net = resolver.root("net")
    val ownerNode = net.children[owner] ?: net.branch(owner)
    val phone = ownerNode.children[device] ?: ownerNode.branch(device)

    val screen = phone.branch("screen")
    screen.choice("on", listOf("true", "false"), "true")
    screen.leaf("brightness", "[0, 100]").set(80)
    screen.choice("rotation", listOf("auto", "portrait", "landscape"), "auto")
    screen.choice("darkmode", listOf("true", "false"), "false")
    screen.leaf("refresh", "[30, 120]").set(60)
    screen.leaf("width").set(32)
    screen.leaf("height").set(18)
    screen.leaf("density").set(160)
    screen.aclRead = listOf("*")
    screen.aclWrite = listOf("net.$owner.$device", "android.systemui")
    val grid = screen.branch("pixel")
    for (x in 0..31) {
        val col = grid.add(DotNode(x.toString(), grid))
        for (y in 0..17) col.add(DotNode(y.toString(), col)).leaf("color").set("16.16.20")
    }

    val vec = screen.branch("vec")
    val objs = vec.branch("obj")
    for (i in 0..15) {
        val obj = VObjectNode(i.toString(), objs)
        objs.children[i.toString()] = obj
        obj.add(obj.choice("shape", listOf("none", "line", "rect", "circle", "text"), "none"))
        obj.add(obj.leaf("at").apply { set("0.0") })
        obj.add(obj.leaf("size").apply { set("10.10") })
        obj.add(obj.leaf("r").apply { set(8) })
        obj.add(obj.leaf("from").apply { set("0.0") })
        obj.add(obj.leaf("to").apply { set("10.10") })
        obj.add(obj.leaf("text").apply { set("DotTree") })
        obj.add(obj.leaf("color").apply { set("255.210.70") })
        obj.add(obj.leaf("width").apply { set(2) })
        obj.add(obj.leaf("z").apply { set(1) })
        obj.add(obj.choice("visible", listOf("true", "false"), "false"))
    }

    val stream = vec.branch("stream")
    stream.choice("mode", listOf("live", "off"), "live")
    stream.leaf("fps", "[1, 60]").set(2)
    stream.leaf("ttl").set(120)
    stream.leaf("quantize").set(1)
    stream.branch("key").leaf("interval").set(30)
    stream.choice("resync", listOf("request"), "request")
    val stats = stream.branch("stats")
    for (name in listOf("frames", "deltas", "dropped", "resyncs")) stats.leaf(name).set(0)
    val bytes = stats.branch("bytes")
    bytes.leaf("raw").set(0)
    bytes.leaf("wire").set(0)
    stats.leaf("ratio").set(1)

    val cam = phone.branch("cam")
    val back = cam.branch("back")
    back.choice("on", listOf("true", "false"), "false")
    back.choice("torch", listOf("true", "false"), "false")
    back.leaf("zoom", "[1.0, 8.0]").set(1.0)
    back.leaf("fps", "[1, 60]").set(30)
    back.branch("focus").choice("mode", listOf("auto", "macro", "continuous"), "auto")
    val capture = back.branch("capture")
    capture.choice("photo", listOf("start"), "start")
    capture.branch("last").leaf("data")
    val front = cam.branch("front")
    front.choice("on", listOf("true", "false"), "false")
    back.meta["sensor"] = "12MP"
    back.meta["flash"] = true
    front.meta["sensor"] = "8MP"
    front.meta["flash"] = false

    val audio = phone.branch("audio")
    val mic = audio.branch("mic")
    mic.choice("mute", listOf("true", "false"), "false")
    mic.leaf("gain", "[0, 100]").set(70)
    mic.leaf("level").set(0.0)
    val speaker = audio.branch("speaker")
    speaker.leaf("volume", "[0, 100]").set(60)
    audio.choice("route", listOf("earpiece", "speaker", "bluetooth"), "speaker")

    val sensor = phone.branch("sensor")
    val accel = sensor.branch("accel")
    accel.leaf("reading").set("0.00.0.00.-9.81")
    accel.leaf("rate", "[1, 200]").set(50)
    val gyro = sensor.branch("gyro")
    gyro.leaf("reading").set("0.0.0")
    gyro.leaf("rate", "[1, 200]").set(50)
    sensor.branch("proximity").leaf("cm").set(8)
    sensor.branch("light").leaf("lux").set(120)
    sensor.branch("pressure").leaf("hpa").set(1013.25)
    sensor.branch("orientation").leaf("reading").set("0.0.0")
    val gps = sensor.branch("gps")
    gps.choice("on", listOf("true", "false"), "true")
    val location = gps.branch("location")
    location.leaf("lat").set(52.3712)
    location.leaf("lon").set(4.8951)

    val radio = phone.branch("radio")
    val wifi = radio.branch("wifi")
    wifi.choice("on", listOf("true", "false"), "true")
    val homeNet = wifi.branch("home-5g")
    homeNet.choice("connected", listOf("true", "false"), "true")
    homeNet.meta["ssid"] = "home-5g"
    homeNet.meta["band"] = "5GHz"
    val bt = radio.branch("bt")
    bt.choice("on", listOf("true", "false"), "true")
    bt.choice("connected", listOf("true", "false"), "false")
    bt.meta["transport"] = "BLE"
    val nfc = radio.branch("nfc")
    nfc.choice("on", listOf("true", "false"), "false")
    nfc.meta["mode"] = "reader"

    val telephony = phone.branch("telephony")
    telephony.choice("state", listOf("idle", "ringing", "offhook"), "idle")
    telephony.leaf("signal", "[0, 4]").set(3)
    telephony.choice("data", listOf("on", "off"), "on")

    val haptic = phone.branch("haptic")
    haptic.leaf("intensity", "[0, 100]").set(50)
    haptic.choice("vibrate", listOf("start"), "start")

    val notif = phone.branch("notif")
    notif.leaf("count").set(0)
    notif.choice("sound", listOf("on", "off"), "on")
    notif.choice("clear", listOf("start"), "start")

    val userInput = phone.branch("input")
    val touch = userInput.branch("touch")
    touch.leaf("x").set(0)
    touch.leaf("y").set(0)
    touch.choice("down", listOf("true", "false"), "false")
    userInput.choice("back", listOf("press"), "press")

    phone.branch("clipboard").leaf("text").set("")

    val terminal = phone.branch("terminal")
    terminal.leaf("prompt").set("dottree>")
    val termLine = terminal.branch("line")
    for (i in 1..8) termLine.leaf(i.toString()).set("")

    val power = phone.branch("power")
    power.branch("battery").leaf("level", "[0, 100]").set(87)
    power.choice("charging", listOf("fast", "slow", "off"), "off")
    power.choice("saver", listOf("true", "false"), "false")
    power.choice("usb", listOf("connected", "disconnected"), "disconnected")

    val android = phone.branch("android")
    val apps = android.branch("perms").branch("app")
    for (pkg in listOf("com.instagram", "com.spotify", "com.maps")) {
        val app = apps.add(DotNode(pkg, apps))
        app.branch("cam").choice("granted", listOf("true", "false"), "false")
        app.branch("mic").choice("granted", listOf("true", "false"), "false")
        app.branch("location").choice("granted", listOf("true", "false"), "false")
        app.aclRead = listOf("*")
        app.aclWrite = listOf("app:$pkg")
    }
    return phone
}

class TickResult(val packet: JSONObject, val deliverAt: Long)

class DeviceSimulator(private val resolver: EngineResolver, private val prefix: String) {

    val encoder = DotStreamEncoder()
    var remoteDropped = 0
    var remoteResyncs = 0
    var lateChance = 0.06

    private val rnd = java.util.Random()
    private var nextTick = 0L
    private var resyncSeen = 0

    fun requestKeyframe() {
        encoder.requestKey = true
    }

    fun tick(nowMs: Long): TickResult? {
        return try {
            val fps = read("$prefix.screen.vec.stream.fps")?.toDoubleOrNull() ?: 2.0
            val ttl = read("$prefix.screen.vec.stream.ttl")?.toDoubleOrNull() ?: 120.0
            val key = read("$prefix.screen.vec.stream.key.interval")?.toDoubleOrNull() ?: 30.0
            encoder.configure(keyInterval = key.toInt(), ttlMs = ttl.toInt())
            if (nowMs < nextTick) return null
            nextTick = nowMs + 1000L / fps.toInt().coerceIn(1, 60)
            checkResync()
            val packet: TickResult? = if (read("$prefix.screen.vec.stream.mode") == "live") {
                val pkt = encoder.encode(buildFrame(nowMs), nowMs)
                if (pkt == null) null
                else {
                    val jitter = rnd.nextDouble()
                    val deliverAt = if (jitter < lateChance) nowMs + ttl.toLong() + 5 else nowMs + (jitter * 30).toLong()
                    TickResult(pkt, deliverAt)
                }
            } else {
                applyDirect(buildFrame(nowMs))
                null
            }
            writeStats()
            sensorNoise()
            packet
        } catch (e: Exception) {
            null
        }
    }

    private fun checkResync() {
        val resync = resolver.node("$prefix.screen.vec.stream.resync")
        if (resync.events.size > resyncSeen) {
            resyncSeen = resync.events.size
            encoder.requestKey = true
        }
    }

    private fun buildFrame(nowMs: Long): Map<String, Map<String, String>> {
        val t = nowMs / 1000.0
        val x = 16 + Math.round(12 * Math.sin(t / 2.0))
        val y = 9 + Math.round(6 * Math.cos(t / 3.0))
        val radius = 4 + Math.round(2 * Math.abs(Math.sin(t / 1.5)))
        val frame = LinkedHashMap<String, Map<String, String>>()
        frame["0"] = linkedMapOf(
            "shape" to "circle", "color" to "255.80.0", "width" to "2", "z" to "1",
            "visible" to "true", "at" to "$x.$y", "r" to radius.toString()
        )
        for (i in 1..8) {
            val value = read("$prefix.terminal.line.$i") ?: ""
            frame[(7 + i).toString()] = linkedMapOf(
                "shape" to "text", "text" to value, "at" to "1." + (2 + i * 2),
                "color" to "150.220.150", "width" to "2", "z" to "5",
                "visible" to if (value.isEmpty()) "false" else "true"
            )
        }
        return frame
    }

    private fun applyDirect(frame: Map<String, Map<String, String>>) {
        for ((obj, props) in frame) {
            for ((prop, value) in props) {
                try {
                    resolver.write("$prefix.screen.vec.obj.$obj.$prop." + DotGrammar.valueSegment(value))
                } catch (e: Exception) {
                }
            }
        }
    }

    private fun writeStats() {
        stat("frames", encoder.frames)
        stat("deltas", encoder.deltas)
        stat("dropped", remoteDropped)
        stat("resyncs", remoteResyncs)
        stat("ratio", encoder.ratio)
        try {
            (resolver.node("$prefix.screen.vec.stream.stats.bytes.raw") as? LeafNode)?.set(encoder.bytesRaw)
            (resolver.node("$prefix.screen.vec.stream.stats.bytes.wire") as? LeafNode)?.set(encoder.bytesWire)
        } catch (e: Exception) {
        }
    }

    private fun stat(name: String, value: Any?) {
        try {
            (resolver.node("$prefix.screen.vec.stream.stats.$name") as? LeafNode)?.set(value)
        } catch (e: Exception) {
        }
    }

    private fun sensorNoise() {
        val muted = read("$prefix.audio.mic.mute") == "true"
        val level = if (muted) 0.0 else Math.round((8.0 + rnd.nextDouble() * 47.0) * 10.0) / 10.0
        setLeaf("$prefix.audio.mic.level", level)
        setLeaf(
            "$prefix.sensor.accel.reading",
            String.format(java.util.Locale.US, "%.2f.%.2f.-9.81", rnd.nextDouble() * 4 - 2, rnd.nextDouble() * 4 - 2)
        )
        setLeaf(
            "$prefix.sensor.gyro.reading",
            String.format(java.util.Locale.US, "%.2f.%.2f.%.2f",
                rnd.nextDouble() * 2 - 1, rnd.nextDouble() * 2 - 1, rnd.nextDouble() * 2 - 1)
        )
        setLeaf("$prefix.sensor.light.lux", Math.round((50.0 + rnd.nextDouble() * 250.0) * 10.0) / 10.0)
        setLeaf("$prefix.telephony.signal", 1 + rnd.nextInt(4))
        val battery = resolver.node("$prefix.power.battery.level") as? LeafNode ?: return
        val cur = (battery.value as? Int) ?: 87
        if (rnd.nextInt(100) < 15 && cur > 5) battery.set(cur - 1)
    }

    private fun setLeaf(address: String, value: Any?) {
        try {
            (resolver.node(address) as? LeafNode)?.set(value)
        } catch (e: Exception) {
        }
    }

    private fun read(address: String): String? = try {
        when (val v = resolver.read(address)) {
            null -> null
            is Map<*, *> -> null
            is List<*> -> null
            else -> v.toString()
        }
    } catch (e: Exception) {
        null
    }
}

class DotTreeEngine(root: String = "net.jones.phone") {

    val resolver = EngineResolver()
    val simulator = DeviceSimulator(resolver, root)
    private val slots = ArrayList<LeafNode>(8)

    init {
        val parts = root.split(".")
        buildPhone(
            resolver,
            if (parts.size > 1) parts[1] else "jones",
            if (parts.size > 2) parts[2] else "phone"
        )
        val line = resolver.node("$root.terminal.line")
        for (i in 1..8) slots.add(line.children[i.toString()] as LeafNode)
    }

    fun read(address: String): String? = try {
        fmtAny(resolver.read(address))
    } catch (e: Exception) {
        null
    }

    fun write(address: String, value: String): String? = try {
        fmtAny(resolver.write(address + "." + DotGrammar.valueSegment(value)))
    } catch (e: Exception) {
        null
    }

    fun term(line: String) {
        for (i in 0..6) slots[i].set(slots[i + 1].value)
        slots[7].set(line)
    }
}
