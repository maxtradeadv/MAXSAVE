"""Share only the public release bytes and authenticate them before parsing."""
import argparse
import base64
from collections import deque
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys
import re
from random import SystemRandom
from urllib.parse import urlsplit
from urllib.error import HTTPError
import zlib
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from archive_io import CHUNK, atomic, read_small
from online_node import GENESIS
from peer_v2 import MAX_PAGE, PeerClient
from scripts.independent_directory import independent_address
import release_checkpoint as release

LIMIT = 4*1024*1024
PREFIX = "mining-release?digest="+release.PIN
ROUTE = PREFIX+"&offset="
COMPACT = PREFIX+"&encoding=zlib&offset="


@lru_cache(maxsize=1)
def compressed(raw):
    return zlib.compress(raw, 6)


def unpack(data):
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(data, LIMIT + 1)
    except zlib.error as exc:
        raise ValueError("invalid compressed checkpoint") from exc
    if len(raw) > LIMIT or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("invalid compressed checkpoint boundary")
    return checked(raw)


def cache_path():
    return Path.home()/".maxsave-online"/"public-release-v1.json"


def checked(raw):
    if not 0 < len(raw) <= LIMIT or hashlib.sha256(raw).hexdigest() != release.PIN:
        raise ValueError("release pin mismatch")
    return raw


@lru_cache(maxsize=1)
def public_bytes():
    for path in (release.FILE, cache_path()):
        try:
            return checked(read_small(path, LIMIT))
        except (OSError, ValueError):
            continue
    raise ValueError("pinned release unavailable")


def page(path):
    route = COMPACT if path.startswith(COMPACT) else ROUTE
    if not path.startswith(route):
        raise ValueError("unknown pin")
    offset = int(path[len(route):])
    raw = public_bytes()
    if route == COMPACT:
        raw = compressed(raw)
        if len(raw) >= len(public_bytes()):
            raise ValueError("compression not beneficial")
    if path != route+str(offset) or offset % CHUNK or not 0 <= offset < len(raw):
        raise ValueError("invalid offset")
    return dict(offset=offset, size=len(raw), genesis=GENESIS.hex(),
                data=base64.b64encode(raw[offset:offset+CHUNK]).decode("ascii"))


