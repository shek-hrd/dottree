package net.jones.dottree

import org.json.JSONObject

/**
 * Receiver side of DotStream, the real-time vector protocol: packets carry a
 * timestamp and a TTL; anything that arrives late is dropped and a keyframe
 * is requested instead of rendering stale geometry.
 */
class DotStreamDecoder {

    var state = mutableMapOf<String, MutableMap<String, String>>()
        private set

    @Volatile var requestKey = false
        private set

    fun consumeRequestKey(): Boolean {
        val requested = requestKey
        requestKey = false
        return requested
    }

    var dropped = 0
        private set
    var resyncs = 0
        private set
    var frames = 0
        private set

    fun decode(packet: JSONObject, nowMs: Long): Map<String, Map<String, String>>? {
        if (nowMs > packet.getLong("t") + packet.getLong("ttl")) {
            dropped += 1
            resyncs += 1
            requestKey = true
            return null
        }
        frames += 1
        val data = packet.getJSONObject("d")
        val keys = data.keys()
        if (packet.getInt("k") == 1) {
            state.clear()
        }
        while (keys.hasNext()) {
            val obj = keys.next()
            val props = data.getJSONObject(obj)
            val map = state.getOrPut(obj) { mutableMapOf() }
            for (prop in props.keys()) {
                val v = props.get(prop)
                map[prop] = if (v is org.json.JSONArray)
                    (0 until v.length()).joinToString(".") { dim(v.getDouble(it)) }
                else v.toString()
            }
        }
        return state
    }

    private fun dim(d: Double): String =
        if (d == Math.floor(d)) d.toLong().toString() else "%.2f".format(d).trimEnd('0').trimEnd('.')
}

/**
 * Sender side of DotStream: change-based compression of multidimensional
 * vector frames. Only properties that changed since the last delivered
 * frame go on the wire; every DEFAULT_KEY_INTERVAL frames, on request, or
 * when the delta is empty the packet is a keyframe. Dot-tuple values are
 * quantized per dimension; plain strings pass through untouched.
 */
class DotStreamEncoder(
    keyInterval: Int = DEFAULT_KEY_INTERVAL,
    ttlMs: Int = DEFAULT_TTL_MS,
    quantize: Int = DEFAULT_QUANTIZE
) {
    var keyInterval = maxOf(1, keyInterval)
    var ttlMs = maxOf(1, ttlMs)
    var quantize = maxOf(1, quantize)

    @Volatile var requestKey = false

    var frames = 0
        private set
    var keys = 0
        private set
    var deltas = 0
        private set
    var bytesRaw = 0L
        private set
    var bytesWire = 0L
        private set

    val ratio: Double
        get() = if (bytesRaw == 0L) 1.0 else Math.round(1000.0 * bytesWire / bytesRaw) / 1000.0

    private val state = LinkedHashMap<String, MutableMap<String, String>>()
    private var framesSinceKey = 0

    fun configure(keyInterval: Int? = null, ttlMs: Int? = null, quantize: Int? = null) {
        if (keyInterval != null) this.keyInterval = maxOf(1, keyInterval)
        if (ttlMs != null) this.ttlMs = maxOf(1, ttlMs)
        if (quantize != null) this.quantize = maxOf(1, quantize)
    }

    fun encode(frame: Map<String, Map<String, String>>, nowMs: Long): JSONObject? {
        val full = normalize(frame)
        val raw = LinkedHashMap<String, Map<String, String>>()
        for ((obj, props) in full) raw[obj] = LinkedHashMap(props)
        frames += 1
        bytesRaw += jsonOf(raw).toString().toByteArray(Charsets.UTF_8).size

        framesSinceKey += 1
        val forceKey = requestKey || state.isEmpty() || framesSinceKey >= keyInterval
        requestKey = false

        val payload: Map<String, Map<String, String>>
        val key: Int
        if (forceKey) {
            payload = full
            key = 1
            keys += 1
            framesSinceKey = 0
        } else {
            val delta = LinkedHashMap<String, Map<String, String>>()
            for ((obj, props) in full) {
                val old = state[obj]
                if (old == null) {
                    delta[obj] = props
                    continue
                }
                val changed = LinkedHashMap<String, String>()
                for ((p, v) in props) if (old[p] != v) changed[p] = v
                if (changed.isNotEmpty()) delta[obj] = changed
            }
            if (delta.isEmpty()) {
                replaceState(raw)
                return null
            }
            payload = delta
            key = 0
            deltas += 1
        }

        val packet = JSONObject().put("t", nowMs).put("ttl", ttlMs.toLong()).put("k", key).put("d", jsonOf(payload))
        bytesWire += packet.toString().toByteArray(Charsets.UTF_8).size
        replaceState(raw)
        return packet
    }

    private fun replaceState(raw: LinkedHashMap<String, Map<String, String>>) {
        state.clear()
        for ((obj, props) in raw) state[obj] = LinkedHashMap(props)
    }

    private fun jsonOf(frame: Map<String, Map<String, String>>): JSONObject {
        val out = JSONObject()
        for ((obj, props) in frame) {
            val jo = JSONObject()
            for ((p, v) in props) jo.put(p, v)
            out.put(obj, jo)
        }
        return out
    }

    private fun normalize(frame: Map<String, Map<String, String>>): Map<String, Map<String, String>> {
        val out = LinkedHashMap<String, MutableMap<String, String>>()
        for ((obj, props) in frame) {
            val m = LinkedHashMap<String, String>()
            for ((p, v) in props) m[p] = quantized(v)
            out[obj] = m
        }
        return out
    }

    private fun quantized(value: String): String {
        val parts = value.split(".")
        if (parts.isEmpty()) return value
        val dims = ArrayList<Double>(parts.size)
        for (p in parts) {
            val d = p.toDoubleOrNull() ?: return value
            // NaN/Infinity parse on the JVM but are not geometry — treat the
            // value as opaque text, matching dottree.py
            if (!d.isFinite() || d < 0) return value
            dims.add(d)
        }
        return dims.joinToString(".") { fmt((Math.round(it / quantize) * quantize).toDouble()) }
    }

    private fun fmt(d: Double): String =
        if (Math.abs(d - Math.round(d)) < 1e-9) Math.round(d).toString()
        else String.format(java.util.Locale.US, "%.2f", d).trimEnd('0').trimEnd('.')

    companion object {
        const val DEFAULT_TTL_MS = 120
        const val DEFAULT_KEY_INTERVAL = 30
        const val DEFAULT_QUANTIZE = 1
    }
}
