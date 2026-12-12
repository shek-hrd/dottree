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