def read_part(row, offset, size):
    if (not isinstance(row, dict) or row.get("genesis") != GENESIS.hex()
            or type(row.get("size")) is not int or not 0 < row["size"] <= LIMIT
            or (offset and row["size"] != size) or type(row.get("offset")) is not int
            or row["offset"] != offset):
        raise ValueError("invalid release range")
    expected = min(CHUNK, row["size"] - offset)
    data = row.get("data")
    if not isinstance(data, str) or len(data) != 4*((expected+2)//3):
        raise ValueError("invalid release length")
    part = base64.b64decode(data, validate=True)
    if len(part) != expected:
        raise ValueError("truncated release")
    return part, row["size"]


def fetch(request, *, compact=False):
    route = COMPACT if compact else ROUTE
    raw = bytearray()
    size = LIMIT
    while len(raw) < size:
        try:
            row = request(route+str(len(raw)))
        except HTTPError as exc:
            # Older listeners reject unknown query formats with 404.
            if not compact or raw or exc.code != 404:
                raise
            return fetch(request)
        part, size = read_part(row, len(raw), size)
        raw.extend(part)
    return unpack(raw) if compact else checked(bytes(raw))


def load_operators(path, endpoints):
    """Local scheduling labels only. No peer can supply a label or add a URL."""
    if path is None:
        return None

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate hostname in operator file")
        return dict(pairs)

    try:
        labels = json.loads(read_small(path), object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("invalid operator file") from exc
    hosts = {url: urlsplit(url).hostname.rstrip(".") for url in endpoints}
    if (not isinstance(labels, dict) or set(labels) != set(hosts.values())
            or any(not isinstance(v, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", v)
                   for v in labels.values())):
        raise ValueError("expected one local operator label per configured hostname")
    return {url: labels[host] for url, host in hosts.items()}


def operator_queues(peers, operators):
    if operators is None:
        return deque(deque([url]) for url in peers)
    groups = {}
    for url in peers:
        groups.setdefault(operators[url], []).append(url)
    # Vary the first (often largest) chunk across independent launches.
    rng = SystemRandom()
    queues = list(groups.values())
    rng.shuffle(queues)
    for group in queues:
        rng.shuffle(group)
    return deque(map(deque, queues))


def fetch_sources(endpoints, request, *, operators=None, sources=None):
    """Rotate compact ranges serially. Only the final pinned bytes are trusted."""
    peers = list(dict.fromkeys(endpoints))
    if not 1 <= len(peers) <= 8:
        raise ValueError("expected one to eight configured peers")
    active = operator_queues(peers, operators)
    fallback = [url for group in active for url in group]
    contributors = set()
    unavailable = set()
    legacy = set()
    raw = bytearray()
    size = LIMIT
    while active and len(raw) < size:
        group = active.popleft()
        url = group.popleft()
        try:
            row = request(url, COMPACT + str(len(raw)))
            part, size = read_part(row, len(raw), size)
        except HTTPError as exc:
            if exc.code != 404:
                unavailable.add(url)
            elif not raw:
                legacy.add(url)
        except (OSError, RecursionError):
            unavailable.add(url)
        except ValueError:
            # A different encoder can produce different compressed sizes.
            pass
        else:
            raw.extend(part)
            contributors.add(url)
            group.append(url)
            active.append(group)
            continue
        if group:
            active.appendleft(group)  # same operator, same missing offset
    if len(raw) == size:
        try:
            verified = unpack(raw)
            if sources is not None:
                sources.update(contributors)
            return verified
        except ValueError:
            pass
    # Never splice uncompressed data into a compressed stream. Retry each
    # eligible source at most once, independently, if a mixed stream failed.
    for url in fallback:
        if url in unavailable or (len(peers) == 1 and url not in legacy):
            continue
        try:
            verified = fetch(lambda route: request(url, route), compact=url not in legacy)
            if sources is not None:
                sources.add(url)
            return verified
        except (OSError, ValueError, RecursionError):
            continue
    raise ValueError("No configured peer supplied the pinned release")


@lru_cache(maxsize=1)
def frame_count():
    return len(json.loads(public_bytes())["frames"])


def matches_prefix(db, snapshot):
    """Compare every sequence, ID and frame before advertising a public pin."""
    count = len(snapshot["frames"])
    seen = 0
    for seq, ident, raw, payload in db.execute(
            "SELECT seq,block_id,raw,payload FROM lab_blocks WHERE seq<=? ORDER BY seq", (count,)):
        if (seq != seen + 1 or len(raw) != 120
                or ident.hex() != snapshot["entries"][seen][0]
                or base64.b64encode(raw + payload).decode("ascii") != snapshot["frames"][seen]):
            return False
        seen += 1
    return seen == count and count > 0


def shares_release(request, snapshot):
    tip = snapshot["tip"]
    branch = request("branch?id="+tip+"&id="+GENESIS.hex())
    return (isinstance(branch, dict) and branch.get("genesis") == GENESIS.hex()
            and branch.get("common") == tip and snapshot["genesis"] == GENESIS.hex())


def match_boundary(journal, request, status, *, check_branch=False):
    """Verify a pinned local prefix. Never take a cursor from the peer."""
    remote = status.get("mesh_prefix_v1")
    if remote != release.PIN:
        return None
    try:
        snapshot = json.loads(public_bytes())
    except (OSError, ValueError):
        return None
    count = len(snapshot["frames"])
    advertised = status.get("journal_sequence")
    if type(advertised) is not int or advertised < count:
        return None
    if not matches_prefix(journal.db, snapshot):
        return None
    try:
        if check_branch and not shares_release(request, snapshot):
            return None
        page = request("blocks?after=" + str(count - 1))
        rows = page.get("blocks")
        if (page.get("genesis") == GENESIS.hex() and isinstance(rows, list)
                and 0 < len(rows) <= MAX_PAGE and release.matches(snapshot, rows[0], count, count - 1)):
            return count, bytes.fromhex(snapshot["entries"][-1][0])
    except (OSError, ValueError, AttributeError, RecursionError):
        pass
    return None


def extends_tip(snapshot, tip):
    """Only advance along the active ancestry of the pinned release."""
    current = snapshot["tip"]
    if current == tip.hex():
        return False
    for row in reversed(snapshot["entries"]):
        if row[0] == current:
            current = row[1]
            if current == tip.hex():
                return True
    return False


def bootstrap(journal, request, status, *, advance=False):
    # Never assign another journal's cursor. The regular sync still checks
    # branches, sequence numbers and all frames outside the installed release.
    if (journal.chain.anchor_id != GENESIS or (not advance and journal.chain.tip != GENESIS)
            or getattr(journal, "checkpoint", None) is None
            or status.get("branch_locator") is not True
            or status.get("genesis") != GENESIS.hex()
            or status.get("database_ok") is not True or status.get("emission_version") != 4
            or (journal.chain.tip == GENESIS and journal.db.execute("SELECT 1 FROM lab_blocks LIMIT 1").fetchone())):
        return False
    try:
        snapshot = json.loads(public_bytes())
        if journal.chain.tip != GENESIS and not extends_tip(snapshot, journal.chain.tip):
            return False
        if not shares_release(request, snapshot):
            return False
    except (OSError, ValueError, RecursionError):
        return False
    return release.install(journal, snapshot)


def recover_release(endpoints, rate, *, operators=None, sources=None):
    """Use only the configured mesh. Publish a cache only after full pin verification."""
    from scripts.peer_transport import Sessions

    try:
        public_bytes()
        return False
    except ValueError:
        pass
    client = Sessions(endpoints, timeout=10, rate=rate)
    # Keep below the default listener budget even if the client allows more.
    # Budget for base64 expansion plus the JSON envelope.
    interval = (4 * ((CHUNK + 2) // 3) + 1024) / min(rate, 512 * 1024)
    next_read = 0

    def read(url, route):
        nonlocal next_read
        delay = next_read - monotonic()
        if delay > 0:
            sleep(delay)
        next_read = monotonic() + interval
        try:
            return client.request(url, route)
        except ConnectionRefusedError:
            # No response payload was transferred. The previous interval
            # has already elapsed. Keep normal pacing for all other errors.
            next_read = 0
            raise

    try:
        raw = fetch_sources(endpoints, read, operators=operators, sources=sources)
    finally:
        client.close()
    atomic(cache_path(), raw)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--peer", type=independent_address, action="append", required=True)
    parser.add_argument("--peer-operators", type=Path)
    args = parser.parse_args()
    client = PeerClient(args.peer, GENESIS, public_only=True)
    try:
        operators = load_operators(args.peer_operators, client.urls)
        raw = fetch_sources(client.urls, client.request, operators=operators)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    atomic(cache_path(), raw)
    print("Verified release", release.PIN)


if __name__ == "__main__":
    main()
