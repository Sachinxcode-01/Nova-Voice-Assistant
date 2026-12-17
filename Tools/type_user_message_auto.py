import pyautogui
import asyncio
import requests
import datetime
import time
from livekit.agents import function_tool

def translate_to_english(text: str) -> str:
    """Translate Hindi/other languages to English for search"""
    translation_map = {
        # Hindi to English
        "à¤¨à¤¿à¤¬à¤‚à¤§": "essay", "à¤²à¤¿à¤–à¥‹": "write", "à¤¬à¤¨à¤¾à¤“": "make", "à¤•à¤°à¥‹": "do",
        "à¤Ÿà¥‡à¤•à¥à¤¨à¥‹à¤²à¥‰à¤œà¥€": "technology", "à¤µà¤¿à¤œà¥à¤žà¤¾à¤¨": "science", "à¤¶à¤¿à¤•à¥à¤·à¤¾": "education",
        "à¤¸à¥à¤µà¤¾à¤¸à¥à¤¥à¥à¤¯": "health", "à¤ªà¤°à¥à¤¯à¤¾à¤µà¤°à¤£": "environment", "à¤•à¤‚à¤ªà¥à¤¯à¥‚à¤Ÿà¤°": "computer",
        "à¤®à¥‹à¤¬à¤¾à¤‡à¤²": "mobile", "à¤«à¥‹à¤¨": "phone", "à¤‡à¤‚à¤Ÿà¤°à¤¨à¥‡à¤Ÿ": "internet",
        "à¤•à¥ƒà¤¤à¥à¤°à¤¿à¤®": "artificial", "à¤¬à¥à¤¦à¥à¤§à¤¿à¤®à¤¤à¥à¤¤à¤¾": "intelligence", "à¤—à¥à¤²à¥‹à¤¬à¤²": "global",
        "à¤µà¤¾à¤°à¥à¤®à¤¿à¤‚à¤—": "warming", "à¤ªà¤¾à¤¨à¥€": "water", "à¤¹à¤µà¤¾": "air", "à¤ªà¥à¤°à¤¦à¥‚à¤·à¤£": "pollution",
        "à¤œà¤¾à¤¨à¤µà¤°": "animal", "à¤ªà¥‡à¤¡à¤¼": "tree", "à¤ªà¥Œà¤§à¥‡": "plants", "à¤ªà¥à¤°à¤•à¥ƒà¤¤à¤¿": "nature",
        
        # Common words
        "à¤®à¥‡à¤°à¤¾": "my", "à¤¤à¥‡à¤°à¤¾": "your", "à¤¹à¤®à¤¾à¤°à¤¾": "our", "à¤‰à¤¸à¤•à¤¾": "his",
        "à¤¯à¤¹": "this", "à¤µà¤¹": "that", "à¤•à¥à¤¯à¤¾": "what", "à¤•à¥à¤¯à¥‹à¤‚": "why",
        "à¤•à¤¬": "when", "à¤•à¤¹à¤¾à¤": "where", "à¤•à¥ˆà¤¸à¥‡": "how", "à¤•à¥Œà¤¨": "who",
        
        # Actions
        "à¤²à¤¿à¤–à¤¨à¤¾": "write", "à¤ªà¤¢à¤¼à¤¨à¤¾": "read", "à¤¸à¥€à¤–à¤¨à¤¾": "learn", "à¤¸à¤¿à¤–à¤¾à¤¨à¤¾": "teach",
        "à¤¬à¥‹à¤²à¤¨à¤¾": "speak", "à¤¸à¥à¤¨à¤¨à¤¾": "listen", "à¤¦à¥‡à¤–à¤¨à¤¾": "see", "à¤¸à¤®à¤à¤¨à¤¾": "understand",
        
        # Document types
        "à¤ªà¤¤à¥à¤°": "letter", "à¤†à¤µà¥‡à¤¦à¤¨": "application", "à¤°à¤¿à¤ªà¥‹à¤°à¥à¤Ÿ": "report",
        "à¤¨à¥‹à¤Ÿ": "note", "à¤¸à¤¾à¤°à¤¾à¤‚à¤¶": "summary", "à¤µà¤¿à¤µà¤°à¤£": "description"
    }
    
    # If text is already in English, return as is
    if all(ord(char) < 128 for char in text):
        return text
    
    # Translate word by word
    words = text.split()
    translated_words = []
    
    for word in words:
        clean_word = word.strip('.,!?').lower()
        if clean_word in translation_map:
            translated_words.append(translation_map[clean_word])
        else:
            # Keep the word as is if no translation found
            translated_words.append(word)
    
    result = ' '.join(translated_words)
    # Capitalize first letter
    if result:
        result = result[0].upper() + result[1:]
    
    return result

