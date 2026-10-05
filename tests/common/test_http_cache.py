#!/usr/bin/env python3
"""Offline tests for tools/common/http_cache.py and the extracted
validate_redis_url helper in tools/common/llm_cache.py."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))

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
