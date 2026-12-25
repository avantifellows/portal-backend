import threading
import time
from concurrent.futures import Future
from typing import Any, Callable, Hashable


class TTLCache:
    """In-process cache for db-service lookups that are the same for every student.

    Threads that miss on the same key share one load. Only values that pass `keep`
    are stored, so a session that doesn't exist yet is looked up again every time.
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
            if entry and entry[0] > time.monotonic():
                return entry[1]
            future = self._loading.get(key)
            is_loader = future is None
            if is_loader:
                future = self._loading[key] = Future()

        if not is_loader:
            return future.result()

        try:
            value = load()
        except BaseException as e:
            with self._lock:
                del self._loading[key]
            future.set_exception(e)
            raise

        with self._lock:
            del self._loading[key]
            if keep(value):
                if len(self._entries) >= self.maxsize:
                    self._entries.clear()
                self._entries[key] = (time.monotonic() + self.ttl_seconds, value)
        future.set_result(value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
