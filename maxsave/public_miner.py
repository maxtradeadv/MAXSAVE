"""Mine test blocks on an explicitly chosen HTTPS bootstrap."""
import argparse
from contextlib import closing
import http.client
from ipaddress import ip_address
import json
from pathlib import Path
import re
from secrets import randbits
import sqlite3
import ssl
import sys
from time import sleep
from urllib.parse import urlsplit

from .block_store import BlockStore
from .core import Block, FORMAT
from .ledger import encode_payload
from .local import account_summary, wallet_writer
from .miner import NONCE_SPACE, search
from .network import (PUBLIC_TESTNET, PUBLIC_TESTNET_GENESIS, PUBLIC_TESTNET_GENESIS_ID,
                      PUBLIC_TESTNET_MAX_BLOCKS, PUBLIC_TESTNET_REWARD_ATOMS, PUBLIC_TESTNET_TARGET)
from .signing import decode_hex


PROTOCOL = "maxsave-bootstrap-v1"
BLOCK_BATCH_SIZE = 8
BLOCK_BYTES = FORMAT.size + len(encode_payload("0" * 64, 0, ()))
MAX_RESPONSE_BYTES = 8192
HTTP_TIMEOUT = 5
RETRY_SECONDS = 1
SEARCH_ATTEMPTS = 1 << 15
GENESIS_HEX = PUBLIC_TESTNET_GENESIS_ID.hex()


class BootstrapError(ValueError):
    """The bootstrap response does not match the public testnet protocol."""


class BootstrapUnavailable(BootstrapError):
    """A transport or service failure may be temporary."""


def _bootstrap_address(url):
    if not 1 <= len(url) <= 2048 or any(not "!" <= character <= "~" for character in url):
        raise BootstrapError("Isi URL bootstrap yang valid.")
    parts = urlsplit(url)
    if (parts.scheme not in ("http", "https") or parts.path not in ("", "/")
            or "?" in url or "#" in url or not re.fullmatch(
                r"(?:[A-Za-z0-9.-]+|\[[A-Fa-f0-9:.]+\])(?::[0-9]{1,5})?", parts.netloc)):
        raise BootstrapError("Gunakan origin HTTPS bootstrap tanpa kredensial, kueri, atau path.")
    host, port = parts.hostname, parts.port
    if port == 0:
        raise BootstrapError("Port bootstrap harus antara 1 dan 65535.")
    if parts.scheme == "http":
        if host == "localhost":
            host = "127.0.0.1"
        try:
            loopback = ip_address(host).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            raise BootstrapError("HTTP hanya tersedia untuk uji bootstrap di loopback.")
    return parts.scheme, host, port


def _head(data):
    if data.get("genesis") != GENESIS_HEX:
        raise BootstrapError("Genesis bootstrap tidak cocok dengan MAXSAVE public testnet.")
    height, tip = data.get("height"), data.get("tip")
    if type(height) is not int or not 0 <= height <= PUBLIC_TESTNET_MAX_BLOCKS:
        raise BootstrapError("Tinggi blok bootstrap tidak valid.")
    try:
        tip_id = decode_hex(tip, 32)
    except ValueError as exc:
        raise BootstrapError("Hash tip bootstrap tidak valid.") from exc
    if (height == 0) != (tip_id == PUBLIC_TESTNET_GENESIS_ID):
        raise BootstrapError("Tinggi blok dan hash tip bootstrap tidak cocok.")
    return height, tip_id


def _status(data):
    if (data.get("protocol") != PROTOCOL or type(data.get("max_height")) is not int
            or data["max_height"] != PUBLIC_TESTNET_MAX_BLOCKS):
        raise BootstrapError("Versi protokol atau batas blok bootstrap tidak cocok.")
    return _head(data)


