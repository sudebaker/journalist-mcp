# Fase 5.2 — HTTP Cache con Redis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cachear respuestas HTTP crudas (solo GET 2xx, TTL fijo 1h) dentro de `request_with_retry` usando Redis, con fail-open total.

**Architecture:** Módulo nuevo `tools/common/http_cache.py` (clase `HTTPCache` + singleton) invocado desde `tools/common/http.py::request_with_retry` antes del fetch (lookup) y después (write-back). Reutiliza la validación SSRF extraída de `llm_cache.py`. Sin Redis (`REDIS_URL` unset) o con Redis caído, el comportamiento es idéntico al actual.

**Tech Stack:** Python 3, redis-py 8.x (`import redis`), pytest, requests. Sin fakeredis — stub propio en los tests.

**Spec:** `docs/superpowers/specs/2026-10-05-fase5-2-http-cache-redis-design.md`

## Global Constraints

- TTL fijo 3600 s. Sin env vars nuevas. Solo se activa si `REDIS_URL` está configurada.
- Solo se cachean respuestas **GET con status 2xx**. Errores (4xx/5xx), timeouts y excepciones NUNCA se cachean. `stream=True` y `cache=False` no pasan por caché.
- Clave: `osint:http:v1:<sha256(method + "\n" + url + "\n" + json.dumps(params, sort_keys=True) si params else "")>`.
- Valor: JSON `{status_code, content_type, body_b64, url, cached_at}`; body en base64 de `response.content` (ya descomprimido).
- Guarda de tamaño: bodies > 10 MB no se cachean (`MAX_CACHEABLE_BYTES = 10 * 1024 * 1024`).
- Fail-open total: la caché jamás lanza excepciones hacia el llamador ni rompe un fetch. Logging a stderr vía `common.structured_logging.get_logger` (stdout reservado para el JSON del protocolo MCP).
- Validación SSRF: solo hosts `{"localhost", "127.0.0.1", "::1"}` (reutilizar `validate_redis_url` de `llm_cache`).
- Tests 100% offline y deterministas: servidor HTTP local + stub de cliente Redis.
- Commits: conventional commits en inglés, mensaje `-m` simple de una línea. Sin Co-Authored-By.
- Verificación de sintaxis de cualquier shell: `bash -n` no aplica aquí; para Python, cada task termina con `pytest` en verde.

---

### Task 1: Extraer `validate_redis_url` a nivel de módulo en `llm_cache.py`

**Files:**
- Modify: `tools/common/llm_cache.py` (método `LLMCache._validate_redis_url`, líneas 43-59)
- Test: `tests/common/test_http_cache.py` (nuevo)

**Interfaces:**
- Consumes: nada (refactor puro).
- Produces: `validate_redis_url(url: str) -> str` importable desde `common.llm_cache`; lanza `CacheError` si el scheme no es `redis`/`rediss` o el host no está en `{"localhost", "127.0.0.1", "::1"}`. `LLMCache._validate_redis_url` delega a ella. Task 2 consume `validate_redis_url` y `CacheError`.

- [ ] **Step 1: Write the failing test**

Crear `tests/common/test_http_cache.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/amphora/Proyectos/journalist-mcp && python3 -m pytest tests/common/test_http_cache.py -v`
Expected: FAIL with `ImportError: cannot import name 'validate_redis_url'`.

- [ ] **Step 3: Write minimal implementation**

En `tools/common/llm_cache.py`:

a) Añadir tras la definición de `CacheError` (línea 22) la constante y la función a nivel de módulo:

```python
ALLOWED_REDIS_HOSTS = {"localhost", "127.0.0.1", "::1"}


def validate_redis_url(url: str) -> str:
    """Validate Redis URL to prevent SSRF attacks."""
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("redis", "rediss"):
            raise CacheError(f"Invalid Redis scheme: {parsed.scheme}")

        hostname = parsed.hostname or "localhost"
        if hostname not in ALLOWED_REDIS_HOSTS:
            raise CacheError(
                f"Redis host '{hostname}' not in allowed list: {ALLOWED_REDIS_HOSTS}"
            )

        return url
    except Exception as e:
        raise CacheError(f"Invalid Redis URL: {url}") from e
```

b) Reemplazar el método `LLMCache._validate_redis_url` (líneas 43-59) por la delegación (mantener el atributo de clase `ALLOWED_REDIS_HOSTS` para compatibilidad):

