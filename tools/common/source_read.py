"""Bounded public GETs for single-process CLI tools, without shared caches or redirects."""
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import math
import signal
import threading
import time

from common.user_agent import new_user_agent


class SourceError(ValueError):
    """Only public reason codes, never URLs, query strings or response bodies."""


def deadline(seconds=22):
    return time.monotonic() + seconds


@contextmanager
def _watchdog(end):
    # requests read timeout is an inactivity limit, not a deadline on a slow body.
    def expired(*_):
        raise SourceError("deadline")

    remaining = end - time.monotonic()
    if remaining <= 0:
        raise SourceError("deadline")
    if (not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread()
            or signal.getitimer(signal.ITIMER_REAL)[0]):
        yield
        return
    old = signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, remaining)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def _delay(value):
    if value is None:
        return 0.5
    try:
        wait = int(value) if value.isdecimal() else parsedate_to_datetime(value).timestamp() - time.time()
        if math.isfinite(wait):
            return max(0.5, wait)
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    raise SourceError("retry_after_invalid")


def read(url, end, limit, accept="application/json", params=None, timeout=12, profile=None):
    import requests

    with _watchdog(end), requests.Session() as session:
        session.trust_env = False
        session.headers.update({"User-Agent": profile or new_user_agent(), "Accept": accept})
        for attempt in range(2):
            left = end - time.monotonic()
            if left <= 0:
                raise SourceError("deadline")
            wait = 0.5
            try:
                with session.get(url, params=params, timeout=(min(4, left), min(timeout, left)),
                                 stream=True, allow_redirects=False) as response:
                    if response.status_code == 200:
                        body = bytearray()
                        for piece in response.iter_content(16384):
                            if time.monotonic() >= end:
                                raise SourceError("deadline")
                            if len(body) + len(piece) > limit:
                                raise SourceError("body_limit")
                            body.extend(piece)
                        if not body:
                            raise SourceError("empty_body")
                        return bytes(body)
                    reason = f"http_{response.status_code}"
                    if response.status_code not in (408, 429, 500, 502, 503, 504):
                        raise SourceError(reason)
                    wait = _delay(response.headers.get("Retry-After"))
            except requests.exceptions.SSLError:
                raise SourceError("tls") from None
            except (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError):
                reason = "transport"
            except requests.RequestException:
                raise SourceError("request_failed") from None
            if attempt or wait > 3 or time.monotonic() + wait + 1 >= end:
                raise SourceError(reason)
            time.sleep(wait)


def interrupted(coverage, results, pages, reason):
    if not pages or coverage is None:
        return None, f"Fuente no verificable ({reason}). No se puede concluir ausencia."
    coverage.update(coverage_status="partial", pages_verified=pages, interruption=reason,
                    coverage_warning=f"{pages} páginas verificadas. Consulta interrumpida ({reason}). "
                                     "Sin conclusión sobre el resto.")
    return results, None
