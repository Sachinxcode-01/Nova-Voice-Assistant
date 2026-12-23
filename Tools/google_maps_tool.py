"""Google Maps multimodal integration for Nova Voice Assistant.

Features:
- Places API (New) natural-language search + Gemini review/vibe summaries
- Photorealistic 3D destination fly-over events (<gmp-map-3d> in HUD)
- Routes API v2 traffic-aware briefings, toll/vehicle trade-offs & encoded polylines
- Along-route detour search (filters stops within max_detour_minutes)
- Proactive Calendar-to-Commute alert scanner (reads GOOGLE_CALENDAR_ICS events)
- Desktop-to-phone handoff (QR SVG via Tools/qr_svg.py + WhatsApp route sharing)
"""

from __future__ import annotations

import asyncio
import base64
import math
import os
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote, quote_plus

import httpx
from livekit.agents import function_tool

from Tools.nova_store import log_action, wrap_untrusted
from Tools.qr_svg import qr_svg

_PLACES_TEXT_URL = "https://places.googleapis.com/v1/places:searchText"
_ROUTES_COMPUTE_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
_PLACES_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.rating",
        "places.userRatingCount",
        "places.priceLevel",
        "places.primaryTypeDisplayName",
        "places.regularOpeningHours.openNow",
        "places.googleMapsUri",
        "places.reviews",
    ]
)
_ROUTES_FIELD_MASK = ",".join(
    [
        "routes.duration",
        "routes.staticDuration",
        "routes.distanceMeters",
        "routes.polyline.encodedPolyline",
        "routes.description",
        "routes.legs.startLocation",
        "routes.legs.endLocation",
        "routes.travelAdvisory.tollInfo",
    ]
)

_VIRTUAL_LOCATION_RE = re.compile(
    r"(?:https?://|zoom\.us|meet\.google\.com|teams\.microsoft\.com|"
    r"webex\.com|skype|discord\.gg|\bonline\b|\bvirtual\b|\bremote\b|\bphone\b|\bcall\b)",
    re.I,
)
_WHEN_RE = re.compile(
    r"(?:[A-Za-z]{3}\s+\d{1,2}\s+[A-Za-z]{3})\s+(\d{1,2}:\d{2}\s*[AP]M)",
    re.I,
)

_LAST_MAP_STATE: dict[str, Any] = {}
_ALERTED_EVENTS: set[tuple[str, str]] = set()


def _maps_api_key() -> str:
    return (
        os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
    )


def _gemini_api_key() -> str:
    return os.getenv("GOOGLE_API_KEY", "").strip()


def _bridge_url() -> str:
    return os.getenv("NOVA_BRIDGE_URL", "http://127.0.0.1:8787").rstrip("/")


def _default_origin() -> str:
    return (
        os.getenv("NOVA_HOME_ADDRESS", "").strip()
        or os.getenv("NOVA_HOME_CITY", "").strip()
        or os.getenv("USER_CITY", "").strip()
    )


def _parse_duration_sec(raw: str | int | float | None) -> int:
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(round(raw)))
    s = str(raw).strip().rstrip("s")
    try:
        return max(0, int(round(float(s))))
    except ValueError:
        return 0


def _format_duration(seconds: int) -> str:
    mins = max(1, round(seconds / 60)) if seconds > 0 else 0
    if mins < 60:
        return f"{mins} min"
    h, m = divmod(mins, 60)
    return f"{h} hr {m} min" if m else f"{h} hr"


