package com.nova.assistant.routines

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

data class CustomRoutine(
    val id: String,
    val name: String,
    val steps: List<String>,
)

/**
 * Persists user-created multi-step routines locally in SharedPreferences.
 */
object CustomRoutineStore {
    private const val PREFS_NAME = "nova_custom_routines_v1"
    private const val KEY_JSON = "routines_json"

    private val _routines = MutableStateFlow<List<CustomRoutine>>(emptyList())
    val routines: StateFlow<List<CustomRoutine>> = _routines.asStateFlow()

    fun init(context: Context) {
        val raw = context.applicationContext
            .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_JSON, "[]")
            .orEmpty()
        _routines.value = deserialize(raw)
    }

    fun add(context: Context, name: String, rawSteps: String): CustomRoutine? {
        val cleanName = name.trim()
        val parsed = parseSteps(rawSteps)
        if (cleanName.isEmpty() || parsed.isEmpty()) return null
        val item = CustomRoutine(
            id = UUID.randomUUID().toString(),
            name = cleanName,
            steps = parsed,
        )
        val updated = _routines.value + item
        persist(context, updated)
        return item
    }

    fun remove(context: Context, id: String) {
        persist(context, _routines.value.filterNot { it.id == id })
    }

    private fun persist(context: Context, items: List<CustomRoutine>) {
        _routines.value = items
        context.applicationContext
            .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_JSON, serialize(items))
            .apply()
    }

    /** Splits multi-line routine step input, trimming whitespace and dropping blanks. */
    internal fun parseSteps(rawSteps: String): List<String> =
        rawSteps.lines()
            .map { it.trim().removePrefix("-").removePrefix("•").trim() }
            .filter { it.isNotEmpty() }

    internal fun serialize(items: List<CustomRoutine>): String {
        val arr = JSONArray()
        for (item in items) {
            val stepsArr = JSONArray()
            item.steps.forEach { stepsArr.put(it) }
            arr.put(
                JSONObject()
                    .put("id", item.id)
                    .put("name", item.name)
                    .put("steps", stepsArr),
            )
        }
        return arr.toString()
    }

    internal fun deserialize(rawJson: String): List<CustomRoutine> {
        if (rawJson.isBlank()) return emptyList()
        return try {
            val arr = JSONArray(rawJson)
            buildList {
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val id = obj.optString("id").trim()
                    val name = obj.optString("name").trim()
                    val stepsArr = obj.optJSONArray("steps") ?: JSONArray()
                    val steps = buildList {
                        for (j in 0 until stepsArr.length()) {
                            stepsArr.optString(j).trim().takeIf { it.isNotEmpty() }?.let(::add)
                        }
                    }
                    if (id.isNotEmpty() && name.isNotEmpty() && steps.isNotEmpty()) {
                        add(CustomRoutine(id = id, name = name, steps = steps))
                    }
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }
}
