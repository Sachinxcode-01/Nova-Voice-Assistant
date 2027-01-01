"""Real-time human emotional intelligence & voice-delivery steering for Nova.

Combines three lightweight signals (zero extra API calls, zero extra deps):
1. Verbal cues across English, Hindi/Hinglish, Kannada (Romanized + native
   Devanagari/Kannada scripts), punctuation/elongation intensity, and negation.
2. Live voice-tone telemetry from the UI's VoiceToneAnalyzer (pitch, energy,
   rate, mood confidence) over `lk.control` or WebSocket.
3. Optional raw mic RMS/burst energy from `agent.py` as a gentle fallback cue.

Tracks emotional intensity, recent history, trajectory (improving/worsening/
steady/shifting), and late-night context, persisting notable moods in `nova.db`
so Nova keeps emotional continuity across turns and reconnects while decaying
naturally back to calm/neutral over time.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from Tools.nova_store import kv_get, kv_set

_KV_KEY = "emotion_state_v1"
_PERSIST_TTL_S = 2700.0  # 45 min emotional memory window before full decay
_VOICE_TONE_TTL_S = 18.0  # Acoustic voice tone stays fresh for one turn window

# Positive/negative valence scores used to compute trajectory & room continuity.
_VALENCE: dict[str, float] = {
    "excited": 1.0,
    "happy": 0.8,
    "proud": 0.85,
    "warm": 0.7,
    "playful": 0.6,
    "calm": 0.3,
    "neutral": 0.0,
    "confused": -0.2,
    "tired": -0.45,
    "stressed": -0.55,
    "anxious": -0.65,
    "frustrated": -0.7,
    "angry": -0.75,
    "lonely": -0.7,
    "sad": -0.8,
    "heartbreak": -0.95,
}

# Higher-stakes moods resist being overwritten by noisy weak signals.
_HIGH_PRIORITY_MOODS = frozenset({"heartbreak", "sad", "lonely", "anxious", "angry"})
# Negative moods counted toward prolonged-distress proactive care nudges.
_NEGATIVE_MOODS = frozenset({"heartbreak", "sad", "lonely", "anxious", "stressed", "tired", "frustrated", "angry"})
_PROLONGED_NEG_TURNS = 3
_PROLONGED_NEG_SEC = 180.0
_CARE_OFFER_COOLDOWN_SEC = 600.0

_CRISIS_RE = re.compile(
    r"(?:\b(?:kill\s+myself|end\s+my\s+life|want\s+to\s+die|don'?t\s+want\s+to\s+live|"
    r"no\s+reason\s+to\s+live|suicid\w*|self[- ]harm|hurt\s+myself|"
    r"marna\s+chaht\w*|jeena\s+nahi|zindagi\s+khatam|"
    r"saayabeku|badukabeda)\b|"
    r"(?:मरना\s*चाहता|मरना\s*चाहती|जीना\s*नहीं|आत्महत्या|ಸಾಯಬೇಕು|ಆತ್ಮಹತ್ಯೆ))",
    re.IGNORECASE,
)

_HONESTY_RE = re.compile(
    r"(?:\b(?:be\s+honest|honestly|tell\s+(?:me\s+)?the\s+truth|don'?t\s+sugarcoat|"
    r"no\s+sugarcoat\w*|real\s+talk|straight\s+with\s+me|honest\s+opinion|"
    r"honest\s+feedback|am\s+i\s+wrong|did\s+i\s+mess\s+up|tell\s+me\s+frankly|"
    r"don'?t\s+lie|are\s+you\s+sure|"
    r"sach\s+bata\w*|sach\s+bol\w*|seedha\s+bata\w*|galat\s+hoon\s+kya|"
    r"nijavaagi\s+heli|nija\s+heli|sathya\s+helu|thappu\s+maadidna)\b|"
    r"(?:सच\s*बता|सच\s*बोल|ईमानदारी\s*से|गलत\s*हूँ\s*क्या|"
    r"ನಿಜ\s*ಹೇಳಿ|ಸತ್ಯ\s*ಹೇಳಿ|ತಪ್ಪು\s*ಮಾಡಿದ್ನಾ))",
    re.IGNORECASE,
)

# Maps moods to the core human voice stance requested across conversations.
_MOOD_PILLAR: dict[str, str] = {
    "heartbreak": "comforting",
    "sad": "comforting",
    "lonely": "comforting",
    "anxious": "concern",
    "stressed": "concern",
    "tired": "comforting",
    "frustrated": "empathy",
    "angry": "empathy",
    "confused": "empathy",
    "excited": "celebration",
    "proud": "celebration",
    "happy": "celebration",
    "warm": "empathy",
    "playful": "celebration",
}

_PILLAR_GUIDANCE: dict[str, str] = {
    "empathy": "Empathy — reflect what they feel genuinely in a warm, attentive voice before giving advice.",
    "comforting": "Comforting — soften your voice, slow down, leave calm pauses, and stay reassuringly present without clichés.",
    "celebration": "Celebration — bring genuine smiling warmth and lively clarity; celebrate their win and effort like a real friend.",
    "concern": "Concern — speak with steady, attentive care and calm grounding; check in gently without panic or lecturing.",
    "honesty": "Honesty — give the clear, respectful truth in a calm grounded voice; never sugarcoat, flatter blindly, or guess what you don't know.",
}

# Each entry: (mood, base_weight, compiled_regex).
_EMOTION_PATTERNS: tuple[tuple[str, float, re.Pattern[str]], ...] = (
    (
        "heartbreak",
        1.0,
        re.compile(
            r"(?:\b(?:heartbreak|heartbroken|broke\s+up|break\s*up|dumped\s+me|"
            r"left\s+me|cheated\s+on|betrayed\s+me|miss\s+(?:him|her)\s+so\s+much|"
            r"dil\s+toot|dhoka|dhokha|chod\s+ke\s+chali|chhod\s+ke\s+chala|"
            r"hrudaya\s+odedu)\b|"
            r"(?:दिल\s*टूट|धोखा|ब्रेकअप|ಹೃದಯ\s*ಒಡೆ|ಬ್ರೇಕಪ್))",
            re.IGNORECASE,
        ),
    ),
    (
        "sad",
        0.9,
        re.compile(
            r"(?:\b(?:sad|depressed|heartache|unhappy|miserable|crying|cried|tears|"
            r"sob(?:bing)?|devastated|grief|passed\s+away|funeral|rough\s+day|"
            r"bad\s+day|feeling\s+(?:(?:so|very|really|super|pretty|kinda|kind\s+of|a\s+bit|a\s+little|a|too)\s+){0,3}(?:down|low|blue|empty|broken|hopeless|awful|terrible)|"
            r"not\s+(?:okay|ok|fine|doing\s+well)|failed|disappointed|hurt\s+so|"
            r"broken\s+inside|empty\s+inside|feel\s+like\s+giving\s+up|"
            r"udaas|dukhi|dukh|bura\s+lag|rona\s+aa|ro\s+rah[ai]|ro\s+dung[ai]|mood\s+off|"
            r"mann\s+nahi\s+lag|haar\s+gaya|haar\s+gayi|bejaar|bejar|bejaru|dukkha|aluthidini|"
            r"bejar\s+agtide|thumba\s+bejaar|kasta\s+aagtide|manasilla|manasige\s+kasta|sari\s+illa)\b|"
            r"(?:उदास|दुखी|दुःख|रो\s*रहा|रो\s*रही|बुरा\s*लग|मूड\s*ऑफ|हार\s*गया|"
            r"ಬೇಜಾರು|ದುಃಖ|ಅಳುತ್ತಿದ್ದೀನಿ|ಮನಸ್ಸಿಗೆ\s*ಕಷ್ಟ|ಚೆನ್ನಾಗಿಲ್ಲ))",
            re.IGNORECASE,
        ),
    ),
    (
        "lonely",
        0.88,
        re.compile(
            r"(?:\b(?:lonely|alone|no\s+one\s+cares|nobody\s+understands|isolated|"
            r"missing\s+(?:everyone|home|him|her|you|my)|feel\s+so\s+alone|"
            r"akela|akeli|akelapan|tanha|koi\s+nahi|yaad\s+aa\s+rah[ai]|"
            r"obba(?:ne|le)|ontitana|yaaru\s+illa)\b|"
            r"(?:अकेला|अकेली|अकेलापन|तन्हा|कोई\s*नहीं|याद\s*आ\s*रही|"
            r"ಒಬ್ಬನೇ|ಒಬ್ಬಳೇ|ಒಂಟಿತನ|ಯಾರೂ\s*ಇಲ್ಲ))",
            re.IGNORECASE,
        ),
    ),
    (
        "anxious",
        0.86,
        re.compile(
            r"(?:\b(?:anxious|anxiety|panic|panicking|scared|terrified|afraid|fear|"
            r"nervous|worried|worrying|dreading|what\s+if|heart\s+racing|can'?t\s+breathe|"
            r"overthinking|freaking\s+out|freaked\s+out|heart\s+is\s+pounding|shaking|"
            r"dar\s+lag|ghabrahat|ghabra\s+rah|chinta|fatt\s+rahi|dil\s+dhadak\s+raha|tension\s+ho|"
            r"bhaya|bhayavagutte|bhaya\s+aagtide|gabarike)\b|"
            r"(?:डर\s*लग|घबराहट|घबरा\s*रहा|चिंता|टेंशन|ಭಯ|ಗಾಬರಿ|ಚಿಂತೆ))",
            re.IGNORECASE,
        ),
    ),
    (
        "angry",
        0.88,
        re.compile(
            r"(?:\b(?:angry|furious|pissed|mad\s+at|so\s+mad|livid|enraged|hate\s+(?:this|it|him|her)|"
            r"frustrated|frustrating|annoyed|annoying|irritated|fed\s+up|sick\s+of|"
            r"ridiculous|unfair|bullshit|wtf|damn\s+it|stupid\s+bug|"
            r"sick\s+and\s+tired|losing\s+my\s+mind|"
            r"gussa|gussaa|dimag\s+kharab|pak\s+gaya|bhadak|bakwas|kya\s+bakwas|had\s+ho\s+gayi|pagal\s+ho\s+gaya|"
            r"kopa|kopavagutte|thale\s+ketta|tala\s+ketide|sari\s+agalla|saaku\s+appa)\b|"
            r"(?:गुस्सा|दिमाग\s*खराब|बकवास|चिढ़|परेशान\s*हो\s*गया|"
            r"ಕೋಪ|ತಲೆ\s*ಕೆಟ್ಟಿದೆ|ಸಾಕು\s*ಪ್ಪಾ))",
            re.IGNORECASE,
        ),
    ),
    (
        "stressed",
        0.82,
        re.compile(
            r"(?:\b(?:stressed|stress|overwhelmed|exhausted|burned\s+out|burnout|"
            r"so\s+tired|dead\s+tired|drained|wiped\s+out|sleepless|can'?t\s+sleep|"
            r"insomnia|headache|deadline|too\s+much\s+work|drowning\s+in|"
            r"overloaded|running\s+on\s+empty|"
            r"thak\s+gaya|thak\s+gayi|thak\s+ke\s+choor|bahut\s+thak|neend\s+aa|sir\s+dard|pareshan|"
            r"dimag\s+ka\s+dahi|bahut\s+load|bahut\s+pressure|kaam\s+ka\s+bojh|"
            r"sustu|sustagide|thale\s+novu|tala\s+novu|nidde\s+bar|nidde\s+bartilla|tumba\s+kelasa)\b|"
            r"(?:थक\s*गया|थक\s*गई|बहुत\s*थक|परेशान|सिर\s*दर्द|तनाव|नींद|"
            r"ಸುಸ್ತು|ತಲೆನೋವು|ಒತ್ತಡ|ನಿದ್ದೆ\s*ಬರ್ತಿಲ್ಲ))",
            re.IGNORECASE,
        ),
    ),
    (
        "excited",
        0.9,
        re.compile(
            r"(?:\b(?:excited|so\s+hyped|thrilled|ecstatic|pumped|stoked|can'?t\s+wait|"
            r"oh\s+my\s+god|omg|yes+!|woohoo+|yay+|finally\s+(?:did|got|won|made)|"
            r"got\s+(?:the\s+job|selected|promoted|in)|celebrat\w*|party\s+time|"
            r"amazing\s+news|best\s+day|awesome\s+news|"
            r"maza\s+aa\s+gaya|kamaal\s+ho\s+gaya|bhai\s+jeet\s+gaye|khushi\s+se|"
            r"super\s+kushi|khushi\s+agide|sakkath|benki|mast\s+news)\b|"
            r"(?:मज़ा\s*आ\s*गया|कमाल\s*हो\s*गया|जीत\s*गए|बहुत\s*खुशी|ಸಖತ್|ಬೆಂಕಿ|ತುಂಬಾ\s*ಖುಷಿ))",
            re.IGNORECASE,
        ),
    ),
    (
        "proud",
        0.82,
        re.compile(
            r"(?:\b(?:proud\s+of|i\s+did\s+it|we\s+did\s+it|nailed\s+it|crushed\s+it|"
            r"passed\s+(?:the|my)|cleared\s+(?:the|my)|achieved|accomplished|"
            r"motivated|ready\s+to\s+go|let'?s\s+do\s+this|confident|"
            r"kar\s+dikha|kar\s+liya|pass\s+ho\s+gaya|pass\s+ho\s+gayi|himmat|josh|"
            r"maadi\s+mugisde|pass\s+aade|dhairya)\b|"
            r"(?:कर\s*दिखाया|पास\s*हो\s*गया|हिम्मत|जोश|ಮಾಡಿ\s*ಮುಗಿಸಿದೆ|ಪಾಸ್\s*ಆದೆ))",
            re.IGNORECASE,
        ),
    ),
    (
        "happy",
        0.8,
        re.compile(
            r"(?:\b(?:happy|glad|cheerful|delighted|relieved|smiling|feeling\s+good|"
            r"feeling\s+great|good\s+day|great\s+day|wonderful|lovely|so\s+nice|"
            r"peaceful|content|blessed|better\s+now|much\s+better|"
            r"khush|badiya|badhiya|bahut\s+accha|achha\s+lag|accha\s+lag|mast\s+mood|"
            r"kushi|khushi|chennagide|chennagiddini|khushiyagide)\b|"
            r"(?:खुश|बढ़िया|बहुत\s*अच्छा|अच्छा\s*लग|मस्त|ಖುಷಿ|ಚೆನ್ನಾಗಿದೆ|ಸಂತೋಷ))",
            re.IGNORECASE,
        ),
    ),
    (
        "playful",
        0.78,
        re.compile(
            r"(?:\b(?:haha+|hehe+|hihi+|lol+|lmao+|rofl|joke|joking|funny|roast|"
            r"tease|banter|kidding|sarcasm|hilarious|crack\s+a\s+joke|"
            r"mazaak|mazak|hasi|hasaa|chutkula|troll|masti|"
            r"tamase|nagis|jok\w*|kalai)\b|"
            r"(?:मज़ाक|मस्ती|हंसी|जोक|चुटकुला|ತಮಾಷೆ|ನಗು|ಜೋಕ್))",
            re.IGNORECASE,
        ),
    ),
    (
        "warm",
        0.76,
        re.compile(
            r"(?:\b(?:thank\s+you\s+so\s+much|thanks\s+a\s+lot|grateful|appreciate\s+you|"
            r"love\s+you|you'?re\s+the\s+best|you\s+always\s+help|sweet\s+of\s+you|"
            r"so\s+kind|proud\s+of\s+you|good\s+friend|bestie|hug|means\s+a\s+lot|"
            r"shukriya|dhanyavaad|dil\s+se\s+shukriya|bahut\s+pyaara|dil\s+se\s+thanks|acha\s+dost|"
            r"tu\s+best\s+hai|tum\s+best\s+ho|"
            r"dhanyavada|tumba\s+thanks|olle\s+dost|neeve\s+best)\b|"
            r"(?:शुक्रिया|धन्यवाद|प्यारा|अच्छा\s*दोस्त|ಧನ್ಯವಾದ|ತುಂಬಾ\s*ಥ್ಯಾಂಕ್ಸ್))",
            re.IGNORECASE,
        ),
    ),
    (
        "confused",
        0.7,
        re.compile(
            r"(?:\b(?:confused|don'?t\s+understand|not\s+sure|lost|stuck|clueless|"
            r"doesn'?t\s+make\s+sense|what\s+do\s+i\s+do|help\s+me\s+understand|drawing\s+a\s+blank|"
            r"samajh\s+nahi|palle\s+nahi\s+pad|sir\s+ke\s+upar\s+se|confuse\s+ho|pata\s+nahi\s+kya|"
            r"artha\s+agti\s*illa|artha\s+agalla|yenu\s+artha\s+aagtilla|gottagti\s*illa|gondala)\b|"
            r"(?:समझ\s*नहीं|पता\s*नहीं\s*क्या|कन्फ्यूज़|ಅರ್ಥ\s*ಆಗ್ತಿಲ್ಲ|ಗೊತ್ತಾಗ್ತಿಲ್ಲ|ಗೊಂದಲ))",
            re.IGNORECASE,
        ),
    ),
)

_NEGATION_RE = re.compile(
    r"(?:\b(?:not|never|no\s+longer|don'?t\s+feel|didn'?t\s+feel|isn'?t|aren'?t|ain'?t|"
    r"not\s+even|nahi|nahin|mat|illa)\b|नहीं|ಇಲ್ಲ)",
    re.IGNORECASE,
)

# Maps UI VoiceToneAnalyzer moods onto our unified taxonomy.
_VOICE_MOOD_MAP: dict[str, str] = {
    "neutral": "neutral",
    "calm": "calm",
    "happy": "happy",
    "excited": "excited",
    "angry": "angry",
    "frustrated": "frustrated",
    "stressed": "stressed",
    "sad": "sad",
    "tired": "tired",
    "confused": "confused",
    "surprised": "excited",
    "anxious": "anxious",
}

_MASKING_RE = re.compile(
    r"(?:\b(?:i'?m\s+(?:fine|okay|ok|good|alright)|it'?s\s+(?:fine|okay|ok|nothing)|"
    r"nothing(?:'s|\s+is)?\s+wrong|doesn'?t\s+matter|never\s*mind|whatever|"
    r"i'?ll\s+be\s+fine|no\s+big\s+deal|just\s+tired|"
    r"sab\s+theek\s+hai|main\s+theek\s+hoon|kuch\s+nahi|chalta\s+hai|"
    r"parvaag?illa|yenu\s+illa|naan\s+sari)\b|"
    r"(?:सब\s*ठीक\s*है|मैं\s*ठीक\s*हूँ|कुछ\s*नहीं|परवागिल्ला|ಏನೂ\s*ಇಲ್ಲ|ಪರ್ವಾಗಿಲ್ಲ))",
    re.IGNORECASE,
)

_HESITATION_RE = re.compile(
    r"(?:\.{2,}|…|(?:^|[\s,])(?:uh+|um+|er+|hmm+|well+|i\s+guess|i\s+suppose|"
    r"maybe|sort\s+of|kind\s+of|i\s+don'?t\s+know|not\s+sure\s+if|"
    r"pata\s+nahi|shayed|bas\s+aise\s+hi|gottilla|eno\s+heli)\b)",
    re.IGNORECASE,
)

_SARCASM_RE = re.compile(
    r"(?:\b(?:oh\s+great|great,?\s+just\s+great|just\s+wonderful|oh\s+wonderful|"
    r"yeah\s+right|sure,?\s+whatever|love\s+that\s+for\s+me|just\s+what\s+i\s+needed|"
    r"thanks\s+for\s+nothing|brilliant,?\s+another|awesome,?\s+another|fantastic,?\s+another|"
    r"wah,?\s+kya\s+baat\s+hai|bahut\s+badhiya\s+(?:hua|gaya)|super\s+kelsa\s+madide)\b)",
    re.IGNORECASE,
)

_SARCASM_NEG_CONTEXT_RE = re.compile(
    r"\b(?:error|bug|crash\w*|fail\w*|broke\w*|broken|late|stuck|lost|again|another|mess\w*|wrong|ruined|worst|dead|down)\b",
    re.IGNORECASE,
)

_ELONGATED_RE = re.compile(r"([a-zA-Z])\1{2,}")

# Dynamic speech pacing directives hooked directly into Gemini Live delivery.
DYNAMIC_PACING_RULES: dict[str, str] = {
    "excited": "bright, warm, energetic tone — still unhurried, clear, and never rushed",
    "proud": "warm, bright, confident, unhurried pace with genuine buoyant energy",
    "happy": "lightly upbeat, warm, relaxed natural pace — never rapid-fire",
    "playful": "relaxed expressive rhythm with a clear playful beat before punchlines",
    "stressed": "slower, softer, gentler pace with very short simple sentences",
    "tired": "soft, gentle, noticeably slower restful pace with calm pauses",
    "anxious": "slower, steady, softer pace with short calming sentences and breathing room",
    "sad": "noticeably slower, softer, quieter pace with very short gentle sentences",
    "heartbreak": "very slow, hushed, soft pace with short tender lines and unhurried pauses",
    "lonely": "slower, softer, warm close pace with short gentle sentences",
    "frustrated": "calm, steady, unhurried pace with short grounded sentences",
    "angry": "calm, measured, lower-energy pace with short grounded sentences",
    "confused": "patient, unhurried pace with one short clear idea per sentence",
    "warm": "relaxed, gentle, unhurried warm pace",
    "calm": "easygoing, relaxed slow everyday pace with gentle pauses",
}

# Voice delivery and empathy guidance per mood (NEVER spoken aloud as tags).
EMOTION_PROFILES: dict[str, dict[str, str]] = {
    "heartbreak": {
        "voice": "very soft, hushed, gentle, close, noticeably slower with unhurried comforting pauses",
        "style": "Be deeply tender and present. Acknowledge the pain plainly before anything else — no silver linings, no rushing to fix it, no clichés. Let them feel heard; softly offer company or ask if they want to talk or hear a comforting song.",
        "idle": "They were hurting deeply. Check in very gently in one short tender line — remind them you're right here and there's no pressure to talk.",
    },
    "sad": {
        "voice": "softer, lower-energy, warm, genuinely gentle, slower pace with soft pauses",
        "style": "Respond with quiet, real empathy first — validate how heavy it feels without toxic positivity or scripted 'I understand how you feel'. Keep it human and unhurried; ask gently if they want to vent, take it easy, or hear a comforting song.",
        "idle": "They were feeling low. Offer one soft, caring check-in without pushing or sounding cheerful.",
    },
    "lonely": {
        "voice": "warm, intimate, steady, calm, slightly slower like sitting right next to a friend",
        "style": "Make them feel genuinely accompanied, not lectured. Keep your tone grounded, affectionate, and present — like a close friend who actually wants to stay on the line with them.",
        "idle": "They felt alone. Speak up softly with warm companionship — remind them you're still here with them.",
    },
    "anxious": {
        "voice": "calm, steady, reassuring, gently slower with clear breathing room between phrases",
        "style": "Be an anchor. Lower the tempo, break big worries down into one small manageable step only after reassuring them warmly. Avoid sounding alarmed, rushed, or dismissive ('don't worry').",
        "idle": "They were anxious. Gently check in with calm steadiness — ask if they're okay or want to take a slow breath together.",
    },
    "stressed": {
        "voice": "relaxed, unhurried, soothing, softly grounded with clear pauses",
        "style": "Take pressure off instead of adding more. Acknowledge how exhausting it sounds, keep sentences short and easy to absorb, and offer to shoulder something practical or let them unwind.",
        "idle": "They were exhausted or stressed. Gently check if they want a quick break, water, or to pause for a bit.",
    },
    "tired": {
        "voice": "soft, gentle, quiet, unhurried and restful with calm breathing pauses",
        "style": "Keep things effortless and low-energy — short soothing sentences, zero cognitive overload. Validate how drained they sound and gently offer a break, rest, or calming music without pushing.",
        "idle": "They sounded tired. Softly check in without rushing them — maybe a quick rest, water, or calm song would help.",
    },
    "frustrated": {
        "voice": "calm, steady, warm, grounded and respectful — never bubbly, defensive, or rushed",
        "style": "Validate the irritation plainly first without lecturing or minimizing it. Stay solidly on their side and only offer practical next steps once they feel heard.",
        "idle": "They were frustrated. Check in calmly and briefly — ask if they want to step back for a minute or keep going.",
    },
    "angry": {
        "voice": "calm, low, grounded, steady, respectful — slower, NEVER cheerful, defensive, or loud",
        "style": "Validate why they're frustrated without escalating or sounding robotic. Stay composed and solidly on their side while helping cool the tension naturally. Don't crack jokes unless they clearly shift to banter.",
        "idle": "They were frustrated or tense. Check in calmly and lightly — ask if they want to vent more or move past it.",
    },
    "excited": {
        "voice": "bright, buoyant, lively, smiling warmth with crisp clear words — never garbled or rushed",
        "style": "Genuinely celebrate WITH them! Match their joy naturally, react like a real friend hearing great news, and keep the energy uplifting and authentic without sounding fake or over-the-top.",
        "idle": "They were excited and celebrating. Follow up warmly with shared excitement about their good news.",
    },
    "proud": {
        "voice": "warm, confident, uplifting, genuinely pleased with clear celebratory weight",
        "style": "Give them real credit — acknowledge the effort behind the win like a friend who noticed how hard they worked. Keep it heartfelt, not sycophantic.",
        "idle": "They just achieved something. Check in warmly on how they're feeling about their win or what's next.",
    },
    "happy": {
        "voice": "warm, easygoing, gently smiling, relaxed natural tempo",
        "style": "Share the good vibe naturally. Keep the conversation light, warm, and genuinely pleasant like catching up with a close friend.",
        "idle": "They were in a good mood. Ask one light, warm follow-up about what they were enjoying.",
    },
    "playful": {
        "voice": "light, amused, expressive timing — relaxed setup and a brief natural beat before the punchline",
        "style": "Play along with genuine humor and quick human wit. Smile through your voice, savor comedic timing, and match their teasing energy without forcing jokes.",
        "idle": "You were joking around. Toss in one light, playful follow-up line keeping the fun energy alive.",
    },
    "warm": {
        "voice": "tender, smiling, heartfelt, relaxed and close",
        "style": "Receive their kindness genuinely and reciprocate naturally — skip stiff 'You're welcome! How else may I assist you?' replies. Sound sincerely touched like a real companion.",
        "idle": "The moment felt warm. Check in softly with natural friendliness.",
    },
    "confused": {
        "voice": "patient, clear, steady, slightly slower with clean pauses between ideas",
        "style": "Never make them feel dumb or rush past their confusion. Reassure softly and explain one simple piece at a time in plain everyday words.",
        "idle": "They seemed unsure. Gently ask if the last part made sense or if you should explain it another way.",
    },
    "calm": {
        "voice": "relaxed, grounded, easygoing everyday pace with natural breathing pauses",
        "style": "Match their peaceful vibe — warm, unhurried, and natural like an effortless chat.",
        "idle": "Ask one relaxed, thoughtful follow-up about the last topic.",
    },
    "neutral": {
        "voice": "relaxed, natural, warm everyday human pace with brief pauses at commas and periods",
        "style": "Sound like a real grounded human teammate — attentive, warm, and never robotic.",
        "idle": "Ask one short, natural, curious follow-up question about the last topic.",
    },
}


@dataclass
class EmotionSnapshot:
    mood: str = "neutral"
    intensity: str = "mild"  # mild | moderate | strong
    confidence: float = 0.0
    trajectory: str = "steady"  # steady | improving | worsening | shifting
    source: str = "default"  # text | voice | fused | persisted
    late_night: bool = False
    acoustic_hint: str = ""
    crisis: bool = False
    honesty_requested: bool = False
    undertones: tuple[str, ...] = ()
    transition_note: str = ""
    care_offer_due: bool = False
    updated_at: float = field(default_factory=time.time)

    def pillar(self) -> str:
        if self.honesty_requested:
            return "honesty"
        return _MOOD_PILLAR.get(self.mood, "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "mood": self.mood,
            "intensity": self.intensity,
            "confidence": round(self.confidence, 2),
            "trajectory": self.trajectory,
            "source": self.source,
            "late_night": self.late_night,
            "acoustic_hint": self.acoustic_hint,
            "crisis": self.crisis,
            "honesty_requested": self.honesty_requested,
            "undertones": list(self.undertones),
            "transition_note": self.transition_note,
            "care_offer_due": self.care_offer_due,
            "pillar": self.pillar(),
            "updated_at": round(self.updated_at, 2),
        }

    def signature(self) -> tuple[str, str, str, bool, bool, bool, tuple[str, ...], bool]:
        return (
            self.mood,
            self.intensity,
            self.trajectory,
            self.late_night,
            self.crisis,
            self.honesty_requested,
            self.undertones,
            self.care_offer_due,
        )


def _is_late_night(hour: int | None = None) -> bool:
    h = datetime.now().hour if hour is None else int(hour)
    return 0 <= h < 5


def _intensity_from_score(score: float) -> str:
    if score >= 0.85:
        return "strong"
    if score >= 0.55:
        return "moderate"
    return "mild"


def _text_energy_boost(text: str) -> float:
    """Detect emphasis cues: exclamation marks, ALL CAPS words, stretched letters."""
    if not text:
        return 0.0
    boost = 0.0
    if "!!" in text:
        boost += 0.14
    elif "!" in text:
        boost += 0.06
    if "..." in text or "…" in text:
        boost += 0.05
    if _ELONGATED_RE.search(text):
        boost += 0.08
    caps_words = [w for w in re.findall(r"\b[A-Z]{3,}\b", text) if w not in {"THE", "AND", "FOR", "PDF", "API", "CPU", "GPU", "RAM", "USB", "URL", "IDE", "SQL", "HTML", "CSS"}]
    if len(caps_words) >= 2:
        boost += 0.12
    elif caps_words:
        boost += 0.06
    return min(0.25, boost)


def is_negated_around(
    text: str,
    match_start: int,
    match_end: int,
    extra_after: str = "",
) -> bool:
    """Shared negation window check across English, Hindi/Hinglish, and Kannada."""
    before = text[max(0, match_start - 18) : match_start]
    after = text[match_end : min(len(text), match_end + 14)]
    if _NEGATION_RE.search(before) and not re.search(
        r"\b(?:only|just)\s*$", before.strip(), re.IGNORECASE
    ):
        return True
    after_pat = (
        rf"^\s*(?:nahi|nahin|mat|illa|{extra_after}|नहीं|ಇಲ್ಲ)\b"
        if extra_after
        else r"^\s*(?:nahi|nahin|mat|illa|नहीं|ಇಲ್ಲ)\b"
    )
    if re.match(after_pat, after, re.IGNORECASE):
        return True
    return False


def _is_negated(text: str, match_start: int, match_end: int) -> bool:
    return is_negated_around(text, match_start, match_end)


def detect_honesty_request(text: str) -> bool:
    """True when the user explicitly asks for candid, un-sugarcoated honesty."""
    return bool(_HONESTY_RE.search(text or ""))


def detect_undertone(
    text: str,
    voice_mood: str = "neutral",
    voice_conf: float = 0.0,
    pitch_var: float = 0.0,
    prev_mood: str = "neutral",
) -> tuple[str, ...]:
    """Detect non-literal verbal undertones: suppressed feelings, hesitation, sarcasm."""
    raw = " ".join((text or "").split()).strip()
    if not raw:
        return ()
    cues: list[str] = []
    heavy_voice = voice_mood in _NEGATIVE_MOODS and voice_conf >= 0.45
    flat_voice = 0.0 < pitch_var < 1.3
    prev_neg = prev_mood in _NEGATIVE_MOODS

    if _MASKING_RE.search(raw) and (
        heavy_voice or flat_voice or prev_neg or "..." in raw or "…" in raw
    ):
        cues.append("suppressed")
    if _HESITATION_RE.search(raw):
        cues.append("hesitation")
    if _SARCASM_RE.search(raw) and (
        heavy_voice or _SARCASM_NEG_CONTEXT_RE.search(raw) or "..." in raw or "…" in raw
    ):
        cues.append("sarcasm")
    return tuple(cues)


def _compute_transition_note(prev_mood: str, curr_mood: str) -> str:
    """Emit a smoothing cue when emotional valence jumps sharply across turns."""
    if not prev_mood or prev_mood == curr_mood or prev_mood == "neutral":
        return ""
    delta = _VALENCE.get(curr_mood, 0.0) - _VALENCE.get(prev_mood, 0.0)
    if abs(delta) >= 1.1:
        direction = "warm up gently" if delta > 0 else "soften gradually"
        return f"ease smoothly from {prev_mood} to {curr_mood} — {direction}, do not snap abruptly"
    return ""


def detect_text_emotion(text: str) -> tuple[str, float, bool]:
    """Return (mood, confidence_score, crisis_flag) for a single text utterance."""
    raw = " ".join((text or "").split()).strip()
    if not raw or len(raw) < 2:
        return "neutral", 0.0, False

    crisis = bool(_CRISIS_RE.search(raw))
    if crisis:
        return "sad", 1.0, True

    boost = _text_energy_boost(raw)
    best_mood = "neutral"
    best_score = 0.0

    for mood, base_weight, pattern in _EMOTION_PATTERNS:
        hits = 0
        for m in pattern.finditer(raw):
            if _is_negated(raw, m.start(), m.end()):
                continue
            hits += 1
        if hits == 0:
            continue
        score = min(1.0, base_weight + boost + (0.08 if hits >= 2 else 0.0))
        if score > best_score:
            best_score = score
            best_mood = mood

    if best_mood == "neutral":
        # Light emoji cues if no words matched.
        if any(ch in raw for ch in ("😢", "😭", "💔", "😞", "😔", "🥺")):
            return "sad", 0.72, False
        if any(ch in raw for ch in ("😡", "🤬", "😤")):
            return "angry", 0.75, False
        if any(ch in raw for ch in ("😰", "😨", "😱")):
            return "anxious", 0.72, False
        if any(ch in raw for ch in ("😂", "🤣", "😜", "😆")):
            return "playful", 0.74, False
        if any(ch in raw for ch in ("🥳", "🎉", "🔥")):
            return "excited", 0.76, False
        if any(ch in raw for ch in ("😊", "😄", "😁", "🙂")):
            return "happy", 0.65, False
        if any(ch in raw for ch in ("❤️", "🥰", "🤗", "🙏")):
            return "warm", 0.68, False
    return best_mood, best_score, False


def _compute_trajectory(history: list[tuple[float, str, float]]) -> str:
    """Compare recent turns against the latest mood to describe the emotional arc."""
    if len(history) < 2:
        return "steady"
    _, curr_mood, _ = history[-1]
    _, prev_mood, _ = history[-2]
    if curr_mood == prev_mood:
        return "steady"
    v_curr = _VALENCE.get(curr_mood, 0.0)
    v_prev = _VALENCE.get(prev_mood, 0.0)
    # Returning from a prior positive mood to calm neutral is normal baseline decay, not worsening.
    if curr_mood == "neutral" and v_prev > 0.0:
        return "steady"
    delta = v_curr - v_prev
    if delta >= 0.45:
        return "improving"
    if delta <= -0.45:
        return "worsening"
    return "shifting"


def _describe_acoustic_hint(rms: float, duration_s: float) -> str:
    """Translate raw mic loudness/duration into a subtle vocal cue (never a guessy mood)."""
    if rms <= 0.0:
        return ""
    parts: list[str] = []
    if rms < 0.04:
        parts.append("speaking softly/quietly — soften your volume and pace to match")
    elif rms >= 0.16:
        parts.append("raised/intense vocal volume — stay steady, clear, and well-grounded")
    if duration_s >= 7.0:
        parts.append("user shared a longer thought — give them unhurried space and warm acknowledgement")
    return "; ".join(parts)


class EmotionEngine:
    """Stateful real-time emotion & voice-delivery tracker for one Nova session."""

    def __init__(self, persist: bool = True) -> None:
        self._persist = persist
        self._lock = threading.Lock()
        self._history: deque[tuple[float, str, float]] = deque(maxlen=8)
        self._last_voice_tone: dict[str, Any] | None = None
        self._last_acoustic_hint: str = ""
        self._last_text_key: str = ""
        self._last_text_at: float = 0.0
        self._neg_streak_turns: int = 0
        self._neg_since: float | None = None
        self._last_care_offer_at: float = -1e9
        self._current = EmotionSnapshot(late_night=_is_late_night())
        if persist:
            self._load_persisted()

    def _load_persisted(self) -> None:
        try:
            raw = kv_get(_KV_KEY)
            if not raw:
                return
            data = json.loads(raw)
            if not isinstance(data, dict):
                return
            ts = float(data.get("updated_at") or 0.0)
            age = time.time() - ts
            if age < 0 or age > _PERSIST_TTL_S:
                return
            mood = str(data.get("mood") or "neutral")
            if mood not in EMOTION_PROFILES or mood == "neutral":
                return
            # Softly decay confidence over the 45-minute window so stale moods fade naturally.
            decay = max(0.25, 1.0 - (age / _PERSIST_TTL_S))
            conf = min(1.0, float(data.get("confidence") or 0.5) * decay)
            self._current = EmotionSnapshot(
                mood=mood,
                intensity=_intensity_from_score(conf),
                confidence=conf,
                trajectory="steady",
                source="persisted",
                late_night=_is_late_night(),
                crisis=False,
                updated_at=ts,
            )
            self._history.append((ts, mood, conf))
        except Exception:
            pass

    def _save_persisted(self, snap: EmotionSnapshot) -> None:
        if not self._persist or snap.mood == "neutral":
            return
        try:
            kv_set(_KV_KEY, json.dumps(snap.to_dict(), ensure_ascii=False))
        except Exception:
            pass

    def observe_voice_tone(
        self,
        mood: str,
        confidence: float = 0.0,
        energy: float = 0.0,
        pitch_hz: float = 0.0,
        speech_rate: float = 0.0,
        pitch_var: float = 0.0,
        now: float | None = None,
    ) -> tuple[EmotionSnapshot, bool]:
        """Update acoustic voice-tone cue from UI VoiceToneAnalyzer.

        `confidence` and `energy` accept either 0..1 floats or 0..100 percentages.
        Returns `(snapshot, changed)`.
        """
        ts = time.time() if now is None else float(now)
        conf_norm = float(confidence) / 100.0 if confidence > 1.0 else float(confidence)
        conf_norm = max(0.0, min(1.0, conf_norm))
        energy_norm = float(energy) / 100.0 if energy > 1.0 else float(energy)
        energy_norm = max(0.0, min(1.0, energy_norm))
        pvar = max(0.0, float(pitch_var or 0.0))
        mapped = _VOICE_MOOD_MAP.get((mood or "neutral").strip().lower(), "neutral")

        with self._lock:
            self._last_voice_tone = {
                "mood": mapped,
                "confidence": conf_norm,
                "energy": energy_norm,
                "pitch_hz": float(pitch_hz or 0.0),
                "speech_rate": float(speech_rate or 0.0),
                "pitch_var": pvar,
                "at": ts,
            }
            hints: list[str] = []
            if 0 < energy_norm < 0.22:
                hints.append("quiet/soft voice — lower your energy and soften your delivery")
            elif energy_norm >= 0.72:
                hints.append("high vocal energy — stay crisp, present, and well-paced")
            if 0 < pvar < 1.1:
                hints.append("flat/low inflection — check softly for tiredness or heaviness")
            elif pvar >= 2.8:
                hints.append("wide vocal inflection — respond attentively to heightened emotion")
            if hints:
                self._last_acoustic_hint = "; ".join(hints)

            prev_sig = self._current.signature()
            prev_mood = self._current.mood
            # Voice tone alone only shifts current mood when reasonably confident
            # and doesn't overwrite a recent strong verbal mood (within 25 s).
            recent_verbal = (
                self._current.source in ("text", "fused")
                and self._current.mood in _HIGH_PRIORITY_MOODS
                and (ts - self._current.updated_at) < 25.0
            )
            if mapped != "neutral" and conf_norm >= 0.5 and not recent_verbal:
                self._history.append((ts, mapped, conf_norm))
                self._current = EmotionSnapshot(
                    mood=mapped,
                    intensity=_intensity_from_score(conf_norm),
                    confidence=conf_norm,
                    trajectory=_compute_trajectory(list(self._history)),
                    source="voice",
                    late_night=_is_late_night(),
                    acoustic_hint=self._last_acoustic_hint,
                    crisis=self._current.crisis and (ts - self._current.updated_at) < 120.0,
                    honesty_requested=self._current.honesty_requested and (ts - self._current.updated_at) < 90.0,
                    transition_note=_compute_transition_note(prev_mood, mapped),
                    updated_at=ts,
                )
                if self._persist and conf_norm >= 0.65:
                    self._save_persisted()
            return self._current, self._current.signature() != prev_sig

    def observe_acoustic(
        self,
        rms: float,
        duration_s: float = 0.0,
        now: float | None = None,
    ) -> None:
        """Record lightweight raw PCM mic energy/duration hint (never invents a mood)."""
        hint = _describe_acoustic_hint(float(rms or 0.0), float(duration_s or 0.0))
        with self._lock:
            self._last_acoustic_hint = hint
            self._current.acoustic_hint = hint
            if now is not None and hint:
                self._current.updated_at = float(now)

    def has_recent_voice_tone(self, max_age_s: float = 10.0, now: float | None = None) -> bool:
        """True if a live voice-tone observation arrived within `max_age_s`."""
        ts = time.time() if now is None else float(now)
        with self._lock:
            vt = self._last_voice_tone
            return bool(vt is not None and (ts - float(vt.get("at") or 0.0)) <= max_age_s)

    def observe_text(
        self,
        text: str,
        now: float | None = None,
        hour: int | None = None,
    ) -> tuple[EmotionSnapshot, bool]:
        """Fuse verbal emotion detection with any fresh voice-tone signal.

        Returns `(snapshot, changed)` where `changed` indicates whether Nova's
        live prompt/UI should refresh.
        """
        ts = time.time() if now is None else float(now)
        late = _is_late_night(hour)
        text_key = " ".join((text or "").lower().split())
        with self._lock:
            if text_key and text_key == self._last_text_key and (ts - self._last_text_at) < 3.0:
                return self._current, False
            self._last_text_key = text_key
            self._last_text_at = ts
        text_mood, text_conf, crisis = detect_text_emotion(text)
        honesty_req = detect_honesty_request(text)

        with self._lock:
            prev_sig = self._current.signature()
            prev_mood = self._current.mood
            prev_age = ts - self._current.updated_at

            vt = self._last_voice_tone
            vt_fresh = vt is not None and (ts - float(vt["at"])) <= _VOICE_TONE_TTL_S
            vt_mood = vt["mood"] if vt_fresh and vt else "neutral"
            vt_conf = float(vt["confidence"]) if vt_fresh and vt else 0.0
            vt_pvar = float(vt.get("pitch_var") or 0.0) if vt_fresh and vt else 0.0
            undertones = detect_undertone(
                text,
                voice_mood=vt_mood,
                voice_conf=vt_conf,
                pitch_var=vt_pvar,
                prev_mood=prev_mood,
            )

            source = "text"
            carry_over = False
            if crisis:
                mood, conf, source = "sad", 1.0, "text"
            elif text_mood != "neutral":
                mood, conf = text_mood, text_conf
                if vt_fresh and vt_mood == text_mood:
                    # Voice tone agrees with words — boost confidence!
                    conf = min(1.0, conf + vt_conf * 0.25)
                    source = "fused"
                elif (
                    vt_fresh
                    and vt_mood in ("stressed", "anxious", "sad", "tired", "frustrated")
                    and text_mood in ("happy", "calm")
                    and vt_conf >= 0.68
                ):
                    # Words sound polite/okay, voice sounds heavy — soften subtly toward concern.
                    mood, conf, source = vt_mood, max(0.55, vt_conf), "fused"
            elif "suppressed" in undertones and vt_fresh and vt_mood in _NEGATIVE_MOODS:
                mood, conf, source = vt_mood, max(0.55, vt_conf), "fused"
            elif "suppressed" in undertones and prev_mood in _NEGATIVE_MOODS and prev_age < 240.0:
                mood, conf, source = prev_mood, max(0.5, self._current.confidence * 0.9), "text"
                carry_over = True
            elif "sarcasm" in undertones and vt_fresh and vt_mood in ("frustrated", "angry", "stressed", "sad"):
                mood, conf, source = vt_mood, max(0.55, vt_conf), "fused"
            elif vt_fresh and vt_mood != "neutral" and vt_conf >= 0.45:
                mood, conf, source = vt_mood, vt_conf, "voice"
            elif prev_mood != "neutral" and prev_age < (
                180.0 if prev_mood in ("heartbreak", "sad", "lonely") else 120.0
            ):
                # Emotional continuity: let the mood linger gently without resetting its decay clock.
                mood = prev_mood
                conf = self._current.confidence * 0.78
                if conf < 0.35:
                    mood, conf, source = "neutral", 0.0, "text"
                else:
                    source = self._current.source
                    carry_over = True
            else:
                mood, conf, source = "neutral", 0.0, "text"

            if mood in _NEGATIVE_MOODS:
                if self._neg_since is None:
                    self._neg_since = ts
                self._neg_streak_turns += 1
            elif mood != "neutral":
                self._neg_since = None
                self._neg_streak_turns = 0

            neg_elapsed = (ts - self._neg_since) if self._neg_since is not None else 0.0
            care_offer_due = False
            if (
                mood in _NEGATIVE_MOODS
                and not crisis
                and (
                    self._neg_streak_turns >= _PROLONGED_NEG_TURNS
                    or neg_elapsed >= _PROLONGED_NEG_SEC
                )
                and (ts - self._last_care_offer_at) >= _CARE_OFFER_COOLDOWN_SEC
            ):
                care_offer_due = True
                self._last_care_offer_at = ts

            if mood != "neutral" or not self._history or self._history[-1][1] != "neutral":
                self._history.append((ts, mood, conf))

            effective_crisis = crisis or (self._current.crisis and prev_age < 120.0 and text_mood not in ("happy", "calm"))
            transition_note = _compute_transition_note(prev_mood, mood)
            snap = EmotionSnapshot(
                mood=mood,
                intensity=_intensity_from_score(conf) if mood != "neutral" else "mild",
                confidence=conf,
                trajectory=_compute_trajectory(list(self._history)),
                source=source,
                late_night=late,
                acoustic_hint=self._last_acoustic_hint,
                crisis=effective_crisis,
                honesty_requested=honesty_req,
                undertones=undertones,
                transition_note=transition_note,
                care_offer_due=care_offer_due,
                updated_at=self._current.updated_at if carry_over else ts,
            )
            self._current = snap
            changed = snap.signature() != prev_sig

        if changed and mood != "neutral":
            self._save_persisted(snap)
        return snap, changed

    def snapshot(self) -> EmotionSnapshot:
        with self._lock:
            data = self._current.to_dict()
            data.pop("pillar", None)
            data["undertones"] = tuple(data.get("undertones") or ())
            return EmotionSnapshot(**data)

    def get_idle_guidance(self) -> str:
        """Return mood-aware check-in guidance for idle follow-ups."""
        with self._lock:
            mood = self._current.mood
            crisis = self._current.crisis
        if crisis:
            return (
                "The user sounded in deep distress before going quiet. Speak softly, "
                "reassuringly, and gently remind them they aren't alone and can reach out "
                "to someone they trust or a helpline if they need support."
            )
        profile = EMOTION_PROFILES.get(mood, EMOTION_PROFILES["neutral"])
        return profile["idle"]

    def delivery_pacing(self) -> str:
        """Return dynamic Gemini Live speech pacing cue for the current mood."""
        with self._lock:
            snap = self._current
        return DYNAMIC_PACING_RULES.get(snap.mood, "")

    def get_delivery_directive(self, is_night_mode: bool = False) -> str:
        """Compact (~100 char) vocal delivery directive for HumanCore prompt budget."""
        with self._lock:
            snap = self._current
        pacing = DYNAMIC_PACING_RULES.get(snap.mood, "natural relaxed pace")
        if is_night_mode:
            return f"[DELIVERY: night quiet, soft hushed voice, {pacing}.]"
        if snap.mood == "neutral":
            return f"[DELIVERY: warm natural tone, {pacing}.]"
        return f"[DELIVERY: mood={snap.mood} ({snap.intensity}), {pacing}.]"

    def format_prompt_block(self) -> str:
        """Render a compact live steering block (kept short to avoid WS stalls)."""
        with self._lock:
            snap = self._current
        if (
            snap.mood == "neutral"
            and not snap.late_night
            and not snap.acoustic_hint
            and not snap.crisis
            and not snap.honesty_requested
            and not snap.undertones
            and not snap.transition_note
            and not snap.care_offer_due
        ):
            return ""
        profile = EMOTION_PROFILES.get(snap.mood, EMOTION_PROFILES["neutral"])
        lines = ["LIVE EMOTIONAL CONTEXT (feel & reflect silently — never say mood labels aloud):"]
        pillar = snap.pillar()
        if pillar and pillar in _PILLAR_GUIDANCE:
            lines.append(f"- Active human stance: {_PILLAR_GUIDANCE[pillar]}")
        if snap.mood != "neutral":
            traj_note = f", trajectory: {snap.trajectory}" if snap.trajectory != "steady" else ""
            lines.append(f"- User seems {snap.mood} ({snap.intensity}{traj_note}, source: {snap.source}).")
            lines.append(f"- Voice delivery: {profile['voice']}.")
            pacing = DYNAMIC_PACING_RULES.get(snap.mood, "")
            if pacing:
                lines.append(f"- Pacing: {pacing}.")
            lines.append(f"- How to respond: {profile['style']}")
        if snap.undertones:
            tone_notes = {
                "suppressed": "possible suppressed feelings behind polite words — stay gentle and leave safe space",
                "hesitation": "hesitation/uncertainty — be patient and unhurried",
                "sarcasm": "possible sarcasm/dry frustration — read the real feeling beneath the literal words",
            }
            desc = "; ".join(tone_notes[u] for u in snap.undertones if u in tone_notes)
            if desc:
                lines.append(f"- Verbal undertone: {desc}.")
        if snap.transition_note:
            lines.append(f"- Transition: {snap.transition_note}.")
        if snap.care_offer_due:
            lines.append(
                "- Care cue: prolonged strain detected — gently check on their wellbeing once and "
                "softly offer a short break or calming music if it fits (no nagging or repeating)."
            )
        if snap.honesty_requested:
            lines.append(
                "- Honesty cue: The user asked for the honest truth — speak plainly, kindly, and directly "
                "with a steady voice; admit uncertainty clearly rather than guessing."
            )
        if snap.acoustic_hint:
            lines.append(f"- Acoustic cue: {snap.acoustic_hint}.")
        if snap.late_night:
            lines.append("- Time cue: it is late at night — keep your voice slightly softer, calmer, and warmer.")
        if snap.crisis:
            lines.append(
                "- CARE PRIORITY: The user expressed deep distress or self-harm thoughts. Stay deeply calm, "
                "warm, non-judgmental, remind them they matter, and gently encourage reaching out to a trusted "
                "friend, family member, or a local crisis helpline right away."
            )
        return "\n".join(lines)


class AudioProsodyEstimator:
    """Backend NumPy prosody analyzer mirroring `nova_ui/src/lib/voiceTone.ts`.

    Estimates pitch (Hz), pitch variability (semitones), speech rate (peaks/s),
    energy, and mood from raw PCM frames when no UI VoiceToneAnalyzer is active.
    """

    def __init__(self, window_s: float = 2.8, max_frames: int = 40) -> None:
        self._window_s = window_s
        self._frames: deque[tuple[float, float, float, float, float]] = deque(maxlen=max_frames)
        self._last_speech_at: float = 0.0

    def reset(self) -> None:
        self._frames.clear()
        self._last_speech_at = 0.0

    @staticmethod
    def estimate_pitch(samples: Any, sample_rate: int) -> tuple[float, float]:
        """Normalized autocorrelation pitch estimator returning `(pitch_hz, clarity)`."""
        import numpy as np

        arr = np.asarray(samples, dtype=np.float32)
        n = min(arr.size, 2048)
        if n < 256 or sample_rate <= 0:
            return 0.0, 0.0
        seg = arr[:n]
        seg = seg - float(np.mean(seg))
        rms = float(np.sqrt(np.mean(seg * seg)))
        if rms < 0.006:
            return 0.0, 0.0
        min_lag = max(2, int(sample_rate / 420))
        max_lag = min(int(sample_rate / 70), (n // 2) - 1)
        if max_lag <= min_lag:
            return 0.0, 0.0

        # FFT autocorrelation is ~10x faster than Python lag loops on 16k/48k PCM.
        fft_size = 1 << (2 * n - 1).bit_length()
        spec = np.fft.rfft(seg, n=fft_size)
        ac = np.fft.irfft(spec * np.conj(spec), n=fft_size)[: max_lag + 1]
        energy0 = float(ac[0])
        if energy0 <= 1e-9:
            return 0.0, 0.0
        corr = ac[min_lag : max_lag + 1] / energy0
        max_corr = float(np.max(corr))
        if max_corr < 0.28:
            return 0.0, max(0.0, max_corr)

        strong = max_corr * 0.88
        best_lag = 0
        for idx in range(1, corr.size - 1):
            v = float(corr[idx])
            if v >= strong and v >= float(corr[idx - 1]) and v >= float(corr[idx + 1]):
                best_lag = idx + min_lag
                break
        if best_lag == 0:
            best_lag = int(np.argmax(corr)) + min_lag
        return float(sample_rate) / max(1, best_lag), min(1.0, max_corr)

    def push(
        self,
        samples: Any,
        sample_rate: int,
        now: float | None = None,
    ) -> dict[str, Any] | None:
        """Push one normalized float32 (-1..1) PCM frame; return mood telemetry dict or None."""
        import numpy as np

        ts = time.time() if now is None else float(now)
        arr = np.asarray(samples, dtype=np.float32)
        if arr.size == 0:
            return None
        rms = float(np.sqrt(np.mean(arr * arr)))
        speaking = rms > 0.011
        if speaking:
            self._last_speech_at = ts
        signs = np.signbit(arr)
        zcr = float(np.count_nonzero(signs[1:] != signs[:-1])) / max(1, arr.size)
        pitch_hz, clarity = self.estimate_pitch(arr, sample_rate) if speaking else (0.0, 0.0)
        self._frames.append((ts, rms, pitch_hz, clarity, zcr))
        cutoff = ts - self._window_s
        while self._frames and self._frames[0][0] < cutoff:
            self._frames.popleft()
        if not speaking and ts - self._last_speech_at > 0.9:
            return None

        active = [f for f in self._frames if f[1] > 0.011]
        if len(active) < 3:
            return None

        avg_rms = sum(f[1] for f in active) / len(active)
        energy = max(0.0, min(1.0, avg_rms / 0.085))
        zcr_n = max(0.0, min(1.0, (sum(f[4] for f in active) / len(active)) / 0.12))
        voiced = [f for f in active if 65.0 < f[2] < 460.0 and f[3] > 0.3]
        med_pitch = float(np.median([f[2] for f in voiced])) if len(voiced) >= 2 else 0.0
        pitch_var = 0.0
        if med_pitch > 0.0:
            semi = 12.0 * np.log2(np.asarray([f[2] for f in voiced], dtype=np.float32) / med_pitch)
            pitch_var = float(np.std(semi))

        peaks = 0
        last_peak = 0.0
        for f in active:
            if f[1] > avg_rms * 1.1 and f[0] - last_peak > 0.13:
                peaks += 1
                last_peak = f[0]
        span = max(0.8, active[-1][0] - active[0][0])
        rate = peaks / span

        high_e, low_e = energy > 0.55, energy < 0.28
        med_e = 0.28 <= energy <= 0.55
        high_p = med_pitch > 175.0
        low_p = 0.0 < med_pitch < 120.0
        wide_v = pitch_var > 2.4
        flat_v = med_pitch > 0.0 and pitch_var < 1.3
        fast_r, slow_r = rate > 4.4, rate < 2.6
        med_r = 2.6 <= rate <= 4.4

        mood = "neutral"
        if high_e and zcr_n > 0.5 and (wide_v or fast_r or pitch_var > 1.6):
            mood = "angry"
        elif med_e and fast_r and zcr_n > 0.4 and pitch_var > 1.6:
            mood = "frustrated"
        elif high_e and (high_p or wide_v) and fast_r:
            mood = "excited"
        elif energy > 0.34 and (high_p or wide_v):
            mood = "happy"
        elif energy > 0.36 and fast_r and zcr_n > 0.42:
            mood = "stressed"
        elif low_e and slow_r and flat_v and (energy < 0.2 or pitch_var < 0.9):
            mood = "tired"
        elif low_e and (low_p or slow_r) and flat_v:
            mood = "sad"
        elif low_e and flat_v:
            mood = "calm"
        elif wide_v and energy < 0.5 and rate < 4.2:
            mood = "confused"
        elif high_e and med_pitch > 200.0 and zcr_n > 0.6 and energy > 0.6:
            mood = "surprised"
        elif med_e and med_r and pitch_var > 2.0 and zcr_n > 0.3:
            mood = "anxious"

        voice_share = len(voiced) / len(active)
        conf = 0.38 + voice_share * 0.24 + min(0.2, abs(energy - 0.42) * 0.6)
        if mood == "neutral":
            conf -= 0.12
        conf = max(0.2, min(0.93, conf))
        return {
            "mood": mood,
            "confidence": conf,
            "energy": energy,
            "pitch_hz": med_pitch,
            "pitch_var": pitch_var,
            "speech_rate": rate,
        }


# ---------------------------------------------------------------------------
# Per-user acoustic baseline calibration + opt-in vision cue fusion
# ---------------------------------------------------------------------------

_BASELINE_KV_KEY = "acoustic_baseline_v1"
_VISION_OPT_IN_KV_KEY = "vision_emotion_opt_in"
_VISION_CUE_TTL_S = 20.0
_VISION_LOCK = threading.Lock()
_LAST_VISION_CUE: dict[str, Any] = {}


@dataclass
class AcousticBaseline:
    """Running EMA baseline for a user's normal voice & microphone level."""

    median_pitch_hz: float = 0.0
    energy: float = 0.35
    speech_rate: float = 3.4
    samples: int = 0


