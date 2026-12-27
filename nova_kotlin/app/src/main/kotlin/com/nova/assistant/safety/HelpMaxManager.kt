package com.nova.assistant.safety

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.location.Geocoder
import android.location.Location
import android.location.LocationManager
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.telephony.SmsManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.nova.assistant.data.NovaConfigStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.text.SimpleDateFormat
import java.util.Collections
import java.util.Date
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import kotlin.coroutines.resume
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

data class HelpMaxConfig(
    val enabled: Boolean,
    val triggerPhrase: String,
    val trustedNumbersRaw: String,
    val autoCallBack: Boolean,
    val sirenEnabled: Boolean,
    val liveTrackEnabled: Boolean,
)

data class HelpMaxPermissions(
    val receiveSms: Boolean,
    val sendSms: Boolean,
    val fineLocation: Boolean,
    val coarseLocation: Boolean,
    val backgroundLocation: Boolean,
    val callPhone: Boolean,
    val notifications: Boolean,
) {
    val hasSms: Boolean get() = receiveSms && sendSms
    val hasLocation: Boolean get() = fineLocation || coarseLocation
    val isReady: Boolean get() = hasSms && hasLocation && callPhone
}

data class BatterySnapshot(
    val percent: Int,
    val healthLabel: String,
    val chargingLabel: String,
    val tempCelsius: Double?,
)

data class LocationSnapshot(
    val latitude: Double,
    val longitude: Double,
    val accuracyMeters: Float?,
    val source: String,
    val ageSeconds: Long?,
) {
    val mapsUrl: String
        get() = String.format(Locale.US, "https://www.google.com/maps/search/?api=1&query=%.6f,%.6f", latitude, longitude)

    val directionsUrl: String
        get() = String.format(Locale.US, "https://www.google.com/maps/dir/?api=1&destination=%.6f,%.6f", latitude, longitude)
}

/**
 * Lost-phone SOS ("Help Max") handler:
 * - Reads incoming SMS triggers without initializing KeyStore
 * - Collects live GPS/network location (with last-known fallback) and battery health
 * - Replies via multipart SMS with coordinates, direct Maps link, and battery details
 * - Calls back the sender automatically (plus posts a high-priority notification)
 */
object HelpMaxManager {
    private const val TAG = "HelpMax"
    private const val CHANNEL_ID = "nova_help_max_sos"
    private const val NOTIF_ID_BASE = 2400
    private const val COOLDOWN_MS = 60_000L
    private const val LOCATION_TIMEOUT_MS = 10_000L
    private const val GOOD_ACCURACY_METERS = 25f
    private const val GEOCODE_TIMEOUT_MS = 3_000L
    private const val SIREN_DURATION_MS = 25_000L
    private val PLUS_CODE_REGEX = Regex("^[23456789CFGHJMPQRVWX]{4,8}\\+[23456789CFGHJMPQRVWX]{2,3}$", RegexOption.IGNORE_CASE)
    private const val CACHED_ADDR_MAX_METERS = 250.0
    private const val KEY_CACHED_ADDR = "helpMaxCachedAddr"
    private const val KEY_CACHED_LAT = "helpMaxCachedLat"
    private const val KEY_CACHED_LNG = "helpMaxCachedLng"

    @Volatile
    private var activeSiren: MediaPlayer? = null
    private var previousAlarmVolume: Int? = null
    private var sirenHandler: Handler? = null
    private var stopSirenRunnable: Runnable? = null

    private val lastHandledBySender = ConcurrentHashMap<String, Long>()

    // --- Pure, unit-testable helpers ---

    fun normalizePhone(raw: String): String {
        val trimmed = raw.trim()
        val hasPlus = trimmed.startsWith("+")
        val digits = trimmed.filter { it.isDigit() }
        return if (hasPlus && digits.isNotEmpty()) "+$digits" else digits
    }

