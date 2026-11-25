"""Serve the MAXSAVE test wallet on IPv4 loopback."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from secrets import compare_digest, token_urlsafe
import sqlite3
from threading import Event, Lock, Thread
from uuid import UUID
import webbrowser

from .block_store import BlockStore, BlockStoreBusy, is_sqlite_busy
from .lan_sync import relay_lan
from .discovery_link import discovery_link
from .ledger import CAP
from .local import (
    MINER_LOCK, WalletWriterBusy, _default_address, _format_msv, _save_address, account_summary, change_wallet_password, create_wallet, mine_saved, open_wallet, pending_summary, prepare_mining_payment, send_saved, wallet_writer,
)
from .network import NETWORKS, NETWORK_LABELS, default_data_dir
from .peer import LocalPeer, local_host
from .signing import decode_hex
from .transfer_proof import recent_wallet_outputs


ROOT = Path(__file__).with_name("wallet_web")
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/wallet.css": ("wallet.css", "text/css; charset=utf-8"),
         "/coin.png": (Path("../../pwa/coin.png"), "image/png"),
         "/languages.js": ("languages.js", "text/javascript; charset=utf-8"),
         "/wallet.js": ("wallet.js", "text/javascript; charset=utf-8")}


def _summary(address, tip, reward_cutoff=None):
    summary = account_summary(address, tip, reward_cutoff=reward_cutoff)
    for key in ("spendable_next_block_atoms", "immature_atoms"):
        summary[key] = str(summary[key])
    return summary


def _request_id(data):
    value = data.get("request_id")
    if value is not None:
        if not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
            raise ValueError("ID permintaan transfer tidak valid.")
    return value


def _payment_block_is_active(payment, active):
    height = payment["height"]
    return 0 < height <= len(active) and active[height - 1].header.block_id.hex() == payment["block"]


def _job_on_active_chain(job, active):
    if (job is not None and job["state"] == "succeeded" and active is not None
            and not _payment_block_is_active(job, active)):
        return {**job, "state": "reorged"}
    return job

class InvalidWalletPassword(ValueError):
    pass


class InsufficientSpendableBalance(ValueError):
    def __init__(self, available, requested):
        self.available = str(available)
        self.requested = str(requested)
        available_msv = _format_msv(available).rstrip("0").rstrip(".").replace(".", ",")
        requested_msv = _format_msv(requested).rstrip("0").rstrip(".").replace(".", ",")
        super().__init__(f"Saldo siap kirim tidak cukup. Tersedia {available_msv} MSV. "
                         f"Kamu mencoba mengirim {requested_msv} MSV.")


class WalletSession:
    def __init__(self, directory, *, receive_only=False, network="local"):
        self.directory = directory
        self.receive_only = receive_only
        self.network = network
        self.genesis = NETWORKS[network]
        self.wallet_path = directory / "wallet.pem"
        self.store_path = directory / "blocks.sqlite3"
        self._store = None

    def store(self):
        if self._store is None:
            self._store = BlockStore(self.store_path, genesis=self.genesis)
        return self._store

    def prepare_send(self, data):
        if self.receive_only:
            raise ValueError("Mode penerima LAN hanya menerima blok.")
        recipient = data.get("recipient")
        decode_hex(recipient, 32)
        atoms = data.get("atoms")
        if (not isinstance(atoms, str) or not 1 <= len(atoms) <= 16
                or not atoms.isascii() or not atoms.isdecimal() or not 0 < int(atoms) <= CAP):
            raise ValueError("Jumlah MSV tidak valid.")
        atoms = int(atoms)
        self.check_spendable(_default_address(self.wallet_path), atoms)
        return self.unlock(data.get("password")), recipient, atoms

    def check_spendable(self, address, atoms):
        store = self.store() if self.store_path.is_file() else None
        peer = store.restore_cached() if store else LocalPeer(genesis=self.genesis)
        cutoff = store.reward_cutoff() if store else None
        available = account_summary(address, peer.tip, reward_cutoff=cutoff)["spendable_next_block_atoms"]
        if atoms > available:
            raise InsufficientSpendableBalance(available, atoms)

    def unlock(self, password):
        if not isinstance(password, str) or not password:
            raise ValueError("Masukkan kata sandi wallet.")
        try:
            return open_wallet(self.wallet_path, password.encode())
        except (ValueError, TypeError) as exc:
            raise InvalidWalletPassword("Wallet tidak bisa dibuka. Periksa kata sandi.") from exc

    def commit_send(self, wallet, recipient, atoms):
        store = self.store()
        peer = store.restore_cached(for_write=True)
        return send_saved(peer, store, wallet, recipient, atoms), peer

    def call(self, action, data, *, include_active=False):
        if action in ("mine", "send", "cancel") and not self.receive_only:
            with wallet_writer(self.directory, timeout=5):
                return self._call(action, data)
        return self._call(action, data, include_active=include_active)

    def _call(self, action, data, *, include_active=False):
        if self.receive_only and action in ("mine", "send"):
            raise ValueError("Mode penerima LAN hanya menerima blok.")

        if action == "status":
            if not self.wallet_path.is_file():
                return {"wallet_exists": False}
            try:
                address = _default_address(self.wallet_path)
            except ValueError:
                return {"wallet_exists": True, "needs_open": True}
            store = self.store() if self.store_path.is_file() else None
            peer = store.restore_cached() if store else LocalPeer(genesis=self.genesis)
            receipts = [json.loads(record) for record in store.payment_receipts()] if store else []
            active = peer.active_blocks() if receipts or include_active else None
            reorged = []
            if receipts:
                confirmed = []
                for receipt in receipts:
                    if _payment_block_is_active(receipt, active):
                        confirmed.append(receipt)
                    else:
                        reorged.append({**receipt, "state": "reorged"})
                receipts = confirmed
            incoming = recent_wallet_outputs(peer, address)
            dates = store.block_dates([row["block"] for row in incoming]) if store else {}
            for row in incoming:
                if row["block"] in dates:
                    row["received_at"] = dates[row["block"]]
            failures = [json.loads(record) for record in store.payment_failures()] if store else []
            snapshot = {"wallet_exists": True,
                        **_summary(address, peer.tip, store.reward_cutoff() if store else None),
                        "pending_transfer": pending_summary(store) if store else None,
                        "payment_receipts": receipts, "failed_payments": failures,
                        "recent_outputs": incoming}
            if reorged:
                snapshot["reorged_payments"] = reorged
            if include_active:
                snapshot["_active_blocks"] = active
            return snapshot

        if action == "cancel":
            if self.store_path.is_file():
                BlockStore(self.store_path, genesis=self.genesis).clear_pending()
            return self.call("status", {})

        if action == "password":
            current, replacement = data.get("password"), data.get("replacement")
            if not isinstance(current, str) or not isinstance(replacement, str):
                raise ValueError("Isi kata sandi lama dan baru.")
            if replacement != data.get("confirmation"):
                raise ValueError("Kedua kata sandi baru berbeda.")
            change_wallet_password(self.wallet_path, current.encode(), replacement.encode())
            return {"password_changed": True}

        if action in ("create", "open"):
            password = data.get("password")
            if action == "create":
                if not isinstance(password, str) or not password:
                    raise ValueError("Masukkan kata sandi wallet.")
                if password != data.get("confirmation"):
                    raise ValueError("Kedua kata sandi berbeda.")
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                wallet = create_wallet(self.wallet_path, password.encode())
            else:
                wallet = self.unlock(password)
            _save_address(self.wallet_path, wallet.address)
            return self.call("status", {})

        if action == "send":
            wallet, recipient, atoms = self.prepare_send(data)
            address, count = wallet.address, 1
            result, peer = self.commit_send(wallet, recipient, atoms)
            store = self.store()
            confirmation = {**result["confirmed_transfer"], "height": result["height"]}
        else:
            address = _default_address(self.wallet_path)
            count = data.get("blocks")
            if type(count) is not int or not 1 <= count <= 10:
                raise ValueError("Pilih 1 sampai 10 blok.")
            store = self.store()
            peer = store.restore_cached(for_write=True)
            confirmation = None
            for _ in range(count):
                result = mine_saved(peer, store, address)
                if "confirmed_transfer" in result:
                    confirmation = {**result["confirmed_transfer"], "height": result["height"]}
        cutoff = store.reward_cutoff()
        summary = {"wallet_exists": True, **_summary(address, peer.tip, cutoff),
                   "last_block": result["block"], "blocks_mined": count,
                   "pending_transfer": pending_summary(store),
                   "recent_outputs": recent_wallet_outputs(peer, address)}
        if confirmation:
            summary["confirmed_transfer"] = confirmation
            summary["recipient_balance"] = _summary(confirmation["recipient"], peer.tip, cutoff)
        return summary


class TransferQueue:
    """One authorized transfer per running wallet server."""

    def __init__(self, session, notify):
        # The HTTP server and worker use separate store snapshots.
        self._session = WalletSession(session.directory, receive_only=session.receive_only, network=session.network)
        self._notify = notify
        self._lock = Lock()
        self._closed = Event()
        self._job = None
        self._worker = None
        self._workers = set()

    def status(self, request_id=None):
        with self._lock:
            current = self._job
        return self._status(current, request_id)

    def _status(self, current, request_id):
        if request_id is not None:
            persisted = BlockStore.read_payment_request(self._session.store_path, request_id=request_id)
            if persisted is not None:
                return persisted
            return current if current is not None and current.get("request_id") == request_id else None
        if current is not None and current["state"] == "succeeded":
            return current
        saved = BlockStore.read_mining_payment(self._session.store_path)
        # SQLite is authoritative once this exact submission was persisted.
        if saved is not None and (current is None or saved[3] == current["submitted_at"]):
            state = json.loads(saved[1]) if saved[1] is not None else {"state": "queued", "stage": "miner"}
            if saved[3] is not None:
                persisted = BlockStore.read_payment_request(self._session.store_path, submitted_at=saved[3])
                if persisted is not None:
                    state["request_id"] = persisted["request_id"]
            return {**self._saved_details(saved), **state}
        return current

    @staticmethod
    def _saved_details(saved):
        recipient, atoms = json.loads(saved[0])[-1][1][0]
        return {"recipient": recipient, "atoms": str(atoms), "submitted_at": saved[3]}

    def resume(self):
        if self._session.receive_only:
            return
        with self._lock:
            if self._closed.is_set() or (self._worker is not None and self._worker.is_alive()):
                return
            saved = BlockStore.read_mining_payment(self._session.store_path)
            if saved is None or saved[1] is not None:
                return
            try:
                address = _default_address(self._session.wallet_path)
            except ValueError:
                return  # Try again when the user opens the wallet and restores its public metadata.
            details = self._saved_details(saved)
            if saved[3] is not None:
                persisted = BlockStore.read_payment_request(self._session.store_path, submitted_at=saved[3])
                if persisted is not None:
                    details["request_id"] = persisted["request_id"]
            self._start(details, "miner", self._resume_payment, address, saved)

    def submit(self, data):
        request_id = _request_id(data)
        with self._lock:
            if self._closed.is_set():
                raise ValueError("Wallet sedang ditutup.")
            if request_id is not None:
                previous = self._status(self._job, request_id)
                if previous is not None:
                    if (previous["recipient"], previous["atoms"]) != (data.get("recipient"), data.get("atoms")):
                        raise ValueError("ID permintaan sudah digunakan untuk transfer lain.")
                    return previous
            saved = BlockStore.read_mining_payment(self._session.store_path)
            if saved is not None and saved[1] is None:
                raise ValueError("Masih ada transfer bertanda tangan dalam antrean miner.")
            if self._job is not None and self._job["state"] == "queued":
                if saved is None or saved[3] != self._job["submitted_at"]:
                    raise ValueError("Masih ada transfer dalam antrean wallet.")
            prepared = self._session.prepare_send(data)
            wallet, recipient, atoms = prepared
            self._session.check_spendable(wallet.address, atoms)
            details = {"recipient": recipient, "atoms": str(atoms),
                       "submitted_at": datetime.now(timezone.utc).isoformat()}
            if request_id is not None:
                details["request_id"] = request_id
            return self._start(details, "signing", self._process, list(prepared), details)

    def _start(self, details, stage, process, *args):
        self._job = {**details, "state": "queued", "stage": stage}
        self._workers = {worker for worker in self._workers if worker.is_alive()}
        self._worker = Thread(target=self._run, args=(details, process, *args), daemon=True)
        self._workers.add(self._worker)
        self._worker.start()
        return self._job

    def _run(self, details, process, *args):
        try:
            result = process(*args)
        except (ValueError, TypeError) as exc:
            result = {"state": "failed", "error": str(exc)}
        except (OSError, sqlite3.Error):
            result = {"state": "failed",
                      "error": "Penyimpanan transfer gagal. Periksa riwayat sebelum mencoba lagi."}
        except Exception:
            result = {"state": "failed",
                      "error": "Proses transfer terhenti. Periksa riwayat sebelum mencoba lagi."}
        if result["state"] == "failed" and details["submitted_at"] is not None:
            try:
                saved = BlockStore.read_mining_payment(self._session.store_path)
                if saved is None or saved[3] != details["submitted_at"]:
                    if self._session.store_path.is_file():
                        store = BlockStore(self._session.store_path, genesis=self._session.genesis)
                        store.record_failed_payment({**details, **result})
            except (OSError, ValueError, sqlite3.Error):
                # Keep the failure visible even when the history database is unavailable.
                pass
        with self._lock:
            if self._job["submitted_at"] == details["submitted_at"]:
                self._job = {**details, **result}
        if result["state"] == "succeeded":
            self._notify()

    def _process(self, prepared, details):
        wallet, recipient, atoms = prepared
        prepared.clear()
        address = wallet.address
        store = self._retry_sqlite(BlockStore, self._session.store_path, genesis=self._session.genesis)
        peer = self._retry_sqlite(store.restore_cached)
        data = self._retry_sqlite(prepare_mining_payment, peer, store, wallet, recipient, atoms)
        del wallet
        self._retry_sqlite(store.queue_mining_payment, data, details["submitted_at"],
                           request_id=details.get("request_id"))
        with self._lock:
            self._job = {**details, "state": "queued", "stage": "miner"}
        return self._mine_payment(store, address, data, details["submitted_at"])

    def _retry_sqlite(self, operation, *args, **kwargs):
        while not self._closed.is_set():
            try:
                return operation(*args, **kwargs)
            except sqlite3.OperationalError as exc:
                if not is_sqlite_busy(exc):
                    raise
                self._closed.wait(0.20)
        raise ValueError("Wallet ditutup sebelum penyimpanan transfer selesai.")

    def _resume_payment(self, address, saved):
        store = self._retry_sqlite(BlockStore, self._session.store_path, genesis=self._session.genesis)
        self._retry_sqlite(store.restore_cached)
        return self._mine_payment(store, address, saved[0], saved[3])

    def _mine_payment(self, store, address, data, submitted_at):
        while not self._closed.is_set():
            try:
                payment = store.mining_payment()
                if payment is None or payment[0] != data or payment[3] != submitted_at:
                    raise ValueError("Antrean miner berubah. Periksa riwayat.")
                if payment[1] is not None:
                    return json.loads(payment[1])
                with wallet_writer(self._session.directory, lock_name=MINER_LOCK):
                    with wallet_writer(self._session.directory):
                        if store.mining_payment() == payment:
                            peer = store.restore_cached(for_write=True)
                            cutoff = store.reward_cutoff()
                            eligible = peer.tip.height + 1
                            if cutoff is not None:
                                eligible = min(cutoff, eligible)
                            mine_saved(peer, store, address, reward_cutoff=eligible,
                                       tier=1 if payment[2] == 0 else 0)
            except (WalletWriterBusy, BlockStoreBusy, sqlite3.OperationalError) as exc:
                if isinstance(exc, sqlite3.OperationalError) and not is_sqlite_busy(exc):
                    raise
            self._closed.wait(0.20)
        return {"state": "queued", "stage": "miner"}

    def close(self):
        with self._lock:
            self._closed.set()
            workers = tuple(self._workers)
        # A persisted result may be visible before its worker finishes.
        for worker in workers:
            worker.join()


class WalletHTTPServer(ThreadingHTTPServer):
    daemon_threads = False

    def serve_forever(self, poll_interval=0.5):
        self.transfer_queue.resume()
        super().serve_forever(poll_interval)

    def server_close(self):
        if hasattr(self, "transfer_queue"):
            self.transfer_queue.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def _reply(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, body):
        self._reply(status, json.dumps(body).encode(), "application/json")

    def do_GET(self):
        if self.headers.get("Host") != self.server.authority or self.path not in FILES:
            self._json(404, {"error": "Halaman tidak ditemukan."})
            return
        name, mime = FILES[self.path]
        data = (ROOT / name).read_bytes()
        if self.path == "/":
            data = data.replace(b"__SESSION_TOKEN__", self.server.token.encode())
        self._reply(200, data, mime)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.authority
                or self.headers.get("Origin") != "http://" + self.server.authority):
            self._json(403, {"error": "Permintaan harus berasal dari antarmuka lokal."})
            return
        if not compare_digest(self.headers.get("X-MAXSAVE-Session", "").encode(),
                              self.server.token.encode()):
            self._json(403, {"code": "session_expired", "error": "Sesi wallet sudah berakhir. Muat ulang halaman."})
            return
        action = self.path[5:] if self.path.startswith("/api/") else ""
        if action not in ("status", "sync", "create", "open", "mine", "send", "send-queue", "send-status", "password", "cancel"):
            self._json(404, {"error": "Operasi tidak dikenal."})
            return
        try:
            job = self.server.transfer_queue.status() if action == "status" else None
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError("Permintaan JSON tidak valid.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Permintaan JSON tidak valid.")
            if action in ("send-queue", "send-status"):
                if action == "send-queue":
                    job = self.server.transfer_queue.submit(data)
                else:
                    job = self.server.transfer_queue.status(_request_id(data))
                if job is not None and job["state"] == "succeeded":
                    with self.server.session_lock:
                        peer = self.server.session.store().restore_cached()
                        job = _job_on_active_chain(job, peer.active_blocks())
                result = {"send_job": job}
            elif action == "sync":
                result = {"sync": self.server.relay_status}
            else:
                with self.server.session_lock:
                    result = self.server.session.call(action, data, include_active=action == "status")
                if action == "open":
                    self.server.transfer_queue.resume()
            if action == "status":
                latest_job = self.server.transfer_queue.status()
                # Pair the reservation with the balance snapshot. A commit after the
                # read still needs its reservation until the new height is visible.
                # Leave a newly observed failure for the next snapshot with its history.
                if (latest_job and latest_job["state"] != "failed"
                        and latest_job.get("height", 0) <= result.get("height", 0)):
                    job = latest_job
                job = _job_on_active_chain(job, result.pop("_active_blocks", None))
        except InsufficientSpendableBalance as exc:
            self._json(400, {"code": "insufficient_spendable_balance", "error": str(exc),
                             "available_atoms": exc.available, "requested_atoms": exc.requested})
        except InvalidWalletPassword as exc:
            self._json(400, {"code": "invalid_wallet_password", "error": str(exc)})
        except WalletWriterBusy as exc:
            self._json(409, {"code": "writer_busy", "error": str(exc)})
        except FileExistsError:
            self._json(409, {"error": "Wallet sudah ada."})
        except (ValueError, TypeError, RecursionError) as exc:
            self._json(400, {"error": str(exc)})
        except (OSError, sqlite3.Error):
            self._json(500, {"error": "Data lokal tidak dapat dibaca atau disimpan."})
        else:
            if action == "send" and self.server.wake_relay is not None:
                self.server.wake_relay()
            if action == "status":
                if self.server.relay_status is not None:
                    result["sync"] = self.server.relay_status
                if job is not None:
                    result["send_job"] = job
                    if job.get("stage") == "miner" and job["state"] == "queued" and "address" in result:
                        raw = int(result["spendable_next_block_atoms"])
                        reserved = int(job["atoms"])
                        result["reserved_transfer_atoms"] = str(reserved)
                        result["available_after_reservation_atoms"] = str(max(0, raw - reserved))
            if "address" in result:
                directory = self.server.session.directory.resolve()
                if directory != default_data_dir(self.server.session.network).resolve():
                    result["miner_data_dir"] = str(directory)
                    result["miner_platform"] = "windows" if os.name == "nt" else "posix"
            if self.server.session.receive_only:
                result["receive_only"] = True
            if self.server.session.network != "local":
                result["network"] = NETWORK_LABELS[self.server.session.network]
            self._json(202 if action == "send-queue" else 200, result)


def make_server(directory, port, *, receive_only=False, network="local"):
    server = WalletHTTPServer(("127.0.0.1", port), Handler)
    server.authority = f"127.0.0.1:{server.server_port}"
    server.token = token_urlsafe()
    server.relay_status = None
    server.wake_relay = None
    server.session = WalletSession(directory, receive_only=receive_only, network=network)
    server.session_lock = Lock()

    def notify_relay():
        if server.wake_relay is not None:
            server.wake_relay()

    server.transfer_queue = TransferQueue(server.session, notify_relay)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--network", choices=NETWORKS, default="local")
    parser.add_argument("--port", type=int, default=8765, help="wallet HTTP port (0 selects an available port)")
    parser.add_argument("--open-browser", action="store_true",
                        help="open the wallet URL for this server in your browser")
    lan = parser.add_mutually_exclusive_group()
    lan.add_argument("--lan-peer", help="send blocks automatically to this private IPv4 peer")
    lan.add_argument("--lan-receive", help="receive blocks on this private IPv4 address")
    lan.add_argument("--mesh-peer", help="experimental bidirectional Discovery VPN peer")
    parser.add_argument("--mesh-bind", help="local VPN IPv4 for bidirectional Discovery")
    parser.add_argument("--vpn", action="store_true", help="use a preconfigured private VPN for testnet")
    parser.add_argument("--allow-peer", help="accept block connections only from this IPv4 address")
    parser.add_argument("--lan-port", type=int, default=18765)
    args = parser.parse_args()
    args.data_dir = args.data_dir or default_data_dir(args.network)
    genesis = NETWORKS[args.network]
    if not 0 <= args.port <= 65535 or not 1 <= args.lan_port <= 65535:
        parser.error("port wallet: 0–65535; port LAN: 1–65535")
    if args.mesh_peer:
        if args.network != "discovery" or not args.vpn or not args.mesh_bind:
            parser.error("--mesh-peer requires --network discovery --vpn --mesh-bind.")
    elif args.mesh_bind:
        parser.error("--mesh-bind requires --mesh-peer.")
    endpoint = args.lan_peer or args.lan_receive or args.mesh_peer
    if args.vpn and (args.network == "local" or not endpoint):
        parser.error("--vpn memerlukan profil testnet atau discovery dan mode pengirim atau penerima.")
    if args.vpn and args.lan_receive and not args.allow_peer:
        parser.error("Penerima VPN memerlukan --allow-peer dengan alamat VPN pengirim.")
    if args.allow_peer and not args.lan_receive:
        parser.error("--allow-peer hanya berlaku pada penerima.")
    try:
        host = local_host(endpoint, vpn=args.vpn) if endpoint else None
        source = local_host(args.allow_peer, vpn=args.vpn) if args.allow_peer else None
        bind = local_host(args.mesh_bind, vpn=True) if args.mesh_bind else None
        if args.mesh_peer and bind == host:
            raise ValueError("Mesh peer must be a different IPv4 address.")
    except ValueError as exc:
        parser.error(str(exc))

    try:
        with ExitStack() as stack:
            server = stack.enter_context(make_server(args.data_dir, args.port,
                                                      receive_only=bool(args.lan_receive), network=args.network))
            store_path = server.session.store_path
            if args.mesh_peer:
                server.relay_status = {"state": "waiting"}

                def update_mesh(**status):
                    server.relay_status = status

                server.wake_relay = stack.enter_context(discovery_link(
                    store_path, bind, host, args.lan_port,
                    report=lambda message: print(message, flush=True), update=update_mesh))
            elif args.lan_receive:
                stack.enter_context(wallet_writer(args.data_dir))
                store = BlockStore(store_path, genesis=genesis)
                peer = store.restore()
                stack.enter_context(peer.listen(args.lan_port, host=host, persist=store.append,
                                                vpn=args.vpn, allowed_source=source))
                print(f"Penerima blok LAN: {host}:{args.lan_port}", flush=True)
            elif args.lan_peer:
                server.relay_status = {"state": "waiting"}

                def update_relay(**status):
                    server.relay_status = status

                server.wake_relay = stack.enter_context(
                    relay_lan(store_path, host, args.lan_port, genesis=genesis,
                              report=lambda message: print(message, flush=True),
                              vpn=args.vpn, update=update_relay))
            url = f"http://{server.authority}/"
            print(f"Wallet MAXSAVE ({args.network}, MSV uji): {url}", flush=True)
            if args.open_browser:
                Thread(target=webbrowser.open_new_tab, args=(url,), daemon=True).start()
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Wallet lokal tidak bisa dijalankan: {exc}\n")


if __name__ == "__main__":
    main()
