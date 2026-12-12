package net.jones.dottree

import android.Manifest
import android.bluetooth.BluetoothAdapter
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.os.BatteryManager
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.provider.Settings
import android.telephony.TelephonyManager

/**
 * Maps real Android APIs onto the DotTree address space, mirroring the
 * showcase device tree so a gateway and a physical phone speak the same
 * addresses. All addresses here are relative to the device root, e.g.
 * "audio.speaker.volume" under "net.<owner>.phone".
 *
 * Every read/write returns the resulting value, or null when the API is
 * unavailable or the permission is missing - the gateway log shows the ERR.
 */
class AndroidAddressSpace(private val context: Context) : SensorEventListener {

    private val sensors = mutableMapOf<String, FloatArray>()
    private val sensorManager = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val cameraManager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    private val battery = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
    private val vibrator = context.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
    private val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager

    companion object {
        val REQUIRED_PERMISSIONS = arrayOf(
            Manifest.permission.CAMERA,
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.ACCESS_FINE_LOCATION,
            Manifest.permission.READ_PHONE_STATE,
            Manifest.permission.POST_NOTIFICATIONS,
            Manifest.permission.BLUETOOTH_CONNECT,
            Manifest.permission.BLUETOOTH_SCAN,
            Manifest.permission.ACTIVITY_RECOGNITION,
            Manifest.permission.BODY_SENSORS
        )

        val ADDRESSES = listOf(
            "screen.brightness",
            "screen.on",
            "screen.pixel.10.5.color",
            "screen.vec.obj.0.at",
            "screen.vec.obj.0.shape",
            "screen.vec.stream.mode",
            "screen.vec.stream.stats.dropped",
            "cam.back.on",
            "cam.back.torch",
            "cam.back.capture.photo",
            "cam.back.capture.last.data",
            "cam.front.on",
            "audio.mic.mute",
            "audio.mic.level",
            "audio.speaker.volume",
            "audio.route",
            "sensor.accel.reading",
            "sensor.gyro.reading",
            "sensor.light.lux",
            "sensor.proximity.cm",
            "sensor.pressure.hpa",
            "sensor.gps.on",
            "radio.wifi.on",
            "radio.bt.on",
            "radio.nfc.on",
            "telephony.state",
            "telephony.signal",
            "haptic.intensity",
            "haptic.vibrate",
            "notif.count",
            "notif.clear",
            "input.touch.down",
            "input.back",
            "clipboard.text",
            "power.battery.level",
            "power.charging",
            "power.usb",
            "android.perms.app.\"net.jones.dottree\".cam.granted"
        )
    }

    fun granted(permission: String): Boolean =
        context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    fun onStart() {
        for (type in intArrayOf(
            Sensor.TYPE_ACCELEROMETER,
            Sensor.TYPE_GYROSCOPE,
            Sensor.TYPE_LIGHT,
            Sensor.TYPE_PROXIMITY,
            Sensor.TYPE_PRESSURE
        )) {
            sensorManager.getDefaultSensor(type)?.let {
                sensorManager.registerListener(this, it, SensorManager.SENSOR_DELAY_NORMAL)
            }
        }
    }

    fun onStop() {
        sensorManager.unregisterListener(this)
    }

    override fun onSensorChanged(event: SensorEvent) {
        val key = when (event.sensor.type) {
            Sensor.TYPE_ACCELEROMETER -> "sensor.accel"
            Sensor.TYPE_GYROSCOPE -> "sensor.gyro"
            Sensor.TYPE_LIGHT -> "sensor.light"
            Sensor.TYPE_PROXIMITY -> "sensor.proximity"
            Sensor.TYPE_PRESSURE -> "sensor.pressure"
            else -> return
        }
        sensors[key] = event.values.copyOf()
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}

