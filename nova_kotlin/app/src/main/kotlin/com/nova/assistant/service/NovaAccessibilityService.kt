package com.nova.assistant.service

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent
import com.nova.assistant.accessibility.DeviceActionExecutor
import com.nova.assistant.accessibility.UiTreeExtractor
import com.nova.assistant.accessibility.UiTreeSnapshot
import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.OrbState
import com.nova.assistant.core.ToolCallLog
import com.nova.assistant.safety.SafetyGuardrail
import com.nova.assistant.safety.TouchGuardManager
import com.nova.assistant.vision.ScreenCaptureHelper

/**
 * Full window inspection, gesture execution, and hardware emergency-stop
 * AccessibilityService for Nova.
 *
 * - UiTreeExtractor produces a compact JSON array of interactive screen nodes.
 * - DeviceActionExecutor performs node taps (with gesture fallback), coordinate
 *   taps, 60% directional swipes, text input (with optional IME enter), and
 *   global navigation actions.
 * - Holding KEYCODE_VOLUME_DOWN for 1.5s aborts active automation and
 *   broadcasts NOVA_EMERGENCY_STOP.
 */
class NovaAccessibilityService : AccessibilityService() {
    companion object {
        const val ACTION_EMERGENCY_STOP = "com.nova.assistant.NOVA_EMERGENCY_STOP"
        private const val EMERGENCY_HOLD_MS = 1500L

        @Volatile
        var instance: NovaAccessibilityService? = null
    }

    val uiTreeExtractor: UiTreeExtractor = UiTreeExtractor()
    lateinit var actionExecutor: DeviceActionExecutor
        private set

    private val keyHandler = Handler(Looper.getMainLooper())
    private var volumeDownPressed = false
    private var emergencyTriggeredForHold = false

    private val emergencyStopRunnable = Runnable {
        if (volumeDownPressed && !emergencyTriggeredForHold) {
            emergencyTriggeredForHold = true
            triggerEmergencyStop()
        }
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        actionExecutor = DeviceActionExecutor(this, uiTreeExtractor)
        instance = this
    }

