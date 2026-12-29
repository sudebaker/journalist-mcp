import io
import os
import unittest
import uuid

from test_acquisition import DATASETS, entry, feed
from procurement.parser import read_atom, parse_entry, NS
from procurement.query import shape, query, build, encode_cursor
from procurement.storage import ingest, migrate

SCOPE = dict(dataset='placsp_minor', period='2021-08')


class Names(unittest.TestCase):
    def test_scope_and_cursor(self):
        for args in [dict(winner_name='S.L.'), dict(winner_name='%%'), dict(winner_name='a'),

                     dict(winner_name='Bosque', modifications_only=True)]:
            with self.assertRaises(ValueError):
                shape('search', dict(SCOPE, **args))
        with self.assertRaises(ValueError):
            shape('search', dict(dataset='placsp_minor', periods=['2021-08','2021-09'], winner_name='Bosque'))
        q = shape('search', dict(SCOPE, winner_name='Bosque'))
        sql, params = build('search', q)
        self.assertNotIn('Bosque', sql)
        cursor = encode_cursor('search', q, dict(source_updated_at=None, source_id='fixture', version_sha256='1'*64))
        with self.assertRaises(ValueError):
            shape('search', dict(SCOPE, winner_name='Campo', cursor=cursor))

    @unittest.skipUnless(os.getenv('PROCUREMENT_TEST_DATABASE_URL'), 'temporary database')
    def test_match_only_relevant_winners(self):
        import psycopg2
        conn = psycopg2.connect(os.environ['PROCUREMENT_TEST_DATABASE_URL'])
        self.addCleanup(conn.close)
        migrate(conn)
        ds = DATASETS[SCOPE['dataset']]
        records = []
        for i, (name, number) in enumerate([
                ('Árbol-Verde SL', 'B12345674'), ('ARBOL VERDE S.L.', 'A12345674'),
                ('Superárbol Verde', 'A12345674'), ('Árbol Verde', '12345678Z')]):
            text = entry(identifier='test:'+uuid.uuid4().hex).replace('Winner 2', name).replace('B123', number)
            record = parse_entry(read_atom(io.BytesIO(feed(text).encode())).find('a:entry', NS))
            records.append(('test.atom', i+1, record))
        ingest(conn, ds, '2021-08', uuid.uuid4().hex*2, 100, 'local:fixture', ds.package('2021-08'),
               'local_unverified', records)
        args = dict(SCOPE, winner_name='arbol verde', limit=1)
        def run(a):
            return query(conn, 'search', shape('search', a))
        self.assertFalse(run(args)['rows'])
        first = run(dict(args, include_local_unverified=True))
        second = run(first['next_arguments'])
        self.assertFalse(second['has_more'])
        matches = [r['matched_winners'] for r in first['rows']+second['rows']]
        self.assertTrue(all(m[0]['valid_control'] for m in matches))
        self.assertEqual([len(m) for m in matches], [1,1])
        self.assertEqual({m[0]['identifiers'][0]['value'] for m in matches}, {'A12345674','B12345674'})
