"""Local history verification and optional peer archive exchange."""
import argparse
import base64
from contextlib import closing
from copy import copy
import zlib
from hashlib import sha256
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online_node import GENESIS, Verifier
from chainstate_store import runtime_checkpoint
from scripts.archive_transition import upgrade
from history_audit import AuditStore, resume_slots
from maxsave.local import wallet_writer
from peer_v2 import PeerClient, MAX_PAGE
from rolling_state import LinearAudit, canonical, INTERVAL, block_id, encode, seal, resume, LIMIT
from archive_io import read_small, atomic
import rolling_archive as archive


def page(client, url, chain):
    response = client.request(url,"branch?id="+chain.tip.hex())
    yield from verify_page(response,chain)


def verify_page(response,chain):
    rows = response["blocks"]
    if (response["genesis"] != GENESIS.hex() or response["common"] != chain.tip.hex()
            or not isinstance(rows,list) or len(rows)>MAX_PAGE):
        raise ValueError("wrong branch or invalid page")
    for row in rows:
        if not isinstance(row["data"],str) or len(row["data"])>87600:
            raise ValueError("oversize frame")
        frame = base64.b64decode(row["data"],validate=True)
        if not 120<=len(frame)<=65656:
            raise ValueError("invalid frame length")
        entry = chain.accept(frame[:120],frame[120:],local_time=int(time.time()))
        if entry.block_id.hex()!=row["id"]:
            raise ValueError("wrong block identity")
        yield frame


def stage(store, chain, frame, directory):
    from pow_header_candidate import ResearchHeader
    from itertools import chain as concat
    db = store.db
    h = chain.head.height
    db.execute("INSERT INTO spool VALUES (?,?)",(h,frame))
    if h%archive.SEGMENT==0:
        start = h-archive.SEGMENT
        rows = db.execute("SELECT frame FROM spool WHERE height>? ORDER BY height",(start,))
        first = next(rows)[0]
        archive.archive(directory,h,ResearchHeader.decode(first[:120]).parent,chain.tip,
                        concat([first],(row[0] for row in rows)))
        # Discard only this follower's archived staging frames.
        db.execute("DELETE FROM spool WHERE height<=?",(h-720,))
    # 10,000 is not a multiple of 60. Commit the sealed archive slot and
    # staging retention together even when a page straddles the boundary.
    if h % INTERVAL == 0 or h % archive.SEGMENT == 0:
        store.save(chain, candidate=h % INTERVAL == 0)


def resume_follower(store, backend):
    """Recover from the newest locally authenticated slot after a torn progress record."""
    slot, chain = next(resume_slots(store, backend, lambda _: None), (None, None))
    if slot == "progress":
        if getattr(store, "_checked_startup", False):
            return chain
        # A valid but older progress blob must not displace a newer local checkpoint.
        for fallback in ("candidate", "archive"):
            try:
                other = store.load(backend, fallback)
            except (ValueError, TypeError, KeyError, zlib.error):
                continue
            if other and other.head.cumulative_work > chain.head.cumulative_work:
                slot, chain = fallback, other
        if slot == "progress":
            store._checked_startup = True
            return chain
    if chain is None:
        if (store.db.execute("SELECT 1 FROM slots LIMIT 1").fetchone()
                or store.db.execute("SELECT 1 FROM spool LIMIT 1").fetchone()):
            raise ValueError("no authenticated archive progress")
        return LinearAudit(backend)
    # Discard only staging frames beyond authenticated progress. Never touch the miner journal.
    # Refuse a partial segment that cannot be reconstructed from the remaining spool.
    height = chain.head.height
    start = height - height % archive.SEGMENT
    count, = store.db.execute("SELECT count(*) FROM spool WHERE height>? AND height<=?",
                              (start, height)).fetchone()
    if count != height - start:
        raise ValueError("incomplete local archive staging")
    with store.db:
        store.db.execute("DELETE FROM spool WHERE height>?", (height,))
        store.save(chain)
    return chain


