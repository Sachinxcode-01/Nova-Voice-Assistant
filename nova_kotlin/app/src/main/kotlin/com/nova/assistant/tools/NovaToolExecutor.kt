package com.nova.assistant.tools

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.BatteryManager
import android.provider.AlarmClock
import android.provider.CalendarContract
import com.nova.assistant.actions.AndroidActionsController
import com.nova.assistant.actions.CallAlarmController
import com.nova.assistant.actions.ExtendedDeviceController
import com.nova.assistant.actions.GalleryController
import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.apps.instagram.InstagramController
import com.nova.assistant.apps.whatsapp.WhatsAppController
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import com.nova.assistant.calls.NovaCallTracker
import com.nova.assistant.camera.CameraControlHelper
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.cricket.CricketUpdatesEngine
import com.nova.assistant.data.NovaConfigStore
import com.nova.assistant.data.NovaHistoryStore
import com.nova.assistant.data.OwnerVerificationStore
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.intelligence.HumanPresence
import com.nova.assistant.intelligence.NightModeManager
import com.nova.assistant.intelligence.RoastManager
import com.nova.assistant.launcher.AppLauncher
import com.nova.assistant.notifications.NovaSmartReader
import com.nova.assistant.reminders.ReminderScheduler
import com.nova.assistant.routines.NovaRoutineRunner
import com.nova.assistant.safety.SafetyGuardrail
import com.nova.assistant.safety.TouchGuardManager
import com.nova.assistant.service.NovaAccessibilityService
import com.nova.assistant.service.NovaNotificationService
import org.json.JSONArray
import org.json.JSONObject

/**
 * Executes JSON tool-call payloads received over the LiveKit Data Channel,
 * enforcing SafetyGuardrail checks before clicks or text input, and returns
 * a structured JSON tool-result payload.
 */
class NovaToolExecutor(private val context: Context) {
    private val appLauncher = AppLauncher(context.applicationContext)
    private val actions = AndroidActionsController(context.applicationContext)
    private val whatsApp = WhatsAppController(context.applicationContext)
    private val instagram = InstagramController(context.applicationContext)
    private val gallery = GalleryController(context.applicationContext)
    private val callAlarm = CallAlarmController(context.applicationContext)
    private val ext = ExtendedDeviceController(context.applicationContext)
    private val aiClient = NovaAiClient()
    private val configStore = NovaConfigStore(context.applicationContext)
    private val uiMutex = Mutex()

    companion object {
        private val uiTools = setOf(
            "instagram_control",
            "instagram_open",
            "gallery_control",
            "open_gallery",
            "shop_search",
            "shop_add_to_cart",
            "shop_batch_add_to_cart",
            "shop_open_cart",
            "shop_open_orders",
            "shop_open_section",
            "shop_proceed_to_order",
            "whatsapp_open",
            "whatsapp_search",
            "send_whatsapp_message",
            "whatsapp_voice_call",
            "whatsapp_video_call",
            "tap_node",
            "tap_element",
            "tap_coordinates",
            "swipe",
            "swipe_screen",
            "input_text",
            "type_text",
            "click_screen_text",
            "global_action",
            "screen_recorder_control",
            "take_photo",
        )

        fun isUiTool(name: String): Boolean = name.trim().lowercase() in uiTools
    }

