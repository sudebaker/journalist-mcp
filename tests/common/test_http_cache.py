#!/usr/bin/env python3
"""Offline tests for tools/common/http_cache.py and the extracted
validate_redis_url helper in tools/common/llm_cache.py."""

import base64
import json
import os
import sys
import time

import redis as redis_lib
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))

from common.http_cache import HTTPCache, get_http_cache, reconstruct_response
from common.llm_cache import CacheError, LLMCache, validate_redis_url


def test_validate_redis_url_accepts_localhost():
    url = "redis://localhost:6379/0"
    assert validate_redis_url(url) == url


def test_validate_redis_url_accepts_loopback_variants():
    for host in ("127.0.0.1", "::1"):
        url = f"redis://{host}:6379/0"
        assert validate_redis_url(url) == url


def test_validate_redis_url_rejects_remote_host():
    with pytest.raises(CacheError):
        validate_redis_url("redis://evil.example.com:6379/0")


def test_validate_redis_url_rejects_bad_scheme():
    with pytest.raises(CacheError):
        validate_redis_url("http://localhost:6379/0")


def test_llm_cache_delegates_to_module_function():
    cache = LLMCache(redis_url="redis://localhost:6379/0", ttl=3600, secret_key="")
    assert cache._validate_redis_url("redis://127.0.0.1:6379/0") == "redis://127.0.0.1:6379/0"
    with pytest.raises(CacheError):
        cache._validate_redis_url("redis://external.host:6379/0")


# --- Task 2: HTTPCache ---


class FakeRedis:
    """In-memory stand-in for redis-py with optional failure injection."""

    def __init__(self):
        self.store = {}
        self.ttls = {}
        self.fail_get = False
        self.fail_set = False

    def get(self, key):
        if self.fail_get:
            raise redis_lib.exceptions.ConnectionError("injected get failure")
        return self.store.get(key)

    def setex(self, key, ttl, value):
        if self.fail_set:
            raise redis_lib.exceptions.ConnectionError("injected set failure")
        self.store[key] = value
        self.ttls[key] = ttl

    def delete(self, key):
        if self.fail_get:
            raise redis_lib.exceptions.ConnectionError("injected delete failure")
        self.store.pop(key, None)
        self.ttls.pop(key, None)


def _cache_with_fake(fake=None):
    cache = HTTPCache(redis_url="redis://localhost:6379/0")
    cache._redis = fake if fake is not None else FakeRedis()
    cache._disabled = False
    return cache


def _fake_response(status_code=200, body=b'{"ok": true}', content_type="application/json"):
    import requests

    response = requests.Response()
    response.status_code = status_code
    response._content = body
    response.headers["Content-Type"] = content_type
    response.url = "https://example.com/api"
    return response


def _make_entry(**overrides):
    entry = {
        "status_code": 200,
        "content_type": "application/json",
        "body_b64": base64.b64encode(b'{"ok": true}').decode("ascii"),
        "url": "https://example.com/api",
        "cached_at": int(time.time()),
    }
    entry.update(overrides)
    return entry


def test_key_is_deterministic_and_param_order_insensitive():
    cache = _cache_with_fake()
    k1 = cache._generate_key("GET", "https://x.io/api", {"b": 2, "a": 1}, True)
    k2 = cache._generate_key("GET", "https://x.io/api", {"a": 1, "b": 2}, True)
    k3 = cache._generate_key("GET", "https://x.io/api", None, True)
    assert k1 == k2
    assert k1 != k3
    assert k1.startswith("osint:http:v1:")


def test_key_differs_by_allow_redirects():
    cache = _cache_with_fake()
    k_redirects = cache._generate_key("GET", "https://x.io/api", None, True)
    k_no_redirects = cache._generate_key("GET", "https://x.io/api", None, False)
    assert k_redirects != k_no_redirects


