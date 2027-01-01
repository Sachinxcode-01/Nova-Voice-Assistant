import logging
import re
import time as _time
from datetime import datetime
from typing import Optional
from livekit.agents import function_tool
import asyncio
import aiohttp
from livekit.agents import RunContext

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    import screen_brightness_control as sbc

    BRIGHTNESS_AVAILABLE = True
except ImportError:
    BRIGHTNESS_AVAILABLE = False
    logger.warning(
        "screen_brightness_control not available. Install with: pip install screen-brightness-control"
    )

try:
    import pycaw.pycaw as pycaw

    VOLUME_AVAILABLE = True
except ImportError:
    VOLUME_AVAILABLE = False
    logger.warning("pycaw not available. Install with: pip install pycaw")


_LAST_USER_UTTERANCE: dict[str, object] = {"text": "", "at": 0.0}
_TIME_ASK_RE = re.compile(
    r"(?:\b(?:what(?:'s|s|\s+is)?\s+(?:the\s+|today(?:'s)?\s+)?(?:time|date|day)|what\s+time\b|current\s+(?:time|date)|"
    r"tell\s+(?:me\s+)?(?:the\s+)?(?:time|date|day)|show\s+(?:me\s+)?(?:the\s+)?(?:time|date)|"
    r"give\s+(?:me\s+)?(?:the\s+)?(?:time|date)|today(?:'s)?\s+(?:date|day)|today\s+date|what\s+day\s+is\s+(?:it|today)|"
    r"date\s+(?:aur|and|&|or|,)\s+time|time\s+(?:aur|and|&|or|,)\s+date|"
    r"time\s+(?:now|please|plz|kya|kitna|batao|bata|batado|batana|bolo|yeshtu|yestu|estu|check)|"
    r"date\s+(?:today|kya|please|plz|batao|bata|batado|batana|bolo|check)|"
    r"please\s+(?:tell\s+)?(?:the\s+)?(?:time|date)|"
    r"kitne\s+baje|kya\s+baj|baj\s+rahe|samay\s+(?:kya|batao|bata|bolo)|kya\s+samay|time\s+kya\s+(?:hai|hua)|"
    r"abhi\s+kya\s+time|aaj\s+(?:ki|ka|kya|kitni)\s+(?:date|time|tareekh|tarikh|din|dinank)|"
    r"tareekh\s+(?:kya|batao|bata)|tarikh\s+(?:kya|batao|bata)|dinank\s+kya|din\s+kya\s+hai|"
    r"samaya\s+yeshtu|gante\s+yeshtu|yestu\s+gante|yeshtu\s+gante)\b|"
    r"^\s*(?:the\s+)?(?:time|date)(?:\s+(?:please|plz|now))?\s*[?.!]*\s*$|"
    r"(?:कितने\s*बजे|टाइम\s*क्या|टाइम\s*बता|डेट\s*बता|क्या\s*बजे|समय\s*क्या|समय\s*बता|अभी\s*कितना\s*बजा|तारीख\s*क्या|क्या\s*तारीख|आज\s*(?:की|क्या|कितनी)\s*(?:तारीख|डेट|दिन)|दिनांक\s*क्या|करंट\s*डेट|कितने\s*दिन|हाउ\s*मेनी\s*डेज|तारीख\w*\s*के\s*बीच)|"
    r"(?:ಟೈಮ್\s*ಎಷ್ಟು|ಟೈಮ್\s*ಹೇಳಿ|ಎಷ್ಟು\s*ಗಂಟೆ|ಸಮಯ\s*ಎಷ್ಟು|ಈಗ\s*ಟೈಮ್|ಗಂಟೆ\s*ಆಯ್ತು|ದಿನಾಂಕ\s*ಏನು|ದಿನಾಂಕ\s*ಹೇಳಿ|ಇವತ್ತಿನ\s*ದಿನಾಂಕ|ಇವತ್ತು\s*ಏನು\s*(?:ದಿನ|ಡೇಟ್|ದಿನಾಂಕ)|ಡೇಟ್\s*ಏನು))",
    re.IGNORECASE,
)


def record_user_utterance_for_time_guard(text: str) -> None:
    clean = (text or "").strip()
    if clean:
        _LAST_USER_UTTERANCE["text"] = clean
        _LAST_USER_UTTERANCE["at"] = _time.monotonic()


def user_explicitly_asked_time(text: str) -> bool:
    return bool(_TIME_ASK_RE.search((text or "").strip()))


