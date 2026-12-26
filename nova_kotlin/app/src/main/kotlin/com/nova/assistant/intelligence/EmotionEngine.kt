package com.nova.assistant.intelligence

import com.nova.assistant.data.NovaHistoryStore
import java.util.Calendar

data class EmotionSnapshot(
    val mood: String = "neutral",
    val intensity: String = "mild", // mild | moderate | strong
    val confidence: Float = 0f,
    val pillar: String = "empathy",
    val isCrisis: Boolean = false,
    val wantsHonesty: Boolean = false,
    val guidance: String = "",
)

/**
 * Pure-Kotlin port of desktop Nova's `Tools/emotion_engine.py`.
 * Zero extra API calls: EN / Hindi / Hinglish / Kannada mood, valence, 45-min decay,
 * 5 human voice pillars (empathy, comforting, celebration, concern, honesty), and crisis cues.
 */
object EmotionEngine {
    private const val DECAY_MS = 45 * 60 * 1000L

    private val crisisRegex = Regex(
        """(?:\b(?:kill\s+myself|end\s+my\s+life|want\s+to\s+die|don'?t\s+want\s+to\s+live|no\s+reason\s+to\s+live|suicid\w*|self[- ]harm|hurt\s+myself|marna\s+chaht\w*|jeena\s+nahi|zindagi\s+khatam|saayabeku|badukabeda)\b|मरना\s*चाहता|मरना\s*चाहती|जीना\s*नहीं|आत्महत्या|ಸಾಯಬೇಕು|ಆತ್ಮಹತ್ಯೆ)""",
        RegexOption.IGNORE_CASE,
    )

    private val honestyRegex = Regex(
        """(?:\b(?:be\s+honest|honestly|tell\s+(?:me\s+)?the\s+truth|don'?t\s+sugarcoat|real\s+talk|straight\s+with\s+me|honest\s+opinion|am\s+i\s+wrong|did\s+i\s+mess\s+up|sach\s+bata\w*|sach\s+bol\w*|seedha\s+bata\w*|nijavaagi\s+heli|nija\s+heli|sathya\s+helu)\b|सच\s*बता|सच\s*बोल|ईमानदारी\s*से|ನಿಜ\s*ಹೇಳಿ|ಸತ್ಯ\s*ಹೇಳಿ)""",
        RegexOption.IGNORE_CASE,
    )

