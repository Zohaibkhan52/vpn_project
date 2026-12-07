"""Small async cache abstraction: Redis when configured, in-memory fallback otherwise."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Protocol

from redis.asyncio import Redis

from app.core.config import get_settings


class Cache(Protocol):
    """Minimal async key/value cache used across the app."""

    async def get_json(self, key: str) -> Any | None: ...
    async def set_json(self, key: str, value: Any, ttl: int) -> None: ...
    async def delete(self, *keys: str) -> None: ...
    async def incr(self, key: str, ttl: int) -> int: ...
    async def set_if_absent(self, key: str, value: str, ttl: int) -> bool: ...
    async def pop(self, key: str) -> str | None: ...
    async def ping(self) -> bool: ...
    async def close(self) -> None: ...


class MemoryCache:
    """Process-local TTL cache (used in tests and on serverless without Redis)."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()

    def _get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if expires < time.monotonic():
            self._data.pop(key, None)
            return None
        return value

    async def get_json(self, key: str) -> Any | None:
        raw = self._get(key)
        return None if raw is None else json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl: int) -> None:
        self._data[key] = (time.monotonic() + ttl, json.dumps(value, default=str))

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self._data.pop(key, None)

    async def incr(self, key: str, ttl: int) -> int:
        async with self._lock:
            current = self._get(key)
            value = int(current or 0) + 1
            expires = self._data[key][0] if current is not None else time.monotonic() + ttl
            self._data[key] = (expires, str(value))
            return value

    async def set_if_absent(self, key: str, value: str, ttl: int) -> bool:
        async with self._lock:
            if self._get(key) is not None:
                return False
            self._data[key] = (time.monotonic() + ttl, value)
            return True

    async def pop(self, key: str) -> str | None:
        async with self._lock:
            value = self._get(key)
            self._data.pop(key, None)
            return None if value is None else str(value)

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        self._data.clear()


class RedisCache:
    """Redis-backed cache."""

    def __init__(self, url: str) -> None:
        self.redis: Redis = Redis.from_url(url, decode_responses=True, socket_timeout=2)

    async def get_json(self, key: str) -> Any | None:
        raw = await self.redis.get(key)
        return None if raw is None else json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl: int) -> None:
        await self.redis.set(key, json.dumps(value, default=str), ex=ttl)

    async def delete(self, *keys: str) -> None:
        if keys:
            await self.redis.delete(*keys)

    async def incr(self, key: str, ttl: int) -> int:
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)
            value, _ = await pipe.execute()
        return int(value)

    async def set_if_absent(self, key: str, value: str, ttl: int) -> bool:
        return bool(await self.redis.set(key, value, ex=ttl, nx=True))

    async def pop(self, key: str) -> str | None:
        value = await self.redis.getdel(key)
        return None if value is None else str(value)

    async def ping(self) -> bool:
        return bool(await self.redis.ping())

    async def close(self) -> None:
        await self.redis.aclose()


_cache: Cache | None = None


def get_cache() -> Cache:
    """Return the process-wide cache instance, creating it on first use."""
    global _cache
    if _cache is None:
        url = get_settings().redis_url
        _cache = RedisCache(url) if url else MemoryCache()
    return _cache


def set_cache(cache: Cache | None) -> None:
    """Override the cache (tests) or reset it (None)."""
    global _cache
    _cache = cache