    fun isDialableSender(raw: String): Boolean {
        val trimmed = raw.trim()
        if (trimmed.isEmpty() || trimmed.any { it.isLetter() }) return false
        val digits = trimmed.filter { it.isDigit() }
        return digits.length >= 6
    }

    fun matchesTrigger(messageBody: String, triggerPhrase: String): Boolean {
        val normTrigger = triggerPhrase.trim().replace(Regex("\\s+"), " ")
        val normBody = messageBody.trim().replace(Regex("\\s+"), " ")
        if (normTrigger.isEmpty() || normBody.isEmpty()) return false
        val pattern = Regex("(?<!\\w)${Regex.escape(normTrigger)}(?!\\w)", RegexOption.IGNORE_CASE)
        return pattern.containsMatchIn(normBody)
    }

    fun isSenderTrusted(sender: String, allowlistRaw: String): Boolean {
        if (!isDialableSender(sender)) return false
        val entries = allowlistRaw
            .split(',', ';', '\n')
            .map { normalizePhone(it) }
            .filter { it.filter { c -> c.isDigit() }.length >= 6 }
        if (entries.isEmpty()) return true

        val senderDigits = sender.filter { it.isDigit() }
        val senderTail = senderDigits.takeLast(10)
        return entries.any { entry ->
            val entryDigits = entry.filter { it.isDigit() }
            senderDigits == entryDigits || (senderTail.length >= 7 && entryDigits.endsWith(senderTail)) ||
                (entryDigits.length >= 10 && senderDigits.endsWith(entryDigits.takeLast(10)))
        }
    }

    fun shouldProcessNow(sender: String, nowMs: Long = System.currentTimeMillis(), cooldownMs: Long = COOLDOWN_MS): Boolean {
        val digits = sender.filter { it.isDigit() }
        val key = when {
            digits.length >= 10 -> digits.takeLast(10)
            digits.isNotEmpty() -> digits
            else -> sender.trim()
        }
        val prev = lastHandledBySender[key]
        if (prev != null && nowMs - prev < cooldownMs) return false
        lastHandledBySender[key] = nowMs
        return true
    }

    internal fun resetCooldownsForTest() {
        lastHandledBySender.clear()
    }

    fun batteryHealthLabel(healthCode: Int): String = when (healthCode) {
        BatteryManager.BATTERY_HEALTH_GOOD -> "Good"
        BatteryManager.BATTERY_HEALTH_OVERHEAT -> "Overheat"
        BatteryManager.BATTERY_HEALTH_DEAD -> "Dead"
        BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE -> "Over Voltage"
        BatteryManager.BATTERY_HEALTH_UNSPECIFIED_FAILURE -> "Failure"
        BatteryManager.BATTERY_HEALTH_COLD -> "Cold"
        else -> "Unknown"
    }

    fun formatAddressParts(
        fullLine: String?,
        featureName: String? = null,
        thoroughfare: String? = null,
        subLocality: String? = null,
        locality: String? = null,
        subAdminArea: String? = null,
        adminArea: String? = null,
        postalCode: String? = null,
    ): String? {
        fun isNoise(part: String?): Boolean {
            val t = part?.trim().orEmpty()
            if (t.isEmpty()) return true
            val low = t.lowercase(Locale.US)
            if (low == "unnamed road" || low == "unnamed location" || low == "unknown road") return true
            if (PLUS_CODE_REGEX.matches(t)) return true
            return false
        }

        val cleanedFull = fullLine
            ?.split(',')
            ?.map { it.trim() }
            ?.filter { !isNoise(it) }
            ?.distinct()
            ?.joinToString(", ")
            ?.takeIf { it.isNotBlank() }

        val built = listOfNotNull(
            thoroughfare?.takeUnless(::isNoise),
            featureName?.takeUnless(::isNoise)?.takeIf { it != thoroughfare },
            subLocality?.takeUnless(::isNoise),
            locality?.takeUnless(::isNoise),
            subAdminArea?.takeUnless(::isNoise)?.takeIf { it != locality },
            adminArea?.takeUnless(::isNoise),
            postalCode?.takeUnless(::isNoise),
        ).map { it.trim() }.distinct().joinToString(", ").takeIf { it.isNotBlank() }

        return when {
            cleanedFull != null && !cleanedFull.lowercase(Locale.US).startsWith("unnamed") -> cleanedFull
            else -> built ?: cleanedFull
        }
    }