def _format_distance(meters: int) -> str:
    if meters <= 0:
        return "0 km"
    if meters < 1000:
        return f"{meters} m"
    km = meters / 1000.0
    return f"{km:.1f} km" if km < 100 else f"{round(km)} km"


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode a Google encoded polyline string into [(lat, lng), ...]."""
    points: list[tuple[float, float]] = []
    if not encoded:
        return points
    idx = 0
    lat = 0
    lng = 0
    length = len(encoded)
    while idx < length:
        result = 0
        shift = 0
        while idx < length:
            b = ord(encoded[idx]) - 63
            idx += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        lat += ~(result >> 1) if (result & 1) else (result >> 1)

        result = 0
        shift = 0
        while idx < length:
            b = ord(encoded[idx]) - 63
            idx += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        lng += ~(result >> 1) if (result & 1) else (result >> 1)
        points.append((lat / 1e5, lng / 1e5))
    return points


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def point_to_polyline_km(
    lat: float, lng: float, poly: list[tuple[float, float]]
) -> float:
    """Return approximate minimum distance (km) from a point to a polyline."""
    if not poly:
        return float("inf")
    if len(poly) == 1:
        return _haversine_km(lat, lng, poly[0][0], poly[0][1])

    cos_lat = max(0.01, math.cos(math.radians(lat)))
    km_per_lat = 111.32
    km_per_lng = 111.32 * cos_lat
    px = lng * km_per_lng
    py = lat * km_per_lat

    best = float("inf")
    for i in range(len(poly) - 1):
        ax, ay = poly[i][1] * km_per_lng, poly[i][0] * km_per_lat
        bx, by = poly[i + 1][1] * km_per_lng, poly[i + 1][0] * km_per_lat
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        if denom == 0:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
        cx, cy = ax + t * dx, ay + t * dy
        dist = math.hypot(px - cx, py - cy)
        if dist < best:
            best = dist
    return best


def _coord_str(val: str | tuple[float, float] | dict[str, Any]) -> str:
    if isinstance(val, tuple) and len(val) == 2:
        return f"{val[0]:.5f},{val[1]:.5f}"
    if isinstance(val, dict) and "lat" in val and "lng" in val:
        return f"{float(val['lat']):.5f},{float(val['lng']):.5f}"
    return str(val or "").strip()


def build_maps_deep_link(
    destination: str | tuple[float, float] | dict[str, Any],
    origin: str | tuple[float, float] | dict[str, Any] = "",
    waypoints: list[str | tuple[float, float] | dict[str, Any]] | None = None,
    travel_mode: str = "driving",
) -> str:
    """Build a valid Google Maps navigation deep link."""
    mode_map = {
        "drive": "driving",
        "driving": "driving",
        "car": "driving",
        "two_wheeler": "driving",
        "two-wheeler": "driving",
        "bike": "driving",
        "motorcycle": "driving",
        "walk": "walking",
        "walking": "walking",
        "transit": "transit",
        "bicycle": "bicycling",
        "bicycling": "bicycling",
    }
    mode = mode_map.get((travel_mode or "driving").strip().lower(), "driving")
    dest_s = _coord_str(destination)
    parts = [f"api=1&destination={quote_plus(dest_s)}&travelmode={mode}"]
    orig_s = _coord_str(origin)
    if orig_s:
        parts.append(f"origin={quote_plus(orig_s)}")
    wps = [_coord_str(w) for w in (waypoints or []) if _coord_str(w)]
    if wps:
        parts.append(f"waypoints={quote(('|'.join(wps[:6])), safe='|,.-')}")
    return "https://www.google.com/maps/dir/?" + "&".join(parts)


def make_qr_svg_data_url(
    url: str,
    fallback_lat: float | None = None,
    fallback_lng: float | None = None,
) -> tuple[str, str]:
    """Return (qr_svg_markup, qr_target_url), keeping payload within qr_svg's 134-byte cap."""
    candidates = [url]
    if fallback_lat is not None and fallback_lng is not None:
        candidates.append(f"https://maps.google.com/?daddr={fallback_lat:.5f},{fallback_lng:.5f}")
        candidates.append(f"https://maps.google.com/?q={fallback_lat:.4f},{fallback_lng:.4f}")
    for cand in candidates:
        if len(cand.encode("utf-8")) <= 134:
            try:
                svg = qr_svg(cand, quiet=2, module_px=5)
                b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
                return f"data:image/svg+xml;base64,{b64}", cand
            except ValueError:
                continue
    return "", url


def _street_view_proxy_url(lat: float | None, lng: float | None) -> str:
    if lat is None or lng is None:
        return ""
    return f"/maps/streetview?lat={lat:.6f}&lng={lng:.6f}&size=640x320"


def _normalize_travel_mode(raw: str) -> str:
    m = (raw or "drive").strip().lower().replace("-", "_").replace(" ", "_")
    if m in ("two_wheeler", "twowheeler", "bike", "scooter", "motorcycle", "2wheeler"):
        return "TWO_WHEELER"
    if m in ("walk", "walking", "foot"):
        return "WALK"
    if m in ("transit", "bus", "metro", "train", "public"):
        return "TRANSIT"
    if m in ("bicycle", "cycling", "cycle"):
        return "BICYCLE"
    return "DRIVE"


def _mode_label(mode: str) -> str:
    return {
        "DRIVE": "Car",
        "TWO_WHEELER": "Two-wheeler",
        "WALK": "Walk",
        "TRANSIT": "Transit",
        "BICYCLE": "Bicycle",
    }.get(mode, mode.title())


