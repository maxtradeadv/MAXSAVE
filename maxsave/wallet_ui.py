"""Serve the MAXSAVE test wallet on IPv4 loopback."""
import argparse
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from secrets import compare_digest, token_urlsafe
import sqlite3

from .block_store import BlockStore
from .lan_sync import relay_lan, relay_peer
from .local import (
    WalletWriterBusy, enqueue_transfer, _default_address, _save_address, account_summary, change_wallet_password, create_wallet, mine_saved, open_wallet, pending_summary, send_saved, valid_queued_transactions, wallet_writer,
)
from .network import NETWORKS, default_data_dir
from .peer import LocalPeer, local_host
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


class WalletSession:
    def __init__(self, directory, *, receive_only=False, network="local", submit_to_peer=False):
        self.directory = directory
        self.receive_only = receive_only
        self.submit_to_peer = submit_to_peer
        self.network = network
        self.genesis = NETWORKS[network]
        self.wallet_path = directory / "wallet.pem"
        self.store_path = directory / "blocks.sqlite3"

    def call(self, action, data):
        if action in ("mine", "send", "cancel") and not self.receive_only:
            with ExitStack() as writer:
                try:
                    writer.enter_context(wallet_writer(self.directory))
                except WalletWriterBusy:
                    if action != "send":
                        raise
                    return self._call(action, data, enqueue=True)
                return self._call(action, data)
        return self._call(action, data, enqueue=self.submit_to_peer)

    def _call(self, action, data, *, enqueue=False):
        if self.receive_only and (action == "mine" or (action == "send" and not self.submit_to_peer)):
            raise ValueError("Mode penerima LAN hanya menerima blok.")

        if action == "status":
            if not self.wallet_path.is_file():
                return {"wallet_exists": False}
            try:
                address = _default_address(self.wallet_path)
            except ValueError:
                return {"wallet_exists": True, "needs_open": True}
            store = BlockStore(self.store_path, genesis=self.genesis) if self.store_path.is_file() else None
            peer = store.restore() if store else LocalPeer(genesis=self.genesis)
            return {"wallet_exists": True, **_summary(address, peer.tip, store.reward_cutoff() if store else None),
                    "pending_transfer": pending_summary(store, address) if store else None,
                    "recent_outputs": recent_wallet_outputs(peer, address)}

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

        if action in ("create", "open", "send"):
            password = data.get("password")
            if not isinstance(password, str) or not password:
                raise ValueError("Masukkan kata sandi wallet.")
            if action == "create":
                if password != data.get("confirmation"):
                    raise ValueError("Kedua kata sandi berbeda.")
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                wallet = create_wallet(self.wallet_path, password.encode())
            else:
                try:
                    wallet = open_wallet(self.wallet_path, password.encode())
                except (ValueError, TypeError) as exc:
                    raise ValueError("Wallet tidak bisa dibuka. Periksa kata sandi.") from exc
            if action in ("create", "open"):
                _save_address(self.wallet_path, wallet.address)
                return self.call("status", {})

        if action == "mine":
            address = _default_address(self.wallet_path)
            count = data.get("blocks")
            if type(count) is not int or not 1 <= count <= 10:
                raise ValueError("Pilih 1 sampai 10 blok.")
        else:
            address, count = wallet.address, 1
        store = BlockStore(self.store_path, genesis=self.genesis)
        peer = store.restore()
        if action == "send":
            atoms = data.get("atoms")
            if not isinstance(atoms, str) or not 1 <= len(atoms) <= 16:
                raise ValueError("Jumlah atom harus bilangan bulat positif.")
            if not atoms.isascii() or not atoms.isdecimal():
                raise ValueError("Jumlah atom harus bilangan bulat positif.")
            if enqueue:
                enqueue_transfer(peer, store, wallet, data.get("recipient"), int(atoms))
                return {**self.call("status", {}), "queued": True}
            result = send_saved(peer, store, wallet, data.get("recipient"), int(atoms))
            confirmation = {**result["confirmed_transfer"], "height": result["height"]}
        else:
            confirmation = None
            for _ in range(count):
                result = mine_saved(peer, store, address)
                if "confirmed_transfer" in result:
                    confirmation = {**result["confirmed_transfer"], "height": result["height"]}
        summary = {"wallet_exists": True, **_summary(address, peer.tip, store.reward_cutoff()),
                   "last_block": result["block"], "blocks_mined": count,
                   "pending_transfer": pending_summary(store, address),
                   "recent_outputs": recent_wallet_outputs(peer, address)}
        if confirmation:
            summary["confirmed_transfer"] = confirmation
            summary["recipient_balance"] = _summary(confirmation["recipient"], peer.tip, store.reward_cutoff())
        return summary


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
                or self.headers.get("Origin") != "http://" + self.server.authority
                or not compare_digest(self.headers.get("X-MAXSAVE-Session", "").encode(),
                                      self.server.token.encode())):
            self._json(403, {"error": "Permintaan harus berasal dari antarmuka lokal."})
            return
        action = self.path[5:] if self.path.startswith("/api/") else ""
        if action not in ("status", "sync", "create", "open", "mine", "send", "password", "cancel"):
            self._json(404, {"error": "Operasi tidak dikenal."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError("Permintaan JSON tidak valid.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Permintaan JSON tidak valid.")
            if action == "sync":
                result = {"sync": self.server.relay_status}
            else:
                result = self.server.session.call(action, data)
        except FileExistsError:
            self._json(409, {"error": "Wallet sudah ada."})
        except (ValueError, TypeError, RecursionError) as exc:
            self._json(400, {"error": str(exc)})
        except (OSError, sqlite3.Error):
            self._json(500, {"error": "Data lokal tidak dapat dibaca atau disimpan."})
        else:
            if action == "status" and self.server.relay_status is not None:
                result["sync"] = self.server.relay_status
            if self.server.session.receive_only:
                result["receive_only"] = True
            if self.server.session.submit_to_peer:
                result["submit_to_peer"] = True
            if self.server.session.network == "testnet":
                result["network"] = "isolated-testnet"
            self._json(200, result)


def make_server(directory, port, *, receive_only=False, network="local", submit_to_peer=False):
    server = HTTPServer(("127.0.0.1", port), Handler)
    server.authority = f"127.0.0.1:{server.server_port}"
    server.token = token_urlsafe()
    server.relay_status = None
    server.session = WalletSession(directory, receive_only=receive_only, network=network,
                                   submit_to_peer=submit_to_peer)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--network", choices=NETWORKS, default="local")
    parser.add_argument("--port", type=int, default=8765)
    lan = parser.add_mutually_exclusive_group()
    lan.add_argument("--lan-peer", help="send blocks automatically to this private IPv4 peer")
    lan.add_argument("--lan-receive", help="receive blocks on this private IPv4 address")
    parser.add_argument("--vpn", action="store_true", help="use a preconfigured private VPN for testnet")
    parser.add_argument("--allow-peer", help="accept block connections only from this IPv4 address")
    parser.add_argument("--send-via-peer", action="store_true", help="submit transfers to --allow-peer")
    parser.add_argument("--lan-port", type=int, default=18765)
    args = parser.parse_args()
    args.data_dir = args.data_dir or default_data_dir(args.network)
    genesis = NETWORKS[args.network]
    if not 0 <= args.port <= 65535 or not 1 <= args.lan_port <= 65535:
        parser.error("port wallet: 0–65535; port LAN: 1–65535")
    endpoint = args.lan_peer or args.lan_receive
    if args.vpn and (args.network != "testnet" or not endpoint):
        parser.error("--vpn memerlukan --network testnet dan mode pengirim atau penerima.")
    if args.vpn and args.lan_receive and not args.allow_peer:
        parser.error("Penerima VPN memerlukan --allow-peer dengan alamat VPN pengirim.")
    if args.allow_peer and not args.lan_receive:
        parser.error("--allow-peer hanya berlaku pada penerima.")
    if args.send_via_peer and (args.network != "testnet" or not args.lan_receive
                               or not args.allow_peer or args.vpn):
        parser.error("--send-via-peer memerlukan --network testnet, --lan-receive, dan --allow-peer di LAN.")
    try:
        host = local_host(endpoint, vpn=args.vpn) if endpoint else None
        source = local_host(args.allow_peer, vpn=args.vpn) if args.allow_peer else None
    except ValueError as exc:
        parser.error(str(exc))

    try:
        with ExitStack() as stack:
            server = stack.enter_context(make_server(args.data_dir, args.port,
                                                      receive_only=bool(args.lan_receive), network=args.network,
                                                      submit_to_peer=args.send_via_peer))
            store_path = server.session.store_path
            if args.lan_receive:
                stack.enter_context(wallet_writer(args.data_dir))
                store = BlockStore(store_path, genesis=genesis)
                peer = store.restore()
                stack.enter_context(peer.listen(args.lan_port, host=host, persist=store.append,
                                                vpn=args.vpn, allowed_source=source))
                if args.send_via_peer:
                    stack.enter_context(relay_peer(
                        lambda: peer, source, args.lan_port, source=host,
                        transactions=lambda: [data for data, _ in
                                              valid_queued_transactions(peer, store, peer.tip)],
                        transactions_only=True,
                        report=lambda message: print(message, flush=True),
                    ))
                print(f"Penerima blok LAN: {host}:{args.lan_port}", flush=True)
            elif args.lan_peer:
                server.relay_status = {"state": "waiting"}

                def update_relay(**status):
                    server.relay_status = status

                stack.enter_context(relay_lan(store_path, host, args.lan_port, genesis=genesis,
                                              report=lambda message: print(message, flush=True),
                                              vpn=args.vpn, update=update_relay))
            print(f"Wallet MAXSAVE ({args.network}, MSV uji): http://{server.authority}/", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Wallet lokal tidak bisa dijalankan: {exc}\n")


if __name__ == "__main__":
    main()
