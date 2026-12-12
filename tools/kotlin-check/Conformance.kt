// Cross-runtime conformance runner (Kotlin side): executes the shared
// scenarios.txt against the embedded engine and prints one canonical
// result per line. conformance.py diffs this output against the Python
// reference and the JS port.
import net.jones.dottree.DotGrammar
import net.jones.dottree.DotTreeEngine
import java.io.File

private fun quoteJson(s: String): String =
    "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

fun canonical(v: Any?): String = when (v) {
    null -> "null"
    is Boolean -> v.toString()
    is Int, is Long -> v.toString()
    is Double -> {
        val s = v.toString()
        if (s.endsWith(".0")) s.dropLast(2) else s
    }
    is String -> quoteJson(v)
    is Map<*, *> -> "{" + v.entries.sortedBy { it.key.toString() }
        .joinToString(", ") { it.key.toString() + "=" + canonical(it.value) } + "}"
    is List<*> -> "[" + v.joinToString(", ") { canonical(it) } + "]"
    else -> v.toString()
}

fun runConformance(path: String) {
    val engine = DotTreeEngine("net.jones.phone")
    val r = engine.resolver
    val phone = r.node("net.jones.phone")
    for (raw in File(path).readLines()) {
        val line = raw.trim()
        if (line.isEmpty() || line.startsWith("#")) continue
        val parts = line.split(" ", limit = 3)
        val out = try {
            when (parts[0]) {
                "read" -> canonical(r.read(parts[1]))
                "write" -> canonical(r.write(parts[1]))
                "wv" -> canonical(r.write(parts[1] + "." + DotGrammar.valueSegment(parts[2])))
                "scoped" -> canonical(r.read(parts[1], listOf(phone)))
                "writescoped" -> canonical(r.write(parts[1], listOf(phone)))
                "node" -> r.node(parts[1]).address
                else -> "ERR"
            }
        } catch (e: Exception) {
            "ERR"
        }
        println(out)
    }
}
