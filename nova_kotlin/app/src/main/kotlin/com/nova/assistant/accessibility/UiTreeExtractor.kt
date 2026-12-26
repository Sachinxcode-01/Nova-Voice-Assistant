package com.nova.assistant.accessibility

import android.graphics.Rect
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject

/**
 * Snapshot of the currently active window's interactive UI tree:
 * compact JSON payload for the LLM plus an ID-keyed cache for DeviceActionExecutor.
 */
data class UiTreeSnapshot(
    val json: JSONArray,
    val nodeCount: Int,
    val capturedAtMs: Long = System.currentTimeMillis(),
)

/**
 * Recursively traverses rootInActiveWindow and outputs a compact, token-efficient
 * JSON array containing only meaningful/interactive nodes.
 */
class UiTreeExtractor(
    private val maxNodes: Int = 180,
    private val maxDepth: Int = 28,
) {
    private val cacheLock = Any()
    private val cachedNodes = HashMap<Int, AccessibilityNodeInfo>()
    private val cachedCenters = HashMap<Int, Pair<Float, Float>>()

    /**
     * Extracts the active window UI tree and refreshes the internal node cache.
     */
    fun extract(root: AccessibilityNodeInfo?): UiTreeSnapshot {
        val output = JSONArray()
        val nextNodes = HashMap<Int, AccessibilityNodeInfo>()
        val nextCenters = HashMap<Int, Pair<Float, Float>>()

        if (root != null) {
            var nextId = 1
            val bounds = Rect()

            fun visit(node: AccessibilityNodeInfo?, depth: Int) {
                if (node == null || depth > maxDepth || nextId > maxNodes) return
                if (!node.isVisibleToUser) return

                val text = node.text?.toString()?.trim().orEmpty()
                val desc = node.contentDescription?.toString()?.trim().orEmpty()
                val viewId = node.viewIdResourceName.orEmpty()
                val clickable = node.isClickable
                val scrollable = node.isScrollable
                val editable = node.isEditable

                val keep = text.isNotEmpty() || desc.isNotEmpty() || viewId.isNotEmpty() || clickable || scrollable || editable
                if (keep) {
                    node.getBoundsInScreen(bounds)
                    val validBounds = bounds.width() > 0 && bounds.height() > 0
                    if (validBounds) {
                        val id = nextId++
                        val cx = bounds.exactCenterX()
                        val cy = bounds.exactCenterY()

                        nextNodes[id] = node
                        nextCenters[id] = cx to cy

                        val item = JSONObject()
                            .put("id", id)
                            .put("text", text)
                            .put("desc", desc)
                            .put("viewId", viewId)
                            .put("type", shortClassName(node.className?.toString()))
                            .put(
                                "bounds",
                                JSONArray()
                                    .put(bounds.left)
                                    .put(bounds.top)
                                    .put(bounds.right)
                                    .put(bounds.bottom),
                            )
                            .put(
                                "center",
                                JSONArray()
                                    .put(cx.toInt())
                                    .put(cy.toInt()),
                            )
                            .put("clickable", clickable)
                            .put("editable", editable)
                            .put("scrollable", scrollable)
                        output.put(item)
                    }
                }

                for (i in 0 until node.childCount) {
                    if (nextId > maxNodes) break
                    visit(node.getChild(i), depth + 1)
                }
            }

            visit(root, 0)
        }

        synchronized(cacheLock) {
            cachedNodes.clear()
            cachedCenters.clear()
            cachedNodes.putAll(nextNodes)
            cachedCenters.putAll(nextCenters)
        }

        return UiTreeSnapshot(json = output, nodeCount = output.length())
    }

    fun getNode(id: Int): AccessibilityNodeInfo? = synchronized(cacheLock) { cachedNodes[id] }

    fun getCenter(id: Int): Pair<Float, Float>? = synchronized(cacheLock) { cachedCenters[id] }

    fun clearCache() {
        synchronized(cacheLock) {
            cachedNodes.clear()
            cachedCenters.clear()
        }
    }

    private fun shortClassName(raw: String?): String {
        if (raw.isNullOrBlank()) return "View"
        return raw.substringAfterLast('.').ifBlank { raw }
    }
}
