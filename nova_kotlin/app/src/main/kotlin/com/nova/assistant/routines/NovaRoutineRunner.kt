package com.nova.assistant.routines

import android.content.Context
import android.os.BatteryManager
import com.nova.assistant.actions.AndroidActionsController
import com.nova.assistant.actions.ExtendedDeviceController
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.intelligence.NightModeManager
import com.nova.assistant.tools.WebIntelligenceTools
import org.json.JSONArray
import org.json.JSONObject

/**
 * One-tap & voice-triggered daily routines for Nova AI.
 */
object NovaRoutineRunner {
    data class RoutineSpec(val id: String, val label: String, val summary: String)

    val allRoutines = listOf(
        RoutineSpec("morning", "Good Morning", "Date, weather, top 3 news, battery & open reminders"),
        RoutineSpec("focus", "Focus Mode", "DND toggle, 30% brightness & Spotify lo-fi focus"),
        RoutineSpec("sleep", "Sleep Mode", "Night Mode ON, Battery Saver & 15% dim screen"),
        RoutineSpec("battery_rescue", "Battery Rescue", "Battery Saver, 20% brightness & battery check"),
    )

    suspend fun run(context: Context, name: String): JSONObject {
        val actions = AndroidActionsController(context.applicationContext)
        val ext = ExtendedDeviceController(context.applicationContext)
        val cfg = NovaConfigStore(context.applicationContext).settings.value
        val bm = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val batPct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)

        return when (name.trim().lowercase().replace(" ", "_")) {
            "morning", "good_morning", "morning_brief" -> {
                val dt = WebIntelligenceTools.getDateTime()
                val wx = WebIntelligenceTools.getWeather(cfg.homeCity)
                val news = WebIntelligenceTools.getTopNews(limit = 3)
                val openRem = JSONArray()
                NovaHistoryStore.listReminders(false).take(5).forEach { openRem.put(it.text) }
                JSONObject()
                    .put("ok", true)
                    .put("routine", "Good Morning")
                    .put("datetime", dt)
                    .put("weather", wx)
                    .put("top_news", news.optJSONArray("headlines") ?: JSONArray())
                    .put("battery_percent", batPct)
                    .put("open_reminders", openRem)
                    .put(
                        "message",
                        "${dt.optString("date")}, ${dt.optString("time")} • ${wx.optString("temperature_c", "—")}°C ${wx.optString("condition")} • Battery $batPct% • ${openRem.length()} open reminders",
                    )
            }
            "focus", "focus_mode", "study" -> {
                val dnd = ext.systemToggle("dnd", true)
                val br = actions.setBrightness(30)
                val sp = ext.spotifyControl("search", "lofi focus beats")
                JSONObject()
                    .put("ok", true)
                    .put("routine", "Focus Mode")
                    .put("message", "Focus Mode started: ${dnd.second}; ${br.second}; ${sp.second}")
            }
            "sleep", "sleep_mode", "night" -> {
                val nm = NightModeManager.applyCommand("on", cfg.nightModeAuto)
                val bs = ext.systemToggle("battery_saver", true)
                val br = actions.setBrightness(15)
                JSONObject()
                    .put("ok", true)
                    .put("routine", "Sleep Mode")
                    .put("message", "$nm; ${bs.second}; ${br.second}")
            }
            "battery_rescue", "save_battery", "low_battery" -> {
                val bs = ext.systemToggle("battery_saver", true)
                val br = actions.setBrightness(20)
                JSONObject()
                    .put("ok", true)
                    .put("routine", "Battery Rescue")
                    .put("battery_percent", batPct)
                    .put("message", "Battery at $batPct%. ${bs.second}; ${br.second}")
            }
            else -> JSONObject()
                .put("ok", false)
                .put("error", "Unknown routine '$name'. Try: morning, focus, sleep, battery_rescue.")
        }
    }
}