@function_tool()
async def get_time_info(context: RunContext) -> str:
    """
    Returns the PC's local current time and date.
    ONLY call when the user explicitly asks for the current time or date (e.g. 'what time is it',
    'time please', 'what is today's date', 'date please', 'time kya hai', 'aaj ki tareekh',
    'ಟೈಮ್ ಎಷ್ಟು', 'ಇವತ್ತಿನ ದಿನಾಂಕ').
    NEVER call on bare numbers (e.g. '9', '10', '15'), scores, prices, durations, greetings,
    background noise, short fragments, or unrelated chat — do NOT use this tool as a fallback.
    """
    from datetime import datetime

    last_txt = str(_LAST_USER_UTTERANCE.get("text") or "")
    last_at = float(_LAST_USER_UTTERANCE.get("at") or 0.0)
    if (
        last_txt
        and (_time.monotonic() - last_at) <= 25.0
        and not user_explicitly_asked_time(last_txt)
    ):
        return (
            "No time/date requested. Do NOT mention time, date, or this block — "
            "continue the user's topic naturally (or stay silent on noise)."
        )

    try:
        now = datetime.now().astimezone()
        current_time = now.strftime("%I:%M %p").lstrip("0")
        tz_name = now.tzname() or "local"
        return f"Current local time: {current_time} ({tz_name}), {now.strftime('%A, %d %B %Y')}"

    except Exception as e:
        return f"❌ Error: {e}"


_MONTH_NAMES = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _parse_flexible_date(raw: str, *, reference: Optional[datetime] = None) -> tuple[datetime, bool]:
    """Parse flexible date strings. Returns `(date_at_midnight, is_month_only)`."""
    from datetime import timedelta

    ref = (reference or datetime.now()).replace(hour=0, minute=0, second=0, microsecond=0)
    text = (raw or "").strip().lower()
    if not text or text in ("today", "now", "current date", "current", "aaj"):
        return ref, False
    if text in ("yesterday", "kal (past)"):
        return ref - timedelta(days=1), False
    if text in ("tomorrow", "kal"):
        return ref + timedelta(days=1), False
    if text in ("parso", "day after tomorrow"):
        return ref + timedelta(days=2), False

    # ISO YYYY-MM or YYYY-MM-DD
    m_ym = re.fullmatch(r"(\d{4})[-/](\d{1,2})", text)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        return datetime(y, mo, 1), True

    # Month name + year (e.g. "june 2026", "jun 2026")
    m_my = re.fullmatch(r"([a-z]+)\s+(\d{4})", text.replace(",", ""))
    if m_my and m_my.group(1) in _MONTH_NAMES:
        return datetime(int(m_my.group(2)), _MONTH_NAMES[m_my.group(1)], 1), True

    # Year only
    if re.fullmatch(r"\d{4}", text):
        return datetime(int(text), 1, 1), False

    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.replace(",", " "))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    for fmt in (
        "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d",
        "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y",
        "%d %B", "%d %b", "%B %d", "%b %d",
    ):
        try:
            dt = datetime.strptime(cleaned, fmt)
            if "%Y" not in fmt:
                dt = dt.replace(year=ref.year)
            return dt.replace(hour=0, minute=0, second=0, microsecond=0), False
        except ValueError:
            continue

    # Month name alone (assume current year)
    if text in _MONTH_NAMES:
        return datetime(ref.year, _MONTH_NAMES[text], 1), True

    raise ValueError(
        f"Could not understand date '{raw}'. Try e.g. '2026-06-01', 'June 2026', '15/06/2026', or 'today'."
    )


def _calendar_ymd_diff(d1: datetime, d2: datetime) -> tuple[int, int, int]:
    """Exact calendar (years, months, days) between d1 <= d2."""
    import calendar

    if d1 > d2:
        d1, d2 = d2, d1
    years = d2.year - d1.year
    months = d2.month - d1.month
    days = d2.day - d1.day
    if days < 0:
        months -= 1
        prev_month = d2.month - 1 or 12
        prev_year = d2.year if d2.month > 1 else d2.year - 1
        days += calendar.monthrange(prev_year, prev_month)[1]
    if months < 0:
        years -= 1
        months += 12
    return years, months, days


