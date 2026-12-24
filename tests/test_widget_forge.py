# ruff: noqa: E402
"""Unit & HTTP integration tests for Live Widget Forge."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parent.parent
NOVA_UI = ROOT / "nova_ui"
for p in (str(ROOT), str(NOVA_UI)):
    if p not in sys.path:
        sys.path.insert(0, p)

from Tools import nova_store
from Tools import widget_forge as wf
from nova_ui import token_server as ts


class TestWidgetForge(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_widget_test_"))
        self.db_path = self.tmp / "nova.db"
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "NOVA_DB_PATH": str(self.db_path),
                "NOVA_BRIDGE_URL": "http://127.0.0.1:8787",
                "NOVA_IPC_TOKEN": "test-ipc-token",
            },
            clear=False,
        )
        self.env_patch.start()
        nova_store._INITIALIZED_DBS.clear()
        with wf._WIN_LOCK:
            wf._OPEN_WINDOWS.clear()
            wf._SPAWN_INDEX = 0

    def tearDown(self) -> None:
        self.env_patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sqlite_wal_schema_and_crud(self) -> None:
        rec = wf.save_widget(
            title="Pomodoro Timer",
            widget_type="timer",
            html_content="<html><body><div id='t'>25:00</div></body></html>",
            width=320,
            height=240,
            is_pinned=1,
        )
        self.assertTrue(rec["widget_id"].startswith("wg_"))

        # Confirm WAL mode and exact required columns exist in forged_widgets
        con = sqlite3.connect(str(self.db_path))
        try:
            mode = con.execute("PRAGMA journal_mode").fetchone()[0].lower()
            self.assertEqual(mode, "wal")
            cols = [row[1] for row in con.execute("PRAGMA table_info(forged_widgets)").fetchall()]
        finally:
            con.close()
        self.assertEqual(
            cols,
            ["widget_id", "title", "widget_type", "html_content", "width", "height", "is_pinned", "created_at"],
        )

        fetched = wf.get_widget(rec["widget_id"])
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["title"], "Pomodoro Timer")
        self.assertEqual(fetched["width"], 320)

        listed = wf.list_saved_widgets(include_html=False)
        self.assertEqual(len(listed), 1)
        self.assertNotIn("html_content", listed[0])

        found = wf.find_widget("pomodoro")
        self.assertEqual(found["widget_id"], rec["widget_id"])

        updated = wf.set_widget_pinned(rec["widget_id"], False)
        self.assertEqual(updated["is_pinned"], 0)

        with mock.patch.object(wf, "_emit_bridge_event"):
            self.assertTrue(wf.delete_widget(rec["widget_id"]))
        self.assertIsNone(wf.get_widget(rec["widget_id"]))

    def test_strip_external_cdns_and_fences(self) -> None:
        raw = """```html
        <!DOCTYPE html><html><head>
        <link rel="stylesheet" href="https://cdn.example.com/app.css">
        <script src="https://cdn.example.com/lib.js"></script>
        <style>@import url("https://fonts.googleapis.com/css2?family=Inter"); body{background:#0b0d12;}</style>
        </head><body><h1>Offline Widget</h1><script>console.log('ok')</script></body></html>
        ```"""
        cleaned = wf._sanitize_widget_html(raw, "Test")
        self.assertNotIn("cdn.example.com", cleaned)
        self.assertNotIn("fonts.googleapis.com", cleaned)
        self.assertNotIn("```", cleaned)
        self.assertIn("Offline Widget", cleaned)
        self.assertIn("console.log('ok')", cleaned)

    def test_infer_widget_type(self) -> None:
        self.assertEqual(wf.infer_widget_type("25 minute Pomodoro focus timer"), "timer")
        self.assertEqual(wf.infer_widget_type("days until launch countdown"), "countdown")
        self.assertEqual(wf.infer_widget_type("daily todo checklist"), "checklist")
        self.assertEqual(wf.infer_widget_type("weekly study schedule table"), "table")
        self.assertEqual(wf.infer_widget_type("quick scratchpad note"), "custom")
        self.assertEqual(wf.infer_widget_type("anything", "table"), "table")

    def test_staggered_window_launch_flags(self) -> None:
        fake_proc = mock.MagicMock()
        fake_proc.poll.return_value = None
        with mock.patch.object(wf, "_find_app_browser", return_value=("C:\\Chrome\\chrome.exe", "Chrome")), \
             mock.patch.object(wf.subprocess, "Popen", return_value=fake_proc) as popen_mock:
            wf._open_widget_window("wg_first123", 340, 260)
            wf._open_widget_window("wg_second456", 340, 260)

        self.assertEqual(popen_mock.call_count, 2)
        args1 = popen_mock.call_args_list[0].args[0]
        args2 = popen_mock.call_args_list[1].args[0]
        self.assertIn("--app=http://127.0.0.1:8787/widget/wg_first123", args1)
        self.assertIn("--window-size=340,260", args1)
        pos1 = [a for a in args1 if a.startswith("--window-position=")][0]
        pos2 = [a for a in args2 if a.startswith("--window-position=")][0]
        self.assertNotEqual(pos1, pos2)

    def test_forge_widget_groq_fallback(self) -> None:
        groq_payload = (
            '{"title":"Focus Timer","widget_type":"timer","width":330,"height":250,'
            '"html_content":"<!DOCTYPE html><html><body><div>25:00</div></body></html>"}'
        )
        with mock.patch.object(wf, "_call_gemini_text", side_effect=RuntimeError("429 quota")), \
             mock.patch.object(wf, "_call_groq_text", return_value=groq_payload), \
             mock.patch.object(wf, "_emit_bridge_event"), \
             mock.patch.object(wf, "_open_widget_window", return_value=True) as launch_mock:
            res = wf.forge_widget_sync("25 minute Pomodoro focus timer", launch=True)

        self.assertEqual(res["title"], "Focus Timer")
        self.assertTrue(res["launched"])
        launch_mock.assert_called_once()
        self.assertIsNotNone(wf.get_widget(res["widget_id"]))


class TestWidgetServerRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_widget_http_"))
        self.db_path = self.tmp / "nova.db"
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "NOVA_DB_PATH": str(self.db_path),
                "NOVA_IPC_TOKEN": "test-ipc-token",
            },
            clear=False,
        )
        self.env_patch.start()
        nova_store._INITIALIZED_DBS.clear()
        self._orig_ipc = ts._IPC_TOKEN
        ts._IPC_TOKEN = "test-ipc-token"

        self.widget = wf.save_widget(
            title='Breakout "Test" <Widget>',
            widget_type="timer",
            html_content=(
                "<!DOCTYPE html><html><head><title>X</title></head>"
                "<body><div id='t'>25:00</div>"
                "<script>try{window.parent.document.title='PWN';}catch(e){}</script>"
                "</body></html>"
            ),
            width=340,
            height=260,
        )
        app = ts.build_app()
        # Disable background telemetry/remote tasks for clean unit tests
        app.on_startup.clear()
        app.on_cleanup.clear()
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.client.close()
        ts._IPC_TOKEN = self._orig_ipc
        self.env_patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def test_widget_route_is_sandboxed_and_escaped(self) -> None:
        resp = await self.client.get(f"/widget/{self.widget['widget_id']}")
        self.assertEqual(resp.status, 200)
        body = await resp.text()
        import re

        iframe_match = re.search(r"<iframe\b[^>]*>", body, flags=re.I)
        self.assertIsNotNone(iframe_match)
        iframe_tag = iframe_match.group(0)
        self.assertIn('sandbox="allow-scripts"', iframe_tag)
        self.assertNotIn("allow-same-origin", iframe_tag)
        self.assertIn("connect-src &#x27;none&#x27;", body)
        # Ensure title & inner script are HTML-escaped inside srcdoc / wrapper
        self.assertIn("&quot;Test&quot; &lt;Widget&gt;", body)
        self.assertNotIn("window.parent.document.title='PWN'", body)
        self.assertIn("frame-ancestors 'none'", resp.headers.get("Content-Security-Policy", ""))

    async def test_widgets_list_pin_and_delete(self) -> None:
        resp = await self.client.get("/api/widgets")
        self.assertEqual(resp.status, 200)
        data = await resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["widgets"]), 1)
        self.assertEqual(data["widgets"][0]["widget_id"], self.widget["widget_id"])

        # Unauthorized DELETE must be blocked
        bad_del = await self.client.delete(f"/api/widgets/{self.widget['widget_id']}")
        self.assertEqual(bad_del.status, 401)

        # Authorized pin toggle
        pin_resp = await self.client.post(
            f"/api/widgets/{self.widget['widget_id']}/pin",
            json={"is_pinned": False},
            headers={"X-Nova-IPC-Token": "test-ipc-token"},
        )
        self.assertEqual(pin_resp.status, 200)
        pin_data = await pin_resp.json()
        self.assertEqual(pin_data["widget"]["is_pinned"], 0)

        # Authorized DELETE removes widget
        ok_del = await self.client.delete(
            f"/api/widgets/{self.widget['widget_id']}",
            headers={"X-Nova-IPC-Token": "test-ipc-token"},
        )
        self.assertEqual(ok_del.status, 200)
        self.assertIsNone(wf.get_widget(self.widget["widget_id"]))

        # Missing widget returns 404
        missing = await self.client.get("/widget/wg_missing000")
        self.assertEqual(missing.status, 404)

    async def test_instant_placeholder_refine_and_scoped_pin_token(self) -> None:
        wid = self.widget["widget_id"]
        # Wrong widget token must fail
        bad_pin = await self.client.post(
            f"/api/widgets/{wid}/pin",
            json={"is_pinned": False},
            headers={"X-Widget-Token": "wrong-token"},
        )
        self.assertEqual(bad_pin.status, 401)

        # Valid scoped per-widget token works for pin WITHOUT session/IPC token
        tok = ts._widget_pin_token(wid)
        ok_pin = await self.client.post(
            f"/api/widgets/{wid}/pin",
            json={"is_pinned": False},
            headers={"X-Widget-Token": tok},
        )
        self.assertEqual(ok_pin.status, 200)
        self.assertEqual((await ok_pin.json())["widget"]["is_pinned"], 0)

        # Scoped pin token MUST NOT authorize DELETE
        denied_del = await self.client.delete(
            f"/api/widgets/{wid}",
            headers={"X-Widget-Token": tok},
        )
        self.assertEqual(denied_del.status, 401)

        # Token for widget A MUST NOT work for widget B
        other_pin = await self.client.post(
            "/api/widgets/wg_other00000/pin",
            json={"is_pinned": True},
            headers={"X-Widget-Token": tok},
        )
        self.assertEqual(other_pin.status, 401)

        # Wrapper embeds EventSource SSE channel and scoped pinToken
        page_resp = await self.client.get(f"/widget/{wid}")
        page_html = await page_resp.text()
        self.assertIn(f"EventSource('/api/widgets/{wid}/events')", page_html)
        self.assertIn("X-Widget-Token", page_html)

    async def test_sse_receives_live_refine_and_instant_forge(self) -> None:
        import asyncio
        import json as _json

        wid = self.widget["widget_id"]
        refined_json = (
            '{"title":"Updated Timer","widget_type":"timer","width":340,"height":260,'
            '"html_content":"<!DOCTYPE html><html><head></head><body><div id=\'t\'>10:00</div></body></html>"}'
        )

        # Open SSE stream on the widget
        sse_resp = await self.client.get(f"/api/widgets/{wid}/events")
        self.assertEqual(sse_resp.status, 200)
        self.assertIn("text/event-stream", sse_resp.headers.get("Content-Type", ""))
        await sse_resp.content.readline()  # : connected

        with mock.patch.object(wf, "_call_gemini_text", return_value=refined_json), \
             mock.patch.object(wf, "_emit_bridge_event"):
            ref_resp = await self.client.post(
                f"/api/widgets/{wid}/refine",
                json={"instruction": "change to 10 minutes"},
                headers={"X-Nova-IPC-Token": "test-ipc-token"},
            )
            self.assertEqual(ref_resp.status, 200)

        # Read the SSE data event pushed by refine
        line = await asyncio.wait_for(sse_resp.content.readline(), timeout=3.0)
        while line.strip() == b"":
            line = await asyncio.wait_for(sse_resp.content.readline(), timeout=3.0)
        self.assertTrue(line.startswith(b"data: "))
        evt = _json.loads(line[6:].decode("utf-8"))
        self.assertEqual(evt["mode"], "updated")
        self.assertEqual(evt["widget"]["title"], "Updated Timer")
        self.assertIn("10:00", evt["html_content"])
        self.assertIn("connect-src 'none'", evt["html_content"])
        sse_resp.close()

        # Instant forge returns 202 placeholder immediately before LLM completes
        forged_json = (
            '{"title":"Quick Checklist","widget_type":"checklist","width":340,"height":300,'
            '"html_content":"<!DOCTYPE html><html><body><label><input type=checkbox> Ship</label></body></html>"}'
        )
        with mock.patch.object(wf, "_call_gemini_text", return_value=forged_json), \
             mock.patch.object(wf, "_open_widget_window", return_value=True), \
             mock.patch.object(wf, "_emit_bridge_event"):
            create_resp = await self.client.post(
                "/api/widgets",
                json={"request": "quick ship checklist", "widget_type": "checklist", "launch": True},
                headers={"X-Nova-IPC-Token": "test-ipc-token"},
            )
            self.assertEqual(create_resp.status, 202)
            created_data = await create_resp.json()
            self.assertEqual(created_data["widget"]["status"], "forging")
            new_wid = created_data["widget"]["widget_id"]
            # Give background task a beat to complete & swap HTML in DB
            for _ in range(25):
                rec = wf.get_widget(new_wid)
                if rec and rec["title"] == "Quick Checklist":
                    break
                await asyncio.sleep(0.05)
            rec = wf.get_widget(new_wid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["title"], "Quick Checklist")
            self.assertIn("Ship", rec["html_content"])


if __name__ == "__main__":
    unittest.main()