    private val patterns: List<Triple<String, Float, Regex>> = listOf(
        Triple(
            "heartbreak", 1.0f,
            Regex("""(?:\b(?:heartbreak|heartbroken|broke\s+up|break\s*up|dumped\s+me|cheated\s+on|betrayed\s+me|dil\s+toot|dhoka|dhokha|hrudaya\s+odedu)\b|दिल\s*टूट|धोखा|ಬ್ರೇಕಪ್)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "sad", 0.9f,
            Regex("""(?:\b(?:sad|depressed|unhappy|miserable|crying|cried|tears|rough\s+day|bad\s+day|feeling\s+(?:down|low|blue|empty|broken|awful)|not\s+(?:okay|ok|fine)|disappointed|udaas|dukhi|dukh|bura\s+lag|rona\s+aa|mood\s+off|bejaar|bejar|bejaru|aluthidini|manasige\s+kasta)\b|उदास|दुखी|रो\s*रहा|रो\s*रही|मूड\s*ऑफ|ಬೇಜಾರು|ದುಃಖ|ಅಳುತ್ತಿದ್ದೀನಿ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "lonely", 0.88f,
            Regex("""(?:\b(?:lonely|alone|no\s+one\s+cares|nobody\s+understands|isolated|akela|akeli|akelapan|tanha|koi\s+nahi|ontitana|yaaru\s+illa)\b|अकेला|अकेली|तन्हा|ಒಂಟಿತನ|ಯಾರೂ\s*ಇಲ್ಲ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "anxious", 0.86f,
            Regex("""(?:\b(?:anxious|anxiety|panic|scared|terrified|afraid|nervous|worried|overthinking|freaking\s+out|dar\s+lag|ghabrahat|chinta|tension\s+ho|bhaya|gabarike)\b|डर\s*लग|घबराहट|चिंता|टेंशन|ಭಯ|ಗಾಬರಿ|ಚಿಂತೆ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "angry", 0.88f,
            Regex("""(?:\b(?:angry|furious|pissed|so\s+mad|frustrated|annoyed|irritated|fed\s+up|sick\s+of|gussa|dimag\s+kharab|pak\s+gaya|bhadak|kopa|kopavagutte|thale\s+ketta)\b|गुस्सा|दिमाग\s*खराब|चिढ़|ಕೋಪ|ತಲೆ\s*ಕೆಟ್ಟಿದೆ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "stressed", 0.82f,
            Regex("""(?:\b(?:stressed|stress|overwhelmed|exhausted|burnout|so\s+tired|dead\s+tired|drained|sleepless|can'?t\s+sleep|headache|deadline|too\s+much\s+work|thak\s+gaya|thak\s+gayi|neend\s+aa|sir\s+dard|pareshan|sustu|sustagide|thale\s+novu)\b|थक\s*गया|थक\s*गई|सिर\s*दर्द|तनाव|नींद|ಸುಸ್ತು|ತಲೆನೋವು|ಒತ್ತಡ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "excited", 0.9f,
            Regex("""(?:\b(?:excited|so\s+hyped|thrilled|pumped|can'?t\s+wait|omg|woohoo+|yay+|got\s+(?:the\s+job|selected|promoted)|celebrat\w*|amazing\s+news|best\s+day|maza\s+aa\s+gaya|kamaal\s+ho\s+gaya|jeet\s+gaye|super\s+kushi|sakkath|benki|mast\s+news)\b|मज़ा\s*आ\s*गया|कमाल\s*हो\s*गया|ಸಖತ್|ಬೆಂಕಿ|ತುಂಬಾ\s*ಖುಷಿ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "proud", 0.82f,
            Regex("""(?:\b(?:proud|nailed\s+it|cracked\s+it|finally\s+(?:did|finished|built|solved)|shipped\s+it|launched|cleared\s+exam|promoted|won\s+the)\b|ಮಾಡಿದೆ|ಗೆದ್ದೆ|जीत\s*गया|बन\s*गया)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "happy", 0.72f,
            Regex("""(?:\b(?:happy|glad|great\s+day|feeling\s+good|awesome|khush|accha\s+lag|bahut\s+badhiya|kushi|khushi|chennagide|super)\b|खुश|अच्छा\s*लग|ಖುಷಿ|ಚೆನ್ನಾಗಿದೆ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "playful", 0.65f,
            Regex("""(?:\b(?:haha+|hehe+|lmao|lol|roast|joke|funny|bro|mazaak|mazak|tamasha|comedy|nagu|joke\s+madu)\b|मज़ाक|हँसी|ತಮಾಷೆ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "confused", 0.62f,
            Regex("""(?:\b(?:confused|don'?t\s+get|stuck|makes\s+no\s+sense|samajh\s+nahi|kya\s+karu|artha\s+agta\s+illa|gondala)\b|समझ\s*नहीं|ಅರ್ಥ\s*ಆಗ್ತಿಲ್ಲ)""", RegexOption.IGNORE_CASE),
        ),
    )

    private val pillarForMood = mapOf(
        "heartbreak" to "comforting",
        "sad" to "comforting",
        "lonely" to "comforting",
        "anxious" to "concern",
        "stressed" to "concern",
        "angry" to "empathy",
        "confused" to "empathy",
        "excited" to "celebration",
        "proud" to "celebration",
        "happy" to "celebration",
        "playful" to "celebration",
    )

    private val pillarGuidance = mapOf(
        "empathy" to "Empathy — reflect what they feel genuinely in a warm, attentive voice before offering fixes.",
        "comforting" to "Comforting — soften your voice, slow down, leave calm breathing pauses, and stay reassuringly present without clichés.",
        "celebration" to "Celebration — bring genuine smiling warmth and bright clear energy; cheer their win like a real friend.",
        "concern" to "Concern — speak with steady, attentive care and calm grounding; check in gently without lecturing or panicking.",
        "honesty" to "Honesty — give the clear, respectful truth kindly; never sugarcoat, flatter blindly, or guess what you don't know.",
    )

    @Volatile
    private var current: EmotionSnapshot = EmotionSnapshot()

    fun currentSnapshot(): EmotionSnapshot {
        val p = NovaHistoryStore.snapshot.value.presence
        val age = System.currentTimeMillis() - p.lastMoodAtMs
        return if (p.lastMood != "neutral" && age in 0..DECAY_MS && current.mood == "neutral") {
            EmotionSnapshot(
                mood = p.lastMood,
                intensity = "mild",
                confidence = 0.4f,
                pillar = pillarForMood[p.lastMood] ?: "empathy",
                guidance = pillarGuidance[pillarForMood[p.lastMood] ?: "empathy"].orEmpty(),
            )
        } else {
            current
        }
    }

    fun analyzeUserUtterance(text: String): EmotionSnapshot {
        val clean = text.trim()
        if (clean.isEmpty()) return currentSnapshot()

        val crisis = crisisRegex.containsMatchIn(clean)
        val honesty = honestyRegex.containsMatchIn(clean)
        var bestMood = "neutral"
        var bestScore = 0f

        for ((mood, weight, rx) in patterns) {
            if (rx.containsMatchIn(clean) && weight > bestScore) {
                bestMood = mood
                bestScore = weight
            }
        }
        val exclamBoost = if (clean.contains("!") || clean.contains("!!")) 0.08f else 0f
        val score = (bestScore + exclamBoost).coerceIn(0f, 1f)

        val snap = when {
            crisis -> EmotionSnapshot(
                mood = "heartbreak",
                intensity = "strong",
                confidence = 1f,
                pillar = "comforting",
                isCrisis = true,
                wantsHonesty = honesty,
                guidance = "CRISIS SAFETY: Speak deeply tenderly, calmly, and clearly. Encourage reaching out to a trusted friend, family member, or local helpline immediately (India Tele-MANAS 14416 / AASRA 9820466726).",
            )
            bestMood != "neutral" -> {
                val intensity = when {
                    score >= 0.88f -> "strong"
                    score >= 0.72f -> "moderate"
                    else -> "mild"
                }
                val pillar = if (honesty) "honesty" else (pillarForMood[bestMood] ?: "empathy")
                EmotionSnapshot(
                    mood = bestMood,
                    intensity = intensity,
                    confidence = score,
                    pillar = pillar,
                    wantsHonesty = honesty,
                    guidance = pillarGuidance[pillar].orEmpty(),
                )
            }
            honesty -> EmotionSnapshot(
                mood = "neutral",
                intensity = "moderate",
                confidence = 0.7f,
                pillar = "honesty",
                wantsHonesty = true,
                guidance = pillarGuidance["honesty"].orEmpty(),
            )
            else -> currentSnapshot()
        }

        current = snap
        if (bestMood != "neutral" || crisis) {
            val today = NovaHistoryStore.todayKey()
            NovaHistoryStore.updatePresence { p ->
                val baseCounts = if (p.moodDate == today) p.moodCountsToday else emptyMap()
                val nextCount = (baseCounts[snap.mood] ?: 0) + 1
                p.copy(
                    lastMood = snap.mood,
                    lastMoodAtMs = System.currentTimeMillis(),
                    moodDate = today,
                    moodCountsToday = baseCounts + (snap.mood to nextCount),
                )
            }
        }
        return snap
    }

    fun formatPromptBlock(nightActive: Boolean): String {
        val snap = currentSnapshot()
        val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        val lateHint = if (nightActive || hour >= 22 || hour < 5) {
            " Keep your voice softer, calmer, and slightly slower for late-night comfort."
        } else {
            ""
        }
        if (snap.isCrisis) return "[EMOTION & SAFETY]\n${snap.guidance}"
        if (snap.mood == "neutral" && !snap.wantsHonesty) {
            return if (lateHint.isNotBlank()) "[VOICE TONE]\n$lateHint".trim() else ""
        }
        return "[EMOTION CONTEXT]\nDetected vibe: ${snap.mood} (${snap.intensity}). ${snap.guidance}$lateHint"
    }
}
