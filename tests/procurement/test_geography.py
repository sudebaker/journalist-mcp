import io
import os
import unittest
import uuid

from test_acquisition import DATASETS, entry, feed
from procurement.parser import read_atom, parse_entry, NS
from procurement.query import shape, query, encode_cursor
from procurement.storage import ingest, migrate

SCOPE = dict(dataset='placsp_minor', period='2020-07', geo_role='execution', geo_area='09')


class Geography(unittest.TestCase):
    def test_catalogue(self):
        from procurement.geography import PROVINCES, REGIONS
        codes = [n for children in PROVINCES.values() for n in children]
        self.assertEqual(len(REGIONS), 19)
        self.assertEqual(len(PROVINCES), 52)
        self.assertEqual(len(codes), 59)
        self.assertEqual(len(set(codes)), len(codes))
        self.assertEqual(PROVINCES["38"], ["ES703","ES706","ES707","ES709"])

    def test_constraints(self):
        for extra in [dict(geo_area='ES00'), dict(geo_role='supplier'),
                      dict(geo_area='ES41', geo_city='León'), dict(execution_nuts='ES412')]:
            with self.assertRaises(ValueError):
                shape('search', dict(SCOPE, **extra))
        q = shape('search', SCOPE)
        cursor = encode_cursor('search', q, dict(source_updated_at=None, source_id='fixture', version_sha256='1'*64))
        with self.assertRaises(ValueError):
            shape('search', dict(SCOPE, geo_role='buyer', cursor=cursor))

    @unittest.skipUnless(os.getenv('PROCUREMENT_TEST_DATABASE_URL'), 'temporary database')
    def test_locations(self):
        import psycopg2
        conn = psycopg2.connect(os.environ['PROCUREMENT_TEST_DATABASE_URL'])
        self.addCleanup(conn.close)
        migrate(conn)
        ds = DATASETS[SCOPE['dataset']]
        records = []
        for i, code in enumerate(['ES412','ES41','ES705','ES709',None]):
            text = entry(identifier='test:'+uuid.uuid4().hex).replace('Winner 2', 'Árbol Verde SL').replace('B123','B12345674')
            r = parse_entry(read_atom(io.BytesIO(feed(text).encode())).find('a:entry', NS))
            r['buyer']['location'] = dict(country_code='ES',postal_zone='28001',city='Madrid')
            r['project']['execution_locations'] = [dict(country_subentity_code=code,city='Río Alto')]
            r['lots'] = [dict(lot_id='L',execution_locations=[dict(country_subentity_code='ES413',city='Otro')])]
            records.append(('test.atom',i+1,r))
        ingest(conn,ds,SCOPE['period'],uuid.uuid4().hex*2,100,'local:fixture',ds.package(SCOPE['period']),'local_unverified',records)
        def search(**changes):
            return query(conn,'search',shape('search',dict(SCOPE,include_local_unverified=True,**changes)))['rows']
        self.assertEqual(len(search(geo_city='rio alto')),1)
        self.assertFalse(search(geo_city='Otro'))
        self.assertEqual(len(search(geo_area='ES41')),5)
        self.assertEqual(len(search(geo_area='35')),1)
        self.assertEqual(len(search(geo_area='ES70')),2)
        self.assertEqual(len(search(geo_role='buyer',geo_area='28',geo_city='Madrid')),5)
        self.assertFalse(search(geo_role='buyer'))
        self.assertFalse(search(geo_area='28'))
        self.assertEqual(search(geo_area='24')[0]['matched_locations'][0]['lot_id'],'L')
        self.assertTrue(search(winner_name='arbol')[0]['matched_locations'])
        self.assertFalse(search(geo_area='24',winner_name='arbol'))