def _extract_place_item(raw: dict[str, Any]) -> dict[str, Any]:
    loc = raw.get("location") or {}
    lat = loc.get("latitude")
    lng = loc.get("longitude")
    reviews_raw = raw.get("reviews") or []
    reviews = []
    for r in reviews_raw[:5]:
        txt = ((r.get("text") or {}).get("text") or "").strip()
        if txt:
            reviews.append(
                {
                    "rating": r.get("rating"),
                    "text": txt[:260],
                }
            )
    open_now = None
    hours = raw.get("regularOpeningHours")
    if isinstance(hours, dict) and "openNow" in hours:
        open_now = bool(hours.get("openNow"))
    return {
        "id": str(raw.get("id") or ""),
        "name": str((raw.get("displayName") or {}).get("text") or "Unnamed place"),
        "address": str(raw.get("formattedAddress") or ""),
        "lat": float(lat) if isinstance(lat, (int, float)) else None,
        "lng": float(lng) if isinstance(lng, (int, float)) else None,
        "rating": raw.get("rating"),
        "ratingCount": raw.get("userRatingCount") or 0,
        "category": str((raw.get("primaryTypeDisplayName") or {}).get("text") or ""),
        "openNow": open_now,
        "priceLevel": str(raw.get("priceLevel") or ""),
        "mapsUri": str(raw.get("googleMapsUri") or ""),
        "streetViewUrl": _street_view_proxy_url(lat, lng),
        "reviews": reviews,
    }


def _summarize_reviews_sync(place_name: str, rating: Any, reviews: list[dict[str, Any]]) -> str:
    """Synthesize a crisp 1-sentence vibe summary using Gemini (with graceful fallback)."""
    snippets = [r["text"] for r in reviews[:5] if r.get("text")]
    if not snippets:
        return f"Rated {rating} stars." if rating is not None else ""
    api_key = _gemini_api_key()
    if api_key:
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            joined = "\n".join(f"- ({r.get('rating', '?')}*) {r['text']}" for r in reviews[:5])
            prompt = (
                f"Summarize what visitors say about '{place_name}' (rating: {rating}) "
                "in ONE concise natural spoken sentence (under 24 words), mentioning key "
                "pros and one notable caveat if present. No URLs or markdown.\n"
                f"Reviews:\n{joined}"
            )
            model = os.getenv("GEMINI_VISION_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            resp = client.models.generate_content(model=model, contents=prompt)
            text = " ".join((getattr(resp, "text", "") or "").split()).strip()
            if text:
                return text[:220]
        except Exception:
            pass
    first = snippets[0].replace("\n", " ").strip()
    if len(first) > 110:
        first = first[:107].rstrip() + "…"
    return f"{rating} stars — visitors note: {first}" if rating is not None else first


async def emit_map_event(payload: dict[str, Any]) -> None:
    """Record latest map state and push a map_update WebSocket event via token_server."""
    global _LAST_MAP_STATE
    ev = dict(payload)
    ev["type"] = "map_update"
    ev.setdefault("ts", int(time.time() * 1000))
    ev.setdefault("autoOpen", True)
    _LAST_MAP_STATE = ev
    try:
        ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
        headers = {"X-Nova-IPC-Token": ipc_tok} if ipc_tok else None
        async with httpx.AsyncClient(timeout=1.5) as client:
            await client.post(f"{_bridge_url()}/agent/event", json=ev, headers=headers)
    except Exception:
        pass


def get_last_map_state() -> dict[str, Any]:
    return dict(_LAST_MAP_STATE)


def _route_request_body(
    origin: str,
    destination: str,
    travel_mode: str = "DRIVE",
    avoid_tolls: bool = False,
    intermediates: list[str] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "origin": {"address": origin},
        "destination": {"address": destination},
        "travelMode": travel_mode,
        "languageCode": "en-US",
        "units": "METRIC",
    }
    if travel_mode in ("DRIVE", "TWO_WHEELER"):
        body["routingPreference"] = "TRAFFIC_AWARE"
        if avoid_tolls:
            body["routeModifiers"] = {"avoidTolls": True}
    if intermediates:
        body["intermediates"] = [{"address": w} for w in intermediates[:5]]
    return body


def _parse_route_response(data: dict[str, Any], label: str, travel_mode: str, avoid_tolls: bool = False) -> dict[str, Any] | None:
    routes = data.get("routes") or []
    if not routes:
        return None
    r = routes[0]
    dur_s = _parse_duration_sec(r.get("duration"))
    static_s = _parse_duration_sec(r.get("staticDuration")) or dur_s
    dist_m = int(r.get("distanceMeters") or 0)
    poly_enc = str((r.get("polyline") or {}).get("encodedPolyline") or "")
    poly_pts = decode_polyline(poly_enc)
    legs = r.get("legs") or []
    start_lat = start_lng = end_lat = end_lng = None
    if legs:
        sl = ((legs[0].get("startLocation") or {}).get("latLng") or {})
        el = ((legs[-1].get("endLocation") or {}).get("latLng") or {})
        start_lat, start_lng = sl.get("latitude"), sl.get("longitude")
        end_lat, end_lng = el.get("latitude"), el.get("longitude")
    if (end_lat is None or end_lng is None) and poly_pts:
        end_lat, end_lng = poly_pts[-1]
    if (start_lat is None or start_lng is None) and poly_pts:
        start_lat, start_lng = poly_pts[0]
    toll_info = (r.get("travelAdvisory") or {}).get("tollInfo") or {}
    has_tolls = bool(toll_info.get("estimatedPrice"))
    return {
        "label": label,
        "travelMode": travel_mode,
        "modeLabel": _mode_label(travel_mode),
        "avoidTolls": avoid_tolls,
        "hasTolls": has_tolls,
        "summary": str(r.get("description") or "").strip(),
        "durationSec": dur_s,
        "durationText": _format_duration(dur_s),
        "staticDurationSec": static_s,
        "trafficDelayMin": max(0, round((dur_s - static_s) / 60)),
        "distanceMeters": dist_m,
        "distanceText": _format_distance(dist_m),
        "encodedPolyline": poly_enc,
        "polylineSample": [[round(p[0], 5), round(p[1], 5)] for p in _downsample_polyline(poly_pts, 80)],
        "start": {"lat": start_lat, "lng": start_lng} if start_lat is not None and start_lng is not None else None,
        "end": {"lat": end_lat, "lng": end_lng} if end_lat is not None and end_lng is not None else None,
    }


def _downsample_polyline(points: list[tuple[float, float]], max_pts: int = 80) -> list[tuple[float, float]]:
    if len(points) <= max_pts:
        return points
    step = (len(points) - 1) / (max_pts - 1)
    return [points[round(i * step)] for i in range(max_pts)]


async def _fetch_places(
    query: str,
    api_key: str,
    location_bias: tuple[float, float] | None = None,
    radius_m: float = 8000.0,
    open_now: bool = False,
    max_results: int = 5,
) -> list[dict[str, Any]]:
    body: dict[str, Any] = {
        "textQuery": query,
        "maxResultCount": max(1, min(int(max_results or 5), 10)),
        "languageCode": "en",
    }
    if open_now:
        body["openNow"] = True
    if location_bias is not None:
        body["locationBias"] = {
            "circle": {
                "center": {"latitude": location_bias[0], "longitude": location_bias[1]},
                "radius": max(500.0, min(float(radius_m), 50000.0)),
            }
        }
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": _PLACES_FIELD_MASK,
    }
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(_PLACES_TEXT_URL, headers=headers, json=body)
        resp.raise_for_status()
        data = resp.json()
    return [_extract_place_item(p) for p in (data.get("places") or [])]


