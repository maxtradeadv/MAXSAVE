"""Local operator adapter for a synchronized, file-backed Exchange test book."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
import secrets
import sqlite3
from threading import Thread


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


class _Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # Do not record account activity or credentials.

    def reply(self, status, **data):
        body = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self):
        server = self.server
        auth = self.headers.get_all("Authorization", [])
        if (len(auth) != 1 or not auth[0].isascii()
                or not secrets.compare_digest(auth[0], "Bearer " + server.token)):
            return self.reply(401, error="unauthorized")
        if self.path not in ("/deposit", "/balance", "/withdraw"):
            return self.reply(404, error="unknown_route")
        if self.command == "POST" and self.path != "/withdraw":
            return self.reply(405, error="read_only")
        try:
            if self.command == "POST":
                return self.reserve()
            row = server.book.report(server.customer)
            data = dict(genesis=server.book.genesis.hex(), tip=row["tip"], hold=row["hold"] or None)
            if self.path == "/balance":
                data.update(available_atoms=row["available"])
            elif self.path == "/deposit":
                data.update(addresses=server.addresses, deposits=[
                    dict(key=k, atoms=a, height=h, credited=bool(c))
                    for k, a, h, c in row["deposits"]])
            else:
                data.update(withdrawals=[
                    dict(request_id=r, atoms=a, txid=t, stage=s)
                    for r, a, t, s in row["payouts"]])
            return self.reply(200, **data)
        except (sqlite3.Error, ValueError, OSError):
            return self.reply(503, error="book_unavailable")

    do_GET = do_POST = dispatch

    def reserve(self):
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get_content_type() != "application/json"
                or "Transfer-Encoding" in self.headers or len(lengths) != 1
                or not re.fullmatch("[0-9]{1,4}", lengths[0]) or int(lengths[0]) > 4096):
            return self.reply(400, error="expected_bounded_json")
        try:
            raw = self.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]):
                raise ValueError()
            obj = json.loads(raw.decode(), object_pairs_hook=_unique)
            if not isinstance(obj, dict) or set(obj) != {"request_id", "destination", "atoms"}:
                raise ValueError()
            rid, dest, atoms = obj["request_id"], obj["destination"], obj["atoms"]
            if (not isinstance(rid, str) or not re.fullmatch("[A-Za-z0-9_-]{1,96}", rid)
                    or not isinstance(dest, str) or not dest.isascii()
                    or type(atoms) is not int or not 0 < atoms < 2**63):
                raise ValueError()
        except (ValueError, RecursionError):
            return self.reply(400, error="invalid_request")
        try:
            created = self.server.book.reserve(rid, self.server.customer, dest, atoms)
        except ValueError as exc:
            if str(exc) == "accounting hold or stale chain":
                return self.reply(503, error="accounting_hold")
            if str(exc) in ("request conflict", "insufficient available funds"):
                return self.reply(409, error=str(exc).replace(" ", "_"))
            return self.reply(400, error="invalid_withdrawal")
        return self.reply(201 if created else 200, request_id=rid, created=created)


@contextmanager
def serve(book, customer, token, port=0):
    """Bind one account to one operator-issued credential. No remote signing."""
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("use secrets.token_hex(32)")
    addresses = [addr for addr, owner in book.owners.items() if owner == customer]
    if not customer or not addresses:
        raise ValueError("unknown account")
    with HTTPServer(("127.0.0.1", port), _Handler) as server:
        server.book, server.customer = book, customer
        server.token, server.addresses = token, addresses
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


class Client:
    def __init__(self, port, token):
        self.port, self.token = port, token

    def request(self, route, payload=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET" if payload is None else "POST", route,
                         None if payload is None else json.dumps(payload),
                         {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()
