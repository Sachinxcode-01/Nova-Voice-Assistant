package com.nova.assistant

import com.nova.assistant.ai.NovaAiClient
import com.nova.assistant.calls.CallPhase
import com.nova.assistant.calls.CallTransitionEvent
import com.nova.assistant.calls.NovaCallTracker
import com.nova.assistant.core.NovaSystemPrompt
import com.nova.assistant.cricket.CricketMatch
import com.nova.assistant.cricket.CricketUpdatesEngine
import com.nova.assistant.cricket.MatchStatus
import com.nova.assistant.data.NovaAppSettings
import com.nova.assistant.guide.NovaFeatureCatalog
import com.nova.assistant.routines.CustomRoutine
import com.nova.assistant.routines.CustomRoutineStore
import com.nova.assistant.ui.components.MarkdownBlock
import com.nova.assistant.ui.components.MarkdownParser
import com.nova.assistant.voice.WakeWordListener
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class NovaHelpersTest {

    @Test
    fun computeRms_handlesSilenceAndFullScale() {
        assertEquals(0f, WakeWordListener.computeRms(ByteArray(0)), 0.0001f)
        assertEquals(0f, WakeWordListener.computeRms(ByteArray(3200)), 0.0001f)

        val loud = ByteArray(400)
        var i = 0
        while (i + 1 < loud.size) {
            loud[i] = 0x00
            loud[i + 1] = 0x40 // 16384 (~0.5 full scale)
            i += 2
        }
        assertEquals(0.5f, WakeWordListener.computeRms(loud), 0.01f)
    }

    @Test
    fun buildWavBytes_writesValidPcmHeader() {
        val pcm = ByteArray(320)
        val wav = WakeWordListener.buildWavBytes(pcm, sampleRate = 16_000)
        assertEquals(44 + pcm.size, wav.size)
        assertEquals("RIFF", String(wav, 0, 4, Charsets.US_ASCII))
        assertEquals("WAVE", String(wav, 8, 4, Charsets.US_ASCII))
        assertEquals("fmt ", String(wav, 12, 4, Charsets.US_ASCII))
        assertEquals("data", String(wav, 36, 4, Charsets.US_ASCII))
        val buf = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(36 + pcm.size, buf.getInt(4))
        assertEquals(16_000, buf.getInt(24))
        assertEquals(pcm.size, buf.getInt(40))
    }

    @Test
    fun isWakeApproved_acceptsOnlyStandaloneYes() {
        assertTrue(WakeWordListener.isWakeApproved("YES"))
        assertTrue(WakeWordListener.isWakeApproved("  yes.\n"))
        assertTrue(WakeWordListener.isWakeApproved("\"Yes!\""))
        assertTrue(WakeWordListener.isWakeApproved("**YES**"))
        assertFalse(WakeWordListener.isWakeApproved("NO"))
        assertFalse(WakeWordListener.isWakeApproved("YES, maybe"))
        assertFalse(WakeWordListener.isWakeApproved("not yes"))
        assertFalse(WakeWordListener.isWakeApproved(""))
    }

    @Test
    fun isVoskWakeHit_matchesOnlyHeyNova() {
        assertTrue(WakeWordListener.isVoskWakeHit("""{"text":"hey nova"}"""))
        assertTrue(WakeWordListener.isVoskWakeHit("""{"partial":"hey nova"}"""))
        assertFalse(WakeWordListener.isVoskWakeHit("""{"text":"[unk]"}"""))
        assertFalse(WakeWordListener.isVoskWakeHit("""{"text":"hi nova"}"""))
        assertFalse(WakeWordListener.isVoskWakeHit("""{"text":"hey now"}"""))
        assertFalse(WakeWordListener.isVoskWakeHit("""not-json"""))
    }

    @Test
    fun extractReplyText_skipsThoughtParts() {
        val raw = """
            {
              "candidates": [{
                "content": {
                  "parts": [
                    {"text": "thinking internally", "thought": true},
                    {"text": "YES"}
                  ]
                }
              }]
            }
        """.trimIndent()
        assertEquals("YES", WakeWordListener.extractReplyText(raw))
    }

    @Test
    fun candidateModels_filtersGemini2AndDeduplicates() {
        val list = WakeWordListener.candidateModels("models/gemini-3.1-flash-lite")
        assertTrue(list.contains("gemini-3.1-flash-lite"))
        assertFalse(list.any { it.startsWith("gemini-2.") })
        assertEquals(list.distinct().size, list.size)
    }

    @Test
    fun customRoutineStore_roundTripsAndParsesSteps() {
        val steps = CustomRoutineStore.parseSteps("- wifi on\n\n• brightness 30\n  battery  ")
        assertEquals(listOf("wifi on", "brightness 30", "battery"), steps)

        val original = listOf(CustomRoutine("r1", "Night", steps))
        val json = CustomRoutineStore.serialize(original)
        assertEquals(original, CustomRoutineStore.deserialize(json))
    }

    @Test
    fun markdownParser_parsesHeadingsBulletsCodeAndParagraphs() {
        val md = """
            # Title
            Hello **world**
            - Item one
            ```kotlin
            println("hi")
            ```
        """.trimIndent()
        val blocks = MarkdownParser.parseBlocks(md)
        assertEquals(4, blocks.size)
        assertTrue(blocks[0] is MarkdownBlock.Heading)
        assertTrue(blocks[1] is MarkdownBlock.Paragraph)
        assertTrue(blocks[2] is MarkdownBlock.Bullet)
        val code = blocks[3] as MarkdownBlock.CodeBlock
        assertEquals("kotlin", code.language)
        assertEquals("""println("hi")""", code.code)
    }

    @Test
    fun parseSseDelta_parsesGeminiAndOpenAiChunks() {
        val geminiLine = """data: {"candidates":[{"content":{"parts":[{"text":"hi","thought":true},{"text":"Hello"}]}}]}"""
        assertEquals("Hello", NovaAiClient.parseSseDelta("gemini", geminiLine))

        val openAiLine = """data: {"choices":[{"delta":{"content":" world"}}]}"""
        assertEquals(" world", NovaAiClient.parseSseDelta("groq", openAiLine))

        assertNull(NovaAiClient.parseSseDelta("groq", "data: [DONE]"))
        assertNull(NovaAiClient.parseSseDelta("gemini", ": keep-alive"))
    }

    @Test
    fun callTracker_classifiesIncomingAnsweredMissedAndEnded() {
        assertEquals(
            CallTransitionEvent.Incoming("+919876543210"),
            NovaCallTracker.classifyTransition(CallPhase.IDLE, CallPhase.RINGING, "+919876543210", ""),
        )
        assertEquals(
            CallTransitionEvent.Missed("+919876543210"),
            NovaCallTracker.classifyTransition(CallPhase.RINGING, CallPhase.IDLE, "", "+919876543210"),
        )
        assertEquals(
            CallTransitionEvent.Answered,
            NovaCallTracker.classifyTransition(CallPhase.RINGING, CallPhase.OFFHOOK, "", "+919876543210"),
        )
        assertEquals(
            CallTransitionEvent.Ended,
            NovaCallTracker.classifyTransition(CallPhase.OFFHOOK, CallPhase.IDLE, "", "+919876543210"),
        )
        assertEquals("+919876543210", NovaCallTracker.cleanPhoneNumber("+91 98765-43210"))
        assertTrue(NovaCallTracker.formatIncomingAnnouncement("Rahul").contains("Rahul"))
        assertTrue(NovaCallTracker.formatMissedAnnouncement("Rahul").contains("Rahul"))
    }

    @Test
    fun featureCatalog_searchesAndExplainsFeatures() {
        assertTrue(NovaFeatureCatalog.features.size >= 10)
        val wake = NovaFeatureCatalog.findBestMatch("how does hey nova wake word work?")
        assertEquals("hey_nova_wake", wake?.id)

        val call = NovaFeatureCatalog.findBestMatch("explain missed call reminder")
        assertEquals("call_assistant", call?.id)

        val sos = NovaFeatureCatalog.findBestMatch("help nova lost phone")
        assertEquals("help_nova_sos", sos?.id)

        val voiceOnly = NovaFeatureCatalog.search("", "Voice")
        assertTrue(voiceOnly.isNotEmpty() && voiceOnly.all { it.category == "Voice" })

        val speech = NovaFeatureCatalog.formatSpeechExplanation(wake!!)
        assertTrue(speech.contains("Step 1:"))
        assertTrue(NovaFeatureCatalog.formatOverview().contains("built-in features"))
    }

    @Test
    fun cricketEngine_parsesClassifiesFiltersAndDetectsChanges() {
        val xml = """
            <rss><channel>
              <item>
                <title><![CDATA[IND 184/3 (18.2 ov) vs AUS *]]></title>
                <description><![CDATA[India lead by 20 runs]]></description>
                <link>https://example.com/m1</link>
                <pubDate>Sat, 26 Dec 2026 10:00:00 GMT</pubDate>
              </item>
              <item>
                <title>ENG beat PAK by 5 wickets</title>
                <description>Match finished</description>
                <link>https://example.com/m2</link>
              </item>
              <item>
                <title>RCB vs CSK, Match 12</title>
                <description>Starts at 7:30 PM IST</description>
                <link>https://example.com/m3</link>
              </item>
            </channel></rss>
        """.trimIndent()
        val raw = CricketUpdatesEngine.parseRssItems(xml, 10)
        assertEquals(3, raw.size)
        assertEquals(MatchStatus.LIVE, CricketUpdatesEngine.classifyMatch(raw[0].title, raw[0].description))
        assertEquals(MatchStatus.RESULT, CricketUpdatesEngine.classifyMatch(raw[1].title, raw[1].description))
        assertEquals(MatchStatus.UPCOMING, CricketUpdatesEngine.classifyMatch(raw[2].title, raw[2].description))

        val matches = raw.map {
            CricketMatch(it.link, it.title, it.description, it.link, it.pubDate, CricketUpdatesEngine.classifyMatch(it.title, it.description))
        }
        assertEquals(1, CricketUpdatesEngine.filterMatches(matches, "IND").size)

        val prev = mapOf("https://example.com/m1" to "IND 170/3 (17.0 ov) vs AUS *")
        val changed = CricketUpdatesEngine.detectScoreChanges(prev, matches)
        assertEquals(1, changed.size)
        assertEquals("https://example.com/m1", changed[0].id)
    }

    @Test
    fun languageStyles_coverAllKannadaDialectsAndHinglish() {
        assertEquals("kn-IN", NovaSystemPrompt.resolveTtsLocaleTag("kn"))
        assertEquals("hi-IN", NovaSystemPrompt.resolveTtsLocaleTag("hi"))
        assertEquals("en-IN", NovaSystemPrompt.resolveTtsLocaleTag("hinglish"))
        assertEquals("en-IN", NovaSystemPrompt.resolveTtsLocaleTag("en-IN"))

        assertTrue(NovaSystemPrompt.kannadaStyleSpecs.size >= 8)
        NovaSystemPrompt.kannadaStyleSpecs.forEach { (id, label) ->
            assertEquals(label, NovaSystemPrompt.kannadaStyleLabel(id))
            val rule = NovaSystemPrompt.kannadaStyleInstruction(id)
            assertTrue("Missing instruction for $id", rule.length > 30)
        }

        val sessionKn = NovaSystemPrompt.buildForSession(
            NovaAppSettings(language = "kn", kannadaStyle = "uttara"),
        )
        assertTrue(sessionKn.contains("Uttara Karnataka"))
        assertTrue(sessionKn.contains("PERFECT HINGLISH RULES"))
        assertTrue(sessionKn.contains("PERFECT KANNADA RULES"))

        val quietKn = NovaSystemPrompt.buildQuietCheckInPrompt(
            settings = NovaAppSettings(language = "kn", kannadaStyle = "coastal"),
            quietSeconds = 30L,
            recentUserLines = listOf("ನಮಸ್ಕಾರ"),
            lastAssistantLine = "ಎಂತ ಸಮಾಚಾರ?",
        )
        assertTrue(quietKn.contains("Coastal"))
    }
}
