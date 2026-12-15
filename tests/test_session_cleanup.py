"""Disconnect/cancellation must leave no owned Live relay or GoAway tasks."""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault('GOOGLE_API_KEY', 'offline-test-key')
from app.main import websocket_endpoint, client
from google.genai import types


class SessionCleanupTest(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, goaway=False, blocked_open=False, cancel_handler=False, handoff=False):
        disconnect = asyncio.Event()
        receiving = asyncio.Event()
        replacement = asyncio.Event()
        adopted = asyncio.Event()
        contexts = []
        readers = set()
        baseline = asyncio.all_tasks()

        class Connection:
            async def __aenter__(self):
                contexts.append(self)
                self.closed = False
                self.opened = False
                if len(contexts) > 1:
                    replacement.set()
                    if blocked_open:
                        await asyncio.Event().wait()
                self.opened = True
                return self

            async def __aexit__(self, *args):
                # No receiver may still be waiting on a socket we close.
                if self in readers:
                    raise AssertionError('socket closed before cancelling receiver')
                self.closed = True

            async def receive(self):
                readers.add(self)
                receiving.set()
                try:
                    if self is not contexts[0]:
                        adopted.set()
                    if goaway and self is contexts[0]:
                        yield types.LiveServerMessage(go_away={'time_left': '30s'})
                        if handoff:
                            await replacement.wait()
                            yield types.LiveServerMessage(server_content={'turn_complete': True})
                            return
                    await asyncio.Event().wait()
                finally:
                    readers.remove(self)

        ws = AsyncMock()
        ws.receive_text.return_value = '{}'
        async def receive():
            await disconnect.wait()
            return {'type': 'websocket.disconnect'}
        ws.receive.side_effect = receive
        with patch.object(client.aio.live, 'connect', side_effect=lambda **kw: Connection()):
            task = asyncio.create_task(websocket_endpoint(ws, 'test', 'cleanup', convo=True))
            try:
                await asyncio.wait_for(receiving.wait(), 2)
                if goaway:
                    await asyncio.wait_for(replacement.wait(), 2)
                if handoff:
                    await asyncio.wait_for(adopted.wait(), 2)
                if cancel_handler:
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                else:
                    disconnect.set()
                    await asyncio.wait_for(task, 2)
                self.assertFalse(readers)
                self.assertTrue(all(c.closed for c in contexts if c.opened))
                remaining = asyncio.all_tasks() - baseline
                self.assertFalse(remaining, [t.get_coro().__qualname__ for t in remaining])
            finally:
                # Keep a failing regression test from leaking into other tests.
                leftovers = asyncio.all_tasks() - baseline
                for t in leftovers:
                    t.cancel()
                await asyncio.gather(*leftovers, return_exceptions=True)

    async def test_browser_disconnect(self):
        await self.exercise()

    async def test_server_cancellation(self):
        await self.exercise(cancel_handler=True)

    async def test_disconnect_with_ready_replacement(self):
        await self.exercise(goaway=True)

    async def test_disconnect_while_replacement_connects(self):
        await self.exercise(goaway=True, blocked_open=True)

    async def test_disconnect_after_successful_handoff(self):
        await self.exercise(goaway=True, handoff=True)
