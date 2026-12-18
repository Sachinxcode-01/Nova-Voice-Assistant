import os
import asyncio
import aiohttp
import webbrowser
import urllib.parse
from typing import Literal
from livekit.agents import function_tool
import logging

logger = logging.getLogger(__name__)


@function_tool()
async def play_media(media_name: str, media_type: Literal["song", "video"] = "song") -> str:
    """
    Plays media content from YouTube.

    Args:
        media_name: Name of song/video to search
        media_type: Content type - 'song' or 'video' (default: 'song')

    Behavior:
        - Uses YouTube Data API if YOUTUBE_API_KEY is set (reads at call time)
        - Falls back to browser search if no key or API fails

    Returns:
        str: Confirmation message with title or error
    """
    try:
        print(f"🎵 Playing media: {media_name} (type: {media_type})")

        api_key = os.getenv("YOUTUBE_API_KEY", "").strip()

        # Build search query with proper URL encoding
        encoded_query = urllib.parse.quote_plus(media_name)

        if not api_key:
            # No API key - fall back to browser search
            search_url = f"https://www.youtube.com/results?search_query={encoded_query}"
            await asyncio.to_thread(webbrowser.open, search_url)
            return f"Opening YouTube for '{media_name}'..."

        # Use YouTube Data API
        # Search type based on media_type
        search_type = "video"  # Always video for playback

        api_url = (
            f"https://www.googleapis.com/youtube/v3/search"
            f"?part=snippet&q={encoded_query}&type={search_type}"
            f"&maxResults=1&key={api_key}"
        )

        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(api_url) as response:
                data = await response.json()

        items = data.get("items", [])
        if items:
            video = items[0]
            video_id = video.get("id", {}).get("videoId")

            if video_id:
                title = video.get("snippet", {}).get("title", media_name)
                watch_url = f"https://www.youtube.com/watch?v={video_id}"
                await asyncio.to_thread(webbrowser.open, watch_url)
                return f"🎵 Now playing: {title}"

        # No results - fall back to browser search
        search_url = f"https://www.youtube.com/results?search_query={encoded_query}"
        await asyncio.to_thread(webbrowser.open, search_url)
        return f"Opening YouTube for '{media_name}'..."

    except aiohttp.ClientError as e:
        logger.error(f"Network error: {e}")
        # Fall back to browser search on network error
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(media_name)}"
        await asyncio.to_thread(webbrowser.open, search_url)
        return f"Opening YouTube for '{media_name}'..."

    except Exception as e:
        logger.error(f"Media error: {e}")
        return f"❌ Error playing media: {str(e)}"