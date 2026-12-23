# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Tools/google_maps_tool.py, token_server Maps handlers, and voice rules."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompts
from Tools import google_maps_tool as gmaps


def _encode_polyline(points: list[tuple[float, float]]) -> str:
    out: list[str] = []
    prev_lat = 0
    prev_lng = 0
    for lat, lng in points:
        ilat = round(lat * 1e5)
        ilng = round(lng * 1e5)
        for delta in (ilat - prev_lat, ilng - prev_lng):
            val = ~(delta << 1) if delta < 0 else (delta << 1)
            while val >= 0x20:
                out.append(chr((0x20 | (val & 0x1F)) + 63))
                val >>= 5
            out.append(chr(val + 63))
        prev_lat, prev_lng = ilat, ilng
    return "".join(out)


class TestGeometryAndHandoff(unittest.TestCase):
    def test_decode_polyline_round_trip(self) -> None:
        pts = [(12.9716, 77.5946), (12.9352, 77.6245), (12.8452, 77.6602)]
        decoded = gmaps.decode_polyline(_encode_polyline(pts))
        self.assertEqual(len(decoded), len(pts))
        for (elat, elng), (alat, alng) in zip(pts, decoded):
            self.assertAlmostEqual(elat, alat, places=4)
            self.assertAlmostEqual(elng, alng, places=4)

    def test_point_to_polyline_distance(self) -> None:
        route = [(12.9716, 77.5946), (12.9716, 77.6946)]
        on_line = gmaps.point_to_polyline_km(12.9716, 77.6446, route)
        off_line = gmaps.point_to_polyline_km(13.0216, 77.6446, route)
        self.assertLess(on_line, 0.05)
        self.assertGreater(off_line, 4.5)

    def test_deep_link_and_qr_fallback(self) -> None:
        url = gmaps.build_maps_deep_link(
            destination="Electronic City",
            origin="MG Road",
            waypoints=["Silk Board"],
            travel_mode="two_wheeler",
        )
        self.assertTrue(url.startswith("https://www.google.com/maps/dir/?api=1&"))
        self.assertIn("destination=Electronic+City", url)
        self.assertIn("origin=MG+Road", url)
        self.assertIn("waypoints=Silk", url)

        long_url = "https://www.google.com/maps/dir/?api=1&destination=" + ("X" * 180)
        data_url, target = gmaps.make_qr_svg_data_url(long_url, 12.8452, 77.6602)
        self.assertTrue(data_url.startswith("data:image/svg+xml;base64,"))
        self.assertEqual(target, "https://maps.google.com/?daddr=12.84520,77.66020")


