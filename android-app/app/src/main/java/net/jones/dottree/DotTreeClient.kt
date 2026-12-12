package net.jones.dottree

import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL

/**
 * Client for a DotTree gateway. Every interaction is a plain dotted address:
 * POST /dot {"op": "READ"|"WRITE", "address": "net.jones.phone..."}.
 */
class DotTreeClient(private var baseUrl: String) {

    @Volatile var lastError: String? = null

    fun setBaseUrl(url: String) {
        baseUrl = url.trimEnd('/')
    }

    fun read(address: String): String? = dot("READ", address)

    fun write(address: String): String? = dot("WRITE", address)

    private fun dot(op: String, address: String): String? {
        return try {
            val conn = URL("$baseUrl/dot").openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.doOutput = true
            conn.connectTimeout = 3000
            conn.readTimeout = 3000
            conn.setRequestProperty("Content-Type", "application/json")
            val body = JSONObject().put("op", op).put("address", address)
            conn.outputStream.use { it.write(body.toString().toByteArray()) }
            val text = BufferedReader(InputStreamReader(conn.inputStream)).use { it.readText() }
            val json = JSONObject(text)
            if (json.optBoolean("ok")) json.opt("result")?.toString() else null
        } catch (e: Exception) {
            lastError = e.message
            null
        }
    }

    fun stream(): JSONObject? {
        return try {
            val conn = URL("$baseUrl/stream").openConnection() as HttpURLConnection
            conn.connectTimeout = 3000
            conn.readTimeout = 3000
            JSONObject(BufferedReader(InputStreamReader(conn.inputStream)).use { it.readText() })
        } catch (e: Exception) {
            lastError = e.message
            null
        }
    }
}