    fun formatReplyMessage(
        battery: BatterySnapshot,
        location: LocationSnapshot?,
        triggerPhrase: String,
        timestamp: String,
        address: String? = null,
        ringerMode: String? = null,
        headerOverride: String? = null,
    ): String {
        val lines = mutableListOf<String>()
        lines.add(headerOverride?.takeIf { it.isNotBlank() } ?: "${triggerPhrase.trim().uppercase(Locale.US)} ALERT")
        val tempText = battery.tempCelsius?.let { String.format(Locale.US, ", %.1fC", it) }.orEmpty()
        lines.add("Battery: ${battery.percent}% (${battery.chargingLabel}, Health: ${battery.healthLabel}$tempText)")
        if (!ringerMode.isNullOrBlank()) {
            lines.add("Ringer: $ringerMode")
        }
        if (location != null) {
            val acc = location.accuracyMeters?.let { " ±${it.roundToInt()}m" }.orEmpty()
            val age = location.ageSeconds?.let { sec ->
                when {
                    sec < 60 -> " (${sec}s ago)"
                    sec < 3600 -> " (${sec / 60}m ago)"
                    else -> " (${sec / 3600}h ago)"
                }
            }.orEmpty()
            lines.add(String.format(Locale.US, "Location (%s%s%s): %.6f, %.6f", location.source, acc, age, location.latitude, location.longitude))
            if (!address.isNullOrBlank()) {
                lines.add("Address: ${address.trim()}")
            }
            lines.add("Map: ${location.mapsUrl}")
            lines.add("Route: ${location.directionsUrl}")
        } else {
            lines.add("Location: Unavailable (GPS/permission off)")
        }
        lines.add("Date & Time: $timestamp")
        return lines.joinToString("\n")
    }

    // --- Android runtime helpers ---

    fun readConfig(context: Context): HelpMaxConfig {
        val prefs = context.applicationContext.getSharedPreferences(NovaConfigStore.PREFS_NAME, Context.MODE_PRIVATE)
        val trigger = prefs.getString(NovaConfigStore.KEY_HELP_MAX_TRIGGER, NovaConfigStore.DEFAULT_HELP_MAX_TRIGGER)
            ?.trim()?.ifEmpty { NovaConfigStore.DEFAULT_HELP_MAX_TRIGGER }
            ?.let { if (it.equals("Help Max", ignoreCase = true)) NovaConfigStore.DEFAULT_HELP_MAX_TRIGGER else it }
            ?: NovaConfigStore.DEFAULT_HELP_MAX_TRIGGER
        return HelpMaxConfig(
            enabled = prefs.getBoolean(NovaConfigStore.KEY_HELP_MAX_ENABLED, false),
            triggerPhrase = trigger,
            trustedNumbersRaw = prefs.getString(NovaConfigStore.KEY_HELP_MAX_TRUSTED, "") ?: "",
            autoCallBack = prefs.getBoolean(NovaConfigStore.KEY_HELP_MAX_AUTO_CALL, true),
            sirenEnabled = prefs.getBoolean(NovaConfigStore.KEY_HELP_MAX_SIREN, false),
            liveTrackEnabled = prefs.getBoolean(NovaConfigStore.KEY_HELP_MAX_LIVE_TRACK, true),
        )
    }

