"""Bus d'événements du processus / process-wide event bus.

`publish` ne bloque jamais : chaque abonné a sa file bornée ; quand elle est pleine, l'événement le plus ancien est
oublié (un abonné lent ne ralentit personne). Les abonnés synchrones lisent avec `get(timeout)` ; le flux SSE lit
avec `async for event in BUS.stream()`, relié à sa boucle asyncio par `call_soon_threadsafe` (aucun fil bloqué).
`publish` never blocks: each subscriber has a bounded queue; when it is full, the oldest event is dropped (a slow
subscriber slows nobody down). Sync subscribers read with `get(timeout)`; the SSE stream reads with
`async for event in BUS.stream()`, bridged to its asyncio loop with `call_soon_threadsafe` (no blocked thread).

Les événements ne transportent jamais le contenu d'un document au-delà de ce que l'interface affiche déjà (§7).
Events never carry document content beyond what the UI already shows (§7).
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import threading
from collections.abc import AsyncIterator
from typing import Any

DEFAULT_MAXSIZE = 1000


class Subscription:
    """Abonnement synchrone / synchronous subscription."""

    def __init__(self, bus: EventBus, maxsize: int = DEFAULT_MAXSIZE) -> None:
        self._bus = bus
        self._items: collections.deque[dict] = collections.deque()
        self._maxsize = maxsize
        self._cond = threading.Condition()
        self._closed = False
        self.dropped = 0  # événements oubliés faute de place / events dropped for lack of room

    def _put(self, event: dict) -> None:
        with self._cond:
            if self._closed:
                return
            if len(self._items) >= self._maxsize:
                self._items.popleft()
                self.dropped += 1
            self._items.append(event)
            self._cond.notify()

    def get(self, timeout: float | None = None) -> dict | None:
        """Prochain événement, ou None après `timeout` secondes (ou si fermé) / next event, or None."""
        with self._cond:
            if not self._items and not self._closed:
                self._cond.wait_for(lambda: self._items or self._closed, timeout)
            return self._items.popleft() if self._items else None

    def drain(self) -> list[dict]:
        """Tous les événements en attente / all pending events."""
        with self._cond:
            items = list(self._items)
            self._items.clear()
            return items

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._bus._remove(self)

    def __enter__(self) -> Subscription:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class _AsyncSink:
    """Abonné asyncio : la file vit dans la boucle de l'abonné / asyncio subscriber: queue lives in its loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop, maxsize: int) -> None:
        self.loop = loop
        self.queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=maxsize)
        self.dropped = 0

    def _put_in_loop(self, event: dict) -> None:
        if self.queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self.queue.get_nowait()
            self.dropped += 1
        self.queue.put_nowait(event)

    def _put(self, event: dict) -> None:
        self.loop.call_soon_threadsafe(self._put_in_loop, event)


class EventBus:
    """Bus thread-safe ; un seul par processus (`BUS`) / thread-safe bus; one per process (`BUS`)."""

    def __init__(self, maxsize: int = DEFAULT_MAXSIZE) -> None:
        self._lock = threading.Lock()
        self._subs: list[Subscription | _AsyncSink] = []
        self._maxsize = maxsize
        self.published = 0

    def publish(self, type: str, **data: Any) -> None:  # `type` : nom imposé par le contrat / contract name
        """Diffuse `{"type": type, **data}` à tous les abonnés, sans jamais bloquer / broadcast, never blocks."""
        event = {"type": type, **data}
        with self._lock:
            subs = list(self._subs)
            self.published += 1
        dead: list[_AsyncSink] = []
        for sub in subs:
            try:
                sub._put(event)
            except RuntimeError:  # boucle fermée / closed loop
                if isinstance(sub, _AsyncSink):
                    dead.append(sub)
        if dead:
            with self._lock:
                self._subs = [s for s in self._subs if s not in dead]

    def subscribe(self, maxsize: int | None = None) -> Subscription:
        sub = Subscription(self, maxsize or self._maxsize)
        with self._lock:
            self._subs.append(sub)
        return sub

    def _remove(self, sub: Subscription | _AsyncSink) -> None:
        with self._lock:
            if sub in self._subs:
                self._subs.remove(sub)

    @property
    def subscribers(self) -> int:
        with self._lock:
            return len(self._subs)

    async def stream(self, *, heartbeat: float | None = None) -> AsyncIterator[dict]:
        """Événements pour le SSE. Avec `heartbeat`, rend `{"type": "ping"}` après autant de secondes de silence
        (le serveur l'écrit `: ping`), sans jamais annuler l'attente interne : un `wait_for` autour de `anext()`
        terminerait le générateur. Events for SSE. With `heartbeat`, yields `{"type": "ping"}` after that many silent
        seconds (the server writes it as `: ping`); never wrap `anext()` in `wait_for`, it would end the generator."""
        sink = _AsyncSink(asyncio.get_running_loop(), self._maxsize)
        with self._lock:
            self._subs.append(sink)
        try:
            while True:
                if heartbeat is None:
                    yield await sink.queue.get()
                    continue
                try:
                    event = await asyncio.wait_for(sink.queue.get(), heartbeat)
                except TimeoutError:
                    yield {"type": "ping"}
                else:
                    yield event
        finally:
            self._remove(sink)


BUS = EventBus()
