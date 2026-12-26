package com.nova.assistant.core

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

/**
 * Shared visual states reflected simultaneously by the floating overlay orb
 * and the main Jetpack Compose screen.
 */
enum class OrbState(val label: String) {
    IDLE("IDLE"),
    LISTENING("LISTENING"),
    THINKING("THINKING"),
    EXECUTING("EXECUTING"),
}

data class ToolCallLog(
    val id: String,
    val name: String,
    val argsSummary: String,
    val resultSummary: String,
    val ok: Boolean,
    val timestampMs: Long = System.currentTimeMillis(),
)

data class NovaUiState(
    val orbState: OrbState = OrbState.IDLE,
    val isConnected: Boolean = false,
    val isMicEnabled: Boolean = false,
    val isOverlayActive: Boolean = false,
    val audioLevel: Float = 0f,
    val detectedMood: String = "neutral",
    val connectionMessage: String = "Tap orb to talk",
    val lastUserTranscript: String = "",
    val lastTranscript: String = "",
    val toolLogs: List<ToolCallLog> = emptyList(),
)

/**
 * Process-wide reactive state bridge between NovaForegroundService,
 * GeminiLiveEngine, NovaLiveKitManager, and Compose UI screens.
 */
object NovaStateHolder {
    private val _state = MutableStateFlow(NovaUiState())
    val state: StateFlow<NovaUiState> = _state.asStateFlow()

    fun setOrbState(orbState: OrbState) {
        _state.update { it.copy(orbState = orbState) }
    }

    fun setAudioLevel(level: Float) {
        val clamped = level.coerceIn(0f, 1f)
        _state.update { it.copy(audioLevel = it.audioLevel * 0.55f + clamped * 0.45f) }
    }

    fun setConnection(connected: Boolean, message: String) {
        _state.update {
            it.copy(
                isConnected = connected,
                connectionMessage = message,
                orbState = if (!connected) OrbState.IDLE else it.orbState,
                audioLevel = if (!connected) 0f else it.audioLevel,
            )
        }
    }

    fun setMicEnabled(enabled: Boolean) {
        _state.update {
            it.copy(
                isMicEnabled = enabled,
                orbState = when {
                    enabled && it.orbState == OrbState.IDLE -> OrbState.LISTENING
                    !enabled && it.orbState == OrbState.LISTENING -> OrbState.IDLE
                    else -> it.orbState
                },
            )
        }
    }

    fun setOverlayActive(active: Boolean) {
        _state.update { it.copy(isOverlayActive = active) }
    }

    fun setUserTranscript(text: String) {
        _state.update { it.copy(lastUserTranscript = text) }
    }

    fun setTranscript(text: String) {
        _state.update { it.copy(lastTranscript = text) }
    }

    fun clearCaptions() {
        _state.update { it.copy(lastUserTranscript = "", lastTranscript = "") }
    }

    fun setDetectedMood(mood: String) {
        val clean = mood.trim().lowercase().ifEmpty { "neutral" }
        _state.update { if (it.detectedMood == clean) it else it.copy(detectedMood = clean) }
    }

    fun pushToolLog(entry: ToolCallLog) {
        _state.update {
            it.copy(toolLogs = (listOf(entry) + it.toolLogs).take(30))
        }
    }
}
