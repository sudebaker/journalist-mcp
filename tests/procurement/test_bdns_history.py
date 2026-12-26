from datetime import timedelta
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import test_acquisition  # installs the tools path for unittest discovery
from bdns import history as h, local
from bdns_search.main import _item_to_evidence

DAY = h.today()
NIF = "B12345674"


def grant(i=1, beneficiary=NIF+" FICTICIA SL", amount=12):
    return dict(id=i, codConcesion="PR"+str(i), beneficiario=beneficiary,
                fechaConcesion=str(DAY), importe=amount, numeroConvocatoria="100",
                fechaAlta=str(DAY), idPersona=42, urlBR="https://example.invalid")


def page(rows):
    return json.dumps(dict(number=0, size=h.SIZE, totalElements=len(rows), content=rows,
                           totalPages=int(bool(rows)), numberOfElements=len(rows))).encode(), None


class History(unittest.TestCase):
    def test_minimization(self):
        row = h.project(grant(), DAY)
        self.assertEqual(row["beneficiario"], NIF)
        self.assertFalse({"idPersona", "urlBR"} & row.keys())
        for invalid in ("***1111** FICTICIA SL", "B12345678 FICTICIA SL", "FICTICIA SL", NIF+" A12345678"):
            self.assertIsNone(h.project(grant(beneficiary=invalid), DAY))
        with self.assertRaises(ValueError):
            h.project(grant(), DAY-timedelta(days=1))
        with patch.object(h, "fetch", return_value=page([grant(), grant()])):
            with self.assertRaises(ValueError):
                h.collect(DAY, 1)

    def test_partial_and_unstable_pages(self):
        payload = json.loads(page([grant()])[0])
        payload.update(totalElements=2, totalPages=2, size=1)
        with patch.object(h, "SIZE", 1), patch.object(h, "fetch", return_value=(json.dumps(payload).encode(), None)), patch.object(h.time, "sleep"):
            self.assertEqual(h.collect(DAY, 1)[0], "partial")
            with self.assertRaises(ValueError):
                h.collect(DAY, 2)

    @unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "requires disposable DB")
    def test_history(self):
        import psycopg2
        dsn = os.environ["PROCUREMENT_TEST_DATABASE_URL"]
        conn = psycopg2.connect(dsn)
        self.addCleanup(conn.close)
        with conn, conn.cursor() as cur:
            cur.execute(Path(h.__file__).with_suffix(".sql").read_text())
        def sync(rows):
            with patch.object(h, "fetch", return_value=page(rows)):
                return h.update(conn, DAY, 1, True)
        def lookup():
            with patch.dict(os.environ, BDNS_READ_DSN=dsn):
                return local.lookup(NIF, str(DAY), str(DAY), 5, _item_to_evidence)["structured_content"]
        self.assertEqual(sync([grant(), grant(2, "***0000**")])["retained"], 1)
        with patch.object(h, "fetch") as net:
            self.assertTrue(h.update(conn, DAY, 1)["reused"])
            net.assert_not_called()
        sync([grant()])
        sync([grant(amount=30)])
        result = lookup()
        self.assertEqual(result["coverage"], "pages_read")
        self.assertEqual(result["results"][0]["metadata"]["importe"], "30")
        with conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM bdns.revision WHERE code='PR1'")
            self.assertEqual(cur.fetchone(), (2,))
        # A failed or truncated scheduled renewal must roll back without
        # hiding the last snapshot or moving its expiry.
        with conn, conn.cursor() as cur:
            cur.execute("SELECT id,captured FROM bdns.latest WHERE day=%s", (DAY,))
            before = cur.fetchone()
        complete = dict(filter_pages_read=True, pages=[{"modified": "v1"}])
        mixed = dict(complete, pages=[{"modified": "v1"}, {"modified": "v2"}])
        for result in (TimeoutError(), ("partial", {"filter_pages_read": False}, {}),
                       ("pages_read", complete, {}), ("pages_read", mixed, {})):
            with patch.object(h, "collect", side_effect=[result]), self.assertRaises(ValueError):
                h.update(conn, DAY, 3, refresh=True, require_complete=True)
            with conn, conn.cursor() as cur:
                cur.execute("SELECT id,captured FROM bdns.latest WHERE day=%s", (DAY,))
                self.assertEqual(cur.fetchone(), before)
            self.assertEqual(lookup()["results"][0]["metadata"]["importe"], "30")
        with patch.object(h, "fetch", return_value=page([grant(amount=30)])):
            self.assertTrue(h.update(conn, DAY, 3, refresh=True, require_complete=True)["filter_pages_read"])
        with patch.object(h, "fetch", side_effect=TimeoutError):
            self.assertEqual(h.update(conn, DAY, 1, True)["state"], "failed")
        self.assertEqual(lookup()["coverage"], "unavailable")
        sync([grant(7)])
        with conn, conn.cursor() as cur:
            h.suppress(cur, "PR7")
        self.assertEqual(sync([grant(7)])["retained"], 0)
        sync([])
        self.assertEqual(lookup()["results"], [])
        with conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM bdns.revision WHERE code='PR1'")
            self.assertEqual(cur.fetchone(), (0,))

        with patch.object(h, "fetch") as net:
            with self.assertRaisesRegex(ValueError, "different scope"):
                h.update(conn, DAY, 1, True, region=77)
            net.assert_not_called()
        other = DAY - timedelta(days=1)
        row = dict(grant(33), fechaConcesion=str(other))
        with patch.object(h, "fetch", return_value=page([row])) as net:
            result = h.update(conn, other, 1, region=77)
            self.assertTrue(result["filter_pages_read"])
            self.assertEqual(result["state"], "partial")
            self.assertTrue(h.update(conn, other, 3, region=77)["reused"])
            with self.assertRaisesRegex(ValueError, "different scope"):
                h.update(conn, other, 1)
            net.assert_called_once_with(other, 0, 77)
        with patch.dict(os.environ, BDNS_READ_DSN=dsn):
            d = local.lookup(NIF, str(other), str(other), 5, _item_to_evidence)["structured_content"]
            self.assertEqual(d["coverage"], "partial")
            self.assertEqual(d["results"][0]["metadata"]["impact_region_id"], 77)

        with patch.object(h, "fetch", return_value=page([grant(i) for i in range(40,47)])):
            h.update(conn, DAY, 1, True)
        with patch.dict(os.environ, BDNS_READ_DSN=dsn):
            data, counts, _ = local.lookup_many(["A12345674", NIF], str(DAY), str(DAY), 5,
                                                _item_to_evidence, (0,1))
            self.assertEqual(list(data), [NIF])
            self.assertEqual(counts, {NIF:7})
            self.assertTrue(data[NIF]["structured_content"]["truncated"])
