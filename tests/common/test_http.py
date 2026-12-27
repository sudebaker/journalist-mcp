#!/usr/bin/env python3
"""Smoke tests for tools/common/http.py."""

import http.server
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))

from common.http import (
    REQUESTS_AVAILABLE,
    _URLLIB3_RETRY_AVAILABLE,
    get_session,
    request_with_retry,
)

KNOW_GOOD_URL = "https://www.google.com"


def _local_server():
    """Starts an ephemeral HTTP/200 server on 127.0.0.1 (offline, deterministic)."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            if "files_and_data" in self.path:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def _counting_server():
    """HTTP server that counts GET hits; /500 always returns 500."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            Handler.hits += 1
            if self.path.startswith("/500"):
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    Handler.hits = 0
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/", Handler


def _patched_cache(monkeypatch, fake=None):
    from common.http_cache import HTTPCache
    from common import http as http_module

    if fake is None:
        # tests/common is a package (__init__.py): import the sibling test
        # module through an explicit path insert, not package-relative.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_http_cache import FakeRedis

        fake = FakeRedis()
    cache = HTTPCache(redis_url="redis://localhost:6379/0")
    cache._redis = fake
    cache._disabled = False
    monkeypatch.setattr(http_module, "get_http_cache", lambda: cache)
    return cache


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_get_session_returns_configured_session():
    session = get_session()
    from common.user_agent import USER_AGENTS
    assert session.headers["User-Agent"] in USER_AGENTS
    assert "Accept" in session.headers


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_get_session_is_cached():
    session1 = get_session()
    session2 = get_session()
    assert session1 is session2, "get_session should reuse the same Session instance"


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_request_with_retry_get_200():
    server, url = _local_server()
    try:
        response = request_with_retry("GET", url, timeout=5, max_retries=2)
        assert response.status_code == 200
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_user_agent_rotation_per_session(monkeypatch):
    from common import http
    from common.user_agent import USER_AGENTS

    agents = []
    for _ in range(len(USER_AGENTS)):
        monkeypatch.setattr(http, "_session", None)
        with get_session() as session:
            agents.append(session.headers["User-Agent"])
            assert get_session().headers["User-Agent"] == agents[-1]
    assert len(set(agents)) == len(USER_AGENTS) == 6
    assert set(agents) == set(USER_AGENTS)


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_request_with_retry_post_files_and_data():
    server, url = _local_server()
    try:
        response = request_with_retry(
            "POST",
            f"{url}files_and_data",
            data={"model": "whisper"},
            files={"file": ("test.mp3", b"audio", "audio/mpeg")},
            timeout=5,
            max_retries=2,
        )
        assert response.status_code == 200
        assert b"whisper" in response.content
        assert b"audio" in response.content
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_request_with_retry_allows_disabling_redirects():
    server, url = _local_server()
    try:
        response = request_with_retry(
            "GET",
            url,
            allow_redirects=False,
            timeout=5,
            max_retries=2,
        )
        assert response.status_code == 200
    finally:
        server.shutdown()
        server.server_close()