    override fun onDestroy() {
        keyHandler.removeCallbacks(emergencyStopRunnable)
        uiTreeExtractor.clearCache()
        instance = null
        super.onDestroy()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null) return
        val t = event.eventType
        if (t == AccessibilityEvent.TYPE_VIEW_CLICKED ||
            t == AccessibilityEvent.TYPE_VIEW_SCROLLED ||
            t == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
        ) {
            val pkg = event.packageName?.toString().orEmpty()
            TouchGuardManager.onInteraction(
                context = applicationContext,
                source = when (t) {
                    AccessibilityEvent.TYPE_VIEW_CLICKED -> "tap"
                    AccessibilityEvent.TYPE_VIEW_SCROLLED -> "scroll"
                    else -> "window"
                },
                activePkg = pkg,
            )
        }
    }

    override fun onInterrupt() {
        if (::actionExecutor.isInitialized) {
            actionExecutor.abort()
        }
    }

    /**
     * Detects a 1.5-second long-press of KEYCODE_VOLUME_DOWN without interfering
     * with normal short volume presses.
     */
    override fun onKeyEvent(event: KeyEvent?): Boolean {
        if (event == null || event.keyCode != KeyEvent.KEYCODE_VOLUME_DOWN) {
            return super.onKeyEvent(event)
        }

        when (event.action) {
            KeyEvent.ACTION_DOWN -> {
                if (event.repeatCount == 0 && !volumeDownPressed) {
                    volumeDownPressed = true
                    emergencyTriggeredForHold = false
                    keyHandler.removeCallbacks(emergencyStopRunnable)
                    keyHandler.postDelayed(emergencyStopRunnable, EMERGENCY_HOLD_MS)
                }
            }
            KeyEvent.ACTION_UP -> {
                volumeDownPressed = false
                keyHandler.removeCallbacks(emergencyStopRunnable)
                if (emergencyTriggeredForHold) {
                    emergencyTriggeredForHold = false
                    return true // Swallow release of the emergency-stop hold
                }
            }
        }
        return false
    }

    private fun triggerEmergencyStop() {
        SafetyGuardrail.deny()
        if (::actionExecutor.isInitialized) {
            actionExecutor.abort()
        }
        NovaStateHolder.setOrbState(OrbState.IDLE)
        NovaStateHolder.pushToolLog(
            ToolCallLog(
                id = "estop_${System.currentTimeMillis()}",
                name = "NOVA_EMERGENCY_STOP",
                argsSummary = "KEYCODE_VOLUME_DOWN held ≥ 1.5s",
                resultSummary = "Active automation aborted",
                ok = true,
            ),
        )
        sendBroadcast(
            Intent(ACTION_EMERGENCY_STOP).apply {
                setPackage(packageName)
                putExtra("reason", "volume_down_long_press")
                putExtra("timestamp_ms", System.currentTimeMillis())
            },
        )
    }

    fun activePackageName(): String = rootInActiveWindow?.packageName?.toString().orEmpty()

    fun nodeDisplayText(id: Int): String {
        val node = uiTreeExtractor.getNode(id) ?: return ""
        val t = node.text?.toString()?.trim().orEmpty()
        val d = node.contentDescription?.toString()?.trim().orEmpty()
        return listOf(t, d).filter { it.isNotEmpty() }.joinToString(" ")
    }

    suspend fun captureScreenshotBase64(): Result<String> = ScreenCaptureHelper.captureBase64Jpeg(this)

    fun extractUiTree(): UiTreeSnapshot = uiTreeExtractor.extract(rootInActiveWindow)

    fun readScreenText(maxChars: Int = 4000): String {
        val snapshot = extractUiTree()
        val sb = StringBuilder()
        for (i in 0 until snapshot.json.length()) {
            val node = snapshot.json.optJSONObject(i) ?: continue
            val line = node.optString("text").ifBlank { node.optString("desc") }
            if (line.isNotBlank()) {
                sb.append(line).append('\n')
                if (sb.length >= maxChars) break
            }
        }
        return sb.toString().trim()
    }

    fun tapNode(id: Int): Boolean {
        if (!::actionExecutor.isInitialized) return false
        actionExecutor.resetAbort()
        return actionExecutor.tapNode(id)
    }

    fun tapCoordinates(x: Float, y: Float): Boolean {
        if (!::actionExecutor.isInitialized) return false
        actionExecutor.resetAbort()
        return actionExecutor.tapCoordinates(x, y)
    }

    fun swipe(direction: String): Boolean {
        if (!::actionExecutor.isInitialized) return false
        actionExecutor.resetAbort()
        return actionExecutor.swipe(direction)
    }

    fun inputText(id: Int, text: String, submit: Boolean = false): Boolean {
        if (!::actionExecutor.isInitialized) return false
        actionExecutor.resetAbort()
        return actionExecutor.inputText(id, text, submit)
    }

    fun clickByText(query: String): Boolean {
        val needle = query.trim().lowercase()
        if (needle.isEmpty()) return false
        val snapshot = extractUiTree()
        for (i in 0 until snapshot.json.length()) {
            val obj = snapshot.json.optJSONObject(i) ?: continue
            if (obj.optString("text").lowercase().contains(needle) ||
                obj.optString("desc").lowercase().contains(needle)
            ) {
                return tapNode(obj.optInt("id"))
            }
        }
        return false
    }

    fun runGlobalAction(action: String): Boolean {
        if (!::actionExecutor.isInitialized) return false
        actionExecutor.resetAbort()
        return actionExecutor.globalAction(action)
    }

    /** Finds the first visible node matching any keyword (text or contentDescription) and taps it. */
    fun clickMatchingAny(keywords: List<String>): Pair<Boolean, String> {
        if (!::actionExecutor.isInitialized) return false to "Executor not ready"
        actionExecutor.resetAbort()
        val snapshot = extractUiTree()
        for (kw in keywords) {
            val needle = kw.trim().lowercase()
            if (needle.isEmpty()) continue
            for (i in 0 until snapshot.json.length()) {
                val obj = snapshot.json.optJSONObject(i) ?: continue
                val t = obj.optString("text")
                val d = obj.optString("desc")
                if (t.lowercase().contains(needle) || d.lowercase().contains(needle)) {
                    val ok = actionExecutor.tapNode(obj.optInt("id"))
                    if (ok) return true to (t.ifBlank { d })
                }
            }
        }
        return false to "No matching control found"
    }

    /** Finds the first visible node matching any viewId suffix/substring and taps it. */
    fun clickByViewId(viewIds: List<String>): Pair<Boolean, String> {
        if (!::actionExecutor.isInitialized) return false to "Executor not ready"
        actionExecutor.resetAbort()
        val snapshot = extractUiTree()
        for (target in viewIds) {
            val needle = target.trim().lowercase()
            if (needle.isEmpty()) continue
            for (i in 0 until snapshot.json.length()) {
                val obj = snapshot.json.optJSONObject(i) ?: continue
                val vid = obj.optString("viewId").lowercase()
                if (vid.isNotEmpty() && (vid == needle || vid.endsWith(":id/$needle") || vid.contains(needle))) {
                    val ok = actionExecutor.tapNode(obj.optInt("id"))
                    if (ok) return true to obj.optString("viewId")
                }
            }
        }
        return false to "No matching viewId found"
    }

    /** Finds the first editable input (optionally filtered by viewId hints) and sets text. */
    fun inputIntoEditable(
        text: String,
        preferredViewIds: List<String> = emptyList(),
        submit: Boolean = false,
    ): Boolean {
        if (!::actionExecutor.isInitialized) return false
        actionExecutor.resetAbort()
        val snapshot = extractUiTree()
        // 1. Prefer editable nodes matching viewId hints (e.g. WhatsApp entry / search box).
        if (preferredViewIds.isNotEmpty()) {
            for (hint in preferredViewIds) {
                val needle = hint.trim().lowercase()
                for (i in 0 until snapshot.json.length()) {
                    val obj = snapshot.json.optJSONObject(i) ?: continue
                    if (obj.optBoolean("editable") && obj.optString("viewId").lowercase().contains(needle)) {
                        if (actionExecutor.inputText(obj.optInt("id"), text, submit)) return true
                    }
                }
            }
        }
        // 2. Fall back to the first visible editable node.
        for (i in 0 until snapshot.json.length()) {
            val obj = snapshot.json.optJSONObject(i) ?: continue
            if (obj.optBoolean("editable")) {
                if (actionExecutor.inputText(obj.optInt("id"), text, submit)) return true
            }
        }
        return false
    }

    /** Checks if any node with a matching viewId/desc is currently visible and returns its text. */
    fun textOfViewId(viewIdHint: String): String? {
        val needle = viewIdHint.trim().lowercase()
        val snapshot = extractUiTree()
        for (i in 0 until snapshot.json.length()) {
            val obj = snapshot.json.optJSONObject(i) ?: continue
            if (obj.optString("viewId").lowercase().contains(needle)) {
                return obj.optString("text")
            }
        }
        return null
    }

    /** Expands Quick Settings and taps the first matching tile (Hotspot, Wi-Fi, Data, Screen Record, etc.). */
    suspend fun clickQuickSettingsTile(keywords: List<String>): Pair<Boolean, String> {
        if (!runGlobalAction("QUICK_SETTINGS")) return false to "Could not expand Quick Settings"
        kotlinx.coroutines.delay(550L)
        val firstTry = clickMatchingAny(keywords)
        if (firstTry.first) return firstTry
        // Many phones place Screen Record / Hotspot / Battery Saver on page 2 of Quick Settings.
        swipe("left")
        kotlinx.coroutines.delay(450L)
        return clickMatchingAny(keywords)
    }
}
