# Diseño: Fase 5.2 — Caché HTTP con Redis (`request_with_retry`)

## 1. Contexto

Las 7 fuentes `*_search` y las herramientas de fetch (`boe`, `borme`, `doc_extractor`, ...) obtienen todo su contenido a través de `tools/common/http.py::request_with_retry`, el punto único de paso HTTP del toolset Python. Las fuentes oficiales (BOE, BORME, TED, DOUE, ...) publican una vez al día y responden lento; repetir la misma investigación re-descarga y re-parsea los mismos documentos.

La infraestructura Redis ya existe parcialmente:

- Go compila `go-redis/v9` y el health check de Redis está implementado (`internal/health/checks.go`, condicionado a `REDIS_URL`).
- Python tiene `redis-py` y una caché de respuestas LLM (`tools/common/llm_cache.py`) con validación SSRF (solo hosts locales), TTL validado y fail-open.

Este spec añade una **caché de respuestas HTTP crudas** dentro de `request_with_retry`. Objetivos, con igual peso:

1. **Ahorrar requests a las fuentes públicas** (rate-limit friendliness).
2. **Velocidad percibida del orquestador** en investigaciones repetidas.

## 2. Decisiones de diseño (aprobadas)

| Decisión | Elección |
|---|---|
| Capa | Respuestas HTTP crudas dentro de `request_with_retry`, clave por URL (+params). |
| Contenido | Solo 2xx con cuerpo completo. Errores (4xx/5xx), timeouts y excepciones **nunca** se cachean (sin caché negativa). |
| TTL | Fijo **3600 s** (1 hora). Sin env var nueva; coincide con el default de `LLM_CACHE_TTL`. |
| Métodos | Solo GET. `stream=True` no se cachea. |
| Activación | Por defecto ON para GETs, con opt-out por llamada (`cache=False`). |
| Fail-open | Sin `REDIS_URL` o con Redis caído → fetch normal, la caché jamás rompe un fetch. |
| Implementación | Módulo nuevo `tools/common/http_cache.py` (Opción A). No se generaliza a clase base; `LLMCache` queda intacto salvo extracción pura de `validate_redis_url`. |

## 3. Alcance

| Módulo | Tipo de cambio | Descripción |
|---|---|---|
| `tools/common/http_cache.py` | Nuevo | Clase `HTTPCache` + singleton `get_http_cache()`; cliente redis-py perezoso con lock. |
| `tools/common/llm_cache.py` | Extracción pura | `_validate_redis_url` → función pública `validate_redis_url()` a nivel de módulo; `LLMCache` delega. Comportamiento idéntico. |
| `tools/common/http.py` | Cableado | `request_with_retry` gana parámetro `cache: bool = True`; lookup antes del fetch, write-back después. |
| `tests/common/test_http.py` | Extensión | Tests de integración caché + `request_with_retry` con stub de cliente. |
| `tests/common/test_http_cache.py` | Nuevo | Tests unitarios de `HTTPCache` con stub (no existe `fakeredis` en el entorno). |
| `README.md` | Docs | Sección "HTTP cache": qué cachea, TTL, fail-open, cómo desactivar por llamada. |

Fuera de alcance: caché de envelopes de resultados (`build_search_result`), caché negativa, TTL por fuente, Prometheus desde los tools Python, migración de `LLMCache` a clase base común.

## 4. Clave y valor

- **Clave**: `osint:http:v1:<sha256(method + "\n" + url + "\n" + json.dumps(params, sort_keys=True) si params else "")>`. Prefijo con namespace para no colisionar con las claves del LLM cache.
- **Valor**: JSON `{status_code, content_type, body_b64, url, cached_at}`.
  - `body_b64`: `response.content` en base64 (sobrevive binarios; requests ya entrega el cuerpo descomprimido).
  - Headers mínimos: solo `content_type` es necesario para reconstruir la respuesta.
- **TTL**: `ex=3600` en el SET.
- **Guarda de tamaño**: cuerpos > 10 MB (`MAX_CACHEABLE_BYTES`) no se cachean — protege la memoria de Redis y excluye justamente los documentos grandes y volátiles.

## 5. Flujo en `request_with_retry`

```
si method == GET y cache y not stream:
    hit = HTTPCache.get(url, params)
    si hit: return reconstruct_response(hit)   # response.from_cache = True
respuesta = fetch normal (retry/backoff actual, sin cambios)
si method == GET y cache y not stream y 2xx y len(body) <= 10MB:
    HTTPCache.set(url, params, respuesta)
return respuesta
```

- **Reconstrucción**: `requests.Response` con `status_code`, `headers` mínimos (`Content-Type`), `._content = base64.b64decode(body_b64)`, `.encoding` desde el charset de `Content-Type` (fallback `utf-8`), `.url`. Atributo extra `from_cache = True` para observabilidad y para que los tools puedan loguearlo.
- El camino de error/exitisting behavior (429/503 Retry-After, backoff, `_simple_retry_request`) no cambia.

## 6. Manejo de errores (fail-open total)

| Situación | Comportamiento |
|---|---|
| `REDIS_URL` sin configurar | Sin cliente; fetch directo. CI y entornos offline intactos. |
| Redis caído / timeout en GET | Warning a stderr vía `structured_logging`; fetch normal. |
| Redis caído / timeout en SET | Warning a stderr; se devuelve la respuesta fresca igualmente. |
| Respuesta 4xx/5xx, timeout, excepción de red | Nunca se cachea; el siguiente paso repite el fetch. |
| Cuerpo > 10 MB | No se cachea; se devuelve la respuesta fresca. |

- Cliente perezoso: se instancia al primer uso con `threading.Lock` (el pool de conexiones de redis-py es thread-safe; `borme_search` usa 8 workers).
- La validación de `REDIS_URL` usa la misma lista de hosts permitidos que `LLMCache` (SSRF: solo `localhost`, `127.0.0.1`, `::1`).

## 7. Testing (offline, determinista)

Stub de cliente Redis en los tests (no existe `fakeredis` instalado), siguiendo el patrón de los tests existentes:

1. **Hit/miss**: primera llamada fetch + write-back; segunda llamada reconstruye sin fetch.
2. **Expiry**: simulado manipulando el stub (entrada caducada → refetch).
3. **Fail-open**: stub que lanza excepción en get y en set → fetch normal, sin excepción hacia el llamador.
4. **No caché de errores**: respuestas 4xx/5xx y excepciones no generan write-back.
5. **Opt-out**: `cache=False` no consulta ni escribe.
6. **GET-only y stream**: POST y `stream=True` ignoran la caché.
7. **Guarda de 10 MB**: cuerpo grande → respuesta fresca, sin write-back.
8. **`REDIS_URL` unset**: no se instancia cliente ni se toca Redis.
9. **Extracción `validate_redis_url`**: los tests existentes de `llm_cache` siguen pasando sin cambios de comportamiento.

## 8. Documentación

- `README.md`: sección "HTTP cache" — qué cachea (GET 2xx), clave, TTL fijo 1h, guarda de tamaño, fail-open, cómo desactivar por llamada (`cache=False`), y que requiere `REDIS_URL` para activarse.
- Sin env vars nuevas: `REDIS_URL` ya está documentada para health/LLM cache.