async def _fetch_route(
    origin: str,
    destination: str,
    api_key: str,
    travel_mode: str = "DRIVE",
    avoid_tolls: bool = False,
    label: str = "Primary",
    intermediates: list[str] | None = None,
) -> dict[str, Any] | None:
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": _ROUTES_FIELD_MASK,
    }
    body = _route_request_body(
        origin=origin,
        destination=destination,
        travel_mode=travel_mode,
        avoid_tolls=avoid_tolls,
        intermediates=intermediates,
    )
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(_ROUTES_COMPUTE_URL, headers=headers, json=body)
        resp.raise_for_status()
        return _parse_route_response(resp.json(), label=label, travel_mode=travel_mode, avoid_tolls=avoid_tolls)


def _format_tradeoff_note(primary: dict[str, Any], alt: dict[str, Any]) -> str:
    diff_min = round((alt["durationSec"] - primary["durationSec"]) / 60)
    if alt.get("avoidTolls"):
        if diff_min > 0:
            return f"Toll-free route takes {diff_min} min longer ({alt['durationText']}, {alt['distanceText']})."
        if diff_min < 0:
            return f"Toll-free route is {abs(diff_min)} min faster ({alt['durationText']}, {alt['distanceText']})."
        return f"Toll-free route takes about the same time ({alt['durationText']})."
    if diff_min < 0:
        return f"{alt['modeLabel']} is {abs(diff_min)} min faster ({alt['durationText']})."
    if diff_min > 0:
        return f"{alt['modeLabel']} takes {diff_min} min longer ({alt['durationText']})."
    return f"{alt['modeLabel']} takes about the same time ({alt['durationText']})."


