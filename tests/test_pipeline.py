import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from ecommerce.demo import generate, server
from ecommerce.etl import connect, load, pages
from ecommerce.report import cohorts, experiment, funnel, supply


@contextmanager
def live_api(data):
    with server(data) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{httpd.server_port}'
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


class PipelineTests(unittest.TestCase):
    def test_seeded_dataset_default(self):
        first = generate()
        self.assertEqual(first, generate())
        self.assertGreaterEqual(len(first['events']) + len(first['orders']), 50_000)
        self.assertLess(len(first['orders']), len(first['sessions']))

    def test_loopback_api_pagination_and_errors(self):
        data = generate(35)
        with live_api(data) as url:
            chunks = list(pages(url, 'events', 7))
            self.assertGreater(len(chunks), 1)
            self.assertEqual(sum(chunks, []), data['events'])
            with self.assertRaises(HTTPError) as err:
                urlopen(url + '/api/v1/events?limit=1001')
            self.assertEqual(err.exception.code, 400)
            with self.assertRaises(HTTPError) as err:
                urlopen(url + '/api/v1/does-not-exist')
            self.assertEqual(err.exception.code, 404)

    def test_api_not_remote(self):
        for url in ('https://127.0.0.1', 'http://example.com', 'http://127.0.0.1@evil.example', 'http://127.0.0.1/api'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                list(pages(url, 'events'))

    def test_repeat_load_and_rollback(self):
        data = generate(35)
        with closing(connect(':memory:')) as db:
            with live_api(data) as url:
                first = load(db, url, 7)
                self.assertEqual(first, load(db, url, 9))
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            broken = generate(50)
            broken['events'][0]['session_id'] = 9999
            with live_api(broken) as url, self.assertRaises(sqlite3.IntegrityError):
                load(db, url)
            self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0], first['events'])

    def test_ordered_funnel_and_first_exposure_experiment(self):
        data = generate(3)
        data['customers'] = [{'customer_id':1,'variant':'A'},{'customer_id':2,'variant':'B'}]
        data['sessions'] = [dict(session_id=i,customer_id=c,session_date=d,channel='direct')
                            for i,c,d in [(1,1,'2025-01-01'),(2,1,'2025-02-01'),(3,2,'2025-06-30')]]
        data['events'] = [dict(event_id=i,session_id=s,ordinal=o,event_type=t,product_id=1)
                          for i,s,o,t in [(1,1,1,'view'),(2,1,2,'checkout'),(3,1,3,'cart'),
                                          (4,2,1,'view'),(5,2,2,'cart'),(6,2,3,'checkout'),
                                          (7,2,4,'purchase'),(8,3,1,'view')]]
        data['orders'] = [dict(order_id=1,session_id=2,product_id=1,quantity=2,total_cents=6400,
                              order_date='2025-02-01',promised_date='2025-02-04',delivered_date='2025-02-04')]
        with live_api(data) as url, closing(connect(':memory:')) as db:
            load(db,url)
            f = list(funnel(db))[0]
            self.assertEqual((f['sessions'],f['viewed'],f['carted'],f['checkout'],f['purchased']), (3,3,2,1,1))
            a = experiment(db)
            self.assertEqual((a['a_exposures'],a['b_exposures'],a['a_converted']), (1,1,0))
            c = list(cohorts(db))
            self.assertEqual([x['month_number'] for x in c],list(range(5)))
            self.assertEqual([x['active_customers'] for x in c],[1,0,0,0,0])
            self.assertEqual(list(supply(db))[0]['orders_30d'],0)

    def test_cli_smoke(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            run = subprocess.run([sys.executable, '-m', 'ecommerce', 'run', '--sessions','100','--out',temp],
                                 capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(run.stdout)['rows_loaded']['sessions'], 100)
            self.assertTrue((folder/'commerce.sqlite').is_file())
            with (folder/'powerbi'/'product_operations.csv').open(newline='') as f:
                rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 8)
                self.assertEqual(rows[0]['inventory_status'], 'out of stock')
            self.assertIn('E-commerce operations', (folder/'dashboard.html').read_text())