class BootstrapClient:
    def __init__(self, url):
        self.scheme, self.host, self.port = _bootstrap_address(url)
        self.context = ssl.create_default_context() if self.scheme == "https" else None

    def _json(self, method, path, body=None):
        if self.scheme == "https":
            connection = http.client.HTTPSConnection(self.host, self.port, timeout=HTTP_TIMEOUT,
                                                     context=self.context)
        else:
            connection = http.client.HTTPConnection(self.host, self.port, timeout=HTTP_TIMEOUT)
        headers = {"Accept": "application/json", "Cache-Control": "no-cache",
                   "User-Agent": "MAXSAVE-Public-Miner/1.0"}
        if body is not None:
            headers["Content-Type"] = "application/octet-stream"
        try:
            with closing(connection):
                connection.request(method, path, body=body, headers=headers)
                with closing(connection.getresponse()) as response:
                    if response.status == 409:
                        return None
                    if response.status in (500, 502, 503, 504):
                        raise BootstrapUnavailable(f"Layanan bootstrap sementara gagal (HTTP {response.status}).")
                    if response.status != 200:
                        raise BootstrapError(f"Bootstrap menolak permintaan (HTTP {response.status}).")
                    mime = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
                    if mime != "application/json":
                        raise BootstrapError("Jenis respons bootstrap bukan JSON.")
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
        except ssl.SSLCertVerificationError as exc:
            raise BootstrapError("Sertifikat TLS bootstrap tidak dapat diverifikasi.") from exc
        except (OSError, http.client.IncompleteRead) as exc:
            raise BootstrapUnavailable("Koneksi ke bootstrap terputus atau melewati batas waktu.") from exc
        except http.client.HTTPException as exc:
            raise BootstrapError("Respons HTTP bootstrap tidak valid.") from exc
        if len(raw) > MAX_RESPONSE_BYTES:
            raise BootstrapError("Respons bootstrap melebihi batas ukuran.")
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise BootstrapError("Isi JSON bootstrap tidak valid.") from exc
        if not isinstance(data, dict):
            raise BootstrapError("Respons bootstrap harus berupa objek JSON.")
        return data

    def status(self):
        data = self._json("GET", "/v1/status")
        if data is None:
            raise BootstrapError("Bootstrap tidak dapat memberikan statusnya.")
        _status(data)
        return data

    def sync_batch(self, peer, store):
        """Validate and persist one accepted batch. Return the new peer and whether it is current."""
        parent = peer.tip
        parent_hash = parent.block.header.block_id.hex()
        data = self._json("GET", "/v1/blocks?after=" + parent_hash)
        if data is None:
            raise BootstrapError("Tip lokal tidak berada di rantai aktif bootstrap. Periksa origin dan direktori data.")
        height, tip_id = _head(data)
        blocks = data.get("blocks")
        if (data.get("parent") != parent_hash or not isinstance(blocks, list)
                or len(blocks) > BLOCK_BATCH_SIZE or parent.height + len(blocks) > height
                or (not blocks and height != parent.height)):
            raise BootstrapError("Batch blok bootstrap tidak sesuai dengan tip lokal.")

        verified = peer.copy() if blocks else peer
        accepted = []
        try:
            for encoded in blocks:
                block = Block.decode(decode_hex(encoded, BLOCK_BYTES))
                verified.add_on_tip(block)
                accepted.append(block)
        except ValueError as exc:
            raise BootstrapError("Batch berisi blok yang gagal divalidasi secara lokal.") from exc
        caught_up = verified.tip.height == height
        if caught_up and verified.tip.block.header.block_id != tip_id:
            raise BootstrapError("Tip hasil validasi tidak cocok dengan tip bootstrap.")
        if accepted:
            store.append_batch(accepted)
        return verified, caught_up

    def submit(self, block, height):
        data = self._json("POST", "/v1/blocks", body=block.encode())
        if data is None:
            return False
        remote_height, tip = _status(data)
        if remote_height < height or (remote_height == height and tip != block.header.block_id):
            raise BootstrapError("Konfirmasi bootstrap tidak sesuai dengan blok yang dikirim.")
        return True


def _report_retry(error):
    print(str(error) + " Miner akan menyinkronkan ulang.", file=sys.stderr, flush=True)
    sleep(RETRY_SECONDS)


