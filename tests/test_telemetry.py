"""Offline lifecycle and error classification regression checks."""
import asyncio
import json
import logging
import unittest
from unittest.mock import patch, Mock

from app.telemetry import JsonFormatter, SessionMiddleware, SessionTelemetry


class TelemetryTest(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_sessions_and_cancellation(self):
        telemetry = SessionTelemetry()
        release = asyncio.Event()
        async def endpoint(scope, receive, send):
            await send({"type": "websocket.accept"})
            await release.wait()
        async def send(message):
            pass
        middleware = SessionMiddleware(endpoint, telemetry)
        scope = {"type": "websocket", "path": "/ws/test/test", "query_string": b"simul=true"}
        with self.assertLogs("app.telemetry", level="INFO") as captured:
            tasks = [asyncio.create_task(middleware(scope, None, send)) for _ in range(2)]
            await asyncio.sleep(0)
            self.assertEqual(telemetry.active["simul"], 2)
            tasks[0].cancel()
            await asyncio.gather(tasks[0], return_exceptions=True)
            self.assertEqual(telemetry.active["simul"], 1)
            release.set()
            await tasks[1]
            self.assertEqual(telemetry.active["simul"], 0)
        self.assertEqual([r.event for r in captured.records].count("session_started"), 2)
        self.assertEqual([r.event for r in captured.records].count("session_ended"), 2)

    async def test_rejected_connection_is_not_counted(self):
        telemetry = SessionTelemetry()
        async def endpoint(scope, receive, send):
            raise RuntimeError("before accept")
        with self.assertRaises(RuntimeError):
            await SessionMiddleware(endpoint, telemetry)(
                {"type": "websocket", "path": "/ws/a/b"}, None, None)
        self.assertFalse(telemetry.active)

    async def test_export_failure_does_not_break_application(self):
        telemetry = SessionTelemetry()
        with patch.object(telemetry, "write_snapshot", side_effect=RuntimeError("offline")):
            with self.assertLogs("app.telemetry", level="ERROR"):
                await telemetry.publish({"simul": 2})

    def test_snapshot_emits_all_modes_and_unique_process_identity(self):
        telemetry = SessionTelemetry()
        telemetry.http = Mock()
        with patch.dict("os.environ", {"MONITORING_PROJECT_ID": "test-project",
                                      "MONITORING_REGION": "asia-northeast1"}):
            telemetry.write_snapshot({"simul": 2})
        series = telemetry.http.post.call_args.kwargs["json"]["timeSeries"]
        values = {s["metric"]["labels"]["mode"]: s["points"][0]["value"]["int64Value"] for s in series}
        self.assertEqual(values, {"simul": "2", "conversation": "0", "agent": "0"})
        self.assertEqual(series[0]["resource"]["labels"]["location"], "asia-northeast1")
        self.assertNotEqual(telemetry.task_id, SessionTelemetry().task_id)
        telemetry.http.post.return_value.raise_for_status.assert_called_once()

    def test_structured_errors_include_recoverable_failures(self):
        formatter = JsonFormatter()
        for message, expected in [("RESOURCE_EXHAUSTED", "resource_exhausted"),
                                  ("429 quota", "resource_exhausted"),
                                  ("1011 unavailable", "other"),
                                  ("1008 policy violation", "other")]:
            try:
                raise RuntimeError(message)
            except RuntimeError:
                import sys
                record = logging.LogRecord("relay", logging.WARNING, "", 0,
                                           "Session error; retrying", (), sys.exc_info())
            payload = json.loads(formatter.format(record))
            self.assertEqual(payload["error_type"], expected)
            self.assertEqual(payload["event"], "app_error")
            self.assertEqual(payload["severity"], "ERROR")
        normal = logging.LogRecord("relay", logging.INFO, "", 0, "Session started", (), None)
        self.assertNotIn("error_type", json.loads(formatter.format(normal)))


if __name__ == "__main__":
    unittest.main()