@function_tool()
async def search_places(
    query: str,
    location_bias: str = "",
    open_now: bool = False,
    max_results: int = 5,
) -> str:
    """Search places with Google Places API (New), summarize top reviews, and show them in the HUD Maps drawer."""
    clean_query = (query or "").strip()
    if not clean_query:
        return "Please tell me what kind of place you want to find."
    api_key = _maps_api_key()
    if not api_key:
        return "Google Maps isn't configured yet — set GOOGLE_MAPS_API_KEY (or enable Places API on GOOGLE_API_KEY)."

    full_query = f"{clean_query} near {location_bias.strip()}" if location_bias.strip() else clean_query
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("maps")
    try:
        places = await _fetch_places(full_query, api_key, open_now=open_now, max_results=max_results)
    except Exception as exc:
        return f"Couldn't search Google Places right now: {exc}"

    if not places:
        return f"No places found matching '{clean_query}'."

    # Synthesize review vibe for top 3 places in parallel (non-fatal on error)
    top = places[:3]
    summaries = await asyncio.gather(
        *[
            asyncio.to_thread(_summarize_reviews_sync, p["name"], p.get("rating"), p.get("reviews") or [])
            for p in top
        ]
    )
    for place, summary in zip(top, summaries):
        place["vibeSummary"] = summary
    for p in places:
        p.pop("reviews", None)

    lead = places[0]
    deep_link = lead.get("mapsUri") or build_maps_deep_link(
        (lead["lat"], lead["lng"]) if lead["lat"] is not None and lead["lng"] is not None else lead["name"]
    )
    qr_data_url, qr_target = make_qr_svg_data_url(deep_link, lead.get("lat"), lead.get("lng"))

    await emit_map_event(
        {
            "mode": "places",
            "title": clean_query,
            "center": {"lat": lead["lat"], "lng": lead["lng"]} if lead["lat"] is not None and lead["lng"] is not None else None,
            "zoom": 14,
            "places": places,
            "streetViewUrl": lead.get("streetViewUrl", ""),
            "deepLink": deep_link,
            "qrTarget": qr_target,
            "qrDataUrl": qr_data_url,
            "autoOpen": True,
        }
    )
    log_action("voice", "search_places", {"query": clean_query}, f"{len(places)} results")
    brief_items = [
        {
            "name": p["name"],
            "rating": p.get("rating"),
            "ratingCount": p.get("ratingCount"),
            "openNow": p.get("openNow"),
            "address": p.get("address"),
            "vibeSummary": p.get("vibeSummary", ""),
        }
        for p in places
    ]
    return wrap_untrusted("Google Places", brief_items)


@function_tool()
async def preview_place_3d(place_query: str) -> str:
    """Open an interactive photorealistic 3D destination fly-over and Street View card in the HUD Maps drawer."""
    clean = (place_query or "").strip()
    if not clean:
        return "Which place would you like to preview in 3D?"
    api_key = _maps_api_key()
    if not api_key:
        return "Google Maps isn't configured yet — set GOOGLE_MAPS_API_KEY (or enable Places API on GOOGLE_API_KEY)."

    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("maps")
    try:
        places = await _fetch_places(clean, api_key, max_results=1)
    except Exception as exc:
        return f"Couldn't load the 3D preview right now: {exc}"
    if not places:
        return f"Couldn't find '{clean}' on Google Maps."

    lead = places[0]
    vibe = await asyncio.to_thread(
        _summarize_reviews_sync, lead["name"], lead.get("rating"), lead.get("reviews") or []
    )
    lead["vibeSummary"] = vibe
    lead.pop("reviews", None)

    deep_link = lead.get("mapsUri") or build_maps_deep_link(
        (lead["lat"], lead["lng"]) if lead["lat"] is not None and lead["lng"] is not None else lead["name"]
    )
    qr_data_url, qr_target = make_qr_svg_data_url(deep_link, lead.get("lat"), lead.get("lng"))

    await emit_map_event(
        {
            "mode": "preview_3d",
            "title": lead["name"],
            "subtitle": lead.get("address", ""),
            "center": {"lat": lead["lat"], "lng": lead["lng"]} if lead["lat"] is not None and lead["lng"] is not None else None,
            "camera": {"range": 650, "tilt": 62, "heading": 25},
            "places": [lead],
            "streetViewUrl": lead.get("streetViewUrl", ""),
            "deepLink": deep_link,
            "qrTarget": qr_target,
            "qrDataUrl": qr_data_url,
            "autoOpen": True,
        }
    )
    log_action("voice", "preview_place_3d", {"place": clean}, lead["name"])
    rating_note = f" Rated {lead['rating']} stars." if lead.get("rating") is not None else ""
    vibe_note = f" {vibe}" if vibe else ""
    return f"Showing a 3D fly-over of {lead['name']}.{rating_note}{vibe_note}"