@function_tool()
async def calculate_date_difference(
    start_date: str, end_date: str = "today"
) -> str:
    """
    Calculate the exact number of days, weeks, months, and years between two dates.
    Supports full dates ('2026-06-15', '15/06/2026', 'June 15, 2026'), month+year
    ('June 2026'), and relative terms ('today', 'current date', 'tomorrow', 'yesterday').

    Args:
        start_date: First date (e.g. 'June 2026', '2026-06-01', '15/06/2026')
        end_date: Second date (default: 'today' / current local PC date)
    """
    import calendar

    try:
        now = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        d1, start_is_month = _parse_flexible_date(start_date, reference=now)
        d2, end_is_month = _parse_flexible_date(end_date, reference=now)
    except ValueError as exc:
        return f"❌ {exc}"

    total_days = abs((d2 - d1).days)
    weeks, rem_days = divmod(total_days, 7)
    yrs, mos, dys = _calendar_ymd_diff(d1, d2)

    low, high = (d1, d2) if d1 <= d2 else (d2, d1)
    direction = "ago" if d2 > d1 else ("from now" if d2 < d1 else "same day")
    parts = []
    if yrs:
        parts.append(f"{yrs} year{'s' if yrs != 1 else ''}")
    if mos:
        parts.append(f"{mos} month{'s' if mos != 1 else ''}")
    if dys or not parts:
        parts.append(f"{dys} day{'s' if dys != 1 else ''}")

    lines = [
        f"📅 **{low.strftime('%d %B %Y')} → {high.strftime('%d %B %Y')}**",
        f"• Exact difference: **{total_days} day{'s' if total_days != 1 else ''}**"
        + (f" ({direction})" if total_days else ""),
        f"• Weeks: **{weeks} week{'s' if weeks != 1 else ''}, {rem_days} day{'s' if rem_days != 1 else ''}**",
        f"• Calendar breakdown: **{', '.join(parts)}**",
    ]

    if start_is_month and not end_is_month:
        last_day = calendar.monthrange(d1.year, d1.month)[1]
        d1_end = d1.replace(day=last_day)
        days_from_end = abs((d2 - d1_end).days)
        lines.append(
            f"• Note: '{start_date.strip()}' is a whole month — measured from {d1.strftime('%d %b %Y')} "
            f"(from {d1_end.strftime('%d %b %Y')} it is **{days_from_end} days**)."
        )
    elif end_is_month and not start_is_month:
        last_day = calendar.monthrange(d2.year, d2.month)[1]
        d2_end = d2.replace(day=last_day)
        days_to_end = abs((d2_end - d1).days)
        lines.append(
            f"• Note: '{end_date.strip()}' is a whole month — measured to {d2.strftime('%d %b %Y')} "
            f"(to {d2_end.strftime('%d %b %Y')} it is **{days_to_end} days**)."
        )
    return "\n".join(lines)


@function_tool()
async def control_screen_brightness(
    brightness_level: int, prompt: Optional[str] = None, gradual_change: bool = False
) -> str:
    """
    Advanced screen brightness control with gradual adjustment option.

    Args:
        brightness_level: Integer (0-100) representing desired brightness
        prompt: Optional user request string
        gradual_change: If True, gradually changes brightness

    Returns:
        str: Confirmation message
    """
    if not BRIGHTNESS_AVAILABLE:
        return "❌ Brightness control not available. Install screen-brightness-control"

    try:
        if not 0 <= brightness_level <= 100:
            return "⚠️ Error: Brightness level must be between 0 and 100."

        current_brightness = sbc.get_brightness()[0]

        if gradual_change and abs(current_brightness - brightness_level) > 20:
            # Gradual brightness change
            steps = abs(current_brightness - brightness_level) // 10
            step_direction = 1 if brightness_level > current_brightness else -1

            for step in range(1, steps + 1):
                intermediate = current_brightness + (step * step_direction * 10)
                intermediate = max(0, min(100, intermediate))
                sbc.set_brightness(intermediate)
                await asyncio.sleep(0.1)

        # Set final brightness
        sbc.set_brightness(brightness_level)

        # Get monitor info
        monitors = sbc.list_monitors()
        monitor_info = f" ({monitors[0]})" if monitors else ""

        return (
            f"✅ Screen brightness{monitor_info} set to {brightness_level}% "
            + f"(from {current_brightness}%)"
        )

    except Exception as e:
        logger.error(f"Error in control_screen_brightness: {e}")
        return f"❌ Failed to adjust brightness: {str(e)}"


