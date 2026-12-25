import threading
import time
from concurrent.futures import Future
from typing import Any, Callable, Hashable

from fastapi import HTTPException

STALE_SECONDS = 300


class TTLCache:
    """In-process cache for db-service lookups that are the same for every student.

    Threads that miss on the same key share one load. Only values that pass `keep`
    are stored, so a session that doesn't exist yet is looked up again every time.

    For STALE_SECONDS after expiry the old value is still used while a reload is
    running or if it fails, so a db-service hiccup doesn't stop students.
    """

    def __init__(self, ttl_seconds: float, maxsize: int = 1024):
        self.ttl_seconds = ttl_seconds
        self.maxsize = maxsize
        self._entries: dict = {}
        self._loading: dict = {}
        self._lock = threading.Lock()

    def get(
        self, key: Hashable, load: Callable[[], Any], keep: Callable[[Any], bool] = bool
    ) -> Any:
        with self._lock:
            entry = self._entries.get(key)
            now = time.monotonic()
            if entry and entry[0] > now:
                return entry[1]
            has_stale = entry is not None and entry[0] + STALE_SECONDS > now
            future = self._loading.get(key)
            is_loader = future is None
            if is_loader:
                future = self._loading[key] = Future()

        if not is_loader:
            return entry[1] if has_stale else future.result()

        try:
            value = load()
        except BaseException as e:
            # A 4xx is db-service's real answer (e.g. not found), not a failure.
            is_answer = isinstance(e, HTTPException) and e.status_code < 500
            with self._lock:
                del self._loading[key]
                if is_answer:
                    self._entries.pop(key, None)
            if has_stale and isinstance(e, Exception) and not is_answer:
                future.set_result(entry[1])
                return entry[1]
            future.set_exception(e)
            raise

        with self._lock:
            del self._loading[key]
            if keep(value):
                if len(self._entries) >= self.maxsize:
                    self._entries.clear()
                self._entries[key] = (time.monotonic() + self.ttl_seconds, value)
            else:
                self._entries.pop(key, None)
        future.set_result(value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
