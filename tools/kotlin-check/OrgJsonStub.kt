// Minimal org.json stub — compile/runtime substitute for the Android org.json
// classes used by the DotTree engine (JSONObject/JSONArray surface only).
// NOT part of the app build; used by tools/kotlin-check to compile and run
// the engine on a plain JVM before it ever reaches a device.
package org.json

class JSONException(message: String) : Exception(message)

class JSONObject {
    val map = LinkedHashMap<String, Any?>()

    constructor()

    constructor(text: String) {
        val p = Parser(text)
        p.skipWs()
        val v = p.parseValue()
        p.skipWs()
        if (v !is JSONObject || p.i != text.length) throw JSONException("not a JSON object")
        v.map.forEach { (k, value) -> map[k] = value }
    }

    fun put(name: String, value: Any?): JSONObject {
        map[name] = value
        return this
    }

    fun get(name: String): Any? = map[name] ?: throw JSONException("no such key: $name")
    fun has(name: String): Boolean = map.containsKey(name)
    fun keys(): Iterator<String> = map.keys.iterator()
    fun getLong(name: String): Long = (get(name) as Number).toLong()
    fun getInt(name: String): Int = (get(name) as Number).toInt()
    fun getJSONObject(name: String): JSONObject = get(name) as JSONObject
    fun getJSONArray(name: String): JSONArray = get(name) as JSONArray

    override fun toString(): String {
        val sb = StringBuilder("{")
        var first = true
        for ((k, v) in map) {
            if (!first) sb.append(",")
            first = false
            sb.append(Parser.quote(k)).append(":").append(Parser.valueString(v))
        }
        sb.append("}")
        return sb.toString()
    }

    class Parser(val s: String) {
        var i = 0

        fun skipWs() {
            while (i < s.length && s[i].isWhitespace()) i++
        }

        fun parseValue(): Any? {
            skipWs()
            when (s[i]) {
                '{' -> {
                    i++
                    val obj = JSONObject()
                    skipWs()
                    if (i < s.length && s[i] == '}') { i++; return obj }
                    while (true) {
                        skipWs()
                        val key = parseString()
                        skipWs()
                        if (i >= s.length || s[i] != ':') throw JSONException("expected :")
                        i++
                        obj.map[key] = parseValue()
                        skipWs()
                        when {
                            i < s.length && s[i] == ',' -> { i++; continue }
                            i < s.length && s[i] == '}' -> { i++; return obj }
                            else -> throw JSONException("bad object")
                        }
                    }
                }
                '[' -> {
                    i++
                    val arr = JSONArray()
                    skipWs()
                    if (i < s.length && s[i] == ']') { i++; return arr }
                    while (true) {
                        arr.list.add(parseValue())
                        skipWs()
                        when {
                            i < s.length && s[i] == ',' -> { i++; continue }
                            i < s.length && s[i] == ']' -> { i++; return arr }
                            else -> throw JSONException("bad array")
                        }
                    }
                }
                '"' -> return parseString()
                't' -> { i += 4; return true }
                'f' -> { i += 5; return false }
                'n' -> { i += 4; return null }
                else -> {
                    val start = i
                    while (i < s.length && (s[i].isDigit() || s[i] in "+-.eE")) i++
                    val num = s.substring(start, i)
                    return if (num.contains('.') || num.contains('e') || num.contains('E'))
                        num.toDouble() else num.toLong()
                }
            }
        }

        fun parseString(): String {
            if (i >= s.length || s[i] != '"') throw JSONException("expected string")
            i++
            val sb = StringBuilder()
            while (s[i] != '"') {
                if (s[i] == '\\') {
                    i++
                    when (s[i]) {
                        'n' -> sb.append('\n')
                        't' -> sb.append('\t')
                        'r' -> sb.append('\r')
                        '"' -> sb.append('"')
                        '\\' -> sb.append('\\')
                        else -> sb.append(s[i])
                    }
                    i++
                } else {
                    sb.append(s[i])
                    i++
                }
            }
            i++
            return sb.toString()
        }

        companion object {
            fun quote(text: String): String {
                val sb = StringBuilder("\"")
                for (c in text) {
                    when (c) {
                        '"' -> sb.append("\\\"")
                        '\\' -> sb.append("\\\\")
                        '\n' -> sb.append("\\n")
                        '\t' -> sb.append("\\t")
                        '\r' -> sb.append("\\r")
                        else -> sb.append(c)
                    }
                }
                sb.append("\"")
                return sb.toString()
            }

            fun valueString(v: Any?): String = when (v) {
                null -> "null"
                is String -> quote(v)
                is JSONObject -> v.toString()
                is JSONArray -> v.toString()
                else -> v.toString()
            }
        }
    }
}

class JSONArray {
    val list = ArrayList<Any?>()

    fun length(): Int = list.size
    fun getDouble(idx: Int): Double = (list[idx] as Number).toDouble()

    override fun toString(): String =
        "[" + list.joinToString(",") { JSONObject.Parser.valueString(it) } + "]"
}
