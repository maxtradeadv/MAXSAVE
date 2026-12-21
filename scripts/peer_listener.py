"""Keep idle HTTP sockets out of the journal owner's request handler."""
import secrets
import json
import select
from time import monotonic
from peer_service import Handler, PeerService


class Frame(Handler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        self.close_connection = True
        try:
            self.handle_one_request()
        except (OSError, ValueError):
            self.close_connection = True
        if not self.close_connection:
            self.server.park = True

    def do_GET(self):
        if self.headers.get_all("Content-Length") or self.headers.get_all("Transfer-Encoding"):
            return self.reply({"error":"unexpected request body"}, 400)
        if self.path.startswith("/api/v2/mining-release?"):
            self.reception_complete()
            if not self.server.admit(self.client_address[0], write=False):
                return self.reply({"error":"rate limit"}, 429)
            from scripts.mesh_release import GENESIS, page
            if self.server.genesis != GENESIS or len(self.path)>256:
                return self.reply({"error":"unknown release"}, 404)
            try:
                result = page(self.path[len("/api/v2/"):])
            except (OSError, ValueError):
                return self.reply({"error":"release unavailable"}, 404)
            return self.reply(result)
        super().do_GET()

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 1 <= size <= 90000:
                raise ValueError()
            self.server.pipeline.sessions.budget.charge(size)
        except ValueError:
            return self.reply({"error":"invalid size"}, 400)
        except TimeoutError:
            return self.reply({"error":"payload quota"}, 429)
        super().do_POST()

    def reply(self, obj, status=200):
        if status >= 300 or len(self.server.idle) >= 8 or self.command != "GET":
            self.close_connection = True
        if status == 200 and self.path == "/api/v2/status":
            obj["pool_revision"] = self.server.revision
            prefix = self.server.release_prefix(obj.get("journal_sequence"))
            if prefix:
                obj["mesh_prefix_v1"] = prefix
        if status < 300:
            try:
                self.server.pipeline.sessions.budget.charge(len(json.dumps(obj, separators=(",", ":"))))
            except TimeoutError:
                self.close_connection = True
                return super().reply({"error":"payload quota"}, 429)
        super().reply(obj, status)

    def end_headers(self):
        if self.close_connection:
            self.send_header("Connection", "close")
        super().end_headers()


class Listener(PeerService):
    def __init__(self, *args, pipeline, **kwargs):
        self.pipeline = pipeline
        self.idle = {}
        self.revision = secrets.token_hex(16)
        super().__init__(*args, handler_class=Frame, **kwargs)

    _prefix = None
    _prefix_version = None
    _prefix_retry = 0

    def release_prefix(self, sequence):
        from scripts.mesh_release import GENESIS, frame_count, matches_prefix, public_bytes, release
        if self.genesis != GENESIS or type(sequence) is not int:
            return None
        try:
            count = frame_count()
        except (OSError, ValueError):
            return None
        if sequence < count:
            return None
        db = self.journal.db
        version = (db.total_changes, db.execute("PRAGMA data_version").fetchone()[0])
        if version != self._prefix_version:
            # Avoid rescanning on every poll when the journal is busy.
            now = monotonic()
            if now < self._prefix_retry:
                return None
            self._prefix_retry = now + 30
            self._prefix = release.PIN if matches_prefix(db, json.loads(public_bytes())) else None
            self._prefix_version = version
        return self._prefix

    def accept_package(self, package):
        before = self.sequence
        ident = super().accept_package(package)
        if self.sequence != before:
            self.revision = secrets.token_hex(16)
            self.pipeline.offer_package(ident, package)
        return ident

    def handle_request(self):
        for sock, (_, until) in list(self.idle.items()):
            if monotonic() >= until:
                self.idle.pop(sock)
                self.shutdown_request(sock)
        ready = select.select([*self.idle, self.socket], [], [], self.timeout)[0]
        if not ready:
            return
        sock = ready[0]
        if sock is self.socket:
            return self._handle_request_noblock()
        addr, _ = self.idle.pop(sock)
        self.process_request(sock, addr)

    def process_request(self, request, client_address):
        before = self.journal.chain.tip
        self.park = False
        try:
            self.finish_request(request, client_address)
            if self.journal.chain.tip != before:
                self.pipeline.offer_tip(self.journal)
            if self.park:
                self.idle[request] = client_address, monotonic()+25
        finally:
            if request not in self.idle:
                self.shutdown_request(request)

    def server_close(self):
        for sock in self.idle:
            self.shutdown_request(sock)
        self.idle.clear()
        super().server_close()
