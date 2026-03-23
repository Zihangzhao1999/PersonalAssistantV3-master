"""Thread-safe WebSocket broadcast manager for live output updates."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from threading import Lock
from typing import Any


@dataclass
class WebSocketManager:
    """Track active websocket clients and replay a small backlog to new connections."""
    sent_messages: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self._connections: list[Any] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = Lock()

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Register the event loop used by background threads for safe broadcasts."""
        self._loop = loop

    async def connect(self, websocket) -> None:
        """Accept a client and replay the recent backlog so the UI can hydrate quickly."""
        await websocket.accept()
        with self._lock:
            self._connections.append(websocket)
            backlog = list(self.sent_messages[-20:])
        for message in backlog:
            await websocket.send_json(message)

    def disconnect(self, websocket) -> None:
        """Remove a websocket from the active connection list."""
        with self._lock:
            self._connections = [connection for connection in self._connections if connection is not websocket]

    def broadcast(self, channel: str, payload: dict) -> None:
        """Queue one channel message and push it to all active websocket clients."""
        message = {"channel": channel, "payload": payload}
        with self._lock:
            self.sent_messages.append(message)
            if len(self.sent_messages) > 100:
                self.sent_messages = self.sent_messages[-100:]
            loop = self._loop
            has_connections = bool(self._connections)
        if loop is not None and has_connections:
            asyncio.run_coroutine_threadsafe(self._broadcast(message), loop)

    async def _broadcast(self, message: dict) -> None:
        """Send a broadcast payload and prune stale sockets that no longer accept writes."""
        stale = []
        with self._lock:
            connections = list(self._connections)
        for websocket in connections:
            try:
                await websocket.send_json(message)
            except Exception:
                stale.append(websocket)
        if stale:
            with self._lock:
                self._connections = [connection for connection in self._connections if connection not in stale]
