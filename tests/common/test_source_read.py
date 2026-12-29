"""No external access. Exercise transport and incomplete pages independently."""
from datetime import date
import io
import json
from pathlib import Path
import signal
import sys
import time
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from bdns_search import main as grants
from common.source_read import SourceError, deadline, read
from contratacion_search import main as contracts


def response(code, body=b"ok", **headers):
    r = requests.Response()
    r.raw = io.BytesIO(body)
    r.status_code = code
    r.headers.update(headers)
    return r


@pytest.mark.parametrize("error", [requests.Timeout(), response(503), response(429, **{"Retry-After": "1"})])
def test_one_transient_retry(error):
    with patch("requests.Session.get", side_effect=[error, response(200)]) as get, patch("time.sleep") as sleep:
        assert read("https://example.org", deadline(), 8) == b"ok"
        assert get.call_count == 2 and not get.call_args.kwargs["allow_redirects"]
        sleep.assert_called_once()


@pytest.mark.parametrize("error", [response(403), response(302), response(200, b""), response(200, b"abcd"),
                                   requests.exceptions.SSLError(), response(429, **{"Retry-After": "90"})])
def test_no_retry(error):
    with patch("requests.Session.get", side_effect=[error]) as get, pytest.raises(SourceError):
        read("https://example.org", deadline(), 3)
    assert get.call_count == 1


@pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="POSIX CLI")
def test_wall_limit():
    handler = signal.getsignal(signal.SIGALRM)
    with patch("requests.Session.get", side_effect=lambda *a, **kw: time.sleep(2)), pytest.raises(SourceError, match="deadline"):
        read("https://example.org", deadline(0.1), 8)
    assert signal.getsignal(signal.SIGALRM) == handler


def page(ids, total, number=0):
    return json.dumps(dict(content=[dict(id=i, fechaConcesion="2024-01-01") for i in ids],
                           size=2, number=number, numberOfElements=len(ids), totalElements=total,
                           totalPages=(total+1)//2, last=number+1 >= (total+1)//2)).encode()


@pytest.mark.parametrize("bad", [b"{}", b"<html/>", page([], 1), page([1, 1], 2), page([1], 4)])
def test_bad_first_page_is_not_zero(bad):
    with patch.object(grants, "read", return_value=bad):
        rows, error = grants.search_bdns("test", "name", "2024-01-01", "2024-01-31", 2, {})
        assert rows is None and error


@pytest.mark.parametrize("bad", [page([4], 3, 1), page([2, 4], 4, 1), page([3], 4, 1), SourceError("deadline")])
def test_never_mix_pages(bad):
    coverage = {}
    with patch.object(grants, "PAGE_SIZE_CAP", 2), patch.object(grants, "read", side_effect=[page([1, 2], 4), bad]):
        rows, error = grants.search_bdns("test", "name", "2024-01-01", "2024-01-31", 4, coverage)
        assert not error and len(rows) == 2
        assert coverage["coverage_status"] == "partial" and coverage["pages_verified"] == 1


def test_confirmed_empty():
    coverage = {}
    with patch.object(grants, "read", return_value=page([], 0)):
        assert grants.search_bdns("test", "name", "2024-01-01", "2024-01-31", 2, coverage) == ([], None)
    assert coverage["coverage_status"] == "complete"


def test_atom_requires_feed_and_validated_next():
    day = date(2026, 1, 1)
    feed = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>one</id>
        <updated>2026-01-01</updated><title>Test</title></entry><link rel="next" href="URL"/></feed>"""
    with patch.object(contracts, "read", return_value=b"<html/>"):
        assert contracts._search_live_atom("test", "name", day, day, 2, {})[0] is None
    for url, calls, why in [(b"https://example.org/", 1, "unexpected_next"),
                            (contracts.LIVE_FEED.replace(".atom", "_20260101_000000.atom").encode(), 2, "deadline")]:
        coverage = {}
        with patch.object(contracts, "read", side_effect=[feed.replace(b"URL", url), SourceError("deadline")]) as get:
            rows, error = contracts._search_live_atom("test", "name", day, day, 2, coverage)
            assert not error and get.call_count == calls and coverage["interruption"] == why
            assert coverage["pages_verified"] == 1
