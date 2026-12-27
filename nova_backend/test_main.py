from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import main as backend  # noqa: E402


class BackendTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.env = {
            "NOVA_ACCESS_PIN": "4321",
            "LIVEKIT_URL": "wss://test.livekit.cloud",
            "LIVEKIT_API_KEY": "APItest",
            "LIVEKIT_API_SECRET": "secretkey1234567890",
            "GOOGLE_API_KEY": "test-gemini-key",
        }

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=backend.app),
            base_url="http://testserver",
        )

    async def test_health_and_no_auth_routes(self) -> None:
        with patch.dict("os.environ", self.env, clear=False):
            async with self._client() as client:
                h = await client.get("/health")
                self.assertEqual(h.status_code, 200)
                self.assertTrue(h.json()["pin_protected"])
                self.assertNotIn("google_auth", h.json())

                a = await client.get("/api/auth/config")
                self.assertEqual(a.status_code, 404)

    async def test_pin_enforcement(self) -> None:
        with patch.dict("os.environ", self.env, clear=False):
            async with self._client() as client:
                self.assertEqual((await client.post("/api/chat", json={"prompt": "hi"})).status_code, 401)
                self.assertEqual((await client.post("/api/livekit/token", json={"room": "r"})).status_code, 401)
                self.assertEqual((await client.post("/api/livekit/token", json={"room": "r", "pin": "0000"})).status_code, 401)

                r = await client.post(
                    "/api/livekit/token",
                    json={"room": "nova-room", "identity": "u1", "name": "Friend"},
                    headers={"X-Nova-Pin": "4321"},
                )
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["token"].count("."), 2)

                with patch.object(backend, "_call_gemini", new=AsyncMock(return_value=("hello back", "gemini-3.1-flash-lite"))):
                    rc = await client.post(
                        "/api/chat",
                        json={"prompt": "hi", "history": [{"role": "user", "text": "prev"}], "pin": "4321"},
                    )
                    self.assertEqual(rc.status_code, 200)
                    self.assertEqual(rc.json()["text"], "hello back")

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


if __name__ == "__main__":
    unittest.main()