def mine(client, store, address, *, limit=None):
    """Return the count of this invocation's proposals read back from the accepted chain."""
    peer = store.restore()
    payload = encode_payload(address, 0, ())
    count = 0
    candidate = None
    submit_result = None
    parent = None
    nonce = 0
    while limit is None or count < limit:
        try:
            peer, caught_up = client.sync_batch(peer, store)
        except BootstrapUnavailable as exc:
            _report_retry(exc)
            continue
        if not caught_up:
            continue
        tip = peer.tip
        tip_id = tip.block.header.block_id
        if candidate is not None:
            block_id = candidate.header.block_id
            if peer.is_active(block_id):
                count += 1
                print(json.dumps({"status": "accepted", "network": PUBLIC_TESTNET,
                                  "height": candidate_height, "block": block_id.hex(),
                                  "address": address, "nonce": candidate.header.nonce,
                                  "reward_atoms": PUBLIC_TESTNET_REWARD_ATOMS,
                                  "balance": account_summary(address, tip, network=PUBLIC_TESTNET)}),
                      flush=True)
                candidate = None
                if count == limit:
                    break
            elif submit_result is True:
                raise BootstrapError("Blok yang diakui bootstrap tidak ditemukan dalam rantai aktifnya.")
            elif candidate.header.parent != tip_id:
                candidate = None
            elif submit_result is False:
                # Avoid repeatedly submitting against an unchanged tip that reports a conflict.
                sleep(RETRY_SECONDS)
        if tip.height == PUBLIC_TESTNET_MAX_BLOCKS:
            print(f"Bootstrap mencapai batas {PUBLIC_TESTNET_MAX_BLOCKS} blok uji.", file=sys.stderr)
            break
        if tip_id != parent:
            parent, nonce = tip_id, randbits(48)
        if candidate is None:
            if nonce == NONCE_SPACE:
                raise BootstrapError("Pencarian nonce pada tip bootstrap ini habis.")
            attempts = min(SEARCH_ATTEMPTS, NONCE_SPACE - nonce)
            candidate = search(parent, payload, PUBLIC_TESTNET_TARGET, start=nonce, attempts=attempts)
            nonce += attempts
            if candidate is None:
                continue
            candidate_height = tip.height + 1
        submit_result = None
        try:
            submit_result = client.submit(candidate, candidate_height)
        except BootstrapUnavailable as exc:
            _report_retry(exc)
            continue  # The write may have committed. Read back before resending.
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", required=True, help="Origin HTTPS bootstrap MAXSAVE")
    parser.add_argument("--data-dir", required=True, type=Path, help="Direktori data public testnet")
    parser.add_argument("--blocks", type=int, help="Berhenti setelah jumlah blok sendiri diterima")
    parser.add_argument("address", help="Alamat publik penerima reward MSV uji")
    args = parser.parse_args(argv)
    if args.blocks is not None and not 1 <= args.blocks <= PUBLIC_TESTNET_MAX_BLOCKS:
        parser.error(f"--blocks harus antara 1 dan {PUBLIC_TESTNET_MAX_BLOCKS}.")
    try:
        decode_hex(args.address, 32)
        client = BootstrapClient(args.bootstrap)
        client.status()
        with wallet_writer(args.data_dir):
            store = BlockStore(args.data_dir / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
            print(f"Miner CPU · MAXSAVE public testnet · {args.address} · Dibuat oleh Satoshi Sakurata",
                  file=sys.stderr, flush=True)
            count = mine(client, store, args.address, limit=args.blocks)
    except KeyboardInterrupt:
        print("Miner MAXSAVE dihentikan.", file=sys.stderr)
        return
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Miner public testnet MAXSAVE: {exc}\n")
    if args.blocks is not None and count < args.blocks:
        parser.exit(1, f"Bootstrap mencapai batas setelah menerima {count} blok dari miner ini.\n")


if __name__ == "__main__":
    main()