```python
    def _validate_redis_url(self, url: str) -> str:
        """Validate Redis URL to prevent SSRF attacks."""
        return validate_redis_url(url)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/common/test_http_cache.py -v`
Expected: 5 PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/common/llm_cache.py tests/common/test_http_cache.py
git commit -m "refactor(common): extract validate_redis_url to module level"
```

---

### Task 2: `HTTPCache` — clase de caché con stub de Redis

**Files:**
- Create: `tools/common/http_cache.py`
- Modify: `tests/common/test_http_cache.py` (añadir stub + tests)

**Interfaces:**
- Consumes: `validate_redis_url` y `CacheError` desde `common.llm_cache` (Task 1); `get_logger` desde `common.structured_logging`; `import redis`.
- Produces (Task 3 consume esto):
  - `class HTTPCache`: constructor `HTTPCache(redis_url: Optional[str] = None)` (None → lee `os.getenv("REDIS_URL")`).
    - `enabled: bool` (property) — True solo si hay URL válida, redis instalado y no deshabilitado.
    - `get(method: str, url: str, params: Optional[dict]) -> Optional[dict]` — entrada JSON o None; nunca lanza.
    - `set(method: str, url: str, params: Optional[dict], response: "requests.Response") -> None` — nunca lanza.
    - Constantes de clase: `NAMESPACE = "osint:http:v1"`, `TTL_SECONDS = 3600`, `MAX_CACHEABLE_BYTES = 10 * 1024 * 1024`.
  - `reconstruct_response(entry: dict) -> requests.Response` — reconstruye respuesta con `from_cache = True`.
  - `get_http_cache() -> HTTPCache` — singleton a nivel de módulo.

- [ ] **Step 1: Write the failing tests**

Añadir a `tests/common/test_http_cache.py` (el stub `FakeRedis` se usa en todos):

```python
import base64
import json
import time

import redis as redis_lib

from common.http_cache import HTTPCache, get_http_cache, reconstruct_response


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
    k1 = cache._generate_key("GET", "https://x.io/api", {"b": 2, "a": 1})
    k2 = cache._generate_key("GET", "https://x.io/api", {"a": 1, "b": 2})
    k3 = cache._generate_key("GET", "https://x.io/api", None)
    assert k1 == k2
    assert k1 != k3
    assert k1.startswith("osint:http:v1:")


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/common/test_http_cache.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'common.http_cache'`.

- [ ] **Step 3: Write minimal implementation**

Crear `tools/common/http_cache.py`:

```python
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

from common.llm_cache import CacheError, validate_redis_url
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
    def _generate_key(method: str, url: str, params: Optional[Dict[str, Any]]) -> str:
        # Non-dict params fail json.dumps -> caught by callers' fail-open paths,
        # so both get() and set() skip caching consistently.
        serialized = json.dumps(params, sort_keys=True) if params else ""
        digest = hashlib.sha256(
            f"{method}\n{url}\n{serialized}".encode("utf-8")
        ).hexdigest()
        return f"{HTTPCache.NAMESPACE}:{digest}"

    def get(self, method: str, url: str, params: Optional[Dict[str, Any]]) -> Optional[dict]:
        """Return a cached response entry, or None on miss/error. Never raises."""
        if method != "GET" or not self.enabled:
            return None
        try:
            client = self.redis
            if client is None:
                return None
            raw = client.get(self._generate_key(method, url, params))
            if not raw:
                return None
            entry = json.loads(raw.decode("utf-8"))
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
    ) -> None:
        """Cache a 2xx GET response. Never raises."""
        if method != "GET" or not self.enabled or response is None:
            return
        if not (200 <= response.status_code < 300):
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
                self._generate_key(method, url, params),
                self.TTL_SECONDS,
                json.dumps(entry),
            )
        except Exception as exc:
            logger.warning(
                "HTTP cache set failed",
                extra_data={"url": url, "error": str(exc)},
            )


def reconstruct_response(entry: dict):
    """Rebuild a requests.Response from a cached entry (from_cache=True)."""
    import requests

    response = requests.Response()
    response.status_code = int(entry["status_code"])
    response._content = base64.b64decode(entry["body_b64"])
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
```

Nota: `CacheError` se importa y se usa de forma implícita (la validación en `__init__` puede lanzarlo). Si el linter marca el import como sin uso, la validación lo usa: `validate_redis_url(url)` lanza `CacheError`; no elimines el import si algún test lo referencia desde este módulo.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/common/test_http_cache.py -v`
Expected: 17 PASS (5 de Task 1 + 12 nuevos).