    suspend fun execute(callId: String, name: String, args: JSONObject): JSONObject {
        val result = try {
            when (name) {
                "open_app" -> {
                    val (ok, msg) = appLauncher.launchApp(args.optString("name"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "deep_link" -> {
                    val (ok, msg) = appLauncher.deepLink(args.optString("uri"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "set_volume" -> setVolume(args.optInt("percent", 50))
                "get_battery" -> getBattery()
                "set_alarm" -> setAlarm(
                    hour = args.optInt("hour", 7),
                    minute = args.optInt("minute", 0),
                    label = args.optString("message", "Nova Alarm"),
                )
                "set_timer" -> setTimer(
                    seconds = args.optInt("seconds", 60),
                    label = args.optString("message", "Nova Timer"),
                )
                "open_url" -> {
                    val (ok, msg) = appLauncher.deepLink(args.optString("url"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "make_call" -> makeCallGuarded(
                    target = args.optString("target").ifBlank { args.optString("number") },
                    direct = args.optBoolean("direct", false),
                )
                "get_call_logs" -> {
                    ownerGateReason(requireStrict = false)?.let { reason ->
                        return wrapResult(callId, name, JSONObject().put("ok", false).put("blocked", true).put("error", reason))
                    }
                    callAlarm.getCallLogs(
                        limit = args.optInt("limit", 15),
                        filter = args.optString("filter", "all"),
                        query = args.optString("query"),
                    )
                }
                "get_alarms_status" -> callAlarm.getAlarmListStatus(
                    openClockApp = args.optBoolean("open_clock_app", false),
                )
                "show_alarms" -> {
                    val (ok, msg) = callAlarm.showAlarms()
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "show_timers" -> {
                    val (ok, msg) = callAlarm.showTimers()
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "dismiss_alarm" -> {
                    val (ok, msg) = callAlarm.dismissAlarm(args.optString("label"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "snooze_alarm" -> {
                    val (ok, msg) = callAlarm.snoozeAlarm()
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "get_call_status" -> {
                    val inc = NovaCallTracker.incomingCall.value
                    val active = NovaCallTracker.inCallState.value
                    val missed = NovaCallTracker.lastMissedCall.value
                    JSONObject()
                        .put("ok", true)
                        .put("incoming_active", inc != null)
                        .put("incoming_caller", inc?.displayLabel.orEmpty())
                        .put("incoming_number", inc?.callerNumber.orEmpty())
                        .put("call_connected", active.active)
                        .put("speaker_on", active.speakerOn)
                        .put("muted", active.muted)
                        .put("recording", active.recording)
                        .put("last_missed_caller", missed?.displayLabel.orEmpty())
                        .put("last_missed_number", missed?.callerNumber.orEmpty())
                        .put(
                            "message",
                            when {
                                inc != null -> "Incoming call from ${inc.displayLabel}"
                                active.active -> "In call with ${active.call?.displayLabel ?: "caller"}"
                                missed != null -> "Last missed call was from ${missed.displayLabel}"
                                else -> "No active or recent missed calls"
                            },
                        )
                }
                "call_action" -> {
                    val appCtx = context.applicationContext
                    val act = args.optString("action").trim().lowercase()
                    val (ok, msg) = when (act) {
                        "speaker_on" -> NovaCallTracker.toggleSpeaker(appCtx, true)
                        "speaker_off" -> NovaCallTracker.toggleSpeaker(appCtx, false)
                        "speaker", "speaker_toggle" -> NovaCallTracker.toggleSpeaker(appCtx, null)
                        "mute" -> NovaCallTracker.toggleMute(appCtx, true)
                        "unmute" -> NovaCallTracker.toggleMute(appCtx, false)
                        "mute_toggle" -> NovaCallTracker.toggleMute(appCtx, null)
                        "record", "rec", "call_record" -> NovaCallTracker.toggleCallRecord(appCtx)
                        "dialpad", "keypad" -> NovaCallTracker.openDialpad(appCtx)
                        "press_digit", "digit" -> NovaCallTracker.pressDialpadDigit(appCtx, args.optString("digit"))
                        "end", "end_call", "hang_up" -> NovaCallTracker.rejectCall(appCtx)
                        else -> false to "Unknown call_action '$act' (use speaker_on/off/toggle, mute/unmute/toggle, record, dialpad, press_digit, end_call)"
                    }
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "answer_call" -> {
                    val (ok, msg) = NovaCallTracker.answerCall(context.applicationContext)
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "reject_call" -> {
                    val replyMsg = args.optString("reply_message").trim()
                    val callerSnapshot = NovaCallTracker.incomingCall.value
                    val (ok, msg) = NovaCallTracker.rejectCall(context.applicationContext)
                    val combined = if (replyMsg.isNotEmpty() && callerSnapshot != null) {
                        val (_, rMsg) = NovaCallTracker.replyWithMessage(context.applicationContext, replyMsg, callerSnapshot)
                        "$msg; $rMsg"
                    } else {
                        msg
                    }
                    JSONObject().put("ok", ok).put("message", combined)
                }
                "reply_call_with_message" -> {
                    val (ok, msg) = NovaCallTracker.replyWithMessage(
                        context = context.applicationContext,
                        message = args.optString("message"),
                    )
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "explain_nova_feature" -> {
                    val query = args.optString("feature").trim()
                    val match = if (query.isEmpty()) null else NovaFeatureCatalog.findBestMatch(query)
                    if (match == null) {
                        JSONObject()
                            .put("ok", true)
                            .put("count", NovaFeatureCatalog.features.size)
                            .put("message", NovaFeatureCatalog.formatOverview())
                    } else {
                        val stepsArr = JSONArray().apply { match.steps.forEach(::put) }
                        val permsArr = JSONArray().apply { match.permissions.forEach(::put) }
                        val exArr = JSONArray().apply { match.examples.forEach(::put) }
                        JSONObject()
                            .put("ok", true)
                            .put("id", match.id)
                            .put("title", match.title)
                            .put("category", match.category)
                            .put("how_it_works", match.howItWorks)
                            .put("steps", stepsArr)
                            .put("permissions", permsArr)
                            .put("examples", exArr)
                            .put("message", NovaFeatureCatalog.formatSpeechExplanation(match))
                    }
                }
                "send_whatsapp_message" -> whatsappMessageGuarded(
                    target = args.optString("target").ifBlank { args.optString("phone") },
                    message = args.optString("message"),
                    autoSend = args.optBoolean("auto_send", true),
                )
                "whatsapp_open" -> {
                    val target = args.optString("target").trim()
                    val (ok, msg) = if (target.isEmpty()) whatsApp.openHome()
                    else whatsApp.searchContact(target, openFirstResult = true)
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "whatsapp_search" -> {
                    val (ok, msg) = whatsApp.searchContact(
                        query = args.optString("query").ifBlank { args.optString("target") },
                        openFirstResult = args.optBoolean("open_chat", false),
                    )
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "whatsapp_voice_call" -> whatsappCallGuarded(
                    target = args.optString("target").ifBlank { args.optString("phone") },
                    isVideo = false,
                )
                "whatsapp_video_call" -> whatsappCallGuarded(
                    target = args.optString("target").ifBlank { args.optString("phone") },
                    isVideo = true,
                )
                "send_whatsapp_media" -> whatsappMediaGuarded(
                    caption = args.optString("caption"),
                    kind = args.optString("kind", "image"),
                )
                "youtube_search" -> {
                    val (ok, msg) = actions.youtubeSearch(args.optString("query"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "instagram_open" -> {
                    val (ok, msg) = instagram.open(args.optString("target", "home"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "instagram_control" -> {
                    val (ok, msg) = instagram.perform(
                        action = args.optString("action", "open"),
                        target = args.optString("target"),
                        count = args.optInt("count", 1),
                    )
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "gallery_control" -> {
                    val action = args.optString("action", "open")
                    if (action.trim().lowercase() == "delete") {
                        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
                            action = "Delete gallery item",
                            packageName = "com.google.android.apps.photos",
                            targetText = "delete current photo or video",
                        )
                        if (!allowed) {
                            return wrapResult(
                                callId,
                                name,
                                JSONObject().put("ok", false).put("blocked", true).put("error", "User denied gallery delete"),
                            )
                        }
                    }
                    gallery.perform(
                        action = action,
                        query = args.optString("query"),
                        kind = args.optString("kind", "all"),
                        limit = args.optInt("limit", 10),
                    )
                }
                "media_control" -> {
                    val (ok, msg) = actions.mediaControl(args.optString("action", "playpause"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "play_media_url" -> {
                    val (ok, msg) = actions.playMediaUrl(args.optString("url"), args.optString("kind", "video"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "send_sms" -> smsGuarded(
                    target = args.optString("target").ifBlank { args.optString("number") },
                    body = args.optString("body"),
                )
                "send_email" -> {
                    val (ok, msg) = actions.sendEmail(args.optString("to"), args.optString("subject"), args.optString("body"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "open_maps" -> {
                    val (ok, msg) = actions.openMaps(args.optString("destination"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "set_brightness" -> {
                    val (ok, msg) = actions.setBrightness(args.optInt("percent", 50))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "get_clipboard" -> JSONObject().put("ok", true).put("text", actions.getClipboard())
                "set_clipboard" -> JSONObject().put("ok", actions.setClipboard(args.optString("text")))
                "share_text" -> {
                    val (ok, msg) = actions.shareText(args.optString("text"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "get_notifications" -> getNotifications(args.optInt("limit", 12))
                "reply_notification" -> replyNotification(
                    key = args.optString("key"),
                    replyText = args.optString("reply_text").ifBlank { args.optString("text") },
                )
                "capture_screenshot", "capture_screen" -> captureScreenshot()
                "analyze_screen" -> analyzeScreen(
                    prompt = args.optString("prompt"),
                    provider = args.optString("provider").ifBlank { null },
                )
                "spotify_control" -> {
                    val (ok, msg) = ext.spotifyControl(args.optString("action", "playpause"), args.optString("query"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "snapchat_open" -> {
                    val (ok, msg) = ext.snapchatOpen(args.optString("target", "camera"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "youtube_open" -> {
                    val (ok, msg) = ext.youtubeOpen(args.optString("target", "home"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "open_gallery" -> {
                    val (ok, msg) = ext.openGallery()
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "linkedin_open" -> {
                    val (ok, msg) = ext.linkedinOpen(args.optString("target", "home"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "telegram_open" -> {
                    val (ok, msg) = ext.telegramOpen(args.optString("target"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "telegram_send_message" -> {
                    val allowed = SafetyGuardrail.requireApprovalIfSensitive(
                        action = "Telegram message",
                        packageName = "org.telegram.messenger",
                        targetText = "send to ${args.optString("target")}: ${args.optString("message")}",
                    )
                    if (!allowed) JSONObject().put("ok", false).put("blocked", true).put("error", "User denied Telegram message")
                    else {
                        val (ok, msg) = ext.telegramSendMessage(args.optString("message"), args.optString("target"))
                        JSONObject().put("ok", ok).put("message", msg)
                    }
                }
                "notes_add" -> {
                    val note = NovaHistoryStore.addNote(args.optString("title"), args.optString("body").ifBlank { args.optString("text") })
                    JSONObject().put("ok", true).put("id", note.id).put("title", note.title)
                }
                "notes_list" -> {
                    ownerGateReason(requireStrict = false)?.let { reason ->
                        return wrapResult(callId, name, JSONObject().put("ok", false).put("blocked", true).put("error", reason))
                    }
                    val arr = JSONArray()
                    NovaHistoryStore.listNotes(args.optString("query"), args.optInt("limit", 15)).forEach { n ->
                        arr.put(JSONObject().put("id", n.id).put("title", n.title).put("body", n.body))
                    }
                    JSONObject().put("ok", true).put("notes", arr)
                }
                "notes_delete" -> {
                    val ok = NovaHistoryStore.deleteNote(args.optString("query"))
                    JSONObject().put("ok", ok).put("message", if (ok) "Note deleted." else "No matching note found.")
                }
                "open_notes_app" -> {
                    val (ok, msg) = ext.openNotesApp()
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "screen_recorder_control" -> {
                    val (ok, msg) = ext.screenRecorderControl(args.optString("action", "start"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "open_audio_recorder" -> {
                    val (ok, msg) = ext.openAudioRecorder()
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "system_toggle" -> {
                    val turnOn = if (args.has("on")) args.optBoolean("on") else null
                    val (ok, msg) = ext.systemToggle(args.optString("target"), turnOn)
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "quick_share" -> {
                    val (ok, msg) = ext.quickShare(args.optString("text"), args.optBoolean("latest_photo", false))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "open_file_manager" -> {
                    val (ok, msg) = ext.openFileManager(args.optString("section", "open"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "list_files" -> {
                    val files = ext.listRecentMediaFiles(
                        limit = args.optInt("limit", 10),
                        kind = args.optString("kind", "all"),
                        query = args.optString("query"),
                    )
                    JSONObject().put("ok", true).put("count", files.length()).put("files", files)
                }
                "take_photo" -> {
                    val (ok, msg) = ext.takePhoto(
                        front = args.optBoolean("front", false),
                        autoShutter = args.optBoolean("auto_shutter", true),
                    )
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "record_video" -> {
                    val (ok, msg) = ext.recordVideo(args.optBoolean("front", false))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "shop_search" -> {
                    val (ok, msg) = ext.shopSearch(args.optString("store", "amazon"), args.optString("query"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "shop_add_to_cart" -> {
                    val (ok, msg) = ext.shopAddToCartAssist(args.optString("store", "amazon"), args.optString("query"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "shop_open_cart" -> {
                    val (ok, msg) = ext.shopOpenCart(args.optString("store", "amazon"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "shop_open_orders" -> {
                    val (ok, msg) = ext.shopOpenOrders(args.optString("store", "amazon"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "shop_open_section" -> {
                    val (ok, msg) = ext.shopOpenSection(
                        args.optString("store", "amazon"),
                        args.optString("section", "cart"),
                    )
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "shop_compare_search" -> ext.shopCompareSearch(args.optString("query"))
                "shop_batch_add_to_cart" -> {
                    val rawList = mutableListOf<String>()
                    args.optJSONArray("queries")?.let { arr ->
                        for (i in 0 until arr.length()) rawList.add(arr.optString(i))
                    }
                    if (rawList.isEmpty()) {
                        args.optString("query").split(',', ';').forEach { rawList.add(it) }
                    }
                    ext.shopBatchAddToCart(args.optString("store", "amazon"), rawList)
                }
                "run_multi_task" -> runMultiTask(
                    tasks = args.optJSONArray("tasks") ?: JSONArray(),
                    parallel = args.optBoolean("parallel", true),
                )
                "shop_proceed_to_order" -> {
                    ownerGateReason()?.let { reason ->
                        return wrapResult(callId, name, JSONObject().put("ok", false).put("blocked", true).put("error", reason))
                    }
                    val store = args.optString("store", "amazon")
                    val allowed = SafetyGuardrail.requireApprovalIfSensitive(
                        action = "Proceed to checkout / order",
                        packageName = store,
                        targetText = "proceed to buy / place order on $store",
                    )
                    if (!allowed) JSONObject().put("ok", false).put("blocked", true).put("error", "User denied checkout/order")
                    else {
                        val (ok, msg) = ext.shopProceedToOrderClick(store)
                        JSONObject().put("ok", ok).put("message", msg)
                    }
                }
                "toggle_flashlight" -> toggleFlashlight(
                    on = if (args.has("on")) args.optBoolean("on") else null,
                )
                "open_camera" -> {
                    val (ok, msg) = CameraControlHelper.openCamera(context, args.optBoolean("front", false))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "get_ui_tree" -> getUiTree()
                "read_screen" -> readScreen()
                "tap_node", "tap_element" -> tapNodeGuarded(args.optInt("id", -1))
                "tap_coordinates" -> tapCoordinatesGuarded(
                    x = args.optDouble("x", 0.0).toFloat(),
                    y = args.optDouble("y", 0.0).toFloat(),
                )
                "swipe", "swipe_screen" -> swipe(args.optString("direction"))
                "input_text", "type_text" -> inputTextGuarded(
                    id = args.optInt("id", -1),
                    text = args.optString("text"),
                    submit = args.optBoolean("submit", false),
                )
                "click_screen_text" -> clickScreenTextGuarded(args.optString("text"))
                "global_action" -> globalAction(args.optString("action"))
                "confirm_action" -> {
                    SafetyGuardrail.confirm()
                    JSONObject().put("ok", true).put("decision", "confirmed")
                }
                "deny_action" -> {
                    SafetyGuardrail.deny()
                    JSONObject().put("ok", true).put("decision", "denied")
                }
                "get_weather" -> {
                    val city = args.optString("city").ifBlank { configStore.settings.value.homeCity }
                    WebIntelligenceTools.getWeather(city)
                }
                "search_web" -> WebIntelligenceTools.searchWeb(args.optString("query"))
                "get_top_news" -> WebIntelligenceTools.getTopNews(args.optString("topic"), args.optInt("limit", 5))
                "get_live_cricket" -> {
                    val category = args.optString("category", "all").ifBlank { "all" }
                    val team = args.optString("team").trim()
                    val limit = args.optInt("limit", 6)
                    val feed = CricketUpdatesEngine.refresh(team)
                    CricketUpdatesEngine.toJson(feed, category = category, teamFilter = team, limit = limit)
                }
                "search_shopping" -> {
                    val q = args.optString("query")
                    val store = args.optString("store", "amazon")
                    val url = WebIntelligenceTools.buildShoppingUrl(q, store)
                    val (ok, msg) = appLauncher.deepLink(url)
                    JSONObject().put("ok", ok).put("message", msg).put("url", url)
                }
                "get_datetime" -> WebIntelligenceTools.getDateTime()
                "get_device_status" -> getDeviceStatus()
                "open_settings_panel" -> openSettingsPanel(args.optString("panel"))
                "create_calendar_event" -> createCalendarEvent(
                    title = args.optString("title"),
                    description = args.optString("description"),
                    location = args.optString("location"),
                )
                "morning_brief" -> buildMorningBrief()
                "remember_fact" -> {
                    val (ok, msg) = NovaHistoryStore.rememberFact(args.optString("fact"))
                    JSONObject().put("ok", ok).put("message", msg)
                }
                "recall_memories" -> {
                    ownerGateReason(requireStrict = false)?.let { reason ->
                        return wrapResult(callId, name, JSONObject().put("ok", false).put("blocked", true).put("error", reason))
                    }
                    val arr = JSONArray()
                    NovaHistoryStore.listFacts(15).forEach { arr.put(it.text) }
                    JSONObject().put("ok", true).put("facts", arr)
                }
                "forget_memory" -> {
                    val ok = NovaHistoryStore.forgetFact(args.optString("query"))
                    JSONObject().put("ok", ok).put("message", if (ok) "Forgotten." else "No matching memory found.")
                }
                "add_reminder" -> {
                    val txt = args.optString("text")
                    val timeLabel = args.optString("time")
                    val item = NovaHistoryStore.addReminder(txt, timeLabel)
                    val triggerAt = ReminderScheduler.parseTriggerAtMs(timeLabel)
                    val scheduled = ReminderScheduler.schedule(context, item.id, item.text, triggerAt)
                    JSONObject()
                        .put("ok", true)
                        .put("id", item.id)
                        .put("text", item.text)
                        .put("time", item.timeLabel)
                        .put("notification_scheduled", scheduled)
                }
                "run_routine" -> NovaRoutineRunner.run(context, args.optString("name", "morning"))
                "read_latest_message" -> {
                    val m = NovaSmartReader.latestReplyable
                    if (m == null) JSONObject().put("ok", false).put("error", "No recent replyable message.")
                    else JSONObject().put("ok", true).put("key", m.key).put("title", m.title).put("text", m.text).put("packageName", m.packageName)
                }
                "reply_latest_message" -> {
                    val m = NovaSmartReader.latestReplyable
                        ?: return@execute JSONObject().put("ok", false).put("error", "No recent replyable message.")
                    val replyText = args.optString("reply_text").ifBlank { args.optString("text") }
                    val allowed = SafetyGuardrail.requireApprovalIfSensitive(
                        action = "Reply to ${m.title}",
                        packageName = m.packageName,
                        targetText = replyText,
                    )
                    if (!allowed) JSONObject().put("ok", false).put("blocked", true).put("error", "User denied reply")
                    else JSONObject().put("ok", NovaNotificationService.replyToNotification(m.key, replyText)).put("replied_to", m.title)
                }
                "list_reminders" -> {
                    val arr = JSONArray()
                    NovaHistoryStore.listReminders(args.optBoolean("include_done", false)).forEach { r ->
                        arr.put(JSONObject().put("id", r.id).put("text", r.text).put("time", r.timeLabel).put("done", r.done))
                    }
                    JSONObject().put("ok", true).put("reminders", arr)
                }
                "complete_reminder" -> {
                    val ok = NovaHistoryStore.markReminderDone(args.optString("query"))
                    JSONObject().put("ok", ok).put("message", if (ok) "Reminder marked done." else "No open reminder matched.")
                }
                "set_night_mode" -> {
                    val mode = args.optString("mode", "status")
                    val msg = NightModeManager.applyCommand(mode, configStore.settings.value.nightModeAuto)
                    JSONObject().put("ok", true).put("message", msg)
                }
                "manage_roast_friend" -> manageRoastFriend(args)
                "get_day_recap" -> JSONObject().put("ok", true).put("recap", HumanPresence.buildDayRecap())
                "set_speaking_pace" -> {
                    val pace = args.optString("pace", "slow").lowercase().let {
                        when (it) {
                            "fast", "brisk", "quick", "tez" -> "brisk"
                            "normal", "natural", "medium" -> "natural"
                            else -> "slow"
                        }
                    }
                    configStore.update { it.copy(speakingPace = pace) }
                    JSONObject().put("ok", true).put("speaking_pace", pace)
                }
                "set_language_style" -> {
                    val rawLang = args.optString("language").trim().lowercase()
                    val rawStyle = args.optString("kannada_style").trim().lowercase()
                    val validStyles = NovaSystemPrompt.kannadaStyleSpecs.map { it.first }.toSet()
                    val nextLang = when (rawLang) {
                        "kannada", "kn" -> "kn"
                        "hindi", "hi" -> "hi"
                        "english", "en", "en-in" -> "en-IN"
                        "hinglish" -> "hinglish"
                        else -> null
                    }
                    val nextStyle = rawStyle.takeIf { it in validStyles }
                    if (nextLang == null && nextStyle == null) {
                        JSONObject().put("ok", false).put("error", "Provide language (hinglish, kn, hi, en-IN) and/or kannada_style (${validStyles.joinToString(", ")}).")
                    } else {
                        configStore.update { cur ->
                            cur.copy(
                                language = nextLang ?: cur.language,
                                kannadaStyle = nextStyle ?: cur.kannadaStyle,
                            )
                        }
                        val updated = configStore.settings.value
                        JSONObject()
                            .put("ok", true)
                            .put("language", updated.language)
                            .put("kannada_style", updated.kannadaStyle)
                            .put("message", "Updated language=${updated.language}, Kannada style=${NovaSystemPrompt.kannadaStyleLabel(updated.kannadaStyle)}.")
                    }
                }
                "set_banter_mode" -> {
                    val level = args.optString("level", "balanced").trim().lowercase()
                    val normalized = when (level) {
                        "off", "none", "disable", "disabled" -> "off"
                        "subtle", "light", "low" -> "subtle"
                        "playful", "high", "max", "savage" -> "playful"
                        else -> "balanced"
                    }
                    configStore.update { it.copy(banterLevel = normalized) }
                    JSONObject().put("ok", true).put("banter_level", normalized)
                }
                "set_quiet_check_ins" -> {
                    val enabled = args.optBoolean("enabled", true)
                    configStore.update { it.copy(idleCheckInEnabled = enabled) }
                    JSONObject().put("ok", true).put("idle_check_ins_enabled", enabled)
                }
                "check_speaker_status" -> {
                    val snap = OwnerVerificationStore.snapshot.value
                    val st = snap.state
                    JSONObject()
                        .put("ok", true)
                        .put("identity", st.identity.name)
                        .put("label", st.identity.label)
                        .put("speaker_name", st.displayName.ifBlank { st.identity.label })
                        .put("owner_name", snap.ownerProfile?.name ?: configStore.settings.value.ownerName)
                        .put("confidence_pct", st.confidencePct)
                        .put("method", st.method)
                        .put("strict_owner_mode", configStore.settings.value.strictOwnerMode)
                        .put("enrolled_users", snap.profiles.size)
                }
                "touch_guard_control" -> {
                    val action = args.optString("action", "status").trim().lowercase()
                    when (action) {
                        "on", "enable", "arm", "activate" -> {
                            val msg = TouchGuardManager.arm(context)
                            JSONObject()
                                .put("ok", true)
                                .put("armed", true)
                                .put("message", msg)
                                .put("status", TouchGuardManager.statusSummary())
                        }
                        "off", "disable", "disarm", "stop" -> {
                            val (ok, msg) = TouchGuardManager.disarm(context, bypassOwnerCheck = false)
                            JSONObject()
                                .put("ok", ok)
                                .put("armed", TouchGuardManager.snapshot.value.armed)
                                .put("message", msg)
                        }
                        "test", "snap", "capture" -> {
                            val triggered = TouchGuardManager.onInteraction(
                                context = context,
                                source = "voice_test",
                                activePkg = context.packageName,
                                forceCapture = true,
                            )
                            JSONObject()
                                .put("ok", triggered)
                                .put("message", if (triggered) "Touch Guard test photo capture started." else "Touch Guard capture skipped (capture already in progress).")
                                .put("status", TouchGuardManager.statusSummary())
                        }
                        "clear" -> {
                            TouchGuardManager.clearAllIncidents()
                            JSONObject()
                                .put("ok", true)
                                .put("message", "All Touch Guard intruder snapshots cleared.")
                        }
                        else -> JSONObject()
                            .put("ok", true)
                            .put("armed", TouchGuardManager.snapshot.value.armed)
                            .put("status", TouchGuardManager.statusSummary())
                            .put("incident_count", TouchGuardManager.snapshot.value.incidents.size)
                    }
                }
                else -> JSONObject()
                    .put("ok", false)
                    .put("error", "Unknown Android tool: $name")
            }
        } catch (e: Exception) {
            JSONObject()
                .put("ok", false)
                .put("error", e.message ?: "Tool execution failed")
        }

        return wrapResult(callId, name, result)
    }

    private fun wrapResult(callId: String, name: String, result: JSONObject): JSONObject =
        JSONObject()
            .put("type", "tool_result")
            .put("id", callId)
            .put("name", name)
            .put("ok", result.optBoolean("ok", false))
            .put("result", result)

    private fun ownerGateReason(requireStrict: Boolean = true): String? {
        val cfg = configStore.settings.value
        if (!cfg.userVerificationEnabled) return null
        OwnerVerificationStore.refreshIfExpired()
        val snap = OwnerVerificationStore.snapshot.value
        if (snap.isLockedOut) {
            return "Security lockout active (${snap.lockoutRemainingSec}s left). Verify as Owner with face or PIN."
        }
        val effectiveLevel = if (cfg.strictOwnerMode) "strict" else cfg.securityLevel
        val shouldBlock = when (effectiveLevel) {
            "strict" -> true
            "balanced" -> !requireStrict
            else -> false
        }
        if (!shouldBlock || !snap.hasAnyEnrollment || snap.state.isOwnerVerified) return null
        val owner = snap.ownerProfile?.name ?: cfg.ownerName
        return "Blocked by Owner Lock ($effectiveLevel): speaker is ${snap.state.identity.label}. Verify as $owner in Profile first."
    }

    private suspend fun makeCallGuarded(target: String, direct: Boolean): JSONObject {
        ownerGateReason()?.let { reason ->
            return JSONObject().put("ok", false).put("blocked", true).put("error", reason)
        }
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = if (direct) "Place direct call" else "Open dialer",
            packageName = "com.android.dialer",
            targetText = "call $target",
        )
        if (!allowed) return JSONObject().put("ok", false).put("blocked", true).put("error", "User denied call")
        val (ok, msg) = actions.makeCall(target, direct)
        return JSONObject().put("ok", ok).put("message", msg)
    }

    private suspend fun whatsappMessageGuarded(target: String, message: String, autoSend: Boolean = true): JSONObject {
        ownerGateReason()?.let { reason ->
            return JSONObject().put("ok", false).put("blocked", true).put("error", reason)
        }
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "WhatsApp message",
            packageName = "com.whatsapp",
            targetText = "send to $target: $message",
        )
        if (!allowed) return JSONObject().put("ok", false).put("blocked", true).put("error", "User denied WhatsApp send")
        val resolved = if (target.isNotBlank()) actions.resolveContactPhone(target)?.second else null
        val (ok, msg) = whatsApp.sendMessage(target, resolved, message, autoSend = autoSend)
        return JSONObject().put("ok", ok).put("message", msg)
    }

    private suspend fun whatsappCallGuarded(target: String, isVideo: Boolean): JSONObject {
        ownerGateReason()?.let { reason ->
            return JSONObject().put("ok", false).put("blocked", true).put("error", reason)
        }
        val kind = if (isVideo) "video" else "voice"
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "WhatsApp $kind call",
            packageName = "com.whatsapp",
            targetText = "$kind call $target",
        )
        if (!allowed) return JSONObject().put("ok", false).put("blocked", true).put("error", "User denied WhatsApp $kind call")
        val resolved = if (target.isNotBlank()) actions.resolveContactPhone(target)?.second else null
        val (ok, msg) = whatsApp.placeCall(target, resolvedPhone = resolved, isVideo = isVideo)
        return JSONObject().put("ok", ok).put("message", msg)
    }

    private suspend fun whatsappMediaGuarded(caption: String, kind: String): JSONObject {
        ownerGateReason()?.let { reason ->
            return JSONObject().put("ok", false).put("blocked", true).put("error", reason)
        }
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "Share WhatsApp $kind",
            packageName = "com.whatsapp",
            targetText = "send $kind $caption",
        )
        if (!allowed) return JSONObject().put("ok", false).put("blocked", true).put("error", "User denied media share")
        val (ok, msg) = actions.sendWhatsAppLatestMedia(caption, kind)
        return JSONObject().put("ok", ok).put("message", msg)
    }

    private suspend fun smsGuarded(target: String, body: String): JSONObject {
        ownerGateReason()?.let { reason ->
            return JSONObject().put("ok", false).put("blocked", true).put("error", reason)
        }
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "Compose SMS",
            packageName = "com.android.mms",
            targetText = "sms $target: $body",
        )
        if (!allowed) return JSONObject().put("ok", false).put("blocked", true).put("error", "User denied SMS")
        val (ok, msg) = actions.sendSms(target, body)
        return JSONObject().put("ok", ok).put("message", msg)
    }

    private fun setVolume(percent: Int): JSONObject {
        val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
        val clamped = percent.coerceIn(0, 100)
        am.setStreamVolume(AudioManager.STREAM_MUSIC, (clamped / 100.0 * max).toInt(), 0)
        val current = am.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / max
        return JSONObject().put("ok", true).put("volume_percent", current)
    }

    private fun getBattery(): JSONObject {
        val bm = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val pct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        return JSONObject()
            .put("ok", true)
            .put("percent", pct)
            .put("charging", bm.isCharging)
    }

    private suspend fun runMultiTask(tasks: JSONArray, parallel: Boolean): JSONObject {
        val count = tasks.length().coerceAtMost(10)
        if (count == 0) {
            return JSONObject().put("ok", false).put("error", "Provide at least one task in 'tasks'.")
        }
        val items = (0 until count).mapNotNull { i ->
            val obj = tasks.optJSONObject(i) ?: return@mapNotNull null
            val toolName = obj.optString("tool").ifBlank { obj.optString("name") }.trim()
            if (toolName.isEmpty() || toolName == "run_multi_task") return@mapNotNull null
            toolName to (obj.optJSONObject("args") ?: JSONObject())
        }
        if (items.isEmpty()) {
            return JSONObject().put("ok", false).put("error", "No valid tasks found.")
        }

        val outList: List<JSONObject> = if (parallel) {
            coroutineScope {
                items.mapIndexed { idx, (toolName, toolArgs) ->
                    async {
                        val subId = "multi_${idx}_$toolName"
                        val wrapped = if (isUiTool(toolName)) {
                            uiMutex.withLock { execute(subId, toolName, toolArgs) }
                        } else {
                            execute(subId, toolName, toolArgs)
                        }
                        JSONObject()
                            .put("tool", toolName)
                            .put("ok", wrapped.optBoolean("ok", false))
                            .put("result", wrapped.optJSONObject("result") ?: JSONObject())
                    }
                }.awaitAll()
            }
        } else {
            items.mapIndexed { idx, (toolName, toolArgs) ->
                val subId = "multi_${idx}_$toolName"
                val wrapped = execute(subId, toolName, toolArgs)
                JSONObject()
                    .put("tool", toolName)
                    .put("ok", wrapped.optBoolean("ok", false))
                    .put("result", wrapped.optJSONObject("result") ?: JSONObject())
            }
        }

        val okCount = outList.count { it.optBoolean("ok", false) }
        val resultsArr = JSONArray().apply { outList.forEach(::put) }
        return JSONObject()
            .put("ok", okCount > 0)
            .put("succeeded", okCount)
            .put("total", outList.size)
            .put("results", resultsArr)
            .put("message", "Completed $okCount/${outList.size} tasks.")
    }

    private fun setAlarm(hour: Int, minute: Int, label: String): JSONObject {
        val h = hour.coerceIn(0, 23)
        val m = minute.coerceIn(0, 59)
        val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
            putExtra(AlarmClock.EXTRA_HOUR, h)
            putExtra(AlarmClock.EXTRA_MINUTES, m)
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
        CallAlarmController.recordAlarm(h, m, label)
        return JSONObject()
            .put("ok", true)
            .put("hour", h)
            .put("minute", m)
            .put("time", CallAlarmController.formatAlarmTime(h, m))
            .put("label", label)
    }

    private fun setTimer(seconds: Int, label: String): JSONObject {
        val intent = Intent(AlarmClock.ACTION_SET_TIMER).apply {
            putExtra(AlarmClock.EXTRA_LENGTH, seconds.coerceAtLeast(1))
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
        return JSONObject().put("ok", true).put("seconds", seconds)
    }

    private fun getNotifications(limit: Int): JSONObject {
        val items = JSONArray()
        for (n in NovaNotificationService.getActiveNotificationsList(limit)) {
            items.put(
                JSONObject()
                    .put("key", n.key)
                    .put("packageName", n.packageName)
                    .put("title", n.title)
                    .put("text", n.text)
                    .put("canReply", n.canReply),
            )
        }
        return JSONObject()
            .put("ok", true)
            .put("listener_connected", NovaNotificationService.instance != null)
            .put("notifications", items)
    }

    private fun replyNotification(key: String, replyText: String): JSONObject {
        val ok = NovaNotificationService.replyToNotification(key, replyText)
        return JSONObject()
            .put("ok", ok)
            .put("key", key)
            .apply { if (!ok) put("error", "Could not send RemoteInput reply (check Notification Listener & reply action)") }
    }

    private suspend fun analyzeScreen(prompt: String, provider: String? = null): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        val shot = svc.captureScreenshotBase64().getOrElse { err ->
            return JSONObject().put("ok", false).put("error", err.message ?: "Screenshot failed")
        }
        val ask = prompt.ifBlank { "Describe what is visible on screen concisely, noting any errors, prices, or buttons." }
        return aiClient.send(ask, configStore.settings.value, imageBase64 = shot, forcedProvider = provider).fold(
            onSuccess = { reply ->
                JSONObject()
                    .put("ok", true)
                    .put("provider", reply.providerUsed)
                    .put("analysis", reply.text)
            },
            onFailure = { err ->
                JSONObject().put("ok", false).put("error", err.message ?: "Vision analysis failed")
            },
        )
    }

    private fun toggleFlashlight(on: Boolean?): JSONObject {
        val (ok, torchNow) = CameraControlHelper.setTorch(context, on)
        return JSONObject().put("ok", ok).put("torch_on", torchNow)
    }

    private suspend fun captureScreenshot(): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        return svc.captureScreenshotBase64().fold(
            onSuccess = { b64 ->
                JSONObject()
                    .put("ok", true)
                    .put("mime", "image/jpeg")
                    .put("image_base64", b64)
            },
            onFailure = { err ->
                JSONObject().put("ok", false).put("error", err.message ?: "Screenshot failed")
            },
        )
    }

    private fun getUiTree(): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        val snap = svc.extractUiTree()
        return JSONObject()
            .put("ok", true)
            .put("packageName", svc.activePackageName())
            .put("count", snap.nodeCount)
            .put("nodes", snap.json)
    }

    private fun readScreen(): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        return JSONObject()
            .put("ok", true)
            .put("packageName", svc.activePackageName())
            .put("text", svc.readScreenText())
    }

    private suspend fun tapNodeGuarded(id: Int): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        val pkg = svc.activePackageName()
        val label = svc.nodeDisplayText(id)
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "Tap node #$id",
            packageName = pkg,
            targetText = label,
        )
        if (!allowed) {
            return JSONObject().put("ok", false).put("blocked", true).put("error", "Denied by SafetyGuardrail")
        }
        return JSONObject().put("ok", svc.tapNode(id)).put("id", id)
    }

    private suspend fun tapCoordinatesGuarded(x: Float, y: Float): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        val pkg = svc.activePackageName()
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "Tap (${x.toInt()}, ${y.toInt()})",
            packageName = pkg,
            targetText = "",
        )
        if (!allowed) {
            return JSONObject().put("ok", false).put("blocked", true).put("error", "Denied by SafetyGuardrail")
        }
        return JSONObject().put("ok", svc.tapCoordinates(x, y)).put("x", x).put("y", y)
    }

    private fun swipe(direction: String): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        return JSONObject().put("ok", svc.swipe(direction)).put("direction", direction)
    }

    private suspend fun inputTextGuarded(id: Int, text: String, submit: Boolean): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        val pkg = svc.activePackageName()
        val target = listOf(svc.nodeDisplayText(id), text).filter { it.isNotBlank() }.joinToString(" | ")
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "Input text into node #$id",
            packageName = pkg,
            targetText = target,
        )
        if (!allowed) {
            return JSONObject().put("ok", false).put("blocked", true).put("error", "Denied by SafetyGuardrail")
        }
        return JSONObject()
            .put("ok", svc.inputText(id, text, submit))
            .put("id", id)
            .put("submit", submit)
    }

    private suspend fun clickScreenTextGuarded(text: String): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        val pkg = svc.activePackageName()
        val allowed = SafetyGuardrail.requireApprovalIfSensitive(
            action = "Tap \"$text\"",
            packageName = pkg,
            targetText = text,
        )
        if (!allowed) {
            return JSONObject().put("ok", false).put("blocked", true).put("error", "Denied by SafetyGuardrail")
        }
        return JSONObject().put("ok", svc.clickByText(text)).put("text", text)
    }

    private fun globalAction(action: String): JSONObject {
        val svc = NovaAccessibilityService.instance
            ?: return JSONObject().put("ok", false).put("error", "Accessibility Service not enabled")
        return JSONObject().put("ok", svc.runGlobalAction(action)).put("action", action)
    }

    private fun getDeviceStatus(): JSONObject {
        val bm = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val pct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val maxV = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
        val volPct = am.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / maxV
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val caps = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) }
        val net = when {
            caps == null -> "offline"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobile_data"
            else -> "connected"
        }
        return JSONObject()
            .put("ok", true)
            .put("battery_percent", pct)
            .put("charging", bm.isCharging)
            .put("volume_percent", volPct)
            .put("network", net)
            .put("night_mode_active", NightModeManager.isActive(configStore.settings.value.nightModeAuto))
            .put("open_reminders", NovaHistoryStore.listReminders(false).size)
            .put("saved_facts", NovaHistoryStore.listFacts(40).size)
    }

    private fun openSettingsPanel(panel: String): JSONObject {
        val (ok, msg) = ext.openSettingsPanel(panel)
        return JSONObject().put("ok", ok).put("message", msg)
    }

    private fun createCalendarEvent(title: String, description: String, location: String): JSONObject {
        val cleanTitle = title.trim().ifEmpty { "Nova Event" }
        return try {
            val intent = Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI).apply {
                putExtra(CalendarContract.Events.TITLE, cleanTitle)
                if (description.isNotBlank()) putExtra(CalendarContract.Events.DESCRIPTION, description)
                if (location.isNotBlank()) putExtra(CalendarContract.Events.EVENT_LOCATION, location)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            JSONObject().put("ok", true).put("message", "Opened calendar to save '$cleanTitle'")
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", e.message ?: "Calendar intent failed")
        }
    }

    private suspend fun buildMorningBrief(): JSONObject {
        val city = configStore.settings.value.homeCity
        val dt = WebIntelligenceTools.getDateTime()
        val wx = WebIntelligenceTools.getWeather(city)
        val news = WebIntelligenceTools.getTopNews(limit = 3)
        val status = getDeviceStatus()
        val openRem = JSONArray()
        NovaHistoryStore.listReminders(false).take(5).forEach { openRem.put(it.text) }
        return JSONObject()
            .put("ok", true)
            .put("datetime", dt)
            .put("weather", wx)
            .put("top_news", news.optJSONArray("headlines") ?: JSONArray())
            .put("battery_percent", status.optInt("battery_percent"))
            .put("open_reminders", openRem)
    }

    private fun manageRoastFriend(args: JSONObject): JSONObject {
        val action = args.optString("action", "profile").lowercase()
        val friend = args.optString("friend", "friend").trim().ifEmpty { "friend" }
        val note = args.optString("note")
        return when (action) {
            "opt_out", "stop" -> {
                NovaHistoryStore.setRoastOptOut(friend, true)
                JSONObject().put("ok", true).put("message", "$friend opted out of roasting.")
            }
            "opt_in", "allow" -> {
                NovaHistoryStore.setRoastOptOut(friend, false)
                JSONObject().put("ok", true).put("message", "$friend can be playfully roasted again.")
            }
            "log_roast" -> {
                NovaHistoryStore.logRoastAngle(friend, note)
                JSONObject().put("ok", true).put("message", "Logged roast angle to avoid repeating it.")
            }
            "add_moment" -> {
                NovaHistoryStore.addRoastMoment(friend, note)
                JSONObject().put("ok", true).put("message", "Saved funny moment for $friend.")
            }
            else -> JSONObject().put("ok", true).put("guidance", RoastManager.formatGuidanceFor(friend))
        }
    }
}