def ingest(client, url, store, backend, directory, pages, segment=None):
    """Independent archival follower, never seeded from a public checkpoint."""
    store.db.execute("CREATE TABLE IF NOT EXISTS spool(height INTEGER PRIMARY KEY, frame BLOB)")
    chain = resume_follower(store, backend)
    if segment:
        path,meta = segment
        if not meta["start"]-1<=chain.head.height<meta["end"]:
            raise ValueError("segment does not extend the local audit")
        for h,frame in enumerate(archive.frames(path,meta),meta["start"]):
            if h<=chain.head.height:
                continue
            chain.accept(frame[:120],frame[120:],local_time=int(time.time()))
            stage(store,chain,frame,directory)
        if chain.tip.hex()!=meta["tip"] or chain.head.height!=meta["end"]:
            raise ValueError("unexpected archive tip")
        store.save(chain,candidate=chain.head.height%INTERVAL==0)
        return chain
    for _ in range(pages):
        count = 0
        for frame in page(client,url,chain):
            count += 1
            stage(store,chain,frame,directory)
        if not count:
            break
        if chain.head.height%INTERVAL:
            store.save(chain)
    return chain


def clients(a):
    if getattr(a, "local_relay", False):
        # Only this fixed, explicit loopback route may use HTTP.
        return PeerClient(["http://127.0.0.1:18444/api/v2/"], GENESIS)
    if a.peer:
        return PeerClient(a.peer,GENESIS,public_only=True)
    from peer_discovery import CommunityDiscovery
    discovery = CommunityDiscovery(GENESIS,cache_path=a.root/"peers.json")
    client = discovery.poll()
    if not client:
        discovery.worker.join(timeout=15)
        client = discovery.poll()
    if not client:
        raise ValueError("no public peers found")
    return client


def sync_suffix(client, base, path, secret, rules, pages, *, initial=None):
    """Resume only from an independently verified local base."""
    def binding():
        return sha256(b"MAXSAVE/verified-local-suffix/v1\0"+rules+sha256(encode(base,base.tip)).digest()).digest()
    state = initial
    if state is None:
        state = base
        try:
            cached = resume(read_small(path,LIMIT+32),secret,binding(),base.backend)
            if cached.head.height>base.head.height and cached.head.cumulative_work>base.head.cumulative_work:
                state = cached
        except (OSError,ValueError,KeyError,TypeError,zlib.error):
            pass
    best = state
    for _ in range(pages):
        # A locator is only a hint. Rebuild a competing branch from its
        # authenticated base and retain the stronger tip on disk throughout.
        locator = "branch?id="+state.tip.hex()
        if state.tip != base.tip and state is best:
            locator += "&id="+base.tip.hex()
        alternative = None
        empty = invalid = False
        for url in client.urls:
            try:
                response = client.request(url,locator)
            except (OSError,ValueError):
                continue
            try:
                if not isinstance(response,dict):
                    raise ValueError("invalid response")
                origin = state
                if response["common"]!=state.tip.hex():
                    if state is not best or response["common"]!=base.tip.hex():
                        raise ValueError("unknown fork point")
                    origin = base
                # Entries and ledger values are immutable. Isolate only the
                # mutable index and epoch window until the entire page passes.
                trial = copy(origin)
                trial.entries = origin.entries.copy()
                trial.window = origin.window.copy()
                count = sum(1 for _ in verify_page(response,trial))
            except (ValueError,KeyError,TypeError,OverflowError,RecursionError):
                invalid = True
                continue
            if not count:
                empty = True
                continue
            if origin is state:
                state = trial
                break
            if alternative is None or trial.head.cumulative_work>alternative.head.cumulative_work:
                alternative = trial
        else:
            if alternative is not None:
                state = alternative
            elif invalid:
                raise ValueError("no valid suffix page")
            elif empty:
                return best
            else:
                raise ValueError("no peer serves this suffix")
        if state.head.cumulative_work>best.head.cumulative_work:
            atomic(path,seal(state,secret,binding()))
            best = state
    return best


def follow_once(client, store, backend, directory, pages):
    """Try another peer on unavailable or invalid frames, preserving local progress."""
    last_error = None
    for url in client.urls:
        try:
            # A malformed page can fail after staging its first frames.
            # Roll back only the unsaved tail before trying another peer.
            with store.db:
                return ingest(client, url, store, backend, directory, pages)
        except (OSError, ValueError, KeyError, TypeError) as error:
            last_error = error
    raise ValueError("no usable archive source") from last_error