@function_tool()
async def get_route_briefing(
    destination: str,
    origin: str = "",
    travel_mode: str = "drive",
    compare_options: bool = True,
) -> str:
    """Compute a live-traffic route, compare toll/vehicle trade-offs, push the HUD map + QR code, and return a spoken briefing."""
    dest = (destination or "").strip()
    if not dest:
        return "Where are you heading?"
    orig = (origin or _default_origin()).strip()
    if not orig:
        return "Please tell me your starting location, or set NOVA_HOME_CITY in Settings."
    api_key = _maps_api_key()
    if not api_key:
        return "Google Maps isn't configured yet — set GOOGLE_MAPS_API_KEY (or enable Routes API on GOOGLE_API_KEY)."

    mode = _normalize_travel_mode(travel_mode)
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("maps")
    try:
        primary = await _fetch_route(orig, dest, api_key, travel_mode=mode, label=f"{_mode_label(mode)} (Fastest)")
    except Exception as exc:
        return f"Couldn't calculate that route right now: {exc}"
    if not primary:
        return f"No route found from {orig} to {dest}."

    alternatives: list[dict[str, Any]] = []
    tradeoffs: list[str] = []
    if compare_options and mode in ("DRIVE", "TWO_WHEELER"):
        alt_coros = [
            _fetch_route(orig, dest, api_key, travel_mode=mode, avoid_tolls=True, label=f"{_mode_label(mode)} (Toll-free)"),
        ]
        other_mode = "TWO_WHEELER" if mode == "DRIVE" else "DRIVE"
        alt_coros.append(
            _fetch_route(orig, dest, api_key, travel_mode=other_mode, label=_mode_label(other_mode))
        )
        results = await asyncio.gather(*alt_coros, return_exceptions=True)
        for res in results:
            if isinstance(res, dict):
                alternatives.append(res)
                tradeoffs.append(_format_tradeoff_note(primary, res))

    end = primary.get("end") or {}
    end_lat, end_lng = end.get("lat"), end.get("lng")
    deep_link = build_maps_deep_link(dest, origin=orig, travel_mode=mode.lower())
    qr_data_url, qr_target = make_qr_svg_data_url(deep_link, end_lat, end_lng)

    await emit_map_event(
        {
            "mode": "route",
            "title": f"{orig} → {dest}",
            "origin": orig,
            "destination": dest,
            "center": {"lat": end_lat, "lng": end_lng} if end_lat is not None and end_lng is not None else None,
            "route": primary,
            "alternatives": alternatives,
            "tradeoffs": tradeoffs,
            "streetViewUrl": _street_view_proxy_url(end_lat, end_lng),
            "deepLink": deep_link,
            "qrTarget": qr_target,
            "qrDataUrl": qr_data_url,
            "autoOpen": True,
        }
    )
    log_action("voice", "get_route_briefing", {"origin": orig, "destination": dest, "mode": mode}, primary["durationText"])

    traffic_note = (
        f" (+{primary['trafficDelayMin']} min traffic delay)"
        if primary["trafficDelayMin"] >= 3
        else " (light traffic)"
    )
    summary_parts = [
        f"Route to {dest} by {_mode_label(mode).lower()}: {primary['durationText']} for {primary['distanceText']}{traffic_note}."
    ]
    if primary.get("summary"):
        summary_parts.append(f"Via {primary['summary']}.")
    summary_parts.extend(tradeoffs[:2])
    summary_parts.append("I opened the route and phone handoff QR in the Maps drawer.")
    return " ".join(summary_parts)


