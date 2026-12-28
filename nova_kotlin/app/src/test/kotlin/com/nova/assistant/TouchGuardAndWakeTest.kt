package com.nova.assistant

import com.nova.assistant.safety.TouchGuardCommand
import com.nova.assistant.safety.TouchGuardIncident
import com.nova.assistant.safety.TouchGuardManager
import com.nova.assistant.voice.GeminiLiveEngine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TouchGuardAndWakeTest {

    @Test
    fun parseCommand_matchesMultilingualTouchGuardPhrases() {
        assertEquals(TouchGuardCommand.ON, TouchGuardManager.parseCommand("nova touch on karo"))
        assertEquals(TouchGuardCommand.ON, TouchGuardManager.parseCommand("Hey Nova touch guard chalu karo"))
        assertEquals(TouchGuardCommand.ON, TouchGuardManager.parseCommand("enable touch guard"))
        assertEquals(TouchGuardCommand.ON, TouchGuardManager.parseCommand("नोवा टच गार्ड चालू करो"))
        assertEquals(TouchGuardCommand.ON, TouchGuardManager.parseCommand("ಟಚ್ ಗಾರ್ಡ್ ಆನ್"))

        assertEquals(TouchGuardCommand.OFF, TouchGuardManager.parseCommand("nova touch off karo"))
        assertEquals(TouchGuardCommand.OFF, TouchGuardManager.parseCommand("touch guard band karo"))
        assertEquals(TouchGuardCommand.OFF, TouchGuardManager.parseCommand("disable touch lock"))
        assertEquals(TouchGuardCommand.OFF, TouchGuardManager.parseCommand("ಟಚ್ ಗಾರ್ಡ್ ಆಫ್"))

        assertEquals(TouchGuardCommand.STATUS, TouchGuardManager.parseCommand("touch guard status"))
        assertNull(TouchGuardManager.parseCommand("open whatsapp"))
        assertNull(TouchGuardManager.parseCommand("turn on flashlight"))
    }

    @Test
    fun shouldTriggerCheck_respectsArmedAndCooldown() {
        assertFalse(TouchGuardManager.shouldTriggerCheck(armed = false, nowMs = 30_000L, lastMs = 0L, cooldownSec = 10))
        assertFalse(TouchGuardManager.shouldTriggerCheck(armed = true, nowMs = 15_000L, lastMs = 10_000L, cooldownSec = 15))
        assertTrue(TouchGuardManager.shouldTriggerCheck(armed = true, nowMs = 26_000L, lastMs = 10_000L, cooldownSec = 15))
    }

    @Test
    fun incident_roundTripsThroughJson() {
        val orig = TouchGuardIncident(
            id = "tg1",
            tsMs = 1798300000000L,
            appPackage = "com.whatsapp",
            source = "tap",
            confidencePct = 24,
            photoPath = "/files/touch_guard_1.jpg",
            ownerMatched = false,
            note = "Non-owner detected",
        )
        assertEquals(orig, TouchGuardIncident.fromJson(orig.toJson()))
    }

    @Test
    fun candidateLiveModels_skipsInvalid38AndDeduplicates() {
        val models = GeminiLiveEngine.candidateLiveModels("models/gemini-3.8-live")
        assertFalse(models.contains("gemini-3.8-live"))
        assertEquals("gemini-3.1-flash-live-preview", models.first())
        assertEquals(models.distinct().size, models.size)

        val custom = GeminiLiveEngine.candidateLiveModels("gemini-2.5-flash-native-audio-preview-12-2025")
        assertEquals("gemini-2.5-flash-native-audio-preview-12-2025", custom.first())
    }
}
