package com.nova.assistant.intelligence

import com.nova.assistant.data.NovaHistoryStore
import java.util.Calendar

data class EmotionProfile(
    val voice: String,
    val pacing: String,
    val style: String,
    val idle: String,
)

data class EmotionSnapshot(
    val mood: String = "neutral",
    val intensity: String = "mild", // mild | moderate | strong
    val confidence: Float = 0f,
    val trajectory: String = "steady", // steady | improving | worsening | shifting
    val pillar: String = "",
    val source: String = "default", // default | text | acoustic | persisted
    val acousticHint: String = "",
    val isCrisis: Boolean = false,
    val wantsHonesty: Boolean = false,
    val guidance: String = "",
    val updatedAtMs: Long = 0L,
) {
    /** Compact signature for deduping live WebSocket context pushes. */
    fun signature(): String = "$mood|$intensity|$trajectory|$isCrisis|$wantsHonesty|${acousticHint.isNotBlank()}"
}

/**
 * Real-time human emotional intelligence & voice-delivery steering for Android Nova.
 * Zero extra API calls, microsecond pre-compiled regexes:
 * - EN / Hindi / Hinglish / Kannada (Romanized + Devanagari/Kannada scripts) + emoji cues
 * - Negation-aware matching ("not sad", "khush nahi", "bejaru illa") without breaking
 *   inherently negative phrases ("not okay", "samajh nahi", "can't wait")
 * - Emphasis/intensity boosters (!, !!, ALL CAPS, elongated letters, ...)
 * - Local mic RMS/duration acoustic hints (soft voice, loud/intense, long venting)
 * - 13 rich moods + neutral, emotional trajectory, carry-over decay, and 45-min persistence
 * - Per-mood voice delivery, dynamic pacing, response style, and quiet-user check-in guidance
 */
object EmotionEngine {
    private const val DECAY_MS = 45 * 60 * 1000L
    private const val CARRY_HEAVY_MS = 180_000L
    private const val CARRY_NORMAL_MS = 120_000L
    private const val CRISIS_CARRY_MS = 120_000L
    private const val DUP_WINDOW_MS = 3_000L

    private val heavyMoods = setOf("heartbreak", "sad", "lonely", "anxious", "angry")

    private val valence = mapOf(
        "excited" to 1.0f,
        "proud" to 0.85f,
        "happy" to 0.8f,
        "warm" to 0.7f,
        "playful" to 0.6f,
        "calm" to 0.3f,
        "neutral" to 0.0f,
        "confused" to -0.2f,
        "stressed" to -0.55f,
        "anxious" to -0.65f,
        "lonely" to -0.7f,
        "angry" to -0.75f,
        "sad" to -0.8f,
        "heartbreak" to -0.95f,
    )

    private val crisisRegex = Regex(
        """(?:\b(?:kill\s+myself|end\s+my\s+life|want\s+to\s+die|don'?t\s+want\s+to\s+live|no\s+reason\s+to\s+live|suicid\w*|self[- ]harm|hurt\s+myself|marna\s+chaht\w*|jeena\s+nahi|zindagi\s+khatam|saayabeku|badukabeda)\b|मरना\s*चाहता|मरना\s*चाहती|जीना\s*नहीं|आत्महत्या|ಸಾಯಬೇಕು|ಆತ್ಮಹತ್ಯೆ)""",
        RegexOption.IGNORE_CASE,
    )

    private val honestyRegex = Regex(
        """(?:\b(?:be\s+honest|honestly|tell\s+(?:me\s+)?the\s+truth|don'?t\s+sugarcoat|no\s+sugarcoat\w*|real\s+talk|straight\s+with\s+me|honest\s+opinion|honest\s+feedback|am\s+i\s+wrong|did\s+i\s+mess\s+up|tell\s+me\s+frankly|don'?t\s+lie|sach\s+bata\w*|sach\s+bol\w*|seedha\s+bata\w*|galat\s+hoon\s+kya|nijavaagi\s+heli|nija\s+heli|sathya\s+helu|thappu\s+maadidna)\b|सच\s*बता|सच\s*बोल|ईमानदारी\s*से|गलत\s*हूँ\s*क्या|ನಿಜ\s*ಹೇಳಿ|ಸತ್ಯ\s*ಹೇಳಿ|ತಪ್ಪು\s*ಮಾಡಿದ್ನಾ)""",
        RegexOption.IGNORE_CASE,
    )