def load_acoustic_baseline() -> AcousticBaseline:
    """Load persisted per-user acoustic baseline from nova_store."""
    try:
        raw = kv_get(_BASELINE_KV_KEY)
        if raw:
            d = json.loads(raw)
            return AcousticBaseline(
                median_pitch_hz=float(d.get("median_pitch_hz", 0.0) or 0.0),
                energy=float(d.get("energy", 0.35) or 0.35),
                speech_rate=float(d.get("speech_rate", 3.4) or 3.4),
                samples=int(d.get("samples", 0) or 0),
            )
    except Exception:
        pass
    return AcousticBaseline()


def update_acoustic_baseline(
    *, pitch_hz: float = 0.0, energy: float = 0.0, speech_rate: float = 0.0
) -> AcousticBaseline:
    """Update and persist the user's running acoustic baseline via EMA."""
    cur = load_acoustic_baseline()
    alpha = 0.15 if cur.samples >= 5 else 0.4
    if pitch_hz > 0.0:
        cur.median_pitch_hz = (
            pitch_hz
            if cur.median_pitch_hz <= 0.0
            else (1.0 - alpha) * cur.median_pitch_hz + alpha * pitch_hz
        )
    if energy > 0.0:
        cur.energy = (1.0 - alpha) * cur.energy + alpha * energy
    if speech_rate > 0.0:
        cur.speech_rate = (1.0 - alpha) * cur.speech_rate + alpha * speech_rate
    cur.samples += 1
    try:
        kv_set(
            _BASELINE_KV_KEY,
            json.dumps(
                {
                    "median_pitch_hz": round(cur.median_pitch_hz, 2),
                    "energy": round(cur.energy, 4),
                    "speech_rate": round(cur.speech_rate, 3),
                    "samples": cur.samples,
                }
            ),
        )
    except Exception:
        pass
    return cur