class TestMapsToolsMocked(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_key = os.environ.get("GOOGLE_MAPS_API_KEY")
        os.environ["GOOGLE_MAPS_API_KEY"] = "test-maps-key"
        gmaps.reset_commute_alert_cache()

    def tearDown(self) -> None:
        if self._prev_key is None:
            os.environ.pop("GOOGLE_MAPS_API_KEY", None)
        else:
            os.environ["GOOGLE_MAPS_API_KEY"] = self._prev_key

    def test_search_places_emits_map_update_without_api_key(self) -> None:
        fake_places = [
            {
                "id": "p1",
                "name": "Third Wave Coffee",
                "address": "Church Street, Bengaluru",
                "lat": 12.9752,
                "lng": 77.6048,
                "rating": 4.6,
                "ratingCount": 1200,
                "category": "Cafe",
                "openNow": True,
                "priceLevel": "PRICE_LEVEL_MODERATE",
                "mapsUri": "https://maps.google.com/?cid=123",
                "streetViewUrl": "/maps/streetview?lat=12.975200&lng=77.604800&size=640x320",
                "reviews": [{"rating": 5, "text": "Great Wi-Fi and quiet corners."}],
            }
        ]
        emitted: list[dict] = []

        async def _capture(ev: dict) -> None:
            emitted.append(ev)

        with (
            patch.object(gmaps, "_fetch_places", new=AsyncMock(return_value=fake_places)),
            patch.object(gmaps, "_summarize_reviews_sync", return_value="4.6 stars — known for strong coffee and quiet Wi-Fi seating."),
            patch.object(gmaps, "emit_map_event", new=_capture),
        ):
            out = asyncio.run(gmaps.search_places("quiet cafe with Wi-Fi", open_now=True))

        self.assertIn("Third Wave Coffee", out)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["mode"], "places")
        self.assertNotIn("test-maps-key", str(emitted[0]))
        self.assertTrue(emitted[0]["qrDataUrl"].startswith("data:image/svg+xml;base64,"))

    def test_route_briefing_compares_toll_and_two_wheeler(self) -> None:
        primary = {
            "label": "Car (Fastest)",
            "travelMode": "DRIVE",
            "modeLabel": "Car",
            "avoidTolls": False,
            "hasTolls": True,
            "summary": "Elevated Expressway",
            "durationSec": 2400,
            "durationText": "40 min",
            "staticDurationSec": 1800,
            "trafficDelayMin": 10,
            "distanceMeters": 18200,
            "distanceText": "18.2 km",
            "encodedPolyline": "",
            "polylineSample": [[12.97, 77.59], [12.84, 77.66]],
            "start": {"lat": 12.97, "lng": 77.59},
            "end": {"lat": 12.84, "lng": 77.66},
        }
        toll_free = {**primary, "label": "Car (Toll-free)", "avoidTolls": True, "durationSec": 3000, "durationText": "50 min"}
        two_wheeler = {**primary, "label": "Two-wheeler", "travelMode": "TWO_WHEELER", "modeLabel": "Two-wheeler", "durationSec": 2100, "durationText": "35 min"}

        emitted: list[dict] = []

        async def _fake_fetch(_orig, _dest, _key, travel_mode="DRIVE", avoid_tolls=False, **_kw):
            if travel_mode == "TWO_WHEELER":
                return two_wheeler
            return toll_free if avoid_tolls else primary

        async def _capture(ev: dict) -> None:
            emitted.append(ev)

        with (
            patch.object(gmaps, "_fetch_route", new=_fake_fetch),
            patch.object(gmaps, "emit_map_event", new=_capture),
        ):
            msg = asyncio.run(gmaps.get_route_briefing("Electronic City", origin="MG Road"))

        self.assertIn("40 min", msg)
        self.assertIn("Toll-free route takes 10 min longer", msg)
        self.assertIn("Two-wheeler is 5 min faster", msg)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["mode"], "route")

    def test_find_along_route_filters_detour_minutes(self) -> None:
        poly = _encode_polyline([(12.9716, 77.5946), (12.9000, 77.6300), (12.8452, 77.6602)])
        base = {
            "durationSec": 1800,
            "durationText": "30 min",
            "distanceMeters": 15000,
            "distanceText": "15.0 km",
            "encodedPolyline": poly,
            "polylineSample": [[12.9716, 77.5946], [12.8452, 77.6602]],
            "start": {"lat": 12.9716, "lng": 77.5946},
            "end": {"lat": 12.8452, "lng": 77.6602},
        }
        stops = [
            {"id": "s1", "name": "Fast Pump", "address": "A", "lat": 12.901, "lng": 77.631, "rating": 4.4, "streetViewUrl": ""},
            {"id": "s2", "name": "Slow Pump", "address": "B", "lat": 12.902, "lng": 77.632, "rating": 4.8, "streetViewUrl": ""},
            {"id": "s3", "name": "Far Pump", "address": "C", "lat": 13.15, "lng": 77.95, "rating": 4.9, "streetViewUrl": ""},
        ]

        async def _fake_route(_orig, _dest, _key, intermediates=None, **_kw):
            if not intermediates:
                return base
            if intermediates[0] == "A":
                return {**base, "durationSec": 1980}  # +3 min
            return {**base, "durationSec": 2520}  # +12 min

        with (
            patch.object(gmaps, "_fetch_route", new=_fake_route),
            patch.object(gmaps, "_fetch_places", new=AsyncMock(return_value=stops)),
            patch.object(gmaps, "emit_map_event", new=AsyncMock()),
        ):
            res = asyncio.run(gmaps.find_along_route("petrol pump", "Electronic City", origin="MG Road", max_detour_minutes=5))

        self.assertIn("Fast Pump (+3 min", res)
        self.assertNotIn("Slow Pump", res)
        self.assertNotIn("Far Pump", res)

    def test_send_route_via_whatsapp_delegates(self) -> None:
        gmaps._LAST_MAP_STATE.clear()
        gmaps._LAST_MAP_STATE.update(
            {
                "title": "MG Road → Electronic City",
                "deepLink": "https://www.google.com/maps/dir/?api=1&destination=Electronic+City",
                "route": {"durationText": "38 min", "distanceText": "18 km"},
            }
        )
        fake_wa = AsyncMock(return_value="Sent to Rahul")
        with patch("Tools.send_whatsapp_message.send_whatsapp_message", new=fake_wa):
            res = asyncio.run(gmaps.send_route_via_whatsapp("Rahul", note="Leaving now"))
        self.assertEqual(res, "Sent to Rahul")
        call_kwargs = fake_wa.await_args.kwargs
        self.assertEqual(call_kwargs["contact"], "Rahul")
        self.assertIn("https://www.google.com/maps/dir/", call_kwargs["message"])

    def test_commute_alerts_skips_virtual_and_dedupes(self) -> None:
        now = datetime(2026, 12, 23, 15, 0)
        events = [
            {"title": "Standup", "when": "Wed 23 Dec 3:30 PM", "location": "https://meet.google.com/abc-xyz"},
            {"title": "Client Sync", "when": "Wed 23 Dec 4:00 PM", "location": "Electronic City Phase 1"},
        ]
        route = {
            "durationSec": 2700,
            "durationText": "45 min",
            "trafficDelayMin": 12,
            "distanceMeters": 18000,
            "distanceText": "18 km",
            "end": {"lat": 12.8452, "lng": 77.6602},
        }
        prev_ics = os.environ.get("GOOGLE_CALENDAR_ICS")
        os.environ["GOOGLE_CALENDAR_ICS"] = "https://calendar.google.com/calendar/ical/test.ics"
        try:
            with (
                patch("Tools.calendar_brief.read_calendar_range", return_value=events),
                patch.object(gmaps, "_fetch_route", new=AsyncMock(return_value=route)),
            ):
                first = asyncio.run(gmaps.check_upcoming_commute_alerts(origin="MG Road", now=now))
                second = asyncio.run(gmaps.check_upcoming_commute_alerts(origin="MG Road", now=now))
        finally:
            if prev_ics is None:
                os.environ.pop("GOOGLE_CALENDAR_ICS", None)
            else:
                os.environ["GOOGLE_CALENDAR_ICS"] = prev_ics

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["title"], "Client Sync")
        self.assertEqual(first[0]["leaveInMin"], 15)
        self.assertIn("heavy", first[0]["message"])
        self.assertEqual(second, [])

    def test_prompts_has_maps_voice_rules(self) -> None:
        instr = prompts.build_agent_instruction(window_title="Test")
        self.assertIn("MAPS, ROUTES & NAVIGATION:", instr)
        self.assertIn("NEVER read raw URLs", instr)
        self.assertIn("send_route_via_whatsapp", instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
