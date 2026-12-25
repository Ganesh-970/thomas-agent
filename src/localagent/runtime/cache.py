"""In-session LRU cache keyed by (canonical_path, mtime_ns, size) for zero redundant disk I/O."""

from __future__ import annotations

import os
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class _CacheItem:
    key: str
    value: Any
    size_bytes: int
    mtime_ns: int | None
    file_size: int | None


class SessionCache:
    """Bounded LRU cache with automatic mtime/size validation and explicit invalidation."""

    def __init__(self, max_entries: int = 256, max_bytes: int = 33_554_432) -> None:
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._items: OrderedDict[str, _CacheItem] = OrderedDict()
        self._total_bytes: int = 0
        self.hits: int = 0
        self.misses: int = 0

    def _evict_if_needed(self) -> None:
        while self._items and (len(self._items) > self.max_entries or self._total_bytes > self.max_bytes):
            _, oldest = self._items.popitem(last=False)
            self._total_bytes -= oldest.size_bytes

    def get_file(self, cache_key: str, real_path: Path) -> Any | None:
        item = self._items.get(cache_key)
        if item is None:
            self.misses += 1
            return None
        try:
            st = real_path.stat()
            if item.mtime_ns != st.st_mtime_ns or item.file_size != st.st_size:
                self.invalidate_key(cache_key)
                self.misses += 1
                return None
        except OSError:
            self.invalidate_key(cache_key)
            self.misses += 1
            return None
        self._items.move_to_end(cache_key)
        self.hits += 1
        return item.value

    def set_file(self, cache_key: str, real_path: Path, value: Any, size_bytes: int) -> None:
        try:
            st = real_path.stat()
            mtime_ns = st.st_mtime_ns
            file_size = st.st_size
        except OSError:
            return
        self.invalidate_key(cache_key)
        item = _CacheItem(
            key=cache_key,
            value=value,
            size_bytes=max(1, size_bytes),
            mtime_ns=mtime_ns,
            file_size=file_size,
        )
        self._items[cache_key] = item
        self._total_bytes += item.size_bytes
        self._evict_if_needed()

    def get_generic(self, cache_key: str) -> Any | None:
        item = self._items.get(cache_key)
        if item is None:
            self.misses += 1
            return None
        self._items.move_to_end(cache_key)
        self.hits += 1
        return item.value

    def set_generic(self, cache_key: str, value: Any, size_bytes: int = 1024) -> None:
        self.invalidate_key(cache_key)
        item = _CacheItem(
            key=cache_key,
            value=value,
            size_bytes=max(1, size_bytes),
            mtime_ns=None,
            file_size=None,
        )
        self._items[cache_key] = item
        self._total_bytes += item.size_bytes
        self._evict_if_needed()

    def invalidate_key(self, cache_key: str) -> None:
        old = self._items.pop(cache_key, None)
        if old is not None:
            self._total_bytes -= old.size_bytes

    def invalidate_path(self, path: str | Path) -> None:
        norm = os.path.normcase(str(Path(path).resolve()))
        parent = os.path.normcase(str(Path(path).resolve().parent))
        to_drop = [
            k
            for k in self._items
            if norm in os.path.normcase(k) or k.startswith(f"dir:{parent}") or k.startswith("tree:")
        ]
        for k in to_drop:
            self.invalidate_key(k)

    def clear(self) -> None:
        self._items.clear()
        self._total_bytes = 0
        self.hits = 0
        self.misses = 0

    def stats(self) -> dict[str, int]:
        return {
            "entries": len(self._items),
            "bytes": self._total_bytes,
            "hits": self.hits,
            "misses": self.misses,
        }
