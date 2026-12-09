"""Load a self-hosted, paginated demo API into a normalized SQLite snapshot."""
import json
import sqlite3
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .demo import TABLES

SCHEMA = """
CREATE TABLE products(product_id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
 unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents>=0));
CREATE TABLE customers(customer_id INTEGER PRIMARY KEY, variant TEXT NOT NULL CHECK(variant IN ('A','B')));
CREATE TABLE sessions(session_id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers,
 session_date TEXT NOT NULL, channel TEXT NOT NULL);
CREATE TABLE events(event_id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions,
 ordinal INTEGER NOT NULL CHECK(ordinal>0), event_type TEXT NOT NULL CHECK(event_type IN ('view','cart','checkout','purchase')),
 product_id INTEGER NOT NULL REFERENCES products, UNIQUE(session_id,ordinal));
CREATE TABLE orders(order_id INTEGER PRIMARY KEY, session_id INTEGER UNIQUE NOT NULL REFERENCES sessions,
 product_id INTEGER NOT NULL REFERENCES products, quantity INTEGER NOT NULL CHECK(quantity>0),
 total_cents INTEGER NOT NULL CHECK(total_cents>=0), order_date TEXT NOT NULL,
 promised_date TEXT NOT NULL, delivered_date TEXT);
CREATE TABLE inventory(product_id INTEGER NOT NULL REFERENCES products, snapshot_date TEXT NOT NULL,
 on_hand INTEGER NOT NULL CHECK(on_hand>=0), PRIMARY KEY(product_id,snapshot_date));
CREATE INDEX sessions_customer_date ON sessions(customer_id,session_date,session_id);
CREATE INDEX orders_product_date ON orders(product_id,order_date);
"""
COLUMNS = {
    'products': ('product_id','name','category','unit_price_cents'),
    'customers': ('customer_id','variant'),
    'sessions': ('session_id','customer_id','session_date','channel'),
    'events': ('event_id','session_id','ordinal','event_type','product_id'),
    'orders': ('order_id','session_id','product_id','quantity','total_cents','order_date','promised_date','delivered_date'),
    'inventory': ('product_id','snapshot_date','on_hand'),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def pages(base_url, name, page_size=1000):
    parsed = urlsplit(base_url)
    if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost')
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment or parsed.username is not None):
        raise ValueError('Only this demo API served on HTTP localhost is supported.')
    if name not in TABLES or not 1 <= page_size <= 1000:
        raise ValueError('Invalid resource or page size.')
    opener = build_opener(ProxyHandler({}), NoRedirect())
    offset, known_total = 0, None
    while True:
        request = Request(f"{base_url.rstrip('/')}/api/v1/{name}?limit={page_size}&offset={offset}",
                          headers={'Accept': 'application/json'})
        with opener.open(request, timeout=10) as res:
            page = json.load(res)
        batch, total, following = page['items'], page['total'], page['next_offset']
        if known_total is None:
            known_total = total
        expected = min(page_size, total-offset)
        if total != known_total or not isinstance(batch, list) or len(batch) != expected:
            raise ValueError(f'Inconsistent pagination for {name}')
        end = offset+len(batch)
        if following != (end if end < total else None):
            raise ValueError(f'Unexpected next page for {name}')
        yield batch
        if following is None:
            break
        offset = following


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def load(db, base_url, page_size=1000):
    """Replace rows transactionally. A failed fetch rolls back all row changes."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='products'").fetchone():
        db.executescript(SCHEMA)
    counts = {}
    with db:
        for table in reversed(TABLES):
            db.execute(f'DELETE FROM {table}')
        for table in TABLES:
            cols = COLUMNS[table]
            placeholders = ','.join('?' for _ in cols)
            statement = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders})"
            count = 0
            for batch in pages(base_url, table, page_size):
                db.executemany(statement, ([row[key] for key in cols] for row in batch))
                count += len(batch)
            counts[table] = count
    return counts
