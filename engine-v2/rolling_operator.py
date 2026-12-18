"""Research operator commands. Keep assumed state separate from verified journals."""
import argparse
import base64
from contextlib import closing
from copy import copy
from getpass import getpass
import json
import zlib
from hashlib import sha256
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online_node import GENESIS, Verifier
from chainstate_store import runtime_checkpoint
from history_audit import AuditStore
from maxsave.local import wallet_writer
from peer_v2 import PeerClient, MAX_PAGE
from rolling_state import LinearAudit, canonical, INTERVAL, block_id, encode, seal, resume, LIMIT
from rolling_release import describe, endorse, fetch_best, publish, read_small, policy_keys, atomic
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
    if h%INTERVAL==0:
        store.save(chain,candidate=True)


def ingest(client, url, store, backend, directory, pages, segment=None):
    """Independent archival follower, never seeded from a public checkpoint."""
    store.db.execute("CREATE TABLE IF NOT EXISTS spool(height INTEGER PRIMARY KEY, frame BLOB)")
    chain = store.load(backend) or LinearAudit(backend)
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
    """Resume only after the caller has authenticated the current quorum base."""
    def binding():
        return sha256(b"MAXSAVE/assumed-suffix/v1\0"+rules+sha256(encode(base,base.tip)).digest()).digest()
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


def run(a,backend):
    public = a.root/"public-rolling"
    if a.action in ("follow","recover"):
        client = clients(a)
        directory = a.root/"archive-audit"
        directory.mkdir(exist_ok=True,mode=0o700)
        auth = runtime_checkpoint(a.root/"chainstate",a.native,True)
        segment = None
        if a.action=="recover":
            if not a.end or not a.parent or not a.tip:
                raise ValueError("supply --end, --parent and --tip from a verified archive catalog")
            cache = a.root/"downloads"
            meta = archive.download(client,client.urls[0],cache,a.end,block_id(a.parent),block_id(a.tip))
            segment = archive.object_path(cache,meta["digest"]),meta
        with closing(AuditStore(directory,*auth)) as store:
            return ingest(client,client.urls[0],store,backend,public/"archive",a.pages,segment)
    if not a.policy:
        raise ValueError("supply a locally pinned --policy")
    policy = json.loads(read_small(a.policy))
    policy_keys(policy)
    if a.action=="watch":
        from checkpoint_coordinator import watch
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        private = None
        if a.pem:
            private = load_pem_private_key(read_small(a.pem),getpass("Encrypted PEM password: ").encode())
            if not isinstance(private,Ed25519PrivateKey):
                raise ValueError("expected Ed25519")
        directory = a.root/"archive-audit"
        directory.mkdir(exist_ok=True,mode=0o700)
        auth = runtime_checkpoint(a.root/"chainstate",a.native,True)
        with closing(AuditStore(directory,*auth)) as store:
            return watch(a,backend,clients(a),store,private,policy)
    if a.action=="fetch":
        client = clients(a)
        state = fetch_best(client,policy,a.root/"assumed"/"latest.bin",backend)
        secret,rules = runtime_checkpoint(a.root/"chainstate",a.native,True)
        return sync_suffix(client,state,a.root/"assumed"/"suffix.bin",secret,rules,a.pages)
    directory = a.root/("archive-audit" if a.follower else "historical-audit")
    if (directory/"mismatch").exists() or not (directory/"audit.sqlite3").is_file():
        raise ValueError("missing or quarantined audit")
    auth = runtime_checkpoint(a.root/"chainstate",a.native,True)
    with closing(AuditStore(directory,*auth)) as store:
        state = store.load(backend,"candidate")
        progress = store.load(backend)
        if (not state or not progress or not 0<=progress.head.height-state.head.height<INTERVAL
                or progress.ancestor(progress.tip,state.head.height).block_id!=state.tip):
            raise ValueError("audit candidate unavailable")
    if a.action=="endorse":
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        if not a.pem or not a.vote_out or not a.expires or not time.time()<a.expires<=time.time()+2592000:
            raise ValueError("supply --pem, --vote-out and --expires (Unix time within 30 days)")
        key = load_pem_private_key(read_small(a.pem),getpass("Encrypted PEM password: ").encode())
        if not isinstance(key,Ed25519PrivateKey):
            raise ValueError("expected Ed25519")
        vote = endorse(state,policy,a.expires,key)
        with a.vote_out.open("xb") as output:
            output.write(canonical(vote))
        return state
    if not 2<=len(a.vote)<=3:
        raise ValueError("supply two or three --vote files")
    votes = [json.loads(read_small(p)) for p in a.vote]
    meta,data = describe(state,policy["epoch"],votes[0]["meta"]["expires"])
    if any(v["meta"]!=meta for v in votes):
        raise ValueError("votes disagree with local audit")
    signed = dict(meta=meta,signatures={v["key"]:v["signature"] for v in votes})
    return publish(public/"latest.bin",policy,signed,data,backend)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["watch","follow","recover","fetch","endorse","publish"])
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--native",type=Path,required=True)
    p.add_argument("--peer",action="append")
    p.add_argument("--end",type=int)
    p.add_argument("--parent")
    p.add_argument("--tip")
    p.add_argument("--pages",type=int,default=16)
    p.add_argument("--policy",type=Path)
    p.add_argument("--pem",type=Path)
    p.add_argument("--vote-out",type=Path)
    p.add_argument("--expires",type=int)
    p.add_argument("--vote",type=Path,action="append",default=[])
    p.add_argument("--follower",action="store_true")
    a = p.parse_args()
    if not 1<=a.pages<=4096:
        p.error("pages must be 1..4096")
    with wallet_writer(a.root), Verifier(a.native) as backend:
        result = run(a,backend)
        print(a.action, result.head.height, result.tip.hex())


if __name__=="__main__":
    main()