    fun permissionStatus(context: Context): HelpMaxPermissions {
        fun granted(perm: String) =
            ContextCompat.checkSelfPermission(context, perm) == PackageManager.PERMISSION_GRANTED

        val notif = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            granted(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            true
        }
        return HelpMaxPermissions(
            receiveSms = granted(Manifest.permission.RECEIVE_SMS),
            sendSms = granted(Manifest.permission.SEND_SMS),
            fineLocation = granted(Manifest.permission.ACCESS_FINE_LOCATION),
            coarseLocation = granted(Manifest.permission.ACCESS_COARSE_LOCATION),
            backgroundLocation = granted(Manifest.permission.ACCESS_BACKGROUND_LOCATION),
            callPhone = granted(Manifest.permission.CALL_PHONE),
            notifications = notif,
        )
    }

    fun readBatterySnapshot(context: Context): BatterySnapshot {
        val intent = context.applicationContext.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = intent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = intent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val pct = if (level >= 0 && scale > 0) {
            (level * 100f / scale).roundToInt().coerceIn(0, 100)
        } else {
            val bm = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
            bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY).coerceIn(0, 100)
        }

        val health = intent?.getIntExtra(BatteryManager.EXTRA_HEALTH, BatteryManager.BATTERY_HEALTH_UNKNOWN)
            ?: BatteryManager.BATTERY_HEALTH_UNKNOWN
        val status = intent?.getIntExtra(BatteryManager.EXTRA_STATUS, BatteryManager.BATTERY_STATUS_UNKNOWN)
            ?: BatteryManager.BATTERY_STATUS_UNKNOWN
        val plugged = intent?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0
        val chargingLabel = when (status) {
            BatteryManager.BATTERY_STATUS_FULL -> "Full"
            BatteryManager.BATTERY_STATUS_CHARGING -> when (plugged) {
                BatteryManager.BATTERY_PLUGGED_AC -> "Charging AC"
                BatteryManager.BATTERY_PLUGGED_USB -> "Charging USB"
                BatteryManager.BATTERY_PLUGGED_WIRELESS -> "Charging Wireless"
                else -> "Charging"
            }
            else -> "Discharging"
        }
        val rawTemp = intent?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Int.MIN_VALUE) ?: Int.MIN_VALUE
        val tempC = if (rawTemp != Int.MIN_VALUE && rawTemp > -500 && rawTemp < 1500) rawTemp / 10.0 else null

        return BatterySnapshot(
            percent = pct,
            healthLabel = batteryHealthLabel(health),
            chargingLabel = chargingLabel,
            tempCelsius = tempC,
        )
    }

    @SuppressLint("MissingPermission")
    suspend fun fetchCurrentLocation(context: Context, timeoutMs: Long = LOCATION_TIMEOUT_MS): LocationSnapshot? {
        val perms = permissionStatus(context)
        if (!perms.hasLocation) return null

        val lm = context.getSystemService(Context.LOCATION_SERVICE) as? LocationManager ?: return null
        val providers = buildList {
            if (perms.fineLocation && runCatching { lm.isProviderEnabled(LocationManager.GPS_PROVIDER) }.getOrDefault(false)) {
                add(LocationManager.GPS_PROVIDER)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
                runCatching { lm.isProviderEnabled(LocationManager.FUSED_PROVIDER) }.getOrDefault(false)
            ) {
                add(LocationManager.FUSED_PROVIDER)
            }
            if (runCatching { lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER) }.getOrDefault(false)) {
                add(LocationManager.NETWORK_PROVIDER)
            }
        }

        val collected = Collections.synchronizedList(mutableListOf<Location>())
        val highAccReady = kotlinx.coroutines.CompletableDeferred<Location>()
        try {
            withTimeoutOrNull(timeoutMs) {
                coroutineScope {
                    val jobs = providers.map { provider ->
                        launch {
                            val loc = requestSingleFix(context, lm, provider)
                            if (loc != null) {
                                collected.add(loc)
                                if (loc.hasAccuracy() && loc.accuracy <= GOOD_ACCURACY_METERS) {
                                    highAccReady.complete(loc)
                                }
                            }
                        }
                    }
                    // Wait until either all providers finish OR a high-accuracy fix (<= 25m) arrives.
                    val joinJob = launch { jobs.forEach { it.join() }; if (!highAccReady.isCompleted) highAccReady.cancel() }
                    runCatching { highAccReady.await() }
                    joinJob.cancel()
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Live location collection failed; falling back to last known fix.", e)
        }
        val fresh = pickBestLocation(synchronized(collected) { collected.toList() })

        val chosen = fresh ?: getBestLastKnownLocation(lm, perms.fineLocation) ?: return null
        val isFresh = fresh != null
        val src = when (chosen.provider) {
            LocationManager.GPS_PROVIDER -> if (isFresh) "Live GPS" else "Last GPS"
            "fused" -> if (isFresh) "Live Fused" else "Last Fused"
            LocationManager.NETWORK_PROVIDER -> if (isFresh) "Live Network" else "Last Network"
            else -> "Last Known"
        }
        val ageSec = if (chosen.time > 0L) ((System.currentTimeMillis() - chosen.time) / 1000L).coerceAtLeast(0L) else null
        return LocationSnapshot(
            latitude = chosen.latitude,
            longitude = chosen.longitude,
            accuracyMeters = if (chosen.hasAccuracy()) chosen.accuracy else null,
            source = src,
            ageSeconds = ageSec,
        )
    }

    @SuppressLint("MissingPermission")
    private suspend fun requestSingleFix(context: Context, lm: LocationManager, provider: String): Location? =
        suspendCancellableCoroutine { cont ->
            val signal = CancellationSignal()
            cont.invokeOnCancellation { signal.cancel() }
            try {
                lm.getCurrentLocation(provider, signal, ContextCompat.getMainExecutor(context)) { loc ->
                    if (cont.isActive) cont.resume(loc)
                }
            } catch (_: Exception) {
                if (cont.isActive) cont.resume(null)
            }
        }

    @SuppressLint("MissingPermission")
    private fun getBestLastKnownLocation(lm: LocationManager, hasFine: Boolean): Location? {
        val providers = buildList {
            if (hasFine) add(LocationManager.GPS_PROVIDER)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) add(LocationManager.FUSED_PROVIDER)
            add(LocationManager.NETWORK_PROVIDER)
            add(LocationManager.PASSIVE_PROVIDER)
        }
        val candidates = providers.mapNotNull { provider ->
            runCatching { lm.getLastKnownLocation(provider) }.getOrNull()
        }
        return pickBestLocation(candidates)
    }

    private fun pickBestLocation(locations: List<Location>): Location? {
        if (locations.isEmpty()) return null
        return locations.maxWithOrNull(
            compareBy<Location> { it.time / 30_000L }
                .thenByDescending { if (it.hasAccuracy()) it.accuracy else Float.MAX_VALUE },
        )
    }

    fun readRingerMode(context: Context): String {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return "Unknown"
        return when (am.ringerMode) {
            AudioManager.RINGER_MODE_NORMAL -> "Normal"
            AudioManager.RINGER_MODE_VIBRATE -> "Vibrate"
            AudioManager.RINGER_MODE_SILENT -> "Silent"
            else -> "Unknown"
        }
    }

    fun distanceMeters(lat1: Double, lng1: Double, lat2: Double, lng2: Double): Double {
        val r = 6_371_000.0
        val dLat = Math.toRadians(lat2 - lat1)
        val dLng = Math.toRadians(lng2 - lng1)
        val a = sin(dLat / 2) * sin(dLat / 2) +
            cos(Math.toRadians(lat1)) * cos(Math.toRadians(lat2)) *
            sin(dLng / 2) * sin(dLng / 2)
        return 2 * r * asin(sqrt(a.coerceIn(0.0, 1.0)))
    }

    fun pickCachedAddress(
        curLat: Double,
        curLng: Double,
        cachedLat: Double?,
        cachedLng: Double?,
        cachedAddress: String?,
        maxDistanceMeters: Double = CACHED_ADDR_MAX_METERS,
    ): String? {
        if (cachedAddress.isNullOrBlank() || cachedLat == null || cachedLng == null) return null
        return if (distanceMeters(curLat, curLng, cachedLat, cachedLng) <= maxDistanceMeters) {
            cachedAddress.trim()
        } else {
            null
        }
    }

    fun hasGeocoder(): Boolean = Geocoder.isPresent()

    fun isOnline(context: Context): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return false
        val caps = cm.getNetworkCapabilities(cm.activeNetwork ?: return false) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    fun readCachedAddress(context: Context): String? =
        context.applicationContext.getSharedPreferences(NovaConfigStore.PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_CACHED_ADDR, null)
            ?.takeIf { it.isNotBlank() }

    private fun readCachedAddressIfNearby(context: Context, lat: Double, lng: Double): String? {
        val prefs = context.applicationContext.getSharedPreferences(NovaConfigStore.PREFS_NAME, Context.MODE_PRIVATE)
        val addr = prefs.getString(KEY_CACHED_ADDR, null)
        val cLat = prefs.getString(KEY_CACHED_LAT, null)?.toDoubleOrNull()
        val cLng = prefs.getString(KEY_CACHED_LNG, null)?.toDoubleOrNull()
        return pickCachedAddress(lat, lng, cLat, cLng, addr)
    }

    private fun saveCachedAddress(context: Context, lat: Double, lng: Double, address: String) {
        context.applicationContext.getSharedPreferences(NovaConfigStore.PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_CACHED_ADDR, address.trim())
            .putString(KEY_CACHED_LAT, lat.toString())
            .putString(KEY_CACHED_LNG, lng.toString())
            .apply()
    }

    suspend fun resolveAddress(context: Context, latitude: Double, longitude: Double, timeoutMs: Long = GEOCODE_TIMEOUT_MS): String? {
        if (!isOnline(context)) {
            val cached = readCachedAddressIfNearby(context, latitude, longitude)
            Log.i(TAG, if (cached != null) "Offline: using cached address" else "Offline: no nearby cached address")
            return cached
        }
        if (!Geocoder.isPresent()) {
            val cached = readCachedAddressIfNearby(context, latitude, longitude)
            Log.i(TAG, "Geocoder unavailable; cached=${cached != null}")
            return cached
        }
        val live = runCatching {
            withTimeoutOrNull(timeoutMs) {
                val geocoder = Geocoder(context.applicationContext, Locale.getDefault())
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    suspendCancellableCoroutine<String?> { cont ->
                        geocoder.getFromLocation(latitude, longitude, 1, object : Geocoder.GeocodeListener {
                            override fun onGeocode(addresses: MutableList<android.location.Address>) {
                                val a = addresses.firstOrNull()
                                val line = a?.let {
                                    formatAddressParts(
                                        fullLine = it.getAddressLine(0),
                                        featureName = it.featureName,
                                        thoroughfare = it.thoroughfare,
                                        subLocality = it.subLocality,
                                        locality = it.locality,
                                        subAdminArea = it.subAdminArea,
                                        adminArea = it.adminArea,
                                        postalCode = it.postalCode,
                                    )
                                }
                                if (cont.isActive) cont.resume(line)
                            }

                            override fun onError(errorMessage: String?) {
                                Log.w(TAG, "Geocoder error: $errorMessage")
                                if (cont.isActive) cont.resume(null)
                            }
                        })
                    }
                } else {
                    withContext(Dispatchers.IO) {
                        @Suppress("DEPRECATION")
                        val a = geocoder.getFromLocation(latitude, longitude, 1)?.firstOrNull()
                        a?.let {
                            formatAddressParts(
                                fullLine = it.getAddressLine(0),
                                featureName = it.featureName,
                                thoroughfare = it.thoroughfare,
                                subLocality = it.subLocality,
                                locality = it.locality,
                                subAdminArea = it.subAdminArea,
                                adminArea = it.adminArea,
                                postalCode = it.postalCode,
                            )
                        }
                    }
                }
            }
        }.onFailure { err ->
            Log.w(TAG, "Geocoder exception: ${err.message}")
        }.getOrNull()

        return if (!live.isNullOrBlank()) {
            saveCachedAddress(context, latitude, longitude, live)
            Log.i(TAG, "Geocoder resolved address (cached for offline fallback)")
            live
        } else {
            val cached = readCachedAddressIfNearby(context, latitude, longitude)
            Log.i(TAG, if (cached != null) "Geocoder empty/timed out: using cached address" else "Geocoder empty/timed out: no cached address")
            cached
        }
    }

    suspend fun buildSosReport(
        context: Context,
        triggerPhrase: String,
        timeoutMs: Long = LOCATION_TIMEOUT_MS,
        headerOverride: String? = null,
    ): Triple<String, BatterySnapshot, LocationSnapshot?> {
        val battery = readBatterySnapshot(context)
        val ringerMode = readRingerMode(context)
        val location = fetchCurrentLocation(context, timeoutMs = timeoutMs)
        val address = location?.let { resolveAddress(context, it.latitude, it.longitude) }
        val timestamp = SimpleDateFormat("dd MMM yyyy, HH:mm:ss", Locale.getDefault()).format(Date())
        Log.i(
            TAG,
            "SOS report loc=${location?.source ?: "none"} acc=${location?.accuracyMeters ?: -1}m age=${location?.ageSeconds ?: -1}s addr=${address ?: "none"}",
        )
        return Triple(
            formatReplyMessage(
                battery = battery,
                location = location,
                triggerPhrase = triggerPhrase,
                timestamp = timestamp,
                address = address,
                ringerMode = ringerMode,
                headerOverride = headerOverride,
            ),
            battery,
            location,
        )
    }

    fun sendSmsReply(context: Context, destination: String, message: String): Boolean {
        if (!permissionStatus(context).sendSms) return false
        val target = normalizePhone(destination)
        if (!isDialableSender(target)) return false
        return try {
            val smsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                context.getSystemService(SmsManager::class.java)
            } else {
                @Suppress("DEPRECATION")
                SmsManager.getDefault()
            } ?: return false
            val parts = smsManager.divideMessage(message)
            if (parts.size > 1) {
                smsManager.sendMultipartTextMessage(target, null, parts, null, null)
            } else {
                smsManager.sendTextMessage(target, null, message, null, null)
            }
            true
        } catch (e: Exception) {
            Log.w(TAG, "SMS reply failed: ${e.message}")
            false
        }
    }

    fun callBackSender(context: Context, destination: String): Boolean {
        val target = normalizePhone(destination)
        if (!isDialableSender(target)) return false
        val hasCall = permissionStatus(context).callPhone
        val action = if (hasCall) Intent.ACTION_CALL else Intent.ACTION_DIAL
        return try {
            val intent = Intent(action, Uri.parse("tel:$target")).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            hasCall
        } catch (e: Exception) {
            Log.w(TAG, "Callback failed: ${e.message}")
            false
        }
    }

    @Synchronized
    fun startSiren(context: Context, durationMs: Long = SIREN_DURATION_MS): Boolean {
        val appCtx = context.applicationContext
        stopSiren(appCtx)
        return try {
            val am = appCtx.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
            if (am != null) {
                previousAlarmVolume = am.getStreamVolume(AudioManager.STREAM_ALARM)
                am.setStreamVolume(AudioManager.STREAM_ALARM, am.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
            }
            val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
                ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
                ?: return false
            val player = MediaPlayer().apply {
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ALARM)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build(),
                )
                setDataSource(appCtx, uri)
                isLooping = true
                prepare()
                start()
            }
            activeSiren = player
            val handler = sirenHandler ?: Handler(Looper.getMainLooper()).also { sirenHandler = it }
            val autoStop = Runnable { stopSiren(appCtx) }
            stopSirenRunnable = autoStop
            handler.postDelayed(autoStop, durationMs.coerceIn(5_000L, 60_000L))
            Log.i(TAG, "Loud alarm siren started (${durationMs}ms)")
            true
        } catch (e: Exception) {
            Log.w(TAG, "Siren failed: ${e.message}")
            stopSiren(appCtx)
            false
        }
    }

    @Synchronized
    fun stopSiren(context: Context) {
        stopSirenRunnable?.let { sirenHandler?.removeCallbacks(it) }
        stopSirenRunnable = null
        activeSiren?.let { player ->
            runCatching { if (player.isPlaying) player.stop() }
            runCatching { player.release() }
        }
        activeSiren = null
        previousAlarmVolume?.let { prev ->
            val am = context.applicationContext.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
            runCatching { am?.setStreamVolume(AudioManager.STREAM_ALARM, prev, 0) }
        }
        previousAlarmVolume = null
    }

    suspend fun handleIncomingSms(context: Context, sender: String, body: String) {
        val appCtx = context.applicationContext
        val cfg = readConfig(appCtx)
        if (!cfg.enabled) return
        if (!matchesTrigger(body, cfg.triggerPhrase)) return
        if (!isSenderTrusted(sender, cfg.trustedNumbersRaw)) {
            Log.i(TAG, "Ignored trigger from untrusted/invalid sender")
            return
        }
        if (!shouldProcessNow(sender)) {
            Log.i(TAG, "Ignored duplicate trigger within cooldown")
            return
        }

        val (report, battery, location) = buildSosReport(appCtx, cfg.triggerPhrase, timeoutMs = 6_000L)
        val smsSent = sendSmsReply(appCtx, sender, report)
        val sirenStarted = if (cfg.sirenEnabled) startSiren(appCtx) else false
        val calledBack = if (cfg.autoCallBack) callBackSender(appCtx, sender) else false
        postAlertNotification(appCtx, sender, location?.mapsUrl, battery.percent, smsSent, calledBack, sirenStarted)
    }

    private fun postAlertNotification(
        context: Context,
        sender: String,
        mapsUrl: String?,
        batteryPct: Int,
        smsSent: Boolean,
        calledBack: Boolean,
        sirenStarted: Boolean,
    ) {
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Help Nova SOS Alerts",
            NotificationManager.IMPORTANCE_HIGH,
        ).apply {
            description = "Alerts when someone sends your lost-phone Help Nova trigger SMS."
        }
        nm.createNotificationChannel(channel)

        val target = normalizePhone(sender)
        val callIntent = Intent(
            if (permissionStatus(context).callPhone) Intent.ACTION_CALL else Intent.ACTION_DIAL,
            Uri.parse("tel:$target"),
        ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val callPending = PendingIntent.getActivity(
            context,
            NOTIF_ID_BASE + 1,
            callIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val statusBits = buildList {
            add(if (smsSent) "SMS sent" else "SMS failed")
            if (calledBack) add("Calling back")
            if (sirenStarted) add("Alarm ringing")
            add("Battery $batteryPct%")
        }.joinToString(" • ")

        val builder = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("Help Nova triggered by $sender")
            .setContentText(statusBits)
            .setStyle(NotificationCompat.BigTextStyle().bigText(statusBits + (mapsUrl?.let { "\n$it" }.orEmpty())))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(callPending)
            .addAction(0, "Call Back", callPending)

        if (sirenStarted) {
            val stopIntent = Intent(context, HelpNovaStopSirenReceiver::class.java)
            val stopPending = PendingIntent.getBroadcast(
                context,
                NOTIF_ID_BASE + 2,
                stopIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            builder.addAction(0, "Stop Alarm", stopPending)
        }

        nm.notify(NOTIF_ID_BASE, builder.build())
    }
}
