package com.nova.assistant.accessibility

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.os.Bundle
import android.view.accessibility.AccessibilityNodeInfo
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Executes high-level UI interactions and natural gestures through
 * NovaAccessibilityService, honoring immediate emergency-stop abort flags.
 */
class DeviceActionExecutor(
    private val service: AccessibilityService,
    private val extractor: UiTreeExtractor,
) {
    private val aborted = AtomicBoolean(false)

    fun resetAbort() {
        aborted.set(false)
    }

    fun abort() {
        aborted.set(true)
    }

    fun isAborted(): Boolean = aborted.get()

    /**
     * Finds the cached node by ID and executes ACTION_CLICK.
     * Falls back to dispatching an 80ms tap gesture at its center coordinates
     * if performAction returns false.
     */
    fun tapNode(id: Int): Boolean {
        if (aborted.get()) return false
        val node = extractor.getNode(id)
        val center = extractor.getCenter(id)

        if (node != null) {
            val clicked = try {
                node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            } catch (_: IllegalStateException) {
                false
            }
            if (clicked) return true
        }

        // Gesture fallback at the cached screen center coordinates.
        return if (center != null) {
            tapCoordinates(center.first, center.second)
        } else {
            false
        }
    }

    /**
     * Dispatches a natural 80ms tap gesture at screen coordinates (x, y).
     */
    fun tapCoordinates(x: Float, y: Float): Boolean {
        if (aborted.get()) return false
        val path = Path().apply {
            moveTo(x.coerceAtLeast(0f), y.coerceAtLeast(0f))
        }
        val stroke = GestureDescription.StrokeDescription(path, 0L, 80L)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return service.dispatchGesture(gesture, null, null)
    }

    /**
     * Dispatches a smooth 300ms swipe gesture spanning 60% of the screen
     * width or height in the requested direction ("up", "down", "left", "right").
     */
    fun swipe(direction: String): Boolean {
        if (aborted.get()) return false
        val dm = service.resources.displayMetrics
        val w = dm.widthPixels.toFloat()
        val h = dm.heightPixels.toFloat()
        val cx = w / 2f
        val cy = h / 2f
        val dx = w * 0.30f // 60% total span centered horizontally
        val dy = h * 0.30f // 60% total span centered vertically

        val (startX, startY, endX, endY) = when (direction.trim().lowercase()) {
            "up" -> floatArrayOf(cx, cy + dy, cx, cy - dy)
            "down" -> floatArrayOf(cx, cy - dy, cx, cy + dy)
            "left" -> floatArrayOf(cx + dx, cy, cx - dx, cy)
            "right" -> floatArrayOf(cx - dx, cy, cx + dx, cy)
            else -> return false
        }

        val path = Path().apply {
            moveTo(startX, startY)
            lineTo(endX, endY)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0L, 300L)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return service.dispatchGesture(gesture, null, null)
    }

    /**
     * Focuses the node, sets text via ACTION_SET_TEXT, and optionally submits
     * via ACTION_IME_ENTER (supported natively on API 30+).
     */
    fun inputText(id: Int, text: String, submit: Boolean): Boolean {
        if (aborted.get()) return false
        val node = extractor.getNode(id) ?: return false

        // Focus node first (best-effort click fallback if focus isn't accepted).
        val focused = node.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        if (!focused) {
            node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        }

        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        }
        val textSet = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)

        if (submit && !aborted.get()) {
            node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
        }
        return textSet
    }

    /**
     * Maps navigation command strings to AccessibilityService global actions.
     */
    fun globalAction(action: String): Boolean {
        if (aborted.get()) return false
        val code = when (action.trim().uppercase()) {
            "BACK" -> AccessibilityService.GLOBAL_ACTION_BACK
            "HOME" -> AccessibilityService.GLOBAL_ACTION_HOME
            "RECENTS", "RECENT" -> AccessibilityService.GLOBAL_ACTION_RECENTS
            "NOTIFICATIONS", "NOTIFICATION" -> AccessibilityService.GLOBAL_ACTION_NOTIFICATIONS
            "QUICK_SETTINGS" -> AccessibilityService.GLOBAL_ACTION_QUICK_SETTINGS
            "LOCK_SCREEN", "LOCK" -> AccessibilityService.GLOBAL_ACTION_LOCK_SCREEN
            "SCREENSHOT" -> AccessibilityService.GLOBAL_ACTION_TAKE_SCREENSHOT
            "POWER_DIALOG" -> AccessibilityService.GLOBAL_ACTION_POWER_DIALOG
            else -> return false
        }
        return service.performGlobalAction(code)
    }
}
