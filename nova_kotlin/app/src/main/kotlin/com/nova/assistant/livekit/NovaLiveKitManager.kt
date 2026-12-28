package com.nova.assistant.livekit

import android.content.Context
import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.OrbState
import com.nova.assistant.core.ToolCallLog
import com.nova.assistant.tools.NovaToolExecutor
import io.livekit.android.LiveKit
import io.livekit.android.events.RoomEvent
import io.livekit.android.events.collect
import io.livekit.android.room.Room
import io.livekit.android.room.track.DataPublishReliability
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Manages the LiveKit WebRTC session for bidirectional audio with a Gemini
 * Multimodal agent and dispatches incoming JSON tool-call payloads received
 * over LiveKit Data Channels.
 */
class NovaLiveKitManager(
    context: Context,
    private val toolExecutor: NovaToolExecutor = NovaToolExecutor(context.applicationContext),
) {
    companion object {
        const val DEFAULT_TOOL_TOPIC = "nova.tools"
    }

    private val appContext = context.applicationContext
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var room: Room? = null
    private var eventsJob: Job? = null

    fun isConnected(): Boolean = room != null

    suspend fun connect(url: String, token: String, enableMic: Boolean = true) {
        disconnect()
        val cleanUrl = url.trim()
        val cleanToken = token.trim()
        if (cleanUrl.isEmpty() || cleanToken.isEmpty()) {
            NovaStateHolder.setConnection(false, "LiveKit URL and Token are required")
            return
        }

        NovaStateHolder.setConnection(false, "Connecting to LiveKit...")
        NovaStateHolder.setOrbState(OrbState.THINKING)
        android.util.Log.i("NovaLiveKit", "Connecting LiveKit room url=$cleanUrl")

        try {
            val lkRoom = LiveKit.create(appContext)
            room = lkRoom

            eventsJob = scope.launch {
                lkRoom.events.collect { event ->
                    handleRoomEvent(event)
                }
            }

            lkRoom.connect(url = cleanUrl, token = cleanToken)
            lkRoom.localParticipant.setMicrophoneEnabled(enableMic)

            NovaStateHolder.setConnection(true, "Connected")
            NovaStateHolder.setMicEnabled(enableMic)
            NovaStateHolder.setOrbState(if (enableMic) OrbState.LISTENING else OrbState.IDLE)
        } catch (e: Exception) {
            NovaStateHolder.setConnection(false, "Connect failed: ${e.message}")
            disconnect()
        }
    }

    suspend fun setMicEnabled(enabled: Boolean) {
        val lkRoom = room ?: return
        lkRoom.localParticipant.setMicrophoneEnabled(enabled)
        NovaStateHolder.setMicEnabled(enabled)
    }

    suspend fun disconnect() {
        eventsJob?.cancel()
        eventsJob = null
        val active = room
        room = null
        try { active?.disconnect() } catch (_: Exception) {}
        try { active?.release() } catch (_: Exception) {}
        NovaStateHolder.setMicEnabled(false)
        NovaStateHolder.setConnection(false, "Disconnected")
        NovaStateHolder.setOrbState(OrbState.IDLE)
    }

    /**
     * Handles incoming LiveKit events:
     * - DataReceived: parses JSON tool calls (`tool_call` / `function_call` / `name`+`args`),
     *   runs NovaToolExecutor on IO, and publishes the JSON result back on the same topic.
     * - Also supports lightweight state signals (`{"type":"state","state":"THINKING"}`) and
     *   transcripts (`{"type":"transcript","text":"..."}`).
     */
    private suspend fun handleRoomEvent(event: RoomEvent) {
        when (event) {
            is RoomEvent.DataReceived -> {
                val raw = event.data.decodeToString().trim()
                val replyTopic = event.topic ?: DEFAULT_TOOL_TOPIC
                handleIncomingJson(raw, replyTopic)
            }
            is RoomEvent.Disconnected -> {
                NovaStateHolder.setMicEnabled(false)
                NovaStateHolder.setConnection(false, "Disconnected")
            }
            is RoomEvent.Reconnecting -> {
                NovaStateHolder.setOrbState(OrbState.THINKING)
                NovaStateHolder.setConnection(false, "Reconnecting...")
            }
            is RoomEvent.Reconnected -> {
                NovaStateHolder.setConnection(true, "Connected")
                NovaStateHolder.setOrbState(
                    if (NovaStateHolder.state.value.isMicEnabled) OrbState.LISTENING else OrbState.IDLE,
                )
            }
            else -> Unit
        }
    }

    private suspend fun handleIncomingJson(raw: String, replyTopic: String) {
        val json = try {
            JSONObject(raw)
        } catch (_: Exception) {
            return
        }

        when (json.optString("type").lowercase()) {
            "state" -> {
                val target = when (json.optString("state").uppercase()) {
                    "LISTENING" -> OrbState.LISTENING
                    "THINKING" -> OrbState.THINKING
                    "EXECUTING" -> OrbState.EXECUTING
                    else -> OrbState.IDLE
                }
                NovaStateHolder.setOrbState(target)
                return
            }
            "transcript" -> {
                NovaStateHolder.setTranscript(json.optString("text"))
                return
            }
        }

        // Support tool call payloads with either "name" or "tool" field.
        val toolName = json.optString("name").ifBlank { json.optString("tool") }
        if (toolName.isBlank()) return

        val callId = json.optString("id").ifBlank { System.currentTimeMillis().toString() }
        val args = json.optJSONObject("args") ?: json.optJSONObject("arguments") ?: JSONObject()

        NovaStateHolder.setOrbState(OrbState.EXECUTING)
        val resultPayload = withContext(Dispatchers.IO) {
            toolExecutor.execute(callId = callId, name = toolName, args = args)
        }

        NovaStateHolder.pushToolLog(
            ToolCallLog(
                id = callId,
                name = toolName,
                argsSummary = args.toString(),
                resultSummary = resultPayload.optJSONObject("result")?.toString() ?: resultPayload.toString(),
                ok = resultPayload.optBoolean("ok", false),
            ),
        )

        publishJson(resultPayload, replyTopic)
        NovaStateHolder.setOrbState(
            if (NovaStateHolder.state.value.isMicEnabled) OrbState.LISTENING else OrbState.IDLE,
        )
    }

    suspend fun publishJson(payload: JSONObject, topic: String = DEFAULT_TOOL_TOPIC) {
        val lkRoom = room ?: return
        lkRoom.localParticipant.publishData(
            data = payload.toString().encodeToByteArray(),
            reliability = DataPublishReliability.RELIABLE,
            topic = topic,
        )
    }
}