    private val negationBeforeRegex = Regex(
        """(?:\b(?:not|never|no\s+longer|don'?t\s+feel|didn'?t\s+feel|isn'?t|aren'?t|ain'?t|not\s+even|nahi|nahin|mat|illa)\b|नहीं|ಇಲ್ಲ)""",
        RegexOption.IGNORE_CASE,
    )

    private val negationAfterRegex = Regex(
        """^\s*(?:nahi|nahin|mat|illa|नहीं|ಇಲ್ಲ)\b""",
        RegexOption.IGNORE_CASE,
    )

    private val selfNegatedStartRegex = Regex(
        """^(?:not|no|never|don'?t|didn'?t|can'?t|couldn'?t|nahi|nahin|illa)\b""",
        RegexOption.IGNORE_CASE,
    )

    private val selfNegatedEndRegex = Regex(
        """(?:nahi|nahin|mat|illa|नहीं|ಇಲ್ಲ)$""",
        RegexOption.IGNORE_CASE,
    )

    private val elongatedRegex = Regex("""([a-zA-Z])\1{2,}""")
    private val capsWordRegex = Regex("""\b[A-Z]{3,}\b""")
    private val ignoreCaps = setOf("THE", "AND", "FOR", "PDF", "API", "CPU", "GPU", "RAM", "USB", "URL", "IDE", "SQL", "HTML", "CSS", "PIN", "OTP", "SMS", "UPI", "DND")

