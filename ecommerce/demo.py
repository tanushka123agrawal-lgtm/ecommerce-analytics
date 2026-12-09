"""Reproducible synthetic commerce data and a read-only localhost API."""
import json
import random
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TABLES = ('products', 'customers', 'sessions', 'events', 'orders', 'inventory')
STAGES = ('view', 'cart', 'checkout', 'purchase')


def generate(n_sessions=26000, seed=42):
    if n_sessions < 1:
        raise ValueError('Session count must be positive.')
    rng = random.Random(seed)
    tables = {name: [] for name in TABLES}
    start = date(2025, 1, 1)
    products = [('Desk lamp', 'Home', 3200), ('Travel mug', 'Home', 1700),
                ('Canvas tote', 'Accessories', 1200), ('Laptop sleeve', 'Accessories', 2600),
                ('USB hub', 'Electronics', 2900), ('Mechanical keyboard', 'Electronics', 6900),
                ('Running belt', 'Outdoors', 1800), ('Bicycle light', 'Outdoors', 2400)]
    for pid, (name, category, cents) in enumerate(products, 1):
        tables['products'].append(dict(product_id=pid, name=name, category=category, unit_price_cents=cents))
        tables['inventory'].append(dict(product_id=pid, snapshot_date='2025-07-01',
                                        on_hand=[0, 9, 22, 45, 100, 220, 360, 500][pid-1]))
    customer_count = max(1, n_sessions // 4)
    for cid in range(1, customer_count + 1):
        tables['customers'].append(dict(customer_id=cid, variant=rng.choice(('A', 'B'))))
    for sid in range(1, n_sessions + 1):
        cid = rng.randint(1, customer_count)
        variant = tables['customers'][cid-1]['variant']
        day = start + timedelta(days=rng.randrange(181))
        pid = rng.randint(1, len(products))
        dt = day.isoformat()
        tables['sessions'].append(dict(session_id=sid, customer_id=cid, session_date=dt,
                                       channel=rng.choice(('search', 'paid', 'direct', 'social'))))
        actions = ['view']
        if rng.random() < .55:
            actions.append('cart')
            if rng.random() < (.49 if variant == 'A' else .55):
                actions.append('checkout')
                if rng.random() < .75:
                    actions.append('purchase')
        for ordinal, action in enumerate(actions, 1):
            tables['events'].append(dict(event_id=len(tables['events'])+1, session_id=sid,
                                         ordinal=ordinal, event_type=action, product_id=pid))
        if actions[-1] == 'purchase':
            quantity = rng.choice((1, 1, 1, 2, 3))
            promised_days = 3 if pid % 2 else 5
            actual_day = day + timedelta(days=max(1, promised_days + rng.choice((-2, -1, 0, 0, 1, 2))))
            tables['orders'].append(dict(
                order_id=len(tables['orders'])+1, session_id=sid, product_id=pid,
                quantity=quantity, total_cents=products[pid-1][2]*quantity, order_date=dt,
                promised_date=(day+timedelta(days=promised_days)).isoformat(),
                delivered_date=actual_day.isoformat() if actual_day < date(2025, 7, 1) and rng.random() > .015 else None))
    return tables


def server(tables, host='127.0.0.1', port=0):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            url = urlparse(self.path)
            resource = url.path.removeprefix('/api/v1/')
            if not url.path.startswith('/api/v1/') or resource not in TABLES:
                self.respond(404, {'error': 'Unknown dataset'})
                return
            args = parse_qs(url.query)
            try:
                limit = int(args.get('limit', ['1000'])[0])
                offset = int(args.get('offset', ['0'])[0])
                if not 1 <= limit <= 1000 or offset < 0:
                    raise ValueError
            except ValueError:
                self.respond(400, {'error': 'Use 1 <= limit <= 1000 and offset >= 0'})
                return
            data = tables[resource]
            self.respond(200, {'items': data[offset:offset+limit], 'total': len(data),
                               'next_offset': offset+limit if offset+limit < len(data) else None})

        def respond(self, status, payload):
            body = json.dumps(payload, separators=(',', ':')).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return ThreadingHTTPServer((host, port), Handler)