def test_entry_not_served_across_allow_redirects_boundary():
    cache = _cache_with_fake()
    cache.set("GET", "https://example.com/api", None, _fake_response(), allow_redirects=True)
    assert cache.get("GET", "https://example.com/api", None, allow_redirects=False) is None
    entry = cache.get("GET", "https://example.com/api", None, allow_redirects=True)
    assert entry is not None and entry["status_code"] == 200


def test_invalidate_removes_entry():
    cache = _cache_with_fake()
    cache.set("GET", "https://example.com/api", None, _fake_response())
    key = cache._generate_key("GET", "https://example.com/api", None)
    assert key in cache._redis.store
    cache.invalidate("GET", "https://example.com/api", None)
    assert key not in cache._redis.store


def test_invalidate_missing_key_does_not_raise():
    cache = _cache_with_fake()
    cache.invalidate("GET", "https://example.com/api", None)  # no raise


def test_invalidate_never_raises_on_redis_error():
    cache = _cache_with_fake(FakeRedis())
    cache._redis.fail_get = True
    cache.invalidate("GET", "https://example.com/api", None)  # no raise


def test_get_set_roundtrip():
    cache = _cache_with_fake()
    assert cache.get("GET", "https://example.com/api", None) is None  # miss
    cache.set("GET", "https://example.com/api", None, _fake_response())
    entry = cache.get("GET", "https://example.com/api", None)
    assert entry is not None
    assert set(entry.keys()) == {"status_code", "content_type", "body_b64", "url", "cached_at"}
    assert entry["status_code"] == 200


def test_get_returns_none_on_redis_error():
    cache = _cache_with_fake(FakeRedis())
    cache._redis.fail_get = True
    assert cache.get("GET", "https://example.com/api", None) is None


def test_set_does_not_raise_on_redis_error():
    cache = _cache_with_fake(FakeRedis())
    cache._redis.fail_set = True
    cache.set("GET", "https://example.com/api", None, _fake_response())  # no raise
    assert cache._redis.store == {}


def test_set_skips_non_2xx():
    cache = _cache_with_fake()
    cache.set("GET", "https://example.com/api", None, _fake_response(status_code=500))
    assert cache._redis.store == {}


def test_set_skips_oversized_body(monkeypatch):
    monkeypatch.setattr(HTTPCache, "MAX_CACHEABLE_BYTES", 16)
    cache = _cache_with_fake()
    cache.set("GET", "https://example.com/api", None, _fake_response(body=b"x" * 1024))
    assert cache._redis.store == {}


def test_set_skips_non_get():
    cache = _cache_with_fake()
    cache.set("POST", "https://example.com/api", None, _fake_response())
    assert cache._redis.store == {}


def test_disabled_without_redis_url(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    cache = HTTPCache(redis_url=None)
    assert cache.enabled is False
    assert cache.redis is None
    assert cache.get("GET", "https://example.com/api", None) is None


def test_disabled_after_connection_failure(monkeypatch):
    def _boom(*args, **kwargs):
        raise redis_lib.exceptions.ConnectionError("no redis here")

    monkeypatch.setattr("common.http_cache.redis.from_url", _boom)
    cache = HTTPCache(redis_url="redis://localhost:6379/0")
    assert cache.get("GET", "https://example.com/api", None) is None
    assert cache.enabled is False  # permanently fail-open, no reconnect hammering


def test_reconstruct_response_roundtrip():
    response = reconstruct_response(_make_entry())
    assert response.status_code == 200
    assert response.from_cache is True
    assert response.json() == {"ok": True}
    assert response.headers["Content-Type"] == "application/json"


def test_get_http_cache_is_singleton():
    assert get_http_cache() is get_http_cache()


def test_set_uses_fixed_ttl():
    cache = _cache_with_fake()
    cache.set("GET", "https://example.com/api", None, _fake_response())
    key = next(iter(cache._redis.ttls))
    assert cache._redis.ttls[key] == HTTPCache.TTL_SECONDS == 3600