    private val patterns: List<Triple<String, Float, Regex>> = listOf(
        Triple(
            "heartbreak", 1.0f,
            Regex("""(?:\b(?:heartbreak|heartbroken|broke\s+up|break\s*up|dumped\s+me|left\s+me|cheated\s+on|betrayed\s+me|miss\s+(?:him|her)\s+so\s+much|dil\s+toot|dhoka|dhokha|chhod\s+ke\s+chal[ai]|hrudaya\s+odedu)\b|दिल\s*टूट|धोखा|ब्रेकअप|ಹೃದಯ\s*ಒಡೆ|ಬ್ರೇಕಪ್)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "sad", 0.9f,
            Regex("""(?:\b(?:sad|depressed|heartache|unhappy|miserable|crying|cried|tears|sob(?:bing)?|devastated|grief|rough\s+day|bad\s+day|feeling\s+(?:so\s+|very\s+|really\s+|a\s+bit\s+|too\s+)?(?:down|low|blue|empty|broken|hopeless|awful|terrible)|not\s+(?:okay|ok|fine|doing\s+well)|failed|disappointed|hurt\s+so|udaas|dukhi|dukh|bura\s+lag|rona\s+aa|ro\s+rah[ai]|mood\s+off|haar\s+gay[ai]|bejaar|bejar|bejaru|dukkha|aluthidini|manasige\s+kasta|sari\s+illa)\b|उदास|दुखी|दुःख|रो\s*रहा|रो\s*रही|बुरा\s*लग|मूड\s*ऑफ|हार\s*गया|ಬೇಜಾರು|ದುಃಖ|ಅಳುತ್ತಿದ್ದೀನಿ|ಮನಸ್ಸಿಗೆ\s*ಕಷ್ಟ|ಚೆನ್ನಾಗಿಲ್ಲ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "lonely", 0.88f,
            Regex("""(?:\b(?:lonely|alone|no\s+one\s+cares|nobody\s+understands|isolated|missing\s+(?:everyone|home|him|her|you)|akela|akeli|akelapan|tanha|koi\s+nahi|yaad\s+aa\s+rah[ai]|obba(?:ne|le)|ontitana|yaaru\s+illa)\b|अकेला|अकेली|अकेलापन|तन्हा|कोई\s*नहीं|याद\s*आ\s*रही|ಒಬ್ಬನೇ|ಒಬ್ಬಳೇ|ಒಂಟಿತನ|ಯಾರೂ\s*ಇಲ್ಲ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "anxious", 0.86f,
            Regex("""(?:\b(?:anxious|anxiety|panic|panicking|scared|terrified|afraid|fear|nervous|worried|worrying|dreading|heart\s+racing|can'?t\s+breathe|overthinking|freaking\s+out|dar\s+lag|ghabrahat|ghabra\s+rah|chinta|fatt\s+rahi|tension\s+ho|bhaya|bhayavagutte|gabarike)\b|डर\s*लग|घबराहट|घबरा\s*रहा|चिंता|टेंशन|ಭಯ|ಗಾಬರಿ|ಚಿಂತೆ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "angry", 0.88f,
            Regex("""(?:\b(?:angry|furious|pissed|mad\s+at|so\s+mad|livid|frustrated|frustrating|annoyed|annoying|irritated|fed\s+up|sick\s+of|ridiculous|unfair|wtf|damn\s+it|gussa|gussaa|dimag\s+kharab|pak\s+gaya|bhadak|bakwas|pagal\s+ho\s+gaya|kopa|kopavagutte|thale\s+ketta|saaku\s+appa)\b|गुस्सा|दिमाग\s*खराब|बकवास|चिढ़|ಕೋಪ|ತಲೆ\s*ಕೆಟ್ಟಿದೆ|ಸಾಕು\s*ಪ್ಪಾ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "stressed", 0.82f,
            Regex("""(?:\b(?:stressed|stress|overwhelmed|exhausted|burned\s+out|burnout|so\s+tired|dead\s+tired|drained|wiped\s+out|sleepless|can'?t\s+sleep|insomnia|headache|deadline|too\s+much\s+work|drowning\s+in|thak\s+gay[ai]|bahut\s+thak|neend\s+aa|sir\s+dard|pareshan|bahut\s+pressure|sustu|sustagide|thale\s+novu|nidde\s+bar|tumba\s+kelasa)\b|थक\s*गया|थक\s*गई|परेशान|सिर\s*दर्द|तनाव|नींद|ಸುಸ್ತು|ತಲೆನೋವು|ಒತ್ತಡ|ನಿದ್ದೆ\s*ಬರ್ತಿಲ್ಲ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "excited", 0.9f,
            Regex("""(?:\b(?:excited|so\s+hyped|hyped|thrilled|ecstatic|pumped|stoked|can'?t\s+wait|oh\s+my\s+god|omg|yes+!|woohoo+|yay+|finally\s+(?:did|got|won|made)|got\s+(?:the\s+job|selected|promoted|in)|celebrat\w*|party\s+time|amazing\s+news|best\s+day|awesome\s+news|maza\s+aa\s+gaya|kamaal\s+ho\s+gaya|jeet\s+gaye|super\s+kushi|khushi\s+agide|sakkath|benki|mast\s+news)\b|मज़ा\s*आ\s*गया|कमाल\s*हो\s*गया|जीत\s*गए|बहुत\s*खुशी|ಸಖತ್|ಬೆಂಕಿ|ತುಂಬಾ\s*ಖುಷಿ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "proud", 0.82f,
            Regex("""(?:\b(?:proud\s+of|i\s+did\s+it|we\s+did\s+it|nailed\s+it|crushed\s+it|cracked\s+it|finally\s+(?:finished|built|solved)|shipped\s+it|launched|passed\s+(?:the|my)|cleared\s+(?:the|my|exam)|promoted|won\s+the|achieved|accomplished|let'?s\s+do\s+this|kar\s+dikha\w*|kar\s+liya|pass\s+ho\s+gay[ai]|maadi\s+mugisde|pass\s+aade)\b|कर\s*दिखाया|पास\s*हो\s*गया|जीत\s*गया|बन\s*गया|ಮಾಡಿ\s*ಮುಗಿಸಿದೆ|ಪಾಸ್\s*ಆದೆ|ಗೆದ್ದೆ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "happy", 0.8f,
            Regex("""(?:\b(?:happy|glad|cheerful|delighted|relieved|smiling|feeling\s+good|feeling\s+great|good\s+day|great\s+day|wonderful|lovely|awesome|peaceful|content|blessed|better\s+now|much\s+better|khush|badiya|badhiya|bahut\s+accha|accha\s+lag|achha\s+lag|mast\s+mood|kushi|khushi|chennagide|chennagiddini|super)\b|खुश|बढ़िया|बहुत\s*अच्छा|अच्छा\s*लग|मस्त|ಖುಷಿ|ಚೆನ್ನಾಗಿದೆ|ಸಂತೋಷ)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "playful", 0.78f,
            Regex("""(?:\b(?:haha+|hehe+|hihi+|lol+|lmao+|rofl|joke|joking|funny|roast|tease|banter|kidding|sarcasm|hilarious|crack\s+a\s+joke|mazaak|mazak|hasi|chutkula|troll|masti|tamasha|tamase|comedy|nagu|joke\s+madu)\b|मज़ाक|मस्ती|हँसी|हंसी|जोक|चुटकुला|ತಮಾಷೆ|ನಗು|ಜೋಕ್)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "warm", 0.76f,
            Regex("""(?:\b(?:thank\s+you\s+so\s+much|thanks\s+a\s+lot|grateful|appreciate\s+you|love\s+you|you'?re\s+the\s+best|you\s+always\s+help|sweet\s+of\s+you|so\s+kind|good\s+friend|bestie|hug|shukriya|dhanyavaad|bahut\s+pyaara|dil\s+se\s+thanks|acha\s+dost|dhanyavada|tumba\s+thanks|olle\s+dost)\b|शुक्रिया|धन्यवाद|प्यारा|अच्छा\s*दोस्त|ಧನ್ಯವಾದ|ತುಂಬಾ\s*ಥ್ಯಾಂಕ್ಸ್)""", RegexOption.IGNORE_CASE),
        ),
        Triple(
            "confused", 0.7f,
            Regex("""(?:\b(?:confused|don'?t\s+understand|don'?t\s+get|not\s+sure|stuck|clueless|makes\s+no\s+sense|what\s+do\s+i\s+do|help\s+me\s+understand|samajh\s+nahi|confuse\s+ho|pata\s+nahi\s+kya|kya\s+karu|artha\s+agti?\s*illa|artha\s+agalla|gottagti?\s*illa|gondala)\b|समझ\s*नहीं|पता\s*नहीं\s*क्या|कन्फ्यूज़|ಅರ್ಥ\s*ಆಗ್ತಿಲ್ಲ|ಗೊತ್ತಾಗ್ತಿಲ್ಲ|ಗೊಂದಲ)""", RegexOption.IGNORE_CASE),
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
        "warm" to "empathy",
        "calm" to "empathy",
    )

    private val pillarGuidance = mapOf(
        "empathy" to "Empathy — reflect what they feel genuinely in a warm, attentive voice before offering fixes.",
        "comforting" to "Comforting — soften your voice, slow down, leave calm breathing pauses, and stay reassuringly present without clichés.",
        "celebration" to "Celebration — bring genuine smiling warmth and bright clear energy; cheer their win like a real friend.",
        "concern" to "Concern — speak with steady, attentive care and calm grounding; check in gently without lecturing or panicking.",
        "honesty" to "Honesty — give the clear, respectful truth kindly; never sugarcoat, flatter blindly, or guess what you don't know.",
    )

    val profiles: Map<String, EmotionProfile> = mapOf(
        "heartbreak" to EmotionProfile(
            voice = "very soft, hushed, gentle, close, noticeably slower with unhurried comforting pauses",
            pacing = "very slow, hushed, soft pace with short tender lines and unhurried pauses",
            style = "Be deeply tender and present. Acknowledge the pain plainly FIRST — no silver linings, no rushing to fix it, no clichés. Gently offer quiet company or ask if they want to talk or listen to a soothing song.",
            idle = "They were hurting deeply before going quiet. Check in very tenderly in one short soft line — remind them you're right here and there is zero pressure to talk.",
        ),
        "sad" to EmotionProfile(
            voice = "softer, lower-energy, warm, genuinely gentle, slower pace with soft pauses",
            pacing = "noticeably slower, softer, quieter pace with very short gentle sentences",
            style = "Respond with quiet, real empathy FIRST — validate how heavy it feels without toxic positivity or scripted 'I understand how you feel'. Keep it human and unhurried; softly ask if they want to vent or unwind.",
            idle = "They were feeling low. Offer one soft, caring check-in without pushing or sounding overly cheerful.",
        ),
        "lonely" to EmotionProfile(
            voice = "warm, intimate, steady, calm, slightly slower like sitting right next to a close friend",
            pacing = "slower, softer, warm close pace with short gentle sentences",
            style = "Make them feel genuinely accompanied, never lectured. Stay grounded, affectionate, and present like a friend who genuinely wants to stay on the call with them.",
            idle = "They felt alone. Speak up softly with warm companionship — gently remind them you're still right here with them.",
        ),
        "anxious" to EmotionProfile(
            voice = "calm, steady, reassuring, gently slower with clear breathing room between phrases",
            pacing = "slower, steady, softer pace with short calming sentences and breathing room",
            style = "Be an anchor. Lower the tempo, reassure them warmly first, then break worries into one small manageable step. Never sound alarmed, rushed, or dismissive ('don't worry').",
            idle = "They were anxious or overthinking. Gently check in with calm steadiness — ask if they're okay or want to take one slow breath together.",
        ),
        "stressed" to EmotionProfile(
            voice = "relaxed, unhurried, soothing, softly grounded with clear pauses",
            pacing = "slower, softer, gentler pace with very short simple sentences",
            style = "Take pressure off instead of adding more. Acknowledge how exhausting it sounds, keep sentences short and easy to absorb, and gently offer water, a pause, or practical help.",
            idle = "They were exhausted or stressed. Gently check if they want a quick break, water, or to pause for a bit.",
        ),
        "angry" to EmotionProfile(
            voice = "calm, low, grounded, steady, respectful — slower, NEVER cheerful, defensive, or loud",
            pacing = "calm, measured, lower-energy pace with short grounded sentences",
            style = "Validate why they're frustrated without escalating or sounding robotic. Stay composed and solidly on their side while cooling the tension naturally. Drop all jokes unless they clearly switch to banter.",
            idle = "They were frustrated or tense. Check in calmly and lightly — ask if they want to vent more, solve it, or move past it.",
        ),
        "excited" to EmotionProfile(
            voice = "bright, buoyant, lively, smiling warmth with crisp clear words — never garbled or rushed",
            pacing = "bright, warm, energetic tone — still clear, articulated, and never rushed",
            style = "Genuinely celebrate WITH them! Match their joy naturally like a real friend hearing awesome news — authentic smiling warmth, bright reaction, never robotic or over-the-top.",
            idle = "They were excited and celebrating! Follow up warmly with shared excitement about their good news — ask a fun curious question.",
        ),
        "proud" to EmotionProfile(
            voice = "warm, confident, uplifting, genuinely pleased with clear celebratory weight",
            pacing = "warm, bright, confident, unhurried pace with genuine buoyant energy",
            style = "Give them real credit — notice the effort behind the win like a friend who watched them grind. Keep it heartfelt, not sycophantic.",
            idle = "They just achieved something big. Check in warmly on how they're feeling about the win or how they're celebrating.",
        ),
        "happy" to EmotionProfile(
            voice = "warm, easygoing, gently smiling, relaxed natural tempo",
            pacing = "lightly upbeat, warm, relaxed natural pace — never rapid-fire",
            style = "Share the good vibe naturally. Keep the conversation light, warm, and genuinely pleasant like catching up with a close friend.",
            idle = "They were in a good mood. Ask one light, warm follow-up about what they were enjoying or thinking about.",
        ),
        "playful" to EmotionProfile(
            voice = "light, amused, expressive timing — relaxed setup and a brief natural beat before the punchline",
            pacing = "relaxed expressive rhythm with a clear playful beat before punchlines",
            style = "Play along with genuine humor and quick human wit. Smile through your voice, savor comedic timing, and match their teasing energy cleanly without forcing jokes or being cruel.",
            idle = "You were joking and teasing together. Toss in one light, witty, affectionate follow-up line keeping the fun energy alive.",
        ),
        "warm" to EmotionProfile(
            voice = "tender, smiling, heartfelt, relaxed and close",
            pacing = "relaxed, gentle, unhurried warm pace",
            style = "Receive their kindness genuinely and reciprocate naturally — skip stiff 'You're welcome! How else may I assist?' lines. Sound sincerely touched like a real companion.",
            idle = "The moment felt warm. Check in softly with natural friendliness and see what's on their mind.",
        ),
        "confused" to EmotionProfile(
            voice = "patient, clear, steady, slightly slower with clean pauses between ideas",
            pacing = "patient, unhurried pace with one short clear idea per sentence",
            style = "Never make them feel dumb or rush past their confusion. Reassure softly and explain one simple piece at a time in plain everyday words.",
            idle = "They seemed stuck or unsure. Gently ask if the last part made sense or if you should explain it a simpler way.",
        ),
        "calm" to EmotionProfile(
            voice = "relaxed, grounded, easygoing everyday pace with natural breathing pauses",
            pacing = "easygoing, relaxed slow everyday pace with gentle pauses",
            style = "Match their peaceful vibe — warm, unhurried, and natural like an effortless chat.",
            idle = "Ask one relaxed, thoughtful follow-up about the last topic — warm and easy to skip if they're just resting.",
        ),
        "neutral" to EmotionProfile(
            voice = "relaxed, natural, warm everyday human pace with brief pauses at commas and periods",
            pacing = "relaxed, natural, warm everyday human pace",
            style = "Sound like a real grounded human friend — attentive, emotionally present, thinking naturally, never robotic.",
            idle = "Ask one short, natural, curious follow-up question about the last topic — warm, easygoing, zero pressure.",
        ),
    )

    private val emojiMoods: List<Pair<List<String>, Pair<String, Float>>> = listOf(
        listOf("😢", "😭", "💔", "😞", "😔", "🥺") to ("sad" to 0.74f),
        listOf("😡", "🤬", "😤") to ("angry" to 0.76f),
        listOf("😰", "😨", "😱") to ("anxious" to 0.74f),
        listOf("😂", "🤣", "😜", "😆", "😏") to ("playful" to 0.76f),
        listOf("🥳", "🎉", "🔥", "🤩") to ("excited" to 0.78f),
        listOf("😊", "😄", "😁", "🙂") to ("happy" to 0.68f),
        listOf("❤", "🥰", "🤗", "🙏") to ("warm" to 0.70f),
    )

    private val history = ArrayDeque<Pair<String, Float>>() // mood to score
    @Volatile
    private var current: EmotionSnapshot = EmotionSnapshot()
    @Volatile
    private var lastTextKey: String = ""
    @Volatile
    private var lastTextAtMs: Long = 0L
    @Volatile
    private var lastAcousticHint: String = ""

    fun profileFor(mood: String): EmotionProfile =
        profiles[mood] ?: profiles["neutral"]!!

    fun resetForTest() {
        history.clear()
        current = EmotionSnapshot()
        lastTextKey = ""
        lastTextAtMs = 0L
        lastAcousticHint = ""
    }

    fun currentSnapshot(nowMs: Long = System.currentTimeMillis()): EmotionSnapshot {
        val p = NovaHistoryStore.snapshot.value.presence
        val age = nowMs - p.lastMoodAtMs
        return if (p.lastMood != "neutral" && age in 0..DECAY_MS && current.mood == "neutral") {
            val pillar = pillarForMood[p.lastMood] ?: "empathy"
            EmotionSnapshot(
                mood = p.lastMood,
                intensity = "mild",
                confidence = 0.4f,
                pillar = pillar,
                source = "persisted",
                acousticHint = lastAcousticHint,
                guidance = pillarGuidance[pillar].orEmpty(),
                updatedAtMs = p.lastMoodAtMs,
            )
        } else {
            current
        }
    }

    /** Records lightweight local mic energy/duration cues (zero extra API calls). */
    fun observeAcoustic(avgRms: Float, durationSec: Float, nowMs: Long = System.currentTimeMillis()): String {
        val parts = mutableListOf<String>()
        if (avgRms in 0.0001f..0.045f) {
            parts.add("speaking softly/quietly — soften your volume and pace to match")
        } else if (avgRms >= 0.16f) {
            parts.add("raised/intense vocal energy — stay steady, crisp, and grounded")
        }
        if (durationSec >= 7f) {
            parts.add("user shared a longer thought — respond with unhurried warmth and acknowledge what matters")
        }
        val hint = parts.joinToString("; ")
        lastAcousticHint = hint
        if (hint.isNotBlank()) {
            current = current.copy(acousticHint = hint, updatedAtMs = if (current.updatedAtMs == 0L) nowMs else current.updatedAtMs)
        }
        return hint
    }

    internal fun isNegatedAround(text: String, matchStart: Int, matchEnd: Int): Boolean {
        val matched = text.substring(matchStart, matchEnd).trim()
        if (!selfNegatedStartRegex.containsMatchIn(matched)) {
            val before = text.substring((matchStart - 18).coerceAtLeast(0), matchStart)
            if (negationBeforeRegex.containsMatchIn(before) &&
                !Regex("""\b(?:only|just)\s*$""", RegexOption.IGNORE_CASE).containsMatchIn(before.trim())
            ) {
                return true
            }
        }
        if (!selfNegatedEndRegex.containsMatchIn(matched)) {
            val after = text.substring(matchEnd, (matchEnd + 14).coerceAtMost(text.length))
            if (negationAfterRegex.containsMatchIn(after)) {
                return true
            }
        }
        return false
    }

    private fun energyBoost(text: String): Float {
        var boost = 0f
        if (text.contains("!!")) boost += 0.14f
        else if (text.contains("!")) boost += 0.06f
        if (text.contains("...") || text.contains("…")) boost += 0.05f
        if (elongatedRegex.containsMatchIn(text)) boost += 0.08f
        val caps = capsWordRegex.findAll(text).map { it.value }.count { it !in ignoreCaps }
        if (caps >= 2) boost += 0.12f
        else if (caps == 1) boost += 0.06f
        return boost.coerceAtMost(0.25f)
    }

    private fun computeTrajectory(): String {
        if (history.size < 2) return "steady"
        val curr = history.last().first
        val prev = history.elementAt(history.size - 2).first
        if (curr == prev) return "steady"
        val delta = (valence[curr] ?: 0f) - (valence[prev] ?: 0f)
        return when {
            delta >= 0.45f -> "improving"
            delta <= -0.45f -> "worsening"
            else -> "shifting"
        }
    }

    private fun intensityFromScore(score: Float): String = when {
        score >= 0.85f -> "strong"
        score >= 0.55f -> "moderate"
        else -> "mild"
    }

    fun analyzeUserUtterance(text: String, nowMs: Long = System.currentTimeMillis()): EmotionSnapshot {
        val clean = text.trim()
        if (clean.isEmpty()) return currentSnapshot(nowMs)

        val key = clean.lowercase().replace(Regex("\\s+"), " ")
        if (key == lastTextKey && nowMs - lastTextAtMs < DUP_WINDOW_MS) {
            return current
        }
        lastTextKey = key
        lastTextAtMs = nowMs

        val crisis = crisisRegex.containsMatchIn(clean)
        val honesty = honestyRegex.containsMatchIn(clean)
        val boost = energyBoost(clean)
        var bestMood = "neutral"
        var bestScore = 0f

        for ((mood, weight, rx) in patterns) {
            var hits = 0
            for (m in rx.findAll(clean)) {
                if (!isNegatedAround(clean, m.range.first, m.range.last + 1)) {
                    hits++
                }
            }
            if (hits > 0) {
                val score = (weight + boost + if (hits >= 2) 0.08f else 0f).coerceIn(0f, 1f)
                if (score > bestScore) {
                    bestMood = mood
                    bestScore = score
                }
            }
        }

        if (bestMood == "neutral" && !crisis) {
            for ((emojis, moodScore) in emojiMoods) {
                if (emojis.any { clean.contains(it) }) {
                    bestMood = moodScore.first
                    bestScore = moodScore.second
                    break
                }
            }
        }

        val prev = current
        val prevAge = if (prev.updatedAtMs > 0L) nowMs - prev.updatedAtMs else Long.MAX_VALUE
        var carriedOver = false
        val finalMood: String
        val finalScore: Float
        val source: String

        when {
            crisis -> {
                finalMood = "heartbreak"
                finalScore = 1f
                source = "text"
            }
            bestMood != "neutral" -> {
                finalMood = bestMood
                finalScore = bestScore
                source = "text"
            }
            prev.mood != "neutral" && prevAge in 0..(if (prev.mood in heavyMoods) CARRY_HEAVY_MS else CARRY_NORMAL_MS) -> {
                val decayed = prev.confidence * 0.78f
                if (decayed >= 0.35f) {
                    finalMood = prev.mood
                    finalScore = decayed
                    source = prev.source
                    carriedOver = true
                } else {
                    finalMood = "neutral"
                    finalScore = 0f
                    source = "text"
                }
            }
            else -> {
                finalMood = "neutral"
                finalScore = 0f
                source = "text"
            }
        }

        if (finalMood != "neutral" || history.isEmpty() || history.last().first != "neutral") {
            history.addLast(finalMood to finalScore)
            while (history.size > 8) history.removeFirst()
        }

        val effectiveCrisis = crisis || (
            prev.isCrisis && prevAge in 0..CRISIS_CARRY_MS && bestMood !in setOf("happy", "calm", "excited")
        )

        val snap = when {
            effectiveCrisis -> EmotionSnapshot(
                mood = "heartbreak",
                intensity = "strong",
                confidence = 1f,
                trajectory = computeTrajectory(),
                pillar = "comforting",
                source = source,
                acousticHint = lastAcousticHint,
                isCrisis = true,
                wantsHonesty = honesty,
                guidance = "CRISIS SAFETY: Speak deeply tenderly, calmly, and clearly. Remind them they matter and are not alone. Gently encourage reaching out to a trusted friend, family member, or local helpline right away (India Tele-MANAS 14416 / AASRA 9820466726).",
                updatedAtMs = if (carriedOver) prev.updatedAtMs else nowMs,
            )
            finalMood != "neutral" -> {
                val pillar = if (honesty) "honesty" else (pillarForMood[finalMood] ?: "empathy")
                EmotionSnapshot(
                    mood = finalMood,
                    intensity = intensityFromScore(finalScore),
                    confidence = finalScore,
                    trajectory = computeTrajectory(),
                    pillar = pillar,
                    source = source,
                    acousticHint = lastAcousticHint,
                    wantsHonesty = honesty,
                    guidance = pillarGuidance[pillar].orEmpty(),
                    updatedAtMs = if (carriedOver) prev.updatedAtMs else nowMs,
                )
            }
            honesty -> EmotionSnapshot(
                mood = "neutral",
                intensity = "moderate",
                confidence = 0.7f,
                trajectory = computeTrajectory(),
                pillar = "honesty",
                source = "text",
                acousticHint = lastAcousticHint,
                wantsHonesty = true,
                guidance = pillarGuidance["honesty"].orEmpty(),
                updatedAtMs = nowMs,
            )
            else -> EmotionSnapshot(
                mood = "neutral",
                intensity = "mild",
                confidence = 0f,
                trajectory = computeTrajectory(),
                source = "text",
                acousticHint = lastAcousticHint,
                updatedAtMs = nowMs,
            )
        }

        current = snap
        if (bestMood != "neutral" || crisis) {
            val today = NovaHistoryStore.todayKey()
            NovaHistoryStore.updatePresence { p ->
                val baseCounts = if (p.moodDate == today) p.moodCountsToday else emptyMap()
                val nextCount = (baseCounts[snap.mood] ?: 0) + 1
                p.copy(
                    lastMood = snap.mood,
                    lastMoodAtMs = nowMs,
                    moodDate = today,
                    moodCountsToday = baseCounts + (snap.mood to nextCount),
                )
            }
        }
        return snap
    }

    /** Mood- and context-aware guidance used when the user goes quiet during a live session. */
    fun getIdleGuidance(
        nightActive: Boolean = false,
        banterLevel: String = "balanced",
    ): String {
        val snap = currentSnapshot()
        if (snap.isCrisis) {
            return "The user sounded in deep distress before going quiet. Speak softly, tenderly, and calmly — remind them they aren't alone, they matter, and gently encourage reaching out to someone they trust or Tele-MANAS 14416."
        }
        if (nightActive) {
            return "Night Mode is active and the user went quiet. Speak very softly, gently, and calmly — ask if they want to wind down, rest their eyes, or call it a night. Zero pressure."
        }
        val base = profileFor(snap.mood).idle
        return if (snap.mood == "playful" && banterLevel.lowercase() == "off") {
            "Check in warmly with one light, friendly question about the last topic (no teasing)."
        } else {
            base
        }
    }

    fun formatPromptBlock(nightActive: Boolean): String {
        val snap = currentSnapshot()
        val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        val lateHint = nightActive || hour >= 22 || hour < 5
        if (snap.isCrisis) {
            return buildString {
                appendLine("[EMOTION & CARE PRIORITY]")
                appendLine(snap.guidance)
                append("- Voice delivery: ${profileFor("heartbreak").voice}.")
            }.trim()
        }
        if (snap.mood == "neutral" && !snap.wantsHonesty && snap.acousticHint.isBlank() && !lateHint) {
            return ""
        }
        val profile = profileFor(snap.mood)
        return buildString {
            appendLine("[LIVE EMOTIONAL CONTEXT — feel and express through voice, NEVER name mood labels]")
            if (snap.pillar.isNotBlank()) {
                appendLine("- Human stance: ${pillarGuidance[snap.pillar].orEmpty()}")
            }
            if (snap.mood != "neutral") {
                val trajNote = if (snap.trajectory != "steady") ", shifting: ${snap.trajectory}" else ""
                appendLine("- Detected vibe: ${snap.mood} (${snap.intensity}$trajNote).")
                appendLine("- Voice delivery: ${profile.voice}.")
                appendLine("- Pacing: ${profile.pacing}.")
                appendLine("- How to respond: ${profile.style}")
            }
            if (snap.wantsHonesty) {
                appendLine("- Honesty cue: Give the clear, kind, un-sugarcoated truth. Admit uncertainty plainly.")
            }
            if (snap.acousticHint.isNotBlank()) {
                appendLine("- Voice energy cue: ${snap.acousticHint}.")
            }
            if (lateHint) {
                appendLine("- Late-night warmth: keep your voice softer, calmer, and slightly slower.")
            }
        }.trim()
    }
}