- [ ] **Step 5: Commit**

```bash
git add tools/common/http_cache.py tests/common/test_http_cache.py
git commit -m "feat(common): add Redis-backed HTTP response cache"
```

---

### Task 3: Cablear la caché en `request_with_retry`

**Files:**
- Modify: `tools/common/http.py` (imports, firma de `request_with_retry` líneas ~184-277, lógica get/set)
- Modify: `tests/common/test_http.py` (añadir servidor con contador + tests de wiring)

**Interfaces:**
- Consumes: `get_http_cache`, `reconstruct_response` desde `common.http_cache` (Task 2); `HTTPCache.enabled`.
- Produces: `request_with_retry(..., cache: bool = True)` — nuevo parámetro con valor por defecto True. En hit, la respuesta devuelta lleva `from_cache = True`. Firma final:

```python
def request_with_retry(
    method: str,
    url: str,
    params: Optional[Dict[str, Any]] = None,
    json: Optional[Any] = None,
    headers: Optional[Dict[str, Any]] = None,
    data: Optional[Any] = None,
    files: Optional[Any] = None,
    timeout: int = 30,
    max_retries: int = 3,
    stream: bool = False,
    allow_redirects: bool = True,
    cache: bool = True,
) -> "requests.Response":
```

- [ ] **Step 1: Write the failing tests**

a) Añadir a `tests/common/test_http.py` un servidor con contador GET (no tocar `_local_server`; los tests existentes siguen igual):

```python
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
        from test_http_cache import FakeRedis

        fake = FakeRedis()
    cache = HTTPCache(redis_url="redis://localhost:6379/0")
    cache._redis = fake
    cache._disabled = False
    monkeypatch.setattr(http_module, "get_http_cache", lambda: cache)
    return cache
```

b) Añadir los tests de wiring:

```python
@pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests not installed")
def test_cache_hit_second_get_skips_server(monkeypatch):
    from common.http import request_with_retry as rwr  # noqa: F401  (import check)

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
    _patched_cache(monkeypatch)
    try:
        request_with_retry("POST", url, timeout=5, json={"a": 1})
        request_with_retry("POST", url, timeout=5, json={"a": 1})
        assert handler.hits == 0  # POST no cuenta como GET; el handler solo hace do_GET
    finally:
        server.shutdown()
        server.server_close()
```

Nota sobre `test_post_is_not_cached`: el servidor de prueba no define `do_POST`, así que POST devuelve 501 y el test verifica que no hay write-back (el store del FakeRedis queda vacío). Añade el store del fake al assert para hacerlo explícito:

```python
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
```

c) Test de no-caché de errores (500):

```python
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
```

d) Test de fail-open cuando Redis cae en get (la caché inicializada falla → fetch normal):

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/common/test_http.py -v`
Expected: FAIL — los tests de hit no encuentran `get_http_cache` en `common.http` (`AttributeError: <module 'common.http'> has no attribute 'get_http_cache'`) y `request_with_retry` aún no acepta `cache=` (`TypeError`).

- [ ] **Step 3: Write minimal implementation**

En `tools/common/http.py`:

a) Añadir al bloque de imports (tras `from common.structured_logging import get_logger`):

```python
from common.http_cache import get_http_cache, reconstruct_response
```

b) Añadir `cache: bool = True` como último parámetro de `request_with_retry` y una línea en el docstring tras `allow_redirects`:

```python
        cache: bool = True,
```

```python
        cache: Consult the Redis HTTP cache for GET requests (default True).
            Ignored for non-GET, stream=True, or when REDIS_URL is unset.
```

c) Insertar la lógica de caché en el cuerpo (el fetch existente queda exactamente igual; `cacheable` se evalúa una vez):

```python
    if not REQUESTS_AVAILABLE:
        raise RuntimeError("requests library is not available")

    http_cache = get_http_cache()
    cacheable = (
        cache and method == "GET" and not stream and http_cache.enabled
    )

    if cacheable:
        cached = http_cache.get(method, url, params)
        if cached is not None:
            logger.info(
                f"HTTP cache hit: {method} {url}",
                extra_data={
                    "http_method": method,
                    "url": url,
                    "cache": "hit",
                },
            )
            return reconstruct_response(cached)

    session = get_session()