    fun read(address: String): String? {
        val parts = address.split(".")
        return try {
            when {
                address == "screen.brightness" ->
                    Settings.System.getInt(
                        context.contentResolver,
                        Settings.System.SCREEN_BRIGHTNESS
                    ).toString()

                address == "screen.on" ->
                    (Settings.System.getInt(
                        context.contentResolver,
                        Settings.System.SCREEN_BRIGHTNESS
                    ) > 0).toString()

                address.endsWith("torch") ->
                    torchAvailable(parts).toString()

                address == "audio.speaker.volume" ->
                    audio.getStreamVolume(AudioManager.STREAM_MUSIC).toString()

                address == "audio.mic.mute" ->
                    audio.isMicrophoneMute.toString()

                address == "audio.route" ->
                    when {
                        audio.isBluetoothScoOn -> "bluetooth"
                        audio.isSpeakerphoneOn -> "speaker"
                        else -> "earpiece"
                    }

                address == "sensor.accel.reading" ->
                    sensors["sensor.accel"]?.joinToString(".") { fmt(it) } ?: "0.0.0"

                address == "sensor.gyro.reading" ->
                    sensors["sensor.gyro"]?.joinToString(".") { fmt(it) } ?: "0.0.0"

                address == "sensor.light.lux" ->
                    (sensors["sensor.light"]?.get(0) ?: 0f).toString()

                address == "sensor.proximity.cm" ->
                    (sensors["sensor.proximity"]?.get(0) ?: 0f).toString()

                address == "sensor.pressure.hpa" ->
                    (sensors["sensor.pressure"]?.get(0) ?: 0f).toString()

                address == "radio.wifi.on" ->
                    (context.getSystemService(Context.WIFI_SERVICE) as android.net.wifi.WifiManager)
                        .isWifiEnabled.toString()

                address == "radio.bt.on" ->
                    (BluetoothAdapter.getDefaultAdapter()?.isEnabled == true).toString()

                address == "radio.nfc.on" -> "unknown"

                address == "telephony.state" ->
                    if (!granted(Manifest.permission.READ_PHONE_STATE)) null
                    else {
                        val tm = context.getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager
                        when (tm.callState) {
                            TelephonyManager.CALL_STATE_RINGING -> "ringing"
                            TelephonyManager.CALL_STATE_OFFHOOK -> "offhook"
                            else -> "idle"
                        }
                    }

                address == "telephony.signal" ->
                    if (!granted(Manifest.permission.READ_PHONE_STATE)) null
                    else {
                        val tm = context.getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager
                        (tm.signalStrength?.level ?: 0).toString()
                    }

                address == "power.battery.level" ->
                    battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY).toString()

                address == "power.charging" ->
                    if (battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_STATUS) ==
                        BatteryManager.BATTERY_STATUS_CHARGING) "fast" else "off"

                address == "power.usb" ->
                    if (battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_STATUS) ==
                        BatteryManager.BATTERY_STATUS_FULL) "connected" else "disconnected"

                address == "clipboard.text" ->
                    clipboard.primaryClip?.getItemAt(0)?.text?.toString() ?: ""

                else -> null
            }
        } catch (e: Exception) {
            null
        }
    }

    fun write(address: String, value: String): String? {
        return try {
            when {
                address == "screen.brightness" -> {
                    Settings.System.putInt(
                        context.contentResolver,
                        Settings.System.SCREEN_BRIGHTNESS,
                        value.toInt()
                    )
                    value
                }

                address.endsWith("torch") -> {
                    val id = backCameraWithFlash() ?: return null
                    cameraManager.setTorchMode(id, value == "true")
                    value
                }

                address == "audio.speaker.volume" -> {
                    val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
                    audio.setStreamVolume(
                        AudioManager.STREAM_MUSIC,
                        (value.toInt() * max / 100).coerceIn(0, max),
                        0
                    )
                    value
                }

                address == "audio.mic.mute" -> {
                    audio.isMicrophoneMute = value == "true"
                    value
                }

                address == "haptic.vibrate" -> {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        vibrator.vibrate(VibrationEffect.createOneShot(80, 50))
                    }
                    "start"
                }

                address == "clipboard.text" -> {
                    clipboard.setPrimaryClip(ClipData.newPlainText("dottree", value))
                    value
                }

                else -> null
            }
        } catch (e: Exception) {
            null
        }
    }

    private fun torchAvailable(parts: List<String>): Boolean {
        return try {
            val id = if (parts.size > 2 && parts[1] == "front") frontCamera() else backCamera()
            cameraManager.getCameraCharacteristics(id)
                .get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
        } catch (e: Exception) {
            false
        }
    }

    private fun backCameraWithFlash(): String? {
        return try {
            cameraManager.cameraIdList.firstOrNull { id ->
                val chars = cameraManager.getCameraCharacteristics(id)
                chars.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK &&
                    chars.get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
            }
        } catch (e: Exception) {
            null
        }
    }

    private fun frontCamera(): String =
        cameraManager.cameraIdList.first { id ->
            cameraManager.getCameraCharacteristics(id)
                .get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_FRONT
        }

    private fun fmt(v: Float): String = "%.2f".format(v)
}
