#!/usr/bin/env python3
"""Redis-backed HTTP response cache for tools/common/http.py.

Caches successful (2xx) GET responses for a fixed TTL so repeated
investigations do not hammer the public OSINT sources. Fails open: without
REDIS_URL, with an unreachable Redis, or on any cache error, the caller
performs the normal HTTP fetch. stdout is reserved for the MCP protocol
JSON — all logging goes to stderr.
"""

import base64
import hashlib
import json
import os
import threading
import time
from typing import Any, Dict, Optional

from common.llm_cache import validate_redis_url
from common.structured_logging import get_logger

logger = get_logger(__name__, "http_cache")

try:
    import redis

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

__all__ = ["HTTPCache", "REDIS_AVAILABLE", "get_http_cache", "reconstruct_response"]

_ENTRY_KEYS = {"status_code", "content_type", "body_b64", "url", "cached_at"}


class HTTPCache:
    """Cache of raw 2xx GET responses in Redis. Never raises; fails open."""

    NAMESPACE = "osint:http:v1"
    TTL_SECONDS = 3600  # 1 hour, fixed (Fase 5.2 design)
    MAX_CACHEABLE_BYTES = 10 * 1024 * 1024  # 10 MB

    def __init__(self, redis_url: Optional[str] = None):
        url = redis_url if redis_url is not None else os.getenv("REDIS_URL")
        if url:
            url = validate_redis_url(url)  # may raise CacheError: same contract as LLMCache
        self.redis_url = url
        self._redis = None
        self._disabled = False
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        """True only when caching can be attempted."""
        return bool(self.redis_url) and REDIS_AVAILABLE and not self._disabled

    @property
    def redis(self):
        """Lazily connect; on first failure, disable for the process lifetime."""
        if not REDIS_AVAILABLE or self._disabled:
            return None
        with self._lock:
            if self._redis is None:
                try:
                    client = redis.from_url(
                        self.redis_url,
                        socket_connect_timeout=2,
                        socket_timeout=2,
                        decode_responses=False,
                    )
                    client.ping()
                    self._redis = client
                except Exception as exc:
                    logger.warning(
                        "HTTP cache disabled: Redis connection failed",
                        extra_data={"error": str(exc)},
                    )
                    self._disabled = True
                    return None
        return self._redis

    @staticmethod
    def _generate_key(
        method: str,
        url: str,
        params: Optional[Dict[str, Any]],
        allow_redirects: bool = True,
        representation: str = "",
    ) -> str:
        # Non-dict params fail json.dumps -> caught by callers' fail-open paths,
        # so both get() and set() skip caching consistently.
        serialized = json.dumps(params, sort_keys=True) if params else ""
        digest = hashlib.sha256(
            f"{method}\n{url}\n{serialized}\n{allow_redirects}\n{representation}".encode("utf-8")
        ).hexdigest()
        return f"{HTTPCache.NAMESPACE}:{digest}"

    def get(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]],
        allow_redirects: bool = True,
        representation: str = "",
    ) -> Optional[dict]:
        """Return a cached response entry, or None on miss/error. Never raises."""
        if method != "GET" or not self.enabled:
            return None
        try:
            client = self.redis
            if client is None:
                return None
            raw = client.get(self._generate_key(method, url, params, allow_redirects, representation))
            if not raw:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            entry = json.loads(raw)
            if not isinstance(entry, dict) or not _ENTRY_KEYS.issubset(entry.keys()):
                logger.warning(
                    "HTTP cache entry malformed, treating as miss",
                    extra_data={"url": url},
                )
                return None
            return entry
        except Exception as exc:
            logger.warning(
                "HTTP cache get failed, treating as miss",
                extra_data={"url": url, "error": str(exc)},
            )
            return None

    def set(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]],
        response: Any,
        allow_redirects: bool = True,
        representation: str = "",
    ) -> None:
        """Cache a 2xx GET response. Never raises."""
        if method != "GET" or not self.enabled or response is None:
            return
        if not (200 <= response.status_code < 300):
            return
        if any(h in response.headers for h in ("Set-Cookie", "Vary")) or any(x in response.headers.get("Cache-Control", "").lower() for x in ("private", "no-store")):
            return
        body = response.content or b""
        if len(body) > self.MAX_CACHEABLE_BYTES:
            return
        entry = {
            "status_code": response.status_code,
            "content_type": response.headers.get("Content-Type", ""),
            "body_b64": base64.b64encode(body).decode("ascii"),
            "url": getattr(response, "url", None) or url,
            "cached_at": int(time.time()),
        }
        try:
            client = self.redis
            if client is None:
                return
            client.setex(
                self._generate_key(method, url, params, allow_redirects, representation),
                self.TTL_SECONDS,
                json.dumps(entry),
            )
        except Exception as exc:
            logger.warning(
                "HTTP cache set failed",
                extra_data={"url": url, "error": str(exc)},
            )

    def invalidate(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]],
        allow_redirects: bool = True,
        representation: str = "",
    ) -> None:
        """Best-effort eviction of a cache entry. Never raises."""
        try:
            client = self.redis
            if client is None:
                return
            client.delete(self._generate_key(method, url, params, allow_redirects, representation))
        except Exception as exc:
            logger.warning(
                "HTTP cache invalidate failed",
                extra_data={"url": url, "error": str(exc)},
            )


def reconstruct_response(entry: dict):
    """Rebuild a requests.Response from a cached entry (from_cache=True)."""
    import requests

    response = requests.Response()
    response.status_code = int(entry["status_code"])
    response._content = base64.b64decode(entry["body_b64"], validate=True)
    content_type = entry.get("content_type", "")
    if content_type:
        response.headers["Content-Type"] = content_type
    response.url = entry.get("url", "")
    charset = "utf-8"
    if "charset=" in content_type:
        charset = (
            content_type.split("charset=", 1)[1].split(";", 1)[0].strip().strip('"')
            or "utf-8"
        )
    response.encoding = charset
    response.from_cache = True
    return response


_http_cache_instance: Optional[HTTPCache] = None


def get_http_cache() -> HTTPCache:
    """Return the process-wide HTTPCache singleton."""
    global _http_cache_instance
    if _http_cache_instance is None:
        _http_cache_instance = HTTPCache()
    return _http_cache_instance
