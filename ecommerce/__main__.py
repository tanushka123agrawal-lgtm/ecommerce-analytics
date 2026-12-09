"""Use python -m ecommerce --help to see runnable commands."""
import argparse
import json
from contextlib import closing
from pathlib import Path
from threading import Thread

from .demo import generate, server
from .dashboard import dashboard
from .etl import connect, load
from .report import export


def run(args):
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    with server(generate(args.sessions, args.seed)) as httpd:
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            load_export(f'http://127.0.0.1:{httpd.server_port}', output)
        finally:
            httpd.shutdown()
            thread.join()


def load_export(url, output, page_size=1000):
    output.mkdir(parents=True, exist_ok=True)
    with closing(connect(output/'commerce.sqlite')) as db:
        counts = load(db, url, page_size)
        views = export(db, output/'powerbi')
    (output/"dashboard.html").write_text(dashboard(views), encoding="utf-8")
    summary = {'rows_loaded': counts, 'orders_and_clickstream_rows': counts['orders']+counts['events'],
               'report_rows': {k:len(v) for k,v in views.items()}}
    (output/'manifest.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest='command', required=True)
    for name, help_text in [
        ('run','Generate synthetic data, ingest it over REST, then export reports.'),
        ('serve','Run just the local read-only mock API.'),
        ('ingest','Load a running localhost demo and export reports.'),
    ]:
        sub = cmds.add_parser(name, help=help_text)
        if name in ('run', 'serve'):
            sub.add_argument('--sessions', type=int, default=26000)
            sub.add_argument('--seed', type=int, default=42)
        if name in ('run', 'ingest'):
            sub.add_argument('--out', default='out')
        if name == 'serve':
            sub.add_argument('--port', type=int, default=8000)
        if name == 'ingest':
            sub.add_argument('--url', default='http://127.0.0.1:8000')
            sub.add_argument('--page-size', type=int, default=1000)
    args = parser.parse_args()
    if args.command == 'run':
        run(args)
    elif args.command == 'ingest':
        load_export(args.url, Path(args.out), args.page_size)
    else:
        with server(generate(args.sessions, args.seed), port=args.port) as httpd:
            print(f'Read-only demo API at http://127.0.0.1:{httpd.server_port}', flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
