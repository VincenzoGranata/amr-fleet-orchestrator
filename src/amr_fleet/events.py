"""Lightweight synchronous publish/subscribe event bus."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

WILDCARD = "*"


@dataclass(frozen=True)
class Event:
    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"type": self.type, "payload": self.payload, "timestamp": self.timestamp}


Handler = Callable[[Event], None]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[Handler]] = defaultdict(list)
        self._lock = threading.Lock()

    def subscribe(self, event_type: str, handler: Handler) -> Callable[[], None]:
        """Register a handler; returns a callable that removes it."""
        with self._lock:
            self._subscribers[event_type].append(handler)

        def unsubscribe() -> None:
            with self._lock:
                if handler in self._subscribers[event_type]:
                    self._subscribers[event_type].remove(handler)

        return unsubscribe

    def publish(self, event_type: str, **payload: Any) -> Event:
        event = Event(event_type, payload)
        with self._lock:
            handlers = [*self._subscribers[event_type], *self._subscribers[WILDCARD]]
        for handler in handlers:
            try:
                handler(event)
            except Exception:  # a faulty observer must never break the publisher
                log.exception("event handler failed for %s", event_type)
        return event


class EventLog:
    """Bounded in-memory log of every event published on a bus."""

    def __init__(self, bus: EventBus, maxlen: int = 500) -> None:
        self._events: deque[Event] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        bus.subscribe(WILDCARD, self._record)

    def _record(self, event: Event) -> None:
        with self._lock:
            self._events.append(event)

    def recent(self, limit: int = 50) -> list[Event]:
        with self._lock:
            return list(self._events)[-limit:][::-1]

    def __len__(self) -> int:
        return len(self._events)
