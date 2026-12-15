"""Offline checks for per-mode Live model selection and older clients."""
import asyncio
import os
import threading
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

os.environ.setdefault("GOOGLE_API_KEY", "offline-test-key")

from fastapi.testclient import TestClient
from app.main import app, client, MODEL, SIMUL_MODEL, _parse_setup


class ModelSelectionTest(unittest.TestCase):
    def test_catalog_preserves_defaults(self):
        data = TestClient(app).get("/api/languages").json()
        self.assertEqual(data["model"], MODEL)
        self.assertIn("gemini-3.1-flash-live-preview", data["conversationModels"])
        self.assertIn("gemini-3.8-live", data["conversationModels"])
        self.assertEqual(data["simulModel"], SIMUL_MODEL)
        self.assertEqual(data["simulModels"], [SIMUL_MODEL])

    def test_model_reaches_live_connection_with_mode_config(self):
        cases = [
            ("convo=true", {}, MODEL),
            ("convo=true", {"model": "gemini-3.8-live"}, "gemini-3.8-live"),
            ("convo=true", {"model": "gemini-3.1-flash-live-preview"}, "gemini-3.1-flash-live-preview"),
            ("convo=true", {"model": SIMUL_MODEL}, MODEL),
            ("convo=true", {"model": "unknown-model"}, MODEL),
            ("convo=true", {"model": ["gemini-3.8-live"]}, MODEL),
            ("simul=true", {}, SIMUL_MODEL),
            ("simul=true", {"model": SIMUL_MODEL}, SIMUL_MODEL),
            ("simul=true", {"model": "gemini-3.8-live"}, SIMUL_MODEL),
            ("", {}, MODEL),
        ]
        for query, setup, expected in cases:
            with self.subTest(query=query, setup=setup):
                ready = threading.Event()
                calls = []
                session = AsyncMock()

                async def receive():
                    ready.set()
                    await asyncio.Future()
                    yield

                session.receive = receive

                @asynccontextmanager
                async def connect(**kwargs):
                    calls.append(kwargs)
                    yield session

                with patch.object(client.aio.live, "connect", connect):
                    with TestClient(app).websocket_connect(f"/ws/test/models?{query}") as ws:
                        ws.send_json({"glossary": [], **setup})
                        self.assertTrue(ready.wait(5))
                        self.assertEqual(calls[0]["model"], expected)
                        config = calls[0]["config"]
                        if query == "simul=true":
                            self.assertIsNotNone(config.translation_config)
                            self.assertIsNone(config.system_instruction)
                        else:
                            self.assertIsNotNone(config.system_instruction)
                            self.assertIsNone(config.translation_config)

    def test_invalid_setup_uses_default_model(self):
        for raw in ["invalid json", "null", "[]", '{"model": 42}']:
            with self.subTest(raw=raw):
                self.assertIsNone(_parse_setup(raw).model)


if __name__ == "__main__":
    unittest.main()