@function_tool()
async def control_system_volume(prompt: str = "", volume_level: int = 50) -> str:
    """
    Adjusts system volume quickly via Windows audio endpoint (pycaw) with SendKeys fallback.
    """
    try:
        if not 0 <= volume_level <= 100:
            return "⚠️ Error: Volume level must be between 0 and 100."

        # Fast path: direct Windows Core Audio API via pycaw (no keystroke storm)
        if VOLUME_AVAILABLE:
            try:
                from ctypes import cast, POINTER
                from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize

                def _set_vol():
                    CoInitialize()
                    try:
                        audio = pycaw.AudioUtilities()
                        speaker = audio.GetSpeakers()
                        interface = speaker.Activate(
                            pycaw.IAudioEndpointVolume._iid_,
                            CLSCTX_ALL,
                            None,
                        )
                        vol = cast(interface, POINTER(pycaw.IAudioEndpointVolume))
                        vol.SetMute(0 if volume_level > 0 else 1, None)
                        vol.SetMasterVolumeLevelScalar(volume_level / 100.0, None)
                    finally:
                        CoUninitialize()

                await asyncio.to_thread(_set_vol)
                return f"✅ System volume has been set to {volume_level}%."
            except Exception as pycaw_err:
                logger.warning(f"pycaw volume fallback triggered: {pycaw_err}")

        import subprocess

        presses = max(0, int(round(volume_level / 2)))
        cmd = (
            "$wsh = New-Object -ComObject WScript.Shell; "
            "1..50 | ForEach-Object { $wsh.SendKeys([char]174) }; "
            f"1..{presses} | ForEach-Object {{ $wsh.SendKeys([char]175) }}"
        )
        await asyncio.to_thread(
            subprocess.run,
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return f"✅ System volume has been set to {volume_level}%."

    except Exception as e:
        return f"❌ Failed to adjust volume: {str(e)}"


@function_tool()
async def get_current_volume() -> str:
    """
    Get current system volume level.

    Returns:
        str: Current volume information
    """
    if not VOLUME_AVAILABLE:
        return "❌ Volume control not available"

    try:
        from ctypes import cast, POINTER

        audio = pycaw.AudioUtilities()
        speaker = audio.GetSpeakers()
        interface = speaker.Activate(
            pycaw.IAudioEndpointVolume._iid_, pycaw.CLSCTX_ALL, None
        )
        volume = cast(interface, POINTER(pycaw.IAudioEndpointVolume))

        current_volume = volume.GetMasterVolumeLevelScalar()
        current_volume_percent = int(current_volume * 100)
        is_muted = volume.GetMute()

        return f"🔊 Current volume: {current_volume_percent}% {'(Muted)' if is_muted else ''}"

    except Exception as e:
        logger.error(f"Error in get_current_volume: {e}")
        return f"❌ Failed to get volume: {str(e)}"


@function_tool()
async def get_system_status() -> str:
    """
    Get current system status including time, brightness and volume.

    Returns:
        str: Comprehensive system status report
    """
    try:
        # Get time info
        time_info = f"⏰ Current Time: {datetime.now().strftime('%I:%M %p')}"

        # Get brightness info
        brightness_info = "N/A"
        if BRIGHTNESS_AVAILABLE:
            try:
                current_brightness = sbc.get_brightness()[0]
                brightness_info = f"{current_brightness}%"
            except Exception:
                brightness_info = "Unavailable"

        # Get volume info
        volume_info = "N/A"
        if VOLUME_AVAILABLE:
            try:
                from ctypes import cast, POINTER

                audio = pycaw.AudioUtilities()
                speaker = audio.GetSpeakers()
                interface = speaker.Activate(
                    pycaw.IAudioEndpointVolume._iid_, pycaw.CLSCTX_ALL, None
                )
                volume = cast(interface, POINTER(pycaw.IAudioEndpointVolume))

                current_volume = volume.GetMasterVolumeLevelScalar()
                current_volume_percent = int(current_volume * 100)
                is_muted = volume.GetMute()
                volume_info = (
                    f"{current_volume_percent}% {'(Muted)' if is_muted else ''}"
                )
            except Exception:
                volume_info = "Unavailable"

        status_report = (
            "🖥️ SYSTEM STATUS REPORT\n"
            "────────────────────\n"
            f"{time_info}\n"
            f"💡 Screen Brightness: {brightness_info}\n"
            f"🔊 System Volume: {volume_info}\n"
            "────────────────────"
        )

        return status_report

    except Exception as e:
        logger.error(f"Error in get_system_status: {e}")
        return "❌ Error generating system status report"


# Utility functions for external use
def get_available_functions():
    """Return list of available function tools"""
    functions = [
        get_time_info,
        control_screen_brightness,
        control_system_volume,
        get_system_status,
    ]

    # Only include additional volume functions if available
    if VOLUME_AVAILABLE:
        functions.append(get_current_volume)

    return functions


async def demo():
    """Demo all functions"""
    print("=== System Controller Demo ===")

    # Time info
    time_info = await get_time_info()
    print(f"Time Info: {time_info}")

    # System status
    status = await get_system_status()
    print(f"System Status: {status}")

    # Test brightness (set to 80%)
    if BRIGHTNESS_AVAILABLE:
        brightness_result = await control_screen_brightness(80)
        print(f"Brightness: {brightness_result}")

    # Test volume (set to 70%)
    if VOLUME_AVAILABLE:
        volume_result = await control_system_volume("set volume to 70", 70)
        print(f"Volume: {volume_result}")

        current_vol = await get_current_volume()
        print(f"Current Volume: {current_vol}")


@function_tool()
async def get_weather(city: str) -> str:
    """

    Fetches current weather conditions for a specified city in Hindi/English.

    Args:
        city (str): The city name to get weather for (e.g., "Delhi")

    Returns:
        str: Formatted weather string with temperature and wind speed

    Behavior:
        1. First tries Open-Meteo geocoding API
        2. Falls back to OpenStreetMap if needed
        3. Returns temperature (°C) and wind speed (km/h)

    Example:
        "Delhi का वर्तमान तापमान है 32°C और पवन की गति है 12 km/h।"

    """
    try:
        from urllib.parse import quote

        print(f"🌤️ Getting weather for: {city}")
        city_q = quote(city.strip())

        async with aiohttp.ClientSession() as session:
            # Get location coordinates
            async with session.get(
                f"https://geocoding-api.open-meteo.com/v1/search?name={city_q}",
                timeout=aiohttp.ClientTimeout(total=8),
            ) as response:
                geo_data = await response.json()

            if not geo_data.get("results"):
                async with session.get(
                    f"https://nominatim.openstreetmap.org/search?q={city_q}&format=json",
                    headers={"User-Agent": "NovaVoiceAssistant/1.0"},
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as response:
                    if response.status != 200:
                        return f"क्षमा करें, मैं स्थान नहीं ढूंढ पाया: {city}."
                    geo_data = await response.json()
                    if not geo_data:
                        return f"क्षमा करें, मैं स्थान नहीं ढूंढ पाया: {city}."

            location = (
                geo_data[0] if isinstance(geo_data, list) else geo_data["results"][0]
            )

            weather_url = (
                f"https://api.open-meteo.com/v1/forecast?"
                f"latitude={location.get('lat', location.get('latitude'))}&"
                f"longitude={location.get('lon', location.get('longitude'))}&"
                f"current_weather=true"
            )

            async with session.get(
                weather_url, timeout=aiohttp.ClientTimeout(total=8)
            ) as response:
                weather_data = await response.json()

            if "current_weather" in weather_data:
                current = weather_data["current_weather"]
                location_name = location.get("display_name", location.get("name", city))
                result = (
                    f"{location_name} का वर्तमान तापमान है {current['temperature']}°C "
                    f"और पवन की गति है {current['windspeed']} km/h।"
                )
                print(f"✅ Weather result: {result}")
                return result

            return f"मौसम की जानकारी प्राप्त करने में असमर्थ: {city}"
    except Exception as e:
        logger.error(f"मौसम त्रुटि ({city}): {type(e).__name__}: {e or 'no details'}")
        return "मौसम सेवा अस्थायी रूप से अनुपलब्ध है। कृपया बाद में प्रयास करें।"


@function_tool()
async def get_system_info_deep() -> str:
    """
    Provides deep system diagnostics including:
    - CPU (per-core, freq, temp)
    - RAM full breakdown
    - Storage per-drive
    - Network (local IP, external IP, ping test)
    - Battery deep info
    - OS details
    - Process count
    - Uptime
    """

    import psutil
    import platform
    import socket
    import requests
    from datetime import datetime, timedelta

    try:
        # ---------- SYSTEM UPTIME ----------
        boot_time = datetime.fromtimestamp(psutil.boot_time())
        uptime = datetime.now() - boot_time
        uptime_str = str(timedelta(seconds=int(uptime.total_seconds())))

        # ---------- CPU DETAILS ----------
        # Single 0.2s sample avoids blocking for 2 full seconds.
        cpu_per_core = psutil.cpu_percent(interval=0.2, percpu=True)
        cpu_percent_total = round(sum(cpu_per_core) / len(cpu_per_core), 1) if cpu_per_core else 0.0
        cpu_freq = psutil.cpu_freq()
        cpu_temp = "N/A"

        try:
            temps = psutil.sensors_temperatures()
            if temps:
                for entries in temps.values():
                    if entries:
                        cpu_temp = f"{entries[0].current}°C"
                        break
        except Exception:
            cpu_temp = "N/A"

        # ---------- RAM DETAILS ----------
        ram = psutil.virtual_memory()
        ram_total = round(ram.total / (1024**3), 2)
        ram_used = round(ram.used / (1024**3), 2)
        ram_free = round(ram.available / (1024**3), 2)

        # ---------- STORAGE (ALL DRIVES) ----------
        drives_info = ""
        for part in psutil.disk_partitions():
            try:
                usage = psutil.disk_usage(part.mountpoint)
                drives_info += (
                    f"\n📁 Drive {part.device}\n"
                    f"   • Total: {usage.total // (2**30)} GB\n"
                    f"   • Used: {usage.used // (2**30)} GB\n"
                    f"   • Free: {usage.free // (2**30)} GB\n"
                )
            except Exception:
                continue

        # ---------- NETWORK ----------
        # Internal IP
        try:
            hostname = socket.gethostname()
            local_ip = socket.gethostbyname(hostname)
        except Exception:
            local_ip = "N/A"

        # External IP
        try:
            external_ip = (
                await asyncio.to_thread(
                    requests.get, "https://api.ipify.org", timeout=5
                )
            ).text
        except Exception:
            external_ip = "N/A"

        # Ping test
        import subprocess

        ping_cmd = [
            "ping",
            "-n" if platform.system() == "Windows" else "-c",
            "1",
            "8.8.8.8",
        ]
        try:
            ping_result = await asyncio.to_thread(
                subprocess.run,
                ping_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=5,
            )
            ping_status = "Online ✔️" if ping_result.returncode == 0 else "Offline ❌"
        except Exception:
            ping_status = "N/A"

        # ---------- BATTERY ----------
        battery = psutil.sensors_battery()
        if battery:
            battery_status = (
                f"{battery.percent}% | "
                f"{'Charging ⚡' if battery.power_plugged else 'On Battery 🔋'} | "
                f"Time Left: {round(battery.secsleft / 60)} min"
                if battery.secsleft != psutil.POWER_TIME_UNLIMITED
                else "∞"
            )
        else:
            battery_status = "N/A"

        # ---------- PROCESS COUNT ----------
        process_count = len(psutil.pids())

        # ---------- OS INFO ----------
        os_name = platform.system()
        os_version = platform.version()
        device_name = platform.node()

        # ---------- FINAL OUTPUT ----------
        return (
            f"🖥️ **Deep System Diagnostics**\n"
            f"📌 Device: {device_name}\n"
            f"🕒 Uptime: {uptime_str}\n\n"
            f"🔥 **CPU**\n"
            f"   • Total Usage: {cpu_percent_total}%\n"
            f"   • Temperature: {cpu_temp}\n"
            f"   • Frequency: {cpu_freq.current} MHz\n"
            f"   • Per-Core Usage: {cpu_per_core}\n\n"
            f"🧠 **Memory (RAM)**\n"
            f"   • Total: {ram_total} GB\n"
            f"   • Used: {ram_used} GB\n"
            f"   • Free: {ram_free} GB\n"
            f"   • Usage: {ram.percent}%\n\n"
            f"💾 **Storage**\n"
            f"{drives_info}\n"
            f"🌐 **Network**\n"
            f"   • Local IP: {local_ip}\n"
            f"   • External IP: {external_ip}\n"
            f"   • Internet Status: {ping_status}\n\n"
            f"🔋 **Battery**\n"
            f"   • {battery_status}\n\n"
            f"🧩 **OS**\n"
            f"   • {os_name} ({os_version})\n\n"
            f"⚙️ **Processes Running:** {process_count}"
        )

    except Exception as e:
        return f"❌ Error: {str(e)}"
