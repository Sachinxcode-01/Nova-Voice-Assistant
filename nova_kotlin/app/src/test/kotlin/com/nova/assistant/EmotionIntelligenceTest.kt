package com.nova.assistant

import com.nova.assistant.core.NovaStateHolder
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.intelligence.EmotionEngine
import com.nova.assistant.intelligence.RoastManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class EmotionIntelligenceTest {

    @Before
    fun setUp() {
        EmotionEngine.resetForTest()
        RoastManager.resetForTest()
    }

    @Test
    fun emotionEngine_detectsCoreMoodsAcrossLanguagesAndEmojis() {
        assertEquals("excited", EmotionEngine.analyzeUserUtterance("OMG I got the job!!", 1000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("heartbreak", EmotionEngine.analyzeUserUtterance("mera dil toot gaya yaar", 2000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("angry", EmotionEngine.analyzeUserUtterance("tumba kopa barthide", 3000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("warm", EmotionEngine.analyzeUserUtterance("thank you so much, you're the best!", 4000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("playful", EmotionEngine.analyzeUserUtterance("haha good one 😂", 5000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("sad", EmotionEngine.analyzeUserUtterance("😭😭", 6000L).mood)
    }

    @Test
    fun emotionEngine_respectsNegationWithoutBreakingNegativePhrases() {
        assertEquals("neutral", EmotionEngine.analyzeUserUtterance("I am not sad at all", 1000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("neutral", EmotionEngine.analyzeUserUtterance("main khush nahi hoon", 2000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("neutral", EmotionEngine.analyzeUserUtterance("nanage bejaru illa", 3000L).mood)

        // Phrases that contain negation inside themselves MUST still match.
        EmotionEngine.resetForTest()
        assertEquals("sad", EmotionEngine.analyzeUserUtterance("I'm not okay today", 4000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("confused", EmotionEngine.analyzeUserUtterance("samajh nahi aa raha", 5000L).mood)

        EmotionEngine.resetForTest()
        assertEquals("excited", EmotionEngine.analyzeUserUtterance("I can't wait for tomorrow!", 6000L).mood)
    }

    @Test
    fun emotionEngine_tracksTrajectoryCrisisAndAcousticHints() {
        val t0 = 10_000L
        EmotionEngine.analyzeUserUtterance("I feel so sad today", t0)
        val improved = EmotionEngine.analyzeUserUtterance("Actually I'm so excited now!!", t0 + 5_000L)
        assertEquals("excited", improved.mood)
        assertEquals("improving", improved.trajectory)
        assertEquals("strong", improved.intensity)

        EmotionEngine.resetForTest()
        val hint = EmotionEngine.observeAcoustic(avgRms = 0.02f, durationSec = 9.5f, nowMs = t0)
        assertTrue(hint.contains("softly"))
        assertTrue(hint.contains("longer thought"))

        EmotionEngine.resetForTest()
        val crisis = EmotionEngine.analyzeUserUtterance("I want to die", t0)
        assertTrue(crisis.isCrisis)
        assertTrue(EmotionEngine.getIdleGuidance().contains("14416"))
    }

    @Test
    fun emotionEngine_carriesMoodAndHonorsIdleGuidance() {
        val t0 = 50_000L
        EmotionEngine.analyzeUserUtterance("I'm feeling heartbroken", t0)
        // Neutral follow-up shortly after should carry mood instead of snapping to neutral.
        val follow = EmotionEngine.analyzeUserUtterance("hmm ok", t0 + 10_000L)
        assertEquals("heartbreak", follow.mood)

        assertTrue(EmotionEngine.getIdleGuidance(nightActive = true).contains("Night Mode"))

        EmotionEngine.resetForTest()
        EmotionEngine.analyzeUserUtterance("roast me bro", t0 + 20_000L)
        assertTrue(EmotionEngine.getIdleGuidance(banterLevel = "off").contains("no teasing"))
    }

    @Test
    fun roastManager_handlesTriggersCooldownSeriousAndBackoff() {
        val t0 = 100_000L
        val boastCue = RoastManager.observeUserMessage("I'm a pro, easy win!", banterLevel = "balanced", nowMs = t0)
        assertTrue(boastCue.contains("sarcastic_comeback"))

        // Cooldown prevents spamming roasts right after.
        assertEquals("", RoastManager.observeUserMessage("watch me win again", banterLevel = "balanced", nowMs = t0 + 5_000L))

        val laughCue = RoastManager.observeUserMessage("haha nice one 😂", banterLevel = "balanced", nowMs = t0 + 6_000L)
        assertTrue(laughCue.contains("SHARED LAUGH"))

        val stopCue = RoastManager.observeUserMessage("bas kar bro, stop roasting", banterLevel = "playful", nowMs = t0 + 7_000L)
        assertTrue(stopCue.contains("BACK-OFF"))
        assertTrue(RoastManager.isCoolingDown(t0 + 10_000L))
        assertTrue(RoastManager.formatPromptBlock(mood = "playful", banterLevel = "playful", nowMs = t0 + 10_000L).contains("zero sarcasm"))

        RoastManager.resetForTest()
        val serious = RoastManager.observeUserMessage("my friend is in the hospital", banterLevel = "playful", nowMs = t0)
        assertTrue(serious.contains("SERIOUS SITUATION"))
        assertTrue(RoastManager.isCoolingDown(t0 + 1_000L))

        RoastManager.resetForTest()
        assertTrue(RoastManager.formatPromptBlock(mood = "sad", intensity = "strong", banterLevel = "playful", nowMs = t0).contains("zero roasting"))
    }

    @Test
    fun systemPrompt_buildsLiveContextQuietCheckInAndSanitizes() {
        val settings = NovaAppSettings(
            ownerName = "Sachin",
            language = "hinglish",
            banterLevel = "playful",
            idleCheckInEnabled = true,
            nightModeAuto = false,
        )
        EmotionEngine.analyzeUserUtterance("OMG we shipped it!!", 10_000L)
        val live = NovaSystemPrompt.buildLiveContextUpdate(settings)
        assertTrue(live.contains("SILENT LIVE CONTEXT"))
        assertTrue(live.contains("excited"))
        assertTrue(live.contains("playful"))

        val quiet = NovaSystemPrompt.buildQuietCheckInPrompt(
            settings = settings,
            quietSeconds = 48L,
            recentUserLines = listOf("We just shipped the update!"),
            lastAssistantLine = "Whoa, nice work!",
        )
        assertTrue(quiet.contains("[QUIET CHECK-IN]"))
        assertTrue(quiet.contains("48 seconds"))
        assertTrue(quiet.contains("Hinglish"))

        val session = NovaSystemPrompt.buildForSession(settings)
        assertTrue(session.contains("SITUATIONAL EMOTION & VOICE TIMING"))
        assertTrue(session.contains("[QUIET CHECK-IN]"))

        assertEquals(
            "Whoa, that's awesome!",
            NovaSystemPrompt.sanitizeSpokenText("Emotion: [smiles] *laughs* emotion_user happy<ctrl95> Whoa, that's awesome!"),
        )
        assertFalse(NovaSystemPrompt.sanitizeSpokenText("Greeting: Hey there").contains("Greeting:"))
    }

    @Test
    fun featureCatalog_andStateHolder_exposeEmotionalPresence() {
        val guide = NovaFeatureCatalog.findBestMatch("how do your emotions roasting and quiet check-ins work?")
        assertEquals("emotional_presence", guide?.id)

        NovaStateHolder.setDetectedMood("Excited")
        assertEquals("excited", NovaStateHolder.state.value.detectedMood)
        NovaStateHolder.setDetectedMood("")
        assertEquals("neutral", NovaStateHolder.state.value.detectedMood)
    }
}
