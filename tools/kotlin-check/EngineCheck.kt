// DotTree native engine smoke test — exercises the Kotlin port the same way
// the page's live suite and the Python unittest battery do: grammar, choice
// semantics, values as terminal segments, quoted segments, reserved
// extensions, wildcards, relative scope, the device tree, terminal slots,
// and a full Simulator -> DotStreamEncoder -> DotStreamDecoder run with
// drop-late delivery and stats.
import net.jones.dottree.DotGrammar
import net.jones.dottree.DotStreamDecoder
import net.jones.dottree.DotTreeEngine
import net.jones.dottree.DotTreeError
import org.json.JSONObject

var failures = 0

fun check(name: String, cond: Boolean, extra: String = "") {
    if (cond) println("ok $name")
    else { failures += 1; println("FAIL $name $extra") }
}

fun main(args: Array<String>) {
    if (args.size >= 2 && args[0] == "conform") {
        runConformance(args[1])
        return
    }
    runChecks()
}

fun runChecks() {
    val engine = DotTreeEngine("net.jones.phone")
    val r = engine.resolver
    val p = "net.jones.phone"

    check("tree built", (r.read(p + ".screen.brightness") as Int) == 80)
    check("choice default", r.read(p + ".screen.on") == "true")

    r.write(p + ".screen.on.false")
    check("switch off", r.read(p + ".screen.on") == "false")
    r.write(p + ".screen.on.true")
    check("switch on", r.read(p + ".screen.on") == "true")

    check("brightness write", (r.write(p + ".screen.brightness.55") as Int) == 55)
    check("brightness read", (r.read(p + ".screen.brightness") as Int) == 55)
    check("state bool", r.read(p + ".screen.on.true") == true)

    check("meta", (r.read(p + ".cam.back.meta") as Map<*, *>)["sensor"] == "12MP")
    val schema = r.read(p + ".screen.rotation.schema") as Map<*, *>
    check("schema", schema["kind"] == "choice" && (schema["states"] as List<*>).size == 3)
    check("status", (r.read(p + ".audio.mic.level.status") as Map<*, *>)["reachable"] == true)
    check("events", (r.read(p + ".screen.on.events") as List<*>).isNotEmpty())
    check("acl", (r.read(p + ".screen.acl") as Map<*, *>)["read"] == listOf("*"))

    var reservedThrown = false
    try { r.write(p + ".screen.meta") } catch (e: DotTreeError) { reservedThrown = true }
    check("reserved read-only", reservedThrown)

    var valueToContainerThrown = false
    try { r.write(p + ".screen.pixel.55") } catch (e: DotTreeError) { valueToContainerThrown = true }
    check("value must hit leaf", valueToContainerThrown)

    val wildcard = r.read(p + ".radio.*.on") as Map<*, *>
    check("wildcard", wildcard.size == 3)

    val room = r.node(p + ".radio")
    check("relative scope", r.read("wifi.on", listOf(room)) == "true")

    check("pixel index address", r.read(p + ".screen.pixel.10.5.color") == "16.16.20")

    engine.write(p + ".clipboard.text", "hello dot world")
    check("quoted value", r.read(p + ".clipboard.text") == "hello dot world")

    check("bad address null", engine.read("net.jones.phone.nope") == null)
    check("empty address null", engine.read("") == null)
    check("double dot null", engine.read("net.jones.phone..on") == null)

    for (i in 1..9) engine.term("line $i")
    check("term shift", r.read(p + ".terminal.line.8") == "line 9")
    check("term shift 2", r.read(p + ".terminal.line.7") == "line 8")

    val decoder = DotStreamDecoder()
    engine.simulator.lateChance = 0.0
    var now = 1_000_000L
    var sawKey = false
    var sawDelta = false
    var packets = 0
    var drops = 0
    var lateDone = false
    var roundtripChecked = false
    for (step in 0 until 120) {
        now += 100
        val tick = engine.simulator.tick(now)
        if (tick != null) {
            packets += 1
            val onWire = JSONObject(tick.packet.toString())
            if (!roundtripChecked) {
                roundtripChecked = true
                check("json roundtrip", onWire.getLong("t") == tick.packet.getLong("t") &&
                    onWire.getLong("ttl") == tick.packet.getLong("ttl") &&
                    onWire.getInt("k") == tick.packet.getInt("k"))
            }
            if (onWire.getInt("k") == 1) sawKey = true else sawDelta = true
            val deliverAt = if (!lateDone && step >= 40) {
                lateDone = true
                now + onWire.getLong("ttl") + 5
            } else tick.deliverAt
            if (decoder.decode(onWire, deliverAt) == null) drops += 1
            if (decoder.consumeRequestKey()) engine.simulator.requestKeyframe()
        }
        engine.simulator.remoteDropped = decoder.dropped
        engine.simulator.remoteResyncs = decoder.resyncs
    }
    check("packets produced", packets > 10)
    check("keyframe seen", sawKey)
    check("delta seen", sawDelta)
    check("late packet delivered", lateDone)
    check("late packet dropped", decoder.dropped == 1 && drops == 1)
    check("resync counted", decoder.resyncs == 1)

    val state = decoder.state
    check("circle rendered", state["0"]?.get("shape") == "circle")
    check("circle color quantized", state["0"]?.get("color") == "255.80.0")
    check("terminal text streamed", state["15"]?.get("text").toString().contains("line"))
    check("terminal obj visible", state["15"]?.get("visible") == "true")
    check("terminal obj at", state["15"]?.get("at") == "1.18")

    check("stats frames", (r.read(p + ".screen.vec.stream.stats.frames") as Int) > 0)
    check("stats deltas", (r.read(p + ".screen.vec.stream.stats.deltas") as Int) > 0)
    check("stats dropped", (r.read(p + ".screen.vec.stream.stats.dropped") as Int) == 1)
    check("stats ratio", (r.read(p + ".screen.vec.stream.stats.ratio") as Double) < 1.0)

    check("engine read", engine.read(p + ".audio.speaker.volume") == "60")
    check("engine write", engine.write(p + ".audio.speaker.volume", "42") == "42")

    r.write(p + ".screen.vec.stream.mode.off")
    val offTick = engine.simulator.tick(now + 10_000)
    check("off mode direct", offTick == null && r.read(p + ".screen.vec.obj.0.shape") == "circle")
    r.write(p + ".screen.vec.stream.mode.live")

    println(if (failures == 0) "ALL PASS" else "$failures FAILURES")
    if (failures > 0) kotlin.system.exitProcess(1)
}
