#!/usr/bin/env python3
import argparse
import datetime
import json
import os
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

TABLES = ('items', 'tasks', 'people', 'places', 'tracks', 'methods', 'links', 'meds', 'vitals', 'prefs')
LANGS = ('en', 'pt')
MAX_BODY = 4 * 1024 * 1024
TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.json': 'application/json',
    '.png': 'image/png',
    '.svg': 'image/svg+xml',
    '.ico': 'image/x-icon',
}


class Store:
    def __init__(self, data_dir, keep):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file = self.dir / 'upkeep.json'
        self.backups = self.dir / 'backups'
        self.keep = keep
        self.lock = threading.Lock()
        self.state = {t: {'rows': [], 'rev': 0} for t in TABLES}
        if self.file.exists():
            try:
                raw = json.loads(self.file.read_text(encoding='utf-8'))
            except ValueError as e:
                sys.exit(f'{self.file} is not valid JSON ({e}); restore it from {self.backups} before starting')
            for t in TABLES:
                d = raw.get(t)
                if isinstance(d, dict) and isinstance(d.get('rows'), list):
                    self.state[t] = {'rows': d['rows'], 'rev': int(d.get('rev', 0))}

    def all(self):
        with self.lock:
            return {t: dict(v) for t, v in self.state.items()}

    def revs(self):
        with self.lock:
            return {t: v['rev'] for t, v in self.state.items()}

    def table(self, t):
        with self.lock:
            return dict(self.state[t])

    def put(self, t, rows, rev):
        with self.lock:
            cur = self.state[t]
            if rev != cur['rev']:
                return False, dict(cur)
            self._backup()
            self.state[t] = {'rows': rows, 'rev': cur['rev'] + 1}
            self._save()
            return True, dict(self.state[t])

    def _save(self):
        tmp = self.file.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        os.replace(tmp, self.file)

    def _backup(self):
        if not self.file.exists():
            return
        self.backups.mkdir(exist_ok=True)
        dst = self.backups / f'upkeep-{datetime.date.today().isoformat()}.json'
        if not dst.exists():
            shutil.copy2(self.file, dst)
        for old in sorted(self.backups.glob('upkeep-*.json'))[:-self.keep]:
            old.unlink()


class Handler(BaseHTTPRequestHandler):
    server_version = 'upkeep'
    store = None
    root = None
    lang = 'en'

    def log_message(self, fmt, *args):
        sys.stderr.write(f'{self.address_string()} {fmt % args}\n')

    def send(self, code, body=b'', ctype='application/json', extra=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store' if ctype == 'application/json' else 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def send_json(self, code, obj):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'))

    def redirect(self, to):
        self.send(302, b'', 'text/plain', {'Location': to})

    def table_name(self, path):
        m = re.fullmatch(r'/api/table/([a-z]+)', path)
        return m.group(1) if m and m.group(1) in TABLES else None

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/api/state':
            return self.send_json(200, {'v': 1, 'tables': self.store.all()})
        if path == '/api/revs':
            return self.send_json(200, self.store.revs())
        if path.startswith('/api/'):
            t = self.table_name(path)
            return self.send_json(200, self.store.table(t)) if t else self.send_json(404, {'error': 'not found'})
        if path == '/':
            return self.redirect(f'/{self.lang}/')
        self.static(path)

    do_HEAD = do_GET

    def do_PUT(self):
        t = self.table_name(urlsplit(self.path).path)
        if not t:
            return self.send_json(404, {'error': 'not found'})
        if not self.headers.get('Content-Type', '').startswith('application/json'):
            return self.send_json(415, {'error': 'send application/json'})
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > MAX_BODY:
            return self.send_json(413, {'error': f'body must be 1 to {MAX_BODY} bytes'})
        try:
            body = json.loads(self.rfile.read(n))
        except ValueError:
            return self.send_json(400, {'error': 'invalid JSON'})
        rows, rev = (body.get('rows'), body.get('rev')) if isinstance(body, dict) else (None, None)
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows) or type(rev) is not int:
            return self.send_json(400, {'error': 'expected {"rows": [objects], "rev": integer}'})
        ok, cur = self.store.put(t, rows, rev)
        self.send_json(200 if ok else 409, cur)

    def static(self, path):
        parts = [p for p in unquote(path).split('/') if p]
        if not parts or parts[0] not in LANGS:
            return self.send(404, b'not found', 'text/plain')
        if len(parts) == 1 and not path.endswith('/'):
            return self.redirect(f'/{parts[0]}/')
        rel = parts[1:] or ['index.html']
        if any(p.startswith('.') or '\\' in p for p in rel):
            return self.send(404, b'not found', 'text/plain')
        base = (self.root / parts[0]).resolve()
        f = base.joinpath(*rel).resolve()
        if base not in f.parents or not f.is_file():
            return self.send(404, b'not found', 'text/plain')
        self.send(200, f.read_bytes(), TYPES.get(f.suffix, 'application/octet-stream'))


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description='Serve Upkeep and keep its data in one JSON file.')
    ap.add_argument('--root', default=str(here / 'dist'), help='build output with en/ and pt/ (default: ./dist)')
    ap.add_argument('--data', default=str(here / 'data'), help='folder for upkeep.json and backups/ (default: ./data)')
    ap.add_argument('--host', default='127.0.0.1', help='comma-separated addresses to listen on (default: 127.0.0.1)')
    ap.add_argument('--port', type=int, default=8090)
    ap.add_argument('--lang', choices=LANGS, default='en', help='language that / redirects to')
    ap.add_argument('--keep', type=int, default=30, help='daily backups to keep')
    a = ap.parse_args()
    root = Path(a.root).resolve()
    for lang in LANGS:
        if not (root / lang / 'index.html').is_file():
            sys.exit(f'{root / lang / "index.html"} is missing; run build.py first')
    Handler.store = Store(a.data, max(1, a.keep))
    Handler.root = root
    Handler.lang = a.lang
    hosts = [h.strip() for h in a.host.split(',') if h.strip()]
    servers = [ThreadingHTTPServer((h, a.port), Handler) for h in hosts]
    for h in hosts:
        print(f'upkeep: http://{h}:{a.port}/', flush=True)
    for s in servers[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