```

d) Justo antes del `return response` final (después del log de "HTTP response"), añadir el write-back:

```python
    if cacheable and 200 <= response.status_code < 300:
        http_cache.set(method, url, params, response)

    return response
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/common/test_http.py tests/common/test_http_cache.py -v`
Expected: PASS completo (los 4 tests de wiring nuevos + todos los previos de test_http.py intactos).

- [ ] **Step 5: Verify no regression across the whole Python suite**

Run: `python3 -m pytest tests/ -x -q`
Expected: PASS. Los tests de `tests/tools/` mockean el fetch y no requieren Redis (sin `REDIS_URL` la caché está deshabilitada y el camino es idéntico al actual).

- [ ] **Step 6: Commit**

```bash
git add tools/common/http.py tests/common/test_http.py
git commit -m "feat(common): cache GET responses in request_with_retry"
```

---

### Task 4: Documentar en README y verificación final

**Files:**
- Modify: `README.md` (sección nueva "HTTP cache", inmediatamente después de la sección "Source contract")

**Interfaces:**
- Consumes: comportamiento final de Tasks 1-3.
- Produces: documentación operativa (sin cambios de código).

- [ ] **Step 1: Añadir la sección al README**

Localizar la sección `## Source contract` en `README.md` e insertar inmediatamente después:

```markdown
## HTTP cache

All source and fetch tools share a single HTTP entry point
(`tools/common/http.py::request_with_retry`). When `REDIS_URL` is configured,
successful GET responses are cached in Redis for **1 hour** (fixed TTL):

- **Cache key:** `osint:http:v1:<sha256(method, url, sorted params)>`.
- **What is cached:** GET responses with 2xx status only. HTTP errors
  (4xx/5xx), timeouts and network exceptions are never cached — the next
  call retries the fetch.
- **Size guard:** response bodies larger than 10 MB are not cached.
- **Fail-open:** if Redis is unreachable or `REDIS_URL` is unset, tools
  behave exactly as before (direct fetch). The cache never breaks a request.
- **Opt-out:** pass `cache=False` to `request_with_retry` to bypass the
  cache for a specific call. `stream=True` requests are never cached.
- **Observability:** cache hits return a response with `from_cache = True`
  and log `HTTP cache hit` to stderr.

No new environment variables are required: the cache is active only when the
existing `REDIS_URL` is set (same validation as the LLM cache: localhost
hosts only).
```

- [ ] **Step 2: Verificación final completa**

Run:
```bash
python3 -m pytest tests/common/ tests/tools/ -q
go test ./...
```
Expected: todo PASS.

Run: `git log --oneline -5`
Expected: 4 commits nuevos del plan (`refactor(common): extract validate_redis_url...`, `feat(common): add Redis-backed HTTP response cache`, `feat(common): cache GET responses in request_with_retry`, `docs(readme): document HTTP cache behavior`).

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs(readme): document HTTP cache behavior"
```

---

## Self-review del plan (hecho por el autor)

1. **Cobertura del spec**: §2 decisiones → Task 2/3 (TTL, clave, guarda, GET-only, opt-out, fail-open); §3 alcance → Tasks 1-4 (llm_cache extracción, http_cache nuevo, wiring, README, tests); §4 clave/valor → Task 2; §5 flujo → Task 3; §6 errores → Task 2 (`test_disabled_*`, fail-open) y Task 3 (no-caché de errores); §7 tests 1-9 → Task 1 (nº 9), Task 2 (nº 1,2,3,4,7,8 con stubs, nº 2 "expiry" vía `test_set_uses_fixed_ttl` que aserta el TTL del setex), Task 3 (nº 4,5,6 en wiring); §8 docs → Task 4.

2. **Placeholders**: ninguno — todos los pasos contienen código completo.
3. **Consistencia de tipos**: `HTTPCache.get/set(method, url, params, response)`, `reconstruct_response(entry)`, `get_http_cache()` y el parámetro `cache: bool = True` se usan con los mismos nombres en Tasks 2 y 3. `validate_redis_url`/`CacheError` de Task 1 se importan igual en Task 2.
