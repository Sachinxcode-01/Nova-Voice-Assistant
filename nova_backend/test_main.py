from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import main as backend  # noqa: E402


class BackendFixesTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.env = {
            "GOOGLE_WEB_CLIENT_ID": "test-web.apps.googleusercontent.com",
            "GOOGLE_CLIENT_SECRET": "test-secret",
            "NOVA_SESSION_SECRET": "super-secret-session-key-1234567890",
            "NOVA_REQUIRE_GOOGLE_AUTH": "1",
            "NOVA_ACCESS_PIN": "4321",
            "LIVEKIT_URL": "wss://test.livekit.cloud",
            "LIVEKIT_API_KEY": "APItest",
            "LIVEKIT_API_SECRET": "secretkey1234567890",
            "GOOGLE_API_KEY": "test-gemini-key",
            "NOVA_DB_PATH": str(Path(__file__).resolve().parent / "_test_nova.db"),
        }

    def tearDown(self) -> None:
        p = Path(self.env["NOVA_DB_PATH"])
        if p.exists():
            p.unlink(missing_ok=True)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=backend.app),
            base_url="http://testserver",
        )

    async def test_auth_config_and_health(self) -> None:
        with patch.dict("os.environ", self.env, clear=False):
            async with self._client() as client:
                h = await client.get("/health")
                self.assertEqual(h.status_code, 200)
                self.assertTrue(h.json()["google_auth"]["required"])
                self.assertIn("db_ready", h.json())

                c = await client.get("/api/auth/config")
                self.assertEqual(c.status_code, 200)
                self.assertTrue(c.json()["pin_fallback_enabled"])
                self.assertEqual(c.json()["google_web_client_id"], "test-web.apps.googleusercontent.com")

    async def test_unauthenticated_and_wrong_pin_rejected(self) -> None:
        with patch.dict("os.environ", self.env, clear=False):
            async with self._client() as client:
                r1 = await client.post("/api/chat", json={"prompt": "hi"})
                self.assertEqual(r1.status_code, 401)
                r2 = await client.post("/api/livekit/token", json={"room": "r"})
                self.assertEqual(r2.status_code, 401)
                r3 = await client.post("/api/livekit/token", json={"room": "r", "pin": "0000"})
                self.assertEqual(r3.status_code, 401)

    async def test_valid_pin_allows_livekit_and_chat_when_google_optional(self) -> None:
        with patch.dict("os.environ", self.env, clear=False):
            async with self._client() as client:
                r = await client.post(
                    "/api/livekit/token",
                    json={"room": "nova-room", "identity": "u1", "name": "Friend"},
                    headers={"X-Nova-Pin": "4321"},
                )
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["token"].count("."), 2)
                self.assertEqual(r.json()["url"], "wss://test.livekit.cloud")

                with patch.object(backend, "_call_gemini", new=AsyncMock(return_value=("hello back", "gemini-3.1-flash-lite"))):
                    rc = await client.post(
                        "/api/chat",
                        json={"prompt": "hi", "history": [{"role": "user", "text": "prev"}], "pin": "4321"},
                    )
                    self.assertEqual(rc.status_code, 200)
                    self.assertEqual(rc.json()["text"], "hello back")

    async def test_google_sign_in_survives_db_write_error(self) -> None:
        fake_claims = {
            "sub": "123",
            "email": "user@example.com",
            "name": "Test User",
            "picture": "https://example.com/a.png",
        }
        with (
            patch.dict("os.environ", self.env, clear=False),
            patch.object(backend, "_verify_google_id_token", new=AsyncMock(return_value=fake_claims)),
            patch.object(backend, "_upsert_user", side_effect=PermissionError("read-only /data")),
        ):
            async with self._client() as client:
                r = await client.post("/api/auth/google", json={"id_token": "fake.jwt.token"})
                self.assertEqual(r.status_code, 200)
                tok = r.json()["session_token"]
                self.assertEqual(tok.count("."), 2)

                me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
                self.assertEqual(me.status_code, 200)
                self.assertEqual(me.json()["user"]["email"], "user@example.com")

    async def test_call_gemini_skips_thoughts_uses_header_and_fails_over_on_timeout(self) -> None:
        calls = []

        async def fake_post(url, headers=None, json=None, timeout=None):
            calls.append((url, headers, json))
            if len(calls) == 1:
                raise httpx.ReadTimeout("slow model")
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "internal thought", "thought": True},
                                    {"text": "Real reply"},
                                ]
                            }
                        }
                    ]
                },
            )

        fake_client = AsyncMock()
        fake_client.post.side_effect = fake_post

        history = [backend.ChatMessage(role="user", text="earlier"), backend.ChatMessage(role="assistant", text="answer")]
        text, model = await backend._call_gemini(fake_client, "my-secret-key", "next question", "sys", None, "image/jpeg", history)
        self.assertEqual(text, "Real reply")
        self.assertEqual(model, backend.GEMINI_FALLBACK_MODELS[1])
        self.assertNotIn("my-secret-key", calls[1][0])
        self.assertEqual(calls[1][1]["x-goog-api-key"], "my-secret-key")
        self.assertEqual(len(calls[1][2]["contents"]), 3)
        self.assertEqual(calls[1][2]["contents"][0]["parts"][0]["text"], "earlier")
        self.assertEqual(calls[1][2]["contents"][1]["role"], "model")


if __name__ == "__main__":
    unittest.main()