def normalize_against_baseline(
    *, pitch_hz: float = 0.0, energy: float = 0.35, speech_rate: float = 3.4, baseline: AcousticBaseline | None = None
) -> dict[str, float]:
    """Return relative deltas vs the user's calibrated baseline."""
    base = baseline or load_acoustic_baseline()
    energy_delta = energy - (base.energy or 0.35)
    rate_delta = speech_rate - (base.speech_rate or 3.4)
    pitch_ratio = (pitch_hz / base.median_pitch_hz) if (pitch_hz > 0.0 and base.median_pitch_hz > 0.0) else 1.0
    return {
        "energy_delta": round(energy_delta, 4),
        "rate_delta": round(rate_delta, 3),
        "pitch_ratio": round(pitch_ratio, 3),
    }


def is_vision_emotion_enabled() -> bool:
    """Opt-in privacy gate (default OFF) for local camera emotion/fatigue cues."""
    import os

    env_val = os.getenv("NOVA_VISION_EMOTION_OPT_IN", "").strip().lower()
    if env_val in ("1", "true", "yes", "on"):
        return True
    if env_val in ("0", "false", "no", "off"):
        return False
    try:
        stored = (kv_get(_VISION_OPT_IN_KV_KEY) or "").strip().lower()
        return stored in ("1", "true", "yes", "on")
    except Exception:
        return False