def recover_segment(client, cache, end, parent, tip):
    """Try discovered peers with the same trusted bounds, retaining resumable chunks."""
    import zstandard as zstd
    archive.index_path(cache, end)
    last_error = None
    urls = tuple(client.urls)
    start = (end // archive.SEGMENT - 1) % max(1, len(urls))
    for url in urls[start:] + urls[:start]:
        try:
            try:
                meta = archive.download(client, url, cache, end, parent, tip)
            except archive.BadResume:
                # The old peer may have corrupted the saved prefix.
                meta = archive.download(client, url, cache, end, parent, tip)
            return archive.object_path(cache, meta["digest"]), meta
        except (OSError, ValueError, KeyError, TypeError, RecursionError, zstd.ZstdError) as error:
            last_error = error
    raise ValueError("no peer supplied the requested archive segment") from last_error


def watch(a, store, backend, directory):
    automatic = not a.peer and not getattr(a, "local_relay", False)
    client = None if automatic else clients(a)
    while True:
        if automatic:
            try:
                client = clients(a)
            except (OSError, ValueError) as error:
                if client is None:
                    print("archive ·", error, "· retry in 60s · on iMac use --local-relay", flush=True)
                    time.sleep(60)
                    continue
                print("archive · discovery unavailable · keeping previous peers", flush=True)
        try:
            chain = follow_once(client, store, backend, directory, a.pages)
            print("archive", chain.head.height, chain.tip.hex(), flush=True)
        except ValueError as error:
            print("archive paused:", error, "· retry in 60s", flush=True)
        time.sleep(60)


def run(a,backend):
    public = a.root/"public-rolling"
    if a.action=="restore-audit":
        directory = a.root/"historical-audit"
        if (directory/"mismatch").exists() or not (directory/"audit.sqlite3").is_file():
            raise ValueError("audit quarantined or missing")
        if not (a.root/"chainstate"/"chainstate.key").is_file():
            raise ValueError("missing local chainstate key")
        if not a.peer and not getattr(a, "discover", False):
            raise ValueError("supply a public archive peer or --discover")
        auth = runtime_checkpoint(a.root/"chainstate",a.native,True)
        with closing(AuditStore(directory,*auth)) as store:
            upgrade(store, backend, a.native)
            return store.recover_snapshot(None, backend, discover=lambda: clients(a))
    if a.action in ("follow","recover","watch"):
        client = None if a.action == "watch" else clients(a)
        directory = a.root/"archive-audit"
        directory.mkdir(exist_ok=True,mode=0o700)
        auth = runtime_checkpoint(a.root/"chainstate",a.native,True)
        segment = None
        if a.action=="recover":
            if not a.end or not a.parent or not a.tip:
                raise ValueError("supply --end, --parent and --tip from a verified archive catalog")
            cache = a.root/"downloads"
            segment = recover_segment(client, cache, a.end, block_id(a.parent), block_id(a.tip))
        with closing(AuditStore(directory,*auth,publish_dir=public)) as store:
            upgrade(store, backend, a.native)
            if segment:
                return ingest(client,client.urls[0],store,backend,public/"archive",a.pages,segment)
            if a.action=="follow":
                return follow_once(client,store,backend,public/"archive",a.pages)
            return watch(a, store, backend, public/"archive")
    raise ValueError("unknown archive action")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["follow","recover","watch","restore-audit"])
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--native",type=Path,required=True)
    sources = p.add_mutually_exclusive_group()
    sources.add_argument("--peer",action="append")
    sources.add_argument("--local-relay", action="store_true",
                         help="read the iMac branch API at 127.0.0.1:18444 (follow/watch only)")
    sources.add_argument("--discover",action="store_true",
                         help="allow community peer discovery for audit recovery")
    p.add_argument("--end",type=int)
    p.add_argument("--parent")
    p.add_argument("--tip")
    p.add_argument("--pages",type=int,default=16)
    a = p.parse_args()
    if a.local_relay and a.action not in ("follow", "watch"):
        p.error("--local-relay is for follow/watch only")
    if not 1<=a.pages<=4096:
        p.error("pages must be 1..4096")
    with wallet_writer(a.root), Verifier(a.native) as backend:
        result = run(a,backend)
        print(a.action, result.head.height, result.tip.hex())


if __name__=="__main__":
    main()
