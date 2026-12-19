"""Cancel non-streaming backend work when the client disconnects (W3.1).

Uvicorn does not cancel a handler whose client has gone, so a non-streaming
request otherwise runs to completion (and may retry after
``model_still_running``) for nobody. This runs the handling as a task, polls
``request.is_disconnected()``, and cancels the task on disconnect. Cancelling
aborts the in-flight httpx request, which closes the engine connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Coroutine
from typing import Any

import anyio
from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from portal.platform.inference.router.metrics import _client_disconnect_cancel_total

logger = logging.getLogger(__name__)

#: Disconnect poll cadence (seconds); the task contract asks for <= 1 s.
POLL_S = 0.5

#: Status recorded for a request whose client left (nginx's convention).
CLIENT_CLOSED = 499


async def cancel_on_disconnect(request: Request, work: Coroutine[Any, Any, Any], path: str) -> Any:
    task = asyncio.ensure_future(work)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=POLL_S)
            if done:
                return task.result()
            if await request.is_disconnected():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
                _client_disconnect_cancel_total.labels(path=path).inc()
                logger.info("client disconnected; cancelled non-streaming work path=%s", path)
                return Response(status_code=CLIENT_CLOSED)
    finally:
        if not task.done():
            task.cancel()


class ClosingStreamingResponse(StreamingResponse):
    """Stream via a detached pump so disconnect cleanup finishes outside any cancel scope."""

    async def stream_response(self, send: Any) -> None:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        pump = asyncio.ensure_future(self._pump(queue))
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": self.status_code,
                    "headers": self.raw_headers,
                }
            )
            while True:
                item = await queue.get()
                if item is None:
                    break
                if isinstance(item, BaseException):
                    raise item
                await send(
                    {"type": "http.response.body", "body": self._encode(item), "more_body": True}
                )
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            pump.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                with anyio.CancelScope(shield=True):
                    await pump
            with anyio.CancelScope(shield=True):
                await self._aclose_body()

    def _encode(self, chunk: Any) -> bytes | memoryview:
        """Normalise one body chunk exactly as StreamingResponse.stream_response does."""
        if isinstance(chunk, memoryview):
            return chunk.cast("B") if chunk.c_contiguous else chunk.tobytes()
        if isinstance(chunk, bytes):
            return chunk
        encoded: bytes = chunk.encode(self.charset)
        return encoded

    async def _pump(self, queue: asyncio.Queue[Any]) -> None:
        try:
            async for chunk in self.body_iterator:
                queue.put_nowait(chunk)
        except Exception as exc:
            queue.put_nowait(exc)
        finally:
            queue.put_nowait(None)

    async def _aclose_body(self) -> None:
        close = getattr(self.body_iterator, "aclose", None)
        if close is not None:
            await close()
