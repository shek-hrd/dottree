package net.jones.dottree

import android.Manifest
import android.app.Activity
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject

/**
 * DotTree test client for a physical Android device.
 *
 * - requests every dangerous permission the address space covers
 * - maps real device APIs onto dotted addresses (AndroidAddressSpace)
 * - relays READ/WRITE to a DotTree gateway over HTTP
 * - renders the gateway's DotStream vector feed on a remote-display view,
 *   dropping packets that arrive past their TTL
 */
class MainActivity : Activity() {

    private lateinit var space: AndroidAddressSpace
    private lateinit var client: DotTreeClient
    private lateinit var log: TextView
    private lateinit var vectorView: VectorView
    private val handler = Handler(Looper.getMainLooper())
    private val decoder = DotStreamDecoder()

    private val root = "net.jones.phone"

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        space = AndroidAddressSpace(this)
        client = DotTreeClient("http://10.0.2.2:8765")
        setContentView(buildUi())
        requestPermissions(AndroidAddressSpace.REQUIRED_PERMISSIONS, 1)
        startStreamLoop()
        startSensorLoop()
        appendLine("address space: %d addresses under %s".format(AndroidAddressSpace.ADDRESSES.size, root))
    }

    override fun onResume() { super.onResume(); space.onStart() }
    override fun onPause() { super.onPause(); space.onStop() }

    override fun onRequestPermissionsResult(
        requestCode: Int, permissions: Array<out String>, grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        val granted = grantResults.count { it == 0 }
        appendLine("permissions granted: %d/%d".format(granted, permissions.size))
        for (i in permissions.indices) {
            if (grantResults[i] != 0) appendLine("  denied: " + permissions[i])
        }
    }

    private fun buildUi(): View {
        val pad = (16 * resources.displayMetrics.density).toInt()
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
        }
        val gateway = EditText(this).apply { setText("http://10.0.2.2:8765"); setTextSize(12f) }
        column.addView(gateway)

        val address = EditText(this).apply { setHint("address, e.g. cam.back.torch"); setTextSize(12f) }
        val value = EditText(this).apply { setHint("value for WRITE (optional)"); setTextSize(12f) }
        column.addView(address)
        column.addView(value)

        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        row.addView(Button(this).apply {
            text = "READ"
            setOnClickListener {
                val addr = resolve(address.text.toString())
                val local = space.read(addr.removePrefix("$root."))
                when {
                    local != null -> appendLine("READ $addr -> $local (device)")
                    else -> thread { val r = client.read(addr); ui("READ", addr, r ?: "ERR") }
                }
            }
        })
        row.addView(Button(this).apply {
            text = "WRITE"
            setOnClickListener {
                val addr = resolve(address.text.toString())
                val v = value.text.toString()
                if (v.isEmpty()) { toast("enter a value"); return@setOnClickListener }
                val parts = addr.split(".")
                val head = parts.dropLast(1).joinToString(".")
                val local = space.write(head, parts.last())
                when {
                    local != null -> appendLine("WRITE $addr -> $local (device)")
                    else -> thread { val r = client.write("$addr.$v"); ui("WRITE", addr, r ?: "ERR") }
                }
            }
        })
        row.addView(Button(this).apply {
            text = "LIST"
            setOnClickListener {
                for (a in AndroidAddressSpace.ADDRESSES) appendLine("  $root.$a")
            }
        })
        column.addView(row)

        vectorView = VectorView(this)
        column.addView(vectorView)

        log = TextView(this).apply { setTextSize(11f); setTextColor(0xFFCFD6E4.toInt()) }
        column.addView(ScrollView(this).apply { addView(log) })
        return ScrollView(this).apply { addView(column) }
    }

    private fun resolve(text: String): String {
        val t = text.trim().trim('"')
        return if (t.startsWith("net.") || t.startsWith("com.")) t else "$root.$t"
    }

    private fun startStreamLoop() {
        thread {
            while (true) {
                val snap = client.stream()
                if (snap != null) {
                    val now = System.currentTimeMillis()
                    for (pkt in snap.getJSONArray("packets")) {
                        val packet = pkt as JSONObject
                        decoder.decode(packet, now)
                    }
                    handler.post {
                        vectorView.setState(decoder.state)
                        vectorView.invalidate()
                    }
                }
                Thread.sleep(100)
            }
        }
    }

    private fun startSensorLoop() {
        thread {
            while (true) {
                for (addr in listOf(
                    "sensor.accel.reading", "sensor.light.lux",
                    "power.battery.level", "audio.speaker.volume"
                )) {
                    val v = space.read(addr) ?: continue
                    handler.post { appendLine("READ $root.$addr -> $v (device)") }
                }
                Thread.sleep(3000)
            }
        }
    }

    private fun thread(block: () -> Unit) {
        Thread {
            try { block() } catch (e: Exception) { appendLine("ERR ${e.message}") }
        }.start()
    }

    private fun ui(op: String, address: String, result: String) {
        handler.post { appendLine("$op $address -> $result") }
    }

    private fun appendLine(line: String) {
        log.append(line + "\n")
    }

    private fun toast(text: String) {
        Toast.makeText(this, text, Toast.LENGTH_SHORT).show()
    }

    /**
     * Remote display: renders the decoded DotStream state. Shape, at, r,
     * color, width and z all arrive as plain dotted addresses.
     */
    class VectorView(context: android.content.Context) : View(context) {

        private var objects: Map<String, Map<String, String>> = emptyMap()
        private val paint = Paint(Paint.ANTI_ALIAS_FLAG)

        fun setState(state: Map<String, Map<String, String>>) {
            objects = state
        }

        override fun onDraw(canvas: Canvas) {
            canvas.drawColor(Color.BLACK)
            val sorted = objects.entries
                .filter { it.value["visible"] == "true" && it.value["shape"] != "none" }
                .sortedBy { (it.value["z"] ?: "0").toFloatOrNull() ?: 0f }
            for ((_, o) in sorted) {
                val rgb = (o["color"] ?: "255.255.255").split(".").map { it.toIntOrNull() ?: 255 }
                paint.color = Color.rgb(rgb.getOrElse(0) { 255 }, rgb.getOrElse(1) { 255 }, rgb.getOrElse(2) { 255 })
                paint.style = Paint.Style.STROKE
                paint.strokeWidth = (o["width"] ?: "2").toFloatOrNull() ?: 2f
                val xy = o["at"] ?: "0.0"
                val parts = xy.split(".")
                val x = parts.getOrNull(0)?.toFloatOrNull() ?: 0f
                val y = parts.getOrNull(1)?.toFloatOrNull() ?: 0f
                when (o["shape"]) {
                    "circle" -> canvas.drawCircle(x, y, (o["r"] ?: "8").toFloatOrNull() ?: 8f, paint)
                    "rect" -> {
                        val size = (o["size"] ?: "10.10").split(".")
                        val w = size.getOrNull(0)?.toFloatOrNull() ?: 10f
                        val h = size.getOrNull(1)?.toFloatOrNull() ?: 10f
                        canvas.drawRect(x - w / 2, y - h / 2, x + w / 2, y + h / 2, paint)
                    }
                    "line" -> {
                        val to = (o["to"] ?: "10.10").split(".")
                        canvas.drawLine(
                            x, y,
                            to.getOrNull(0)?.toFloatOrNull() ?: 10f,
                            to.getOrNull(1)?.toFloatOrNull() ?: 10f, paint
                        )
                    }
                    "text" -> {
                        paint.style = Paint.Style.FILL
                        paint.textSize = 24f
                        canvas.drawText(o["text"] ?: "", x, y, paint)
                    }
                }
            }
        }
    }
}