@function_tool()
async def find_along_route(
    query: str,
    destination: str,
    origin: str = "",
    max_detour_minutes: int = 5,
) -> str:
    """Find places along the route between origin and destination that add at most max_detour_minutes."""
    clean_query = (query or "").strip()
    dest = (destination or "").strip()
    if not clean_query or not dest:
        return "Tell me what stop you want to find and your destination."
    orig = (origin or _default_origin()).strip()
    if not orig:
        return "Please tell me your starting location, or set NOVA_HOME_CITY in Settings."
    api_key = _maps_api_key()
    if not api_key:
        return "Google Maps isn't configured yet — set GOOGLE_MAPS_API_KEY (or enable Places & Routes APIs)."

    max_detour = max(1, min(int(max_detour_minutes or 5), 30))
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("maps")
    try:
        base_route = await _fetch_route(orig, dest, api_key, travel_mode="DRIVE", label="Base route")
        if not base_route:
            return f"Couldn't find a base route from {orig} to {dest}."
        poly = decode_polyline(base_route.get("encodedPolyline") or "")
        mid = poly[len(poly) // 2] if poly else None
        candidates = await _fetch_places(clean_query, api_key, location_bias=mid, radius_m=10000.0, max_results=8)
    except Exception as exc:
        return f"Couldn't search along that route right now: {exc}"

    if not candidates:
        return f"No '{clean_query}' stops found along the way to {dest}."

    # Filter first by corridor proximity to the route polyline (fast, zero extra API calls)
    near: list[tuple[float, dict[str, Any]]] = []
    for p in candidates:
        if p.get("lat") is None or p.get("lng") is None:
            continue
        dist_km = point_to_polyline_km(p["lat"], p["lng"], poly)
        if dist_km <= max(2.0, max_detour * 0.6):
            p["corridorKm"] = round(dist_km, 2)
            near.append((dist_km, p))
    near.sort(key=lambda item: item[0])
    top_candidates = [item[1] for item in near[:4]]

    if not top_candidates:
        return f"None of the nearby '{clean_query}' options sit close enough to your route."

    # Verify actual detour duration with Routes API for top candidates
    base_sec = base_route["durationSec"]
    verified: list[dict[str, Any]] = []
    detour_checks = await asyncio.gather(
        *[
            _fetch_route(
                orig,
                dest,
                api_key,
                travel_mode="DRIVE",
                label=p["name"],
                intermediates=[p["address"] or f"{p['lat']},{p['lng']}"],
            )
            for p in top_candidates
        ],
        return_exceptions=True,
    )
    for place, detour_route in zip(top_candidates, detour_checks):
        if isinstance(detour_route, dict):
            detour_min = max(0, round((detour_route["durationSec"] - base_sec) / 60))
        else:
            # Estimate detour minutes conservatively from corridor distance (~2.5 min/km round trip)
            detour_min = max(1, round(place.get("corridorKm", 1.0) * 2.5))
        if detour_min <= max_detour:
            place["detourMinutes"] = detour_min
            place.pop("reviews", None)
            verified.append(place)

    verified.sort(key=lambda p: (p["detourMinutes"], -(p.get("rating") or 0)))
    if not verified:
        return f"No '{clean_query}' stops add {max_detour} minutes or less to your route to {dest}."

    best = verified[0]
    end = base_route.get("end") or {}
    deep_link = build_maps_deep_link(
        dest,
        origin=orig,
        waypoints=[(best["lat"], best["lng"])],
    )
    qr_data_url, qr_target = make_qr_svg_data_url(deep_link, end.get("lat"), end.get("lng"))

    await emit_map_event(
        {
            "mode": "route",
            "title": f"{clean_query} along route to {dest}",
            "origin": orig,
            "destination": dest,
            "center": {"lat": best["lat"], "lng": best["lng"]},
            "route": base_route,
            "places": verified,
            "streetViewUrl": best.get("streetViewUrl", ""),
            "deepLink": deep_link,
            "qrTarget": qr_target,
            "qrDataUrl": qr_data_url,
            "autoOpen": True,
        }
    )
    log_action("voice", "find_along_route", {"query": clean_query, "destination": dest}, f"{len(verified)} stops")
    lines = [
        f"{p['name']} (+{p['detourMinutes']} min" + (f", {p['rating']}★" if p.get("rating") else "") + ")"
        for p in verified[:3]
    ]
    return f"Found {len(verified)} stop(s) adding {max_detour} min or less toward {dest}: " + "; ".join(lines) + "."


@function_tool()
async def send_route_via_whatsapp(contact_name: str, note: str = "") -> str:
    """Send the active or most recent Google Maps route/place link to a contact via WhatsApp."""
    recipient = (contact_name or "").strip()
    if not recipient:
        return "Who should I send the route link to on WhatsApp?"
    state = get_last_map_state()
    deep_link = str(state.get("deepLink") or "").strip()
    if not deep_link:
        return "There's no active route or place yet. Ask me for a route or place first."

    title = str(state.get("title") or "Google Maps Route").strip()
    route = state.get("route") or {}
    eta = f" ({route['durationText']}, {route['distanceText']})" if route.get("durationText") else ""
    prefix = f"{note.strip()}\n" if (note or "").strip() else ""
    message = f"{prefix}{title}{eta}\n{deep_link}"

    from Tools.send_whatsapp_message import send_whatsapp_message

    result = await send_whatsapp_message(contact=recipient, message=message)
    log_action("voice", "send_route_via_whatsapp", {"contact": recipient}, title)
    return result


def _parse_event_start_today(when_str: str, now: datetime | None = None) -> datetime | None:
    ref = now or datetime.now()
    m = _WHEN_RE.search(when_str or "")
    if not m:
        return None
    t_raw = " ".join(m.group(1).upper().split())
    for fmt in ("%I:%M %p", "%I:%M%p"):
        try:
            parsed = datetime.strptime(t_raw, fmt).time()
            return datetime.combine(ref.date(), parsed)
        except ValueError:
            continue
    return None


def _is_physical_location(location: str) -> bool:
    loc = (location or "").strip()
    if len(loc) < 4:
        return False
    return not bool(_VIRTUAL_LOCATION_RE.search(loc))


async def check_upcoming_commute_alerts(
    origin: str = "",
    lookahead_minutes: int = 120,
    alert_window_minutes: int = 30,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Scan today's calendar for physical-location events and compute live-traffic departure alerts."""
    if not os.getenv("GOOGLE_CALENDAR_ICS", "").strip().startswith("https://"):
        return []
    api_key = _maps_api_key()
    orig = (origin or _default_origin()).strip()
    if not api_key or not orig:
        return []

    ref = now or datetime.now()
    try:
        from Tools.calendar_brief import read_calendar_range

        events = await asyncio.to_thread(read_calendar_range, "today", 1)
    except Exception:
        return []

    alerts: list[dict[str, Any]] = []
    for ev in events:
        title = str(ev.get("title") or "").strip()
        when_str = str(ev.get("when") or "").strip()
        location = str(ev.get("location") or "").strip()
        if not title or not _is_physical_location(location):
            continue
        key = (title, when_str)
        if key in _ALERTED_EVENTS:
            continue
        start_dt = _parse_event_start_today(when_str, now=ref)
        if start_dt is None:
            continue
        mins_until_event = (start_dt - ref).total_seconds() / 60.0
        if mins_until_event < 5 or mins_until_event > lookahead_minutes:
            continue

        try:
            route = await _fetch_route(orig, location, api_key, travel_mode="DRIVE", label=f"To {title}")
        except Exception:
            continue
        if not route:
            continue

        travel_min = max(1, round(route["durationSec"] / 60))
        leave_in_min = round(mins_until_event - travel_min)
        if leave_in_min <= alert_window_minutes:
            _ALERTED_EVENTS.add(key)
            end = route.get("end") or {}
            deep_link = build_maps_deep_link(location, origin=orig)
            qr_data_url, qr_target = make_qr_svg_data_url(deep_link, end.get("lat"), end.get("lng"))
            traffic_word = (
                "heavy"
                if route["trafficDelayMin"] >= 10
                else ("moderate" if route["trafficDelayMin"] >= 4 else "normal")
            )
            leave_phrase = "now" if leave_in_min <= 2 else f"in {leave_in_min} minutes"
            spoken = (
                f"Traffic toward {location} is {traffic_word} right now — "
                f"leave {leave_phrase} to make {title} at {start_dt.strftime('%I:%M %p').lstrip('0')}."
            )
            alert = {
                "title": title,
                "location": location,
                "when": when_str,
                "leaveInMin": max(0, leave_in_min),
                "travelDurationText": route["durationText"],
                "trafficDelayMin": route["trafficDelayMin"],
                "message": spoken,
                "mapEvent": {
                    "mode": "route",
                    "title": f"{title} · {location}",
                    "origin": orig,
                    "destination": location,
                    "center": {"lat": end.get("lat"), "lng": end.get("lng")} if end.get("lat") is not None else None,
                    "route": route,
                    "streetViewUrl": _street_view_proxy_url(end.get("lat"), end.get("lng")),
                    "deepLink": deep_link,
                    "qrTarget": qr_target,
                    "qrDataUrl": qr_data_url,
                    "commuteAlert": {
                        "title": title,
                        "pillText": f"Leave {leave_phrase}: {title[:22]}",
                        "message": spoken,
                        "leaveInMin": max(0, leave_in_min),
                    },
                    "autoOpen": True,
                },
            }
            alerts.append(alert)
    return alerts


def reset_commute_alert_cache() -> None:
    """Clear deduplicated commute alerts (used in tests or daily rollover)."""
    _ALERTED_EVENTS.clear()