import pyautogui
import asyncio
import aiohttp
import json
from livekit.agents import function_tool

async def translate_to_english_free(text: str) -> str:
    """
    Translate text to English using free APIs without API keys
    """
    if not text.strip():
        return text
    
    # Check if text is already in English
    if is_english(text):
        return text
    
    # Try multiple free translation services
    translation = await try_google_translate(text)
    if translation:
        return translation
    
    translation = await try_my_memory_translate(text)
    if translation:
        return translation
    
    translation = await try_libretranslate(text)
    if translation:
        return translation
    
    # Fallback to basic translation if all APIs fail
    return fallback_translation(text)

def is_english(text: str) -> bool:
    """Check if text is already in English"""
    try:
        return all(ord(char) < 128 or char.isspace() for char in text)
    except:
        return True

async def try_google_translate(text: str) -> str:
    """
    Try Google Translate (free unofficial API)
    """
    try:
        url = "https://translate.googleapis.com/translate_a/single"
        params = {
            'client': 'gtx',
            'sl': 'auto',  # source language (auto-detect)
            'tl': 'en',    # target language (English)
            'dt': 't',
            'q': text
        }
        
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.get(url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    # Extract translated text from response
                    if data and len(data) > 0:
                        translated_parts = [part[0] for part in data[0] if part[0]]
                        return ''.join(translated_parts)
    except Exception as e:
        print(f"Google Translate failed: {e}")
    return None

async def try_my_memory_translate(text: str) -> str:
    """
    Try MyMemory Translation API (free)
    """
    try:
        url = "https://api.mymemory.translated.net/get"
        params = {
            'q': text,
            'langpair': 'auto|en'
        }
        
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.get(url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    if data.get('responseStatus') == 200:
                        return data['responseData']['translatedText']
    except Exception as e:
        print(f"MyMemory Translate failed: {e}")
    return None

async def try_libretranslate(text: str) -> str:
    """
    Try LibreTranslate (free open-source)
    """
    try:
        # Try different LibreTranslate instances
        instances = [
            "https://libretranslate.de/translate",
            "https://translate.argosopentech.com/translate",
            "https://libretranslate.pussthecat.org/translate"
        ]
        
        payload = {
            'q': text,
            'source': 'auto',
            'target': 'en',
            'format': 'text'
        }
        
        headers = {
            'Content-Type': 'application/json'
        }
        
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            for instance_url in instances:
                try:
                    async with session.post(instance_url, 
                                          data=json.dumps(payload), 
                                          headers=headers) as response:
                        if response.status == 200:
                            data = await response.json()
                            return data.get('translatedText')
                except:
                    continue  # Try next instance
                    
    except Exception as e:
        print(f"LibreTranslate failed: {e}")
    return None

def fallback_translation(text: str) -> str:
    """
    Basic fallback translation for common words
    """
    basic_translations = {
        # Hindi
        "à¤¨à¤®à¤¸à¥à¤¤à¥‡": "hello", "à¤¹à¥ˆà¤²à¥‹": "hello", "à¤¹à¤¾à¤¯": "hi", "à¤•à¥ˆà¤¸à¥‡": "how", "à¤¹à¥‹": "are",
        "à¤†à¤ª": "you", "à¤¤à¥à¤®": "you", "à¤®à¥ˆà¤‚": "I", "à¤®à¥‡à¤°à¤¾": "my", "à¤¨à¤¾à¤®": "name",
        "à¤§à¤¨à¥à¤¯à¤µà¤¾à¤¦": "thank you", "à¤¶à¥à¤•à¥à¤°à¤¿à¤¯à¤¾": "thanks", "à¤•à¥ƒà¤ªà¤¯à¤¾": "please",
        "à¤¹à¤¾à¤": "yes", "à¤¨à¤¾": "no", "à¤¨à¤¹à¥€à¤‚": "no", "à¤ à¥€à¤•": "ok", "à¤…à¤šà¥à¤›à¤¾": "good",
        
        # Actions
        "à¤²à¤¿à¤–à¥‹": "write", "à¤Ÿà¤¾à¤‡à¤ª": "type", "à¤¬à¤¨à¤¾à¤“": "make", "à¤•à¤°à¥‹": "do",
        "à¤¦à¤¿à¤–à¤¾à¤“": "show", "à¤­à¥‡à¤œà¥‹": "send", "à¤–à¥‹à¤²à¥‹": "open", "à¤¬à¤‚à¤¦": "close",
        
        # Common words
        "à¤®à¤¦à¤¦": "help", "à¤¸à¤®à¤¯": "time", "à¤¦à¤¿à¤¨": "day", "à¤°à¤¾à¤¤": "night",
        "à¤•à¥à¤¯à¤¾": "what", "à¤•à¥à¤¯à¥‹à¤‚": "why", "à¤•à¤¬": "when", "à¤•à¤¹à¤¾à¤": "where"
    }
    
    words = text.split()
    translated_words = []
    
    for word in words:
        clean_word = word.strip('.,!?;:').lower()
        if clean_word in basic_translations:
            translated_words.append(basic_translations[clean_word])
        else:
            translated_words.append(word)
    
    return ' '.join(translated_words)

@function_tool()
async def type_user_message_auto(message: str) -> str:
    """
    Types content into active window after translating to English.
    Uses free translation APIs without API keys.
    
    Args:
        message: Text to type (any language, will be translated to English)
        
    Returns:
        str: Typing confirmation
    """
    
    if not message or not message.strip():
        return "âš ï¸ Message is empty sir."
    
    try:
        # Store original mouse position
        original_pos = pyautogui.position()
        
        # Translate to English using free APIs
        english_message = await translate_to_english_free(message.strip())
        
        # Add a small delay to ensure focus is on correct window
        await asyncio.sleep(0.5)
        
        # Type the translated message
        await asyncio.to_thread(pyautogui.typewrite, english_message, interval=0.05)
        
        # Return to original position
        pyautogui.moveTo(original_pos.x, original_pos.y)
        
        return f"âœ… Typed successfully: \"{english_message}\""
        
    except Exception as e:
        return f"âŒ Error while typing: {str(e)}"



async def fetch_essay_content(topic: str) -> str:
    """Fetch 300 words English essay content from internet - FAST VERSION"""
    try:
        # First translate topic to English for search
        english_topic = translate_to_english(topic)
        print(f"ðŸ”¤ TOPIC TRANSLATION: '{topic}' â†’ '{english_topic}'")
        
        print(f"ðŸš€ FAST SEARCH STARTED FOR: '{english_topic}'")
        print("=" * 50)
        
        # METHOD 1: Quick Wikipedia try (5 seconds timeout)
        print("1ï¸âƒ£ TRYING WIKIPEDIA API...")
        clean_topic = english_topic.replace(' ', '_')
        wiki_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{clean_topic}"
        print(f"   ðŸ“¡ URL: {wiki_url}")
        
        start_time = time.time()
        response = await asyncio.to_thread(requests.get, wiki_url, timeout=5)
        wiki_time = time.time() - start_time
        
        print(f"   â±ï¸ Response Time: {wiki_time:.2f}s")
        print(f"   ðŸ“Š Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            if 'extract' in data:
                content = data['extract']
                word_count = len(content.split())
                print(f"   âœ… WIKIPEDIA SUCCESS - {word_count} words")
                print(f"   ðŸ“„ Preview: {content[:80]}...")
                
                # Quick content adjustment
                if word_count > 300:
                    content = ' '.join(content.split()[:300]) + "..."
                elif word_count < 150:
                    content += f" {english_topic} continues to be relevant in modern contexts with ongoing developments and applications across various fields."
                
                print("=" * 50)
                return content
            else:
                print("   âŒ No extract in response")
        else:
            print(f"   âŒ Wikipedia failed: {response.status_code}")
        
        # METHOD 2: Quick DuckDuckGo (3 seconds timeout)
        print("2ï¸âƒ£ TRYING DUCKDUCKGO API...")
        ddg_url = "https://api.duckduckgo.com/"
        params = {'q': english_topic, 'format': 'json', 'no_html': '1'}
        print(f"   ðŸ“¡ URL: {ddg_url}")
        print(f"   ðŸ” Query: {english_topic}")
        
        start_time = time.time()
        ddg_response = await asyncio.to_thread(requests.get, ddg_url, params=params, timeout=3)
        ddg_time = time.time() - start_time
        
        print(f"   â±ï¸ Response Time: {ddg_time:.2f}s")
        
        ddg_data = ddg_response.json()
        
        if ddg_data.get('Abstract'):
            content = ddg_data['Abstract']
            word_count = len(content.split())
            print(f"   âœ… DUCKDUCKGO SUCCESS - {word_count} words")
            print(f"   ðŸ“„ Preview: {content[:80]}...")
            print("=" * 50)
            return content
        else:
            print("   âŒ No abstract found")
        
        # METHOD 3: Ultra-fast generated content
        print("3ï¸âƒ£ USING INSTANT GENERATED CONTENT...")
        
        # Pre-built templates for common topics
        instant_templates = {
            "technology": """Technology has revolutionized modern society through rapid innovation and digital transformation. The evolution of computing, internet connectivity, and mobile devices has fundamentally changed how people communicate, work, and access information. From artificial intelligence to blockchain, emerging technologies continue to reshape industries and create new opportunities. The impact of technology extends across education, healthcare, business, and entertainment, driving efficiency and enabling global collaboration. While offering tremendous benefits, technology also presents challenges like privacy concerns and digital divides that require careful consideration and responsible development.""",
            
            "environment": """The environment encompasses all living and non-living things occurring naturally on Earth. Environmental conservation has become increasingly important due to challenges like climate change, pollution, deforestation, and biodiversity loss. Sustainable practices aim to balance human needs with ecological preservation for future generations. Environmental science studies these interactions and develops solutions for pressing ecological issues. Protecting natural resources and promoting environmental awareness are essential for planetary health and human well-being."""
        }
        
        # Check for instant template
        topic_lower = english_topic.lower()
        for key, template in instant_templates.items():
            if key in topic_lower:
                print(f"   âœ… INSTANT TEMPLATE USED: {key}")
                print("=" * 50)
                return template
        
        # Quick generated content
        quick_content = f"""{english_topic} represents a significant subject with broad implications across multiple domains. This topic has evolved through historical developments and continues to demonstrate contemporary relevance through various applications and ongoing research. The importance of {english_topic} extends to technological, social, and economic spheres, influencing modern society in numerous ways. Current advancements and future potential make this an area of continued interest and study for researchers, professionals, and the general public alike. Understanding {english_topic} provides valuable insights into broader trends and developments shaping our world today and in the future."""
        
        print(f"   âœ… GENERATED INSTANT CONTENT - {len(quick_content.split())} words")
        print("=" * 50)
        return quick_content
        
    except Exception as e:
        print(f"ðŸš¨ SEARCH ERROR: {e}")
        print("ðŸ”„ USING FALLBACK CONTENT")
        print("=" * 50)
        return f"""The topic of {english_topic} encompasses important concepts and applications relevant to contemporary discussions. This subject has developed through various stages and continues to evolve with new discoveries and innovations. The significance of {english_topic} can be observed across different fields and contexts, making it a valuable area of study and practical application. Ongoing research and development in this domain suggest continued relevance and potential for future advancements that may further enhance our understanding and utilization of related principles and technologies."""


@function_tool()
async def create_essay_in_notepad() -> str:
    """
    Create a 300-word essay in Notepad by asking user for title.
    Automatically researches the topic and writes in English.
    
    Returns:
        str: Success confirmation
    """
    return "ðŸ“ à¤•à¥ƒà¤ªà¤¯à¤¾ à¤¨à¤¿à¤¬à¤‚à¤§ à¤•à¤¾ à¤µà¤¿à¤·à¤¯ à¤¬à¤¤à¤¾à¤à¤‚:\n\nà¤®à¥ˆà¤‚ à¤¤à¥à¤°à¤‚à¤¤ à¤°à¤¿à¤¸à¤°à¥à¤š à¤•à¤°à¤•à¥‡ 300 à¤¶à¤¬à¥à¤¦à¥‹à¤‚ à¤•à¤¾ à¤¨à¤¿à¤¬à¤‚à¤§ à¤…à¤‚à¤—à¥à¤°à¥‡à¤œà¥€ à¤®à¥‡à¤‚ à¤²à¤¿à¤– à¤¦à¥‚à¤‚à¤—à¤¾!\n\nà¤‰à¤¦à¤¾à¤¹à¤°à¤£: à¤Ÿà¥‡à¤•à¥à¤¨à¥‹à¤²à¥‰à¤œà¥€, à¤µà¤¿à¤œà¥à¤žà¤¾à¤¨, à¤¶à¤¿à¤•à¥à¤·à¤¾, à¤¸à¥à¤µà¤¾à¤¸à¥à¤¥à¥à¤¯, à¤ªà¤°à¥à¤¯à¤¾à¤µà¤°à¤£\n\nYou can tell me in Hindi or English - I'll understand both! ðŸ‡®ðŸ‡³ðŸ‡ºðŸ‡¸"


@function_tool()
async def write_essay_in_notepad(topic: str) -> str:
    """
    Write a 300-word essay in Notepad on the given topic.
    Ultra-fast research and writing. Supports all languages.
    
    Args:
        topic: Essay topic/title (any language)
        
    Returns:
        str: Success confirmation
    """
    
    if not topic.strip():
        return "âŒ à¤•à¥ƒà¤ªà¤¯à¤¾ à¤¨à¤¿à¤¬à¤‚à¤§ à¤•à¤¾ à¤µà¤¿à¤·à¤¯ à¤¦à¥‡à¤‚à¥¤ | Please provide an essay topic."
    
    try:
        print(f"ðŸŽ¯ ESSAY COMMAND RECEIVED: '{topic}'")
        
        # Translate topic to English for search
        english_topic = translate_to_english(topic)
        print(f"ðŸ”¤ TRANSLATED TO ENGLISH: '{english_topic}'")
        
        print("âš¡ STARTING INSTANT ESSAY CREATION...")
        
        # Store original position
        original_pos = pyautogui.position()
        
        # STEP 1: Ultra-fast content fetch
        print("ðŸ” PHASE 1: Content Research")
        start_fetch = time.time()
        essay_content = await fetch_essay_content(topic)  # Pass original topic for context
        fetch_time = time.time() - start_fetch
        word_count = len(essay_content.split())
        
        print(f"âœ… CONTENT READY: {word_count} words in {fetch_time:.2f}s")
        
        # STEP 2: Quick Notepad opening
        print("ðŸ–¥ï¸ PHASE 2: Notepad Setup")
        await asyncio.to_thread(pyautogui.hotkey, 'win', 'r')
        await asyncio.sleep(0.3)
        await asyncio.to_thread(pyautogui.typewrite, 'notepad')
        await asyncio.sleep(0.2)
        await asyncio.to_thread(pyautogui.press, 'enter')
        await asyncio.sleep(1.5)  # Reduced wait time
        
        # STEP 3: Fast typing
        print("âŒ¨ï¸ PHASE 3: Instant Typing")
        current_date = datetime.datetime.now().strftime("%d/%m/%Y")
        
        essay_text = f"""ESSAY: {english_topic}
Date: {current_date}

{essay_content}

Word Count: {word_count} words
Generated: {datetime.datetime.now().strftime('%H:%M:%S')}"""
        
        # Fast typing with minimal delays
        lines = essay_text.split('\n')
        for i, line in enumerate(lines):
            if line.strip():
                await asyncio.to_thread(pyautogui.typewrite, line, interval=0.02)  # Faster typing
            if i < len(lines) - 1:
                await asyncio.to_thread(pyautogui.press, 'enter')
        
        # STEP 4: Quick save
        print("ðŸ’¾ PHASE 4: Quick Save")
        await asyncio.sleep(0.5)
        await asyncio.to_thread(pyautogui.hotkey, 'ctrl', 's')
        await asyncio.sleep(1)
        
        safe_topic = english_topic.replace(' ', '_')[:20]
        filename = f"essay_{safe_topic}_{datetime.datetime.now().strftime('%H%M%S')}.txt"
        
        await asyncio.to_thread(pyautogui.typewrite, filename, interval=0.03)
        await asyncio.to_thread(pyautogui.press, 'enter')
        
        # Return cursor
        pyautogui.moveTo(original_pos.x, original_pos.y)
        
        total_time = time.time() - start_fetch
        print(f"âœ… ESSAY COMPLETED: {total_time:.2f} seconds total")
        
        return f"""âœ… à¤¨à¤¿à¤¬à¤‚à¤§ à¤¤à¥ˆà¤¯à¤¾à¤°! | Essay Created!

ðŸ“– à¤µà¤¿à¤·à¤¯/Topic: {topic} â†’ {english_topic}
ðŸ“„ à¤«à¤¾à¤‡à¤²/File: {filename}  
ðŸ“ à¤¶à¤¬à¥à¤¦/Words: {word_count}
â±ï¸ à¤¸à¤®à¤¯/Time: {total_time:.1f}s
ðŸŽ¯ à¤¸à¥à¤¥à¤¿à¤¤à¤¿/Status: à¤¤à¥ˆà¤¯à¤¾à¤° | Ready to use"""

    except Exception as e:
        error_msg = f"âŒ à¤¤à¥à¤°à¥à¤Ÿà¤¿ | Error: {str(e)}"
        print(f"ðŸš¨ {error_msg}")
        return error_msg


# PyAutoGUI Configuration
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05  # Faster operations


import os

@function_tool()
async def modify_essay_in_notepad(change_request: str) -> str:
    """
    Modifies the currently open essay in Notepad based on change request.
    Selects all text, deletes it, and writes modified version with changes.

    Args:
        change_request: Description of changes to make (e.g., "add more points about benefits", "make it more formal", "shorten to 200 words")
        
    Returns:
        str: Success confirmation with modification details
    """
    
    if not change_request.strip():
        return "âŒ à¤•à¥ƒà¤ªà¤¯à¤¾ à¤¬à¤¤à¤¾à¤à¤‚ à¤•à¥à¤¯à¤¾ à¤¬à¤¦à¤²à¤¾à¤µ à¤•à¤°à¤¨à¥‡ à¤¹à¥ˆà¤‚ | Please specify what changes to make"
    
    try:
        print(f"ðŸ”„ ESSAY MODIFICATION REQUEST: '{change_request}'")
        
        # Store original position
        original_pos = pyautogui.position()
        
        # STEP 1: Make sure Notepad is active and get current content
        print("ðŸ“‹ PHASE 1: Reading Current Essay...")
        
        # Click on Notepad to ensure focus
        await asyncio.to_thread(pyautogui.click)
        await asyncio.sleep(0.3)
        
        # Select all and copy to get current content
        await asyncio.to_thread(pyautogui.hotkey, 'ctrl', 'a')
        await asyncio.sleep(0.3)
        await asyncio.to_thread(pyautogui.hotkey, 'ctrl', 'c')
        await asyncio.sleep(0.3)
        
        # Get current content from clipboard
        try:
            import pyperclip
            current_content = pyperclip.paste()
        except ImportError:
            return "âŒ pyperclip required for essay modification"
        
        if not current_content.strip():
            return "âŒ No content found in Notepad. Please open an essay first."
        
        print(f"âœ… Current essay read: {len(current_content.split())} words")
        
        # Extract topic from current essay
        lines = current_content.split('\n')
        current_topic = "Essay"
        for line in lines:
            if line.startswith("ESSAY:"):
                current_topic = line.replace("ESSAY:", "").strip()
                break
        
        print(f"ðŸ“– Topic: {current_topic}")
        
        # STEP 2: Generate modified content using Groq
        print("ðŸ¤– PHASE 2: Generating Modified Content...")
        
        GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
        GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
        
        system_prompt = """You are a professional essay writer and editor. Modify the provided essay according to the change request.

IMPORTANT RULES:
1. Return the COMPLETE modified essay with all sections
2. Preserve the essay title/heading format (ESSAY: [Topic])
3. Preserve the date line if present
4. Apply the requested changes while maintaining essay quality
5. Keep similar word count unless asked to change length
6. Maintain proper paragraph structure
7. Add/modify word count at the end

Return the complete modified essay with same formatting as original."""

        payload = {
            "model": "openai/gpt-oss-120b",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"CURRENT ESSAY:\n{current_content}\n\nCHANGE REQUEST: {change_request}\n\nProvide the complete modified essay."}
            ],
            "temperature": 0.4,
            "max_tokens": 4096
        }

        headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
        
        async with aiohttp.ClientSession() as session:
            async with session.post(GROQ_API_URL, headers=headers, json=payload, timeout=60) as res:
                data = await res.json()
                if res.status != 200:
                    return f"âŒ API Error: {data}"

                modified_content = (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                    .strip()
                )

        # Remove any markdown if present
        if modified_content.startswith("```"):
            lines = modified_content.split("\n")
            modified_content = "\n".join(lines[1:-1])
        
        new_word_count = len(modified_content.split())
        print(f"âœ… Modified content generated: {new_word_count} words")
        
        # STEP 3: Replace content in Notepad
        print("âŒ¨ï¸ PHASE 3: Replacing Essay Content...")
        
        # Select all existing content
        await asyncio.to_thread(pyautogui.hotkey, 'ctrl', 'a')
        await asyncio.sleep(0.2)
        
        # Delete selected content
        await asyncio.to_thread(pyautogui.press, 'delete')
        await asyncio.sleep(0.2)
        
        # Type new content
        lines = modified_content.split('\n')
        for i, line in enumerate(lines):
            if line.strip() or i < len(lines) - 1:  # Keep empty lines for formatting
                await asyncio.to_thread(pyautogui.typewrite, line, interval=0.02)
            if i < len(lines) - 1:
                await asyncio.to_thread(pyautogui.press, 'enter')
                await asyncio.sleep(0.05)
        
        # STEP 4: Save modified essay
        print("ðŸ’¾ PHASE 4: Saving Changes...")
        await asyncio.sleep(0.5)
        await asyncio.to_thread(pyautogui.hotkey, 'ctrl', 's')
        
        # Return cursor to original position
        pyautogui.moveTo(original_pos.x, original_pos.y)
        
        # Prepare response in Hindi/English
        hindi_response = f"""âœ… à¤¨à¤¿à¤¬à¤‚à¤§ à¤®à¥‡à¤‚ à¤¬à¤¦à¤²à¤¾à¤µ à¤¸à¤«à¤²! | Essay Modified Successfully!

ðŸ“– à¤µà¤¿à¤·à¤¯/Topic: {current_topic}
ðŸ“ à¤¬à¤¦à¤²à¤¾à¤µ/Changes: {change_request}
ðŸ“Š à¤ªà¥à¤°à¤¾à¤¨à¥‡ à¤¶à¤¬à¥à¤¦/Old Words: {len(current_content.split())}
ðŸ“Š à¤¨à¤ à¤¶à¤¬à¥à¤¦/New Words: {new_word_count}
ðŸŽ¯ à¤¸à¥à¤¥à¤¿à¤¤à¤¿/Status: à¤¬à¤¦à¤²à¤¾à¤µ à¤¸à¤«à¤² | Modification Complete

à¤¬à¤¦à¤²à¤¾à¤µ à¤²à¤¾à¤—à¥‚ à¤•à¤° à¤¦à¤¿à¤ à¤—à¤ à¤¹à¥ˆà¤‚! | Changes have been applied!"""
        
        print(f"âœ… Essay modified: {new_word_count} words")
        return hindi_response
        
    except Exception as e:
        error_msg = f"âŒ à¤¤à¥à¤°à¥à¤Ÿà¤¿ | Error: {str(e)}"
        print(f"ðŸš¨ {error_msg}")
        return error_msg


@function_tool()
async def improve_essay_style(style_request: str) -> str:
    """
    Improves the essay style in Notepad (formal, academic, simple, persuasive, etc.)
    
    Args:
        style_request: Desired style (e.g., "make it more formal", "academic style", "simple language")
        
    Returns:
        str: Success confirmation
    """
    return await modify_essay_in_notepad(f"Rewrite the essay in {style_request} style while maintaining all key points")


@function_tool()
async def add_points_to_essay(points: str) -> str:
    """
    Adds specific points or arguments to the current essay
    
    Args:
        points: Additional points to include
        
    Returns:
        str: Success confirmation
    """
    return await modify_essay_in_notepad(f"Add these points to the essay: {points}. Integrate them naturally into the existing content.")