def test_urllib3_retry_availability():
    assert isinstance(_URLLIB3_RETRY_AVAILABLE, bool)


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_hit_second_get_skips_server(monkeypatch):
    server, url, handler = _counting_server()
    _patched_cache(monkeypatch)
    try:
        first = request_with_retry("GET", url, timeout=5)
        second = request_with_retry("GET", url, timeout=5)
        assert first.status_code == 200
        assert getattr(first, "from_cache", False) is False
        assert second.status_code == 200
        assert getattr(second, "from_cache", False) is True
        assert handler.hits == 1
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_opt_out_hits_server_twice(monkeypatch):
    server, url, handler = _counting_server()
    _patched_cache(monkeypatch)
    try:
        request_with_retry("GET", url, timeout=5, cache=False)
        request_with_retry("GET", url, timeout=5, cache=False)
        assert handler.hits == 2
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_post_is_not_cached(monkeypatch):
    server, url, handler = _counting_server()
    cache = _patched_cache(monkeypatch)
    try:
        request_with_retry("POST", url, timeout=5, json={"a": 1})
        request_with_retry("POST", url, timeout=5, json={"a": 1})
        assert cache._redis.store == {}
        assert handler.hits == 0
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_error_response_is_not_cached(monkeypatch):
    server, url, handler = _counting_server()
    cache = _patched_cache(monkeypatch)
    try:
        first = request_with_retry("GET", url + "500", timeout=5, max_retries=0)
        second = request_with_retry("GET", url + "500", timeout=5, max_retries=0)
        assert first.status_code == 500 and second.status_code == 500
        assert cache._redis.store == {}
        assert handler.hits == 2  # el error no se cachea: refetch siempre
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_fail_open_on_redis_error(monkeypatch):
    server, url, handler = _counting_server()
    cache = _patched_cache(monkeypatch)
    cache._redis.fail_get = True
    cache._redis.fail_set = True
    try:
        response = request_with_retry("GET", url, timeout=5)
        assert response.status_code == 200
        assert getattr(response, "from_cache", False) is False
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_fail_open_on_invalid_redis_url(monkeypatch):
    from common.llm_cache import CacheError
    from common import http as http_module

    def _raising_factory():
        raise CacheError("invalid redis url")

    monkeypatch.setattr(http_module, "get_http_cache", _raising_factory)
    server, url, handler = _counting_server()
    try:
        response = request_with_retry("GET", url, timeout=5)
        assert response.status_code == 200
        assert getattr(response, "from_cache", False) is False
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_hit_with_corrupted_entry_falls_back_to_fetch(monkeypatch):
    server, url, handler = _counting_server()
    cache = _patched_cache(monkeypatch)
    cache._redis.store[cache._generate_key("GET", url, None)] = json.dumps({
        "status_code": 200,
        "content_type": "application/json",
        "body_b64": "!!!not-base64!!!",
        "url": url,
        "cached_at": int(time.time()),
    })
    try:
        response = request_with_retry("GET", url, timeout=5)
        assert response.status_code == 200
        assert getattr(response, "from_cache", False) is False
        assert handler.hits == 1
        # Corrupted entry evicted by invalidate (the refetch may re-cache a
        # fresh, valid entry under the same key, so check content, not absence).
        stored = cache._redis.store.get(cache._generate_key("GET", url, None))
        if stored is not None:
            assert "not-base64" not in stored
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_boundaries_by_allow_redirects(monkeypatch):
    server, url, handler = _counting_server()
    _patched_cache(monkeypatch)
    try:
        followed = request_with_retry("GET", url, timeout=5, allow_redirects=True)
        strict = request_with_retry("GET", url, timeout=5, allow_redirects=False)
        assert followed.status_code == 200
        assert getattr(followed, "from_cache", False) is False
        assert strict.status_code == 200
        assert getattr(strict, "from_cache", False) is False
        assert handler.hits == 2
        cached_twice = request_with_retry("GET", url, timeout=5, allow_redirects=False)
        assert getattr(cached_twice, "from_cache", False) is True
        assert handler.hits == 2
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    if not REQUESTS_AVAILABLE:
        print("requests not available — skipping", file=sys.stderr)
        sys.exit(0)

    print(f"urllib3 Retry available: {_URLLIB3_RETRY_AVAILABLE}", file=sys.stderr)

    session = get_session()
    print(f"Session UA: {session.headers['User-Agent']}", file=sys.stderr)

    response = request_with_retry("GET", KNOW_GOOD_URL, timeout=15, max_retries=2)
    print(f"HTTP {response.status_code}", file=sys.stderr)
    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    print("Smoke test PASSED", file=sys.stderr)


@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_scraper_redirect_preserves_session_identity(monkeypatch, tmp_path):
    import requests
    from common.user_agent import USER_AGENTS
    from web_scraper import main as scraper

    seen = []

    def respond(self, request, **kwargs):
        seen.append(request.headers["User-Agent"])
        response = requests.Response()
        response.status_code = 302 if len(seen) == 1 else 200
        response.headers["Location"] = "https://example.invalid/second"
        response._content = b"fixture"
        return response

    monkeypatch.setattr(requests.Session, "send", respond)
    monkeypatch.setattr(scraper, "_is_internal_url", lambda url: False)
    monkeypatch.setattr(scraper, "RATE_LIMIT_FILE", str(tmp_path / "rate.json"))
    assert scraper.fetch_url("https://example.invalid/first") == ("fixture", None)
    assert len(seen) == 2 and seen[0] == seen[1] and seen[0] in USER_AGENTS