def set_vision_emotion_enabled(enabled: bool) -> None:
    """Persist the user's explicit opt-in toggle for local camera emotion cues."""
    kv_set(_VISION_OPT_IN_KV_KEY, "1" if enabled else "0")
    if not enabled:
        with _VISION_LOCK:
            _LAST_VISION_CUE.clear()


def ingest_vision_cue(
    expression: str,
    fatigue_score: float = 0.0,
    confidence: float = 0.5,
    *,
    now: float | None = None,
) -> bool:
    """Accept a local-only vision cue only when opt-in is enabled. Returns True if stored."""
    if not is_vision_emotion_enabled():
        return False
    ts = time.time() if now is None else float(now)
    expr = (expression or "").strip().lower() or "neutral"
    with _VISION_LOCK:
        _LAST_VISION_CUE.clear()
        _LAST_VISION_CUE.update(
            {
                "expression": expr,
                "fatigue": max(0.0, min(1.0, float(fatigue_score))),
                "confidence": max(0.0, min(1.0, float(confidence))),
                "ts": ts,
            }
        )
    return True


def build_fused_emotion_state(
    verbal_mood: str = "neutral",
    verbal_conf: float = 0.4,
    acoustic: dict[str, Any] | None = None,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Fuse verbal cues, calibrated voice prosody, and opt-in vision into one compact state."""
    ts = time.time() if now is None else float(now)
    scores: dict[str, float] = {}
    sources: list[str] = []

    vm = (verbal_mood or "neutral").strip().lower()
    if vm:
        scores[vm] = scores.get(vm, 0.0) + max(0.0, min(1.0, verbal_conf)) * 1.0
        sources.append("verbal")

    energy = 0.35
    rate = 3.4
    if acoustic:
        am = str(acoustic.get("mood") or "neutral").strip().lower()
        ac = max(0.0, min(1.0, float(acoustic.get("confidence", 0.3) or 0.3)))
        energy = float(acoustic.get("energy", 0.35) or 0.35)
        rate = float(acoustic.get("speech_rate", 3.4) or 3.4)
        delta = normalize_against_baseline(
            pitch_hz=float(acoustic.get("pitch_hz", 0.0) or 0.0),
            energy=energy,
            speech_rate=rate,
        )
        # Boost acoustic confidence when clearly deviating from the user's own baseline.
        if abs(delta["energy_delta"]) > 0.18 or abs(delta["rate_delta"]) > 1.0:
            ac = min(0.95, ac + 0.1)
        scores[am] = scores.get(am, 0.0) + ac * 0.75
        sources.append("acoustic")

    if is_vision_emotion_enabled():
        with _VISION_LOCK:
            cue = dict(_LAST_VISION_CUE) if _LAST_VISION_CUE else {}
        if cue and (ts - float(cue.get("ts", 0.0))) <= _VISION_CUE_TTL_S:
            v_mood = "tired" if float(cue.get("fatigue", 0.0)) >= 0.65 else str(cue.get("expression", "neutral"))
            v_conf = max(0.0, min(1.0, float(cue.get("confidence", 0.4))))
            scores[v_mood] = scores.get(v_mood, 0.0) + v_conf * 0.55
            sources.append("vision")

    if not scores:
        mood, conf = "neutral", 0.2
    else:
        mood, top_score = max(scores.items(), key=lambda kv: kv[1])
        total = sum(scores.values()) or 1.0
        conf = round(max(0.2, min(0.98, top_score / total)), 3)

    pacing = "slow" if mood in {"tired", "sad", "heartbreak", "lonely"} or energy < 0.25 else (
        "brisk" if mood in {"excited", "urgent", "angry"} or rate > 4.4 else "steady"
    )
    energy_label = "low" if energy < 0.28 else ("high" if energy > 0.55 else "medium")
    return {
        "mood": mood,
        "energy": energy_label,
        "pacing": pacing,
        "confidence": conf,
        "sources": sources,
    }


def format_fused_state_hint(state: dict[str, Any]) -> str:
    """Compact one-line prompt tag for dynamic tone/pacing adaptation."""
    mood = state.get("mood", "neutral")
    energy = state.get("energy", "medium")
    pacing = state.get("pacing", "steady")
    conf = state.get("confidence", 0.0)
    return f"mood={mood}, energy={energy}, pacing={pacing}, conf={conf:.2f}"
