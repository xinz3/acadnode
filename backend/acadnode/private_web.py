"""Read-only results: loopback by default or authenticated TLS on a LAN IP."""
import argparse
import subprocess
import json
from . import agenda, fees, school_files
import base64
import ipaddress
import re
import secrets
import sqlite3
import ssl
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from .records import Records
from .dashboard import SCRIPT_HASH, FEE_HASH, RESULT_HASH, FILE_HASH, render


def serve(db, port, bind='127.0.0.1', cert=None, key=None, password_file=None, tailnet_host=None,
          tailnet_owner_file=None, *, demo=False):
    address = ipaddress.IPv4Address(bind)
    expected = None
    if demo:
        if (any((cert, key, password_file, tailnet_host, tailnet_owner_file)) or
                Path(db).name != 'demo_acadnode.db' or (Records(db).latest() or {}).get('source') != 'demo'):
            raise ValueError('Demo mode requires a seeded demo database and no private listener options')
    elif not address.is_loopback or any((cert, key, password_file)):
        if not (cert and key and password_file) or not (address.is_private and not address.is_unspecified):
            raise ValueError('LAN access requires a private address, TLS, and authentication')
        password = password_file.read_text(encoding='ascii').strip()
        if len(password) < 24 or not password.isascii() or not password.isalnum():
            raise ValueError('Use a generated alphanumeric password with at least 24 characters')
        expected = b'Basic ' + base64.b64encode(f'acadnode:{password}'.encode('ascii'))
    allowed = {f'{bind}:{port}'}
    if address.is_loopback:
        allowed.add(f'localhost:{port}')
    if tailnet_host and (address.is_loopback or expected is None or
                         not re.fullmatch(r'[a-z0-9-]+\.[a-z0-9-]+\.ts\.net', tailnet_host)):
        raise ValueError('Tailnet proxy requires authenticated LAN TLS and a MagicDNS hostname')
    owner = None
    if tailnet_owner_file:
        if not tailnet_host:
            raise ValueError('Tailnet identity requires the isolated Serve listener')
        owner = tailnet_owner_file.read_text(encoding='ascii').strip()
        if not owner or not owner.isprintable() or any(c.isspace() for c in owner):
            raise ValueError('Invalid tailnet owner login')

    agenda.init(db)
    fees.init(db)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()

        def log_message(self, format, *args):
            pass  # Do not persist request paths or auth metadata.

        def end_headers(self):
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', f"default-src 'none'; connect-src 'self'; script-src 'sha256-{SCRIPT_HASH}' 'sha256-{FEE_HASH}' 'sha256-{RESULT_HASH}' 'sha256-{FILE_HASH}'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            super().end_headers()

        def do_GET(self):
            hosts = self.headers.get_all('Host', [])
            server = self.server
            assert isinstance(server, ResultsServer)
            # For wildcard demo binds, accept the actual destination IP, not arbitrary Host values.
            valid_hosts = server.allowed_hosts
            if demo:
                local_ip = self.connection.getsockname()[0]
                valid_hosts = {f'{local_ip}:{port}'}
                if ipaddress.IPv4Address(local_ip).is_loopback:
                    valid_hosts.add(f'localhost:{port}')
            if len(hosts) != 1 or hosts[0] not in valid_hosts:
                self.send_error(403)
                return
            if server.tailnet_owner is not None:
                # Serve replaces caller-supplied identity headers. Trust it only on
                # the opt-in loopback proxy hop, never on the LAN listener.
                identity = self.headers.get_all('Tailscale-User-Login', [])
                if identity != [server.tailnet_owner]:
                    self.send_error(403, 'Connect to Tailscale with your AcadNode account')
                    return
            elif expected is not None:
                provided = self.headers.get_all('Authorization', [])
                if len(provided) != 1 or not secrets.compare_digest(provided[0].encode('latin1'), expected):
                    self.send_response(401)
                    self.send_header('WWW-Authenticate', 'Basic realm="AcadNode", charset="UTF-8"')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
            if self.path.partition('?')[0] == '/files':
                return school_files.handle(self, render, Records(db).latest)
            if self.path == '/api/fees/sync' and self.command == 'POST':
                return self.planner('fees', None)
            match = re.fullmatch(r'/api/(classes|deadlines)(?:/([1-9][0-9]{0,17}))?',self.path)
            if match:
                return self.planner(match[1], int(match[2]) if match[2] else None)
            if self.command != 'GET' or self.path not in ('/', '/results','/fees'):
                self.send_error(404)
                return
            try:
                payload = render(Records(db).latest() if self.path != '/fees' else fees.rows(db), self.path, fees.psea(db) if self.path=='/fees' else None).encode('utf-8')
            except (OSError, sqlite3.Error, ValueError, KeyError):
                self.send_error(503, 'Academic record unavailable')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_POST = do_PATCH = do_DELETE = do_GET

        def planner(self, kind, item):
            def reply(code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            try:
                data = None
                if self.command != 'GET':
                    origins = self.headers.get_all('Origin', [])
                    scheme = 'http://' if demo else 'https://'
                    if (origins and origins != [scheme + self.headers['Host']]) or self.headers.get('X-AcadNode') != 'planner' or self.headers.get('Sec-Fetch-Site','same-origin') != 'same-origin':
                        return reply(403, {'error':'Request not permitted'})
                    if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))>1:
                        return reply(400, {'error':'Invalid body'})
                    if self.command != 'DELETE':
                        size = int(self.headers.get('Content-Length','0'))
                        if not 0 < size <= 32768 or self.headers.get_content_type() != 'application/json':
                            return reply(400, {'error':'Expected JSON up to 32 KiB'})
                        data = json.loads(self.rfile.read(size).decode())
                if kind=='fees':
                    try:
                        return reply(200,fees.sync(db))
                    except (OSError,ValueError,TimeoutError,subprocess.SubprocessError):
                        return reply(503,{'error':'Folder sync unavailable'})
                result = agenda.crud(db,kind,self.command,item,data)
                return reply(201 if self.command=='POST' else 200,result)
            except KeyError:
                return reply(404, {'error':'Item no longer exists'})
            except (ValueError,OverflowError):
                return reply(400, {'error':'Check the fields, dates, weight and Zoom URL.'})
            except sqlite3.Error:
                return reply(503, {'error':'Planner unavailable. Retry shortly.'})

    class ResultsServer(ThreadingHTTPServer):
        def __init__(self, address, hosts, tailnet_owner=None):
            self.allowed_hosts = hosts
            self.tailnet_owner = tailnet_owner
            super().__init__(address, Handler)

    with ExitStack() as stack:
        server = stack.enter_context(ResultsServer((bind, port), allowed))
        if expected is not None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            assert cert is not None and key is not None
            context.load_cert_chain(certfile=cert, keyfile=key)
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        if tailnet_host:
            proxy = stack.enter_context(ResultsServer(('127.0.0.1', port),
                                                       {tailnet_host, f'{tailnet_host}:{port}'}, owner))
            Thread(target=proxy.serve_forever, daemon=True).start()
            stack.callback(proxy.shutdown)
        server.serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8443)
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--cert', type=Path)
    parser.add_argument('--key', type=Path)
    parser.add_argument('--password-file', type=Path)
    parser.add_argument('--tailnet-host')
    parser.add_argument('--tailnet-owner-file', type=Path)
    args = parser.parse_args()
    serve(args.db, args.port, args.bind, args.cert, args.key, args.password_file, args.tailnet_host,
          args.tailnet_owner_file)
