"""HTTPS-сервис только для чтения мобильной истории закупок."""
import argparse
import hmac
import os
import re
import sqlite3
import ssl
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mobile_export import snapshot_bytes


class SnapshotHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, db_path, token, **kwargs):
        self.db_path = db_path
        self.expected = ("Bearer " + token).encode("utf-8")
        super().__init__(*args, **kwargs)

    def do_GET(self):
        if self.path != "/v1/history":
            self.send_error(404)
            return
        auth = self.headers.get("Authorization", "").encode("latin-1")
        if not hmac.compare_digest(self.expected, auth):
            self.send_error(401)
            return
        try:
            data = snapshot_bytes(self.db_path)
        except (sqlite3.Error, OSError, ValueError):
            self.send_error(503, "History unavailable")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=Path(__file__).with_name("history.sqlite3"))
    cli.add_argument("--bind", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=8766)
    cli.add_argument("--cert", required=True, help="Сертификат и цепочка в PEM")
    cli.add_argument("--key", required=True, help="Закрытый ключ PEM")
    args = cli.parse_args()
    token = os.environ.get("MOBILE_API_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,}", token):
        cli.error("Задайте MOBILE_API_TOKEN (не менее 32 символов base64url)")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.cert, args.key)
    handler = partial(SnapshotHandler, db_path=args.db, token=token)
    with ThreadingHTTPServer((args.bind, args.port), handler) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
