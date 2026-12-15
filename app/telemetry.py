"""Connection lifecycle logs and per-process Cloud Monitoring heartbeats."""
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import os
import re
import time
from urllib.parse import parse_qs
from uuid import uuid4

log = logging.getLogger(__name__)
MODES = ("conversation", "simul", "agent")
METRIC = "custom.googleapis.com/live_translator/active_sessions"


class JsonFormatter(logging.Formatter):
    def format(self, record):
        message = record.getMessage()
        if record.exc_info:
            message += "\n" + self.formatException(record.exc_info)
        payload = {"severity": record.levelname, "message": message,
                   "logger": record.name}
        for key in ("event", "mode", "duration_seconds"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.levelno >= logging.ERROR or (record.levelno >= logging.WARNING and record.exc_info):
            payload["event"] = "app_error"
            payload["severity"] = "ERROR"
            payload["error_type"] = (
                "resource_exhausted" if re.search(
                    r"RESOURCE_EXHAUSTED|resource exhausted|\b429\b", message, re.I
                ) else "other"
            )
        return json.dumps(payload, ensure_ascii=False)


class SessionTelemetry:
    def __init__(self):
        self.active = Counter()
        self.task_id = uuid4().hex
        self.last_write = 0.0
        self.http = None

    def write_snapshot(self, counts):
        # Runs on a worker thread: credential refresh/network I/O must never
        # block the audio relay. The dedicated project variable survives the
        # Gemini SDK's GOOGLE_CLOUD_PROJECT cleanup in main.py.
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        project = os.environ["MONITORING_PROJECT_ID"]
        if self.http is None:
            credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/monitoring.write"])
            self.http = AuthorizedSession(credentials)
        # Monitoring accepts at most one point per series every five seconds.
        time.sleep(max(0, 5.1 - (time.monotonic() - self.last_write)))
        now = datetime.now(timezone.utc).isoformat()
        resource = {"type": "generic_task", "labels": {
            "project_id": project, "location": os.environ["MONITORING_REGION"],
            "namespace": os.getenv("K_SERVICE", "live-translation"),
            "job": os.getenv("K_REVISION", "local"), "task_id": self.task_id,
        }}
        series = [{"metric": {"type": METRIC, "labels": {"mode": mode}},
                   "resource": resource, "metricKind": "GAUGE", "valueType": "INT64",
                   "points": [{"interval": {"endTime": now},
                               "value": {"int64Value": str(counts.get(mode, 0))}}]}
                  for mode in MODES]
        self.last_write = time.monotonic()
        response = self.http.post(
            f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries",
            json={"timeSeries": series}, timeout=10,
        )
        response.raise_for_status()

    async def publish(self, counts):
        try:
            await asyncio.to_thread(self.write_snapshot, counts)
        except Exception:
            log.exception("Session metrics export failed")

    @asynccontextmanager
    async def lifespan(self, app):
        if not os.getenv("MONITORING_PROJECT_ID"):
            yield
            return
        stop = asyncio.Event()

        async def heartbeat():
            while not stop.is_set():
                await self.publish(dict(self.active))
                try:
                    await asyncio.wait_for(stop.wait(), timeout=30)
                except asyncio.TimeoutError:
                    pass

        task = asyncio.create_task(heartbeat())
        try:
            yield
        finally:
            stop.set()
            await task
            await self.publish({})
            if self.http is not None:
                self.http.close()


class SessionMiddleware:
    def __init__(self, app, telemetry):
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope, receive, send):
        if scope["type"] != "websocket" or not scope["path"].startswith("/ws/"):
            return await self.app(scope, receive, send)
        query = parse_qs(scope.get("query_string", b"").decode())
        enabled = lambda key: query.get(key, [""])[0].lower() in ("true", "1", "yes", "on")
        mode = "simul" if enabled("simul") else "conversation" if enabled("convo") else "agent"
        started = None

        async def tracked_send(message):
            nonlocal started
            await send(message)
            if message["type"] == "websocket.accept" and started is None:
                started = time.monotonic()
                self.telemetry.active[mode] += 1
                log.info("Browser session started", extra={"event": "session_started", "mode": mode})

        try:
            await self.app(scope, receive, tracked_send)
        finally:
            if started is not None:
                self.telemetry.active[mode] -= 1
                log.info("Browser session ended", extra={
                    "event": "session_ended", "mode": mode,
                    "duration_seconds": round(time.monotonic() - started, 3),
                })
