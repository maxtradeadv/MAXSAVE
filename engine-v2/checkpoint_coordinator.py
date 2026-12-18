"""Opt-in operator coordination over the existing public peer transport."""
from cryptography.exceptions import InvalidSignature
from pathlib import Path
from pow_chain_candidate import ONLINE_ANCHOR
import time

from rolling_release import (DOMAIN, atomic, bundle, describe, endorse,
                             policy_keys, publish)
from rolling_state import INTERVAL, canonical


def coordinate(root, store, backend, client, policy, private=None, now=None):
    """Sign only independently replayed candidates, never assumed state."""
    now = int(time.time()) if now is None else now
    keys = policy_keys(policy)
    tip = store.load(backend)
    candidate = store.load(backend,"candidate")
    if not tip or not candidate or candidate.head.height < policy["minimum_height"]:
        return "waiting for boundary"
    height = candidate.head.height
    if (not 0 <= tip.head.height-height < INTERVAL or
            tip.head.timestamp > now+60 or
            tip.ancestor_header(tip.tip,height).block_id != candidate.tip or
            candidate.head.timestamp > now+60):
        raise ValueError("inconsistent audit")
    public = Path(root)/"public-rolling"
    latest = public/"latest.bin"
    # UTC day buckets let independent operators endorse identical bytes.
    expires = (now//86400+8)*86400
    meta,data = describe(candidate,policy["epoch"],expires)
    if latest.exists():
        old = bundle(latest)[0]["meta"]
        if old["height"]>height or (old["height"]==height and old["digest"]!=meta["digest"]):
            raise ValueError("local checkpoint conflict")
        if old==meta:
            from rolling_release import restore
            manifest,blob = bundle(latest)
            restore(manifest,blob,policy,backend,now)
            return "current"
    votes = {}
    if private is not None:
        # Commit the decision before exposing a signature. No second digest
        # at the same height, including after a restart.
        db = store.db
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS signed_boundary(epoch INTEGER PRIMARY KEY,height INTEGER,digest TEXT)")
            previous = db.execute("SELECT height,digest FROM signed_boundary WHERE epoch=?",
                                  (meta["epoch"],)).fetchone()
            if previous and (previous[0]>height or (previous[0]==height and previous[1]!=meta["digest"])):
                raise ValueError("refusing conflicting vote")
            db.execute("INSERT OR REPLACE INTO signed_boundary VALUES(?,?,?)",
                       (meta["epoch"],height,meta["digest"]))
        vote = endorse(candidate,policy,expires,private)
        atomic(public/"vote.json",canonical(vote))
        votes[vote["key"]] = vote["signature"]
    for url in client.urls[:8]:
        try:
            vote = client.request(url,"rolling-vote")
            if vote["meta"]!=meta:
                continue
            key,sig = vote["key"],vote["signature"]
            if not isinstance(sig,str) or len(sig)!=128:
                continue
            keys[key].verify(bytes.fromhex(sig),DOMAIN+canonical(meta))
            votes[key] = sig
        except (InvalidSignature,OSError,KeyError,TypeError,ValueError,RecursionError):
            continue
        if len(votes)>=2:
            break
    if len(votes)<2:
        return "waiting for quorum"
    publish(latest,policy,dict(meta=meta,signatures=votes),data,backend,now)
    return "published"


def watch(a,backend,client,store,private,policy):
    from rolling_operator import ingest
    discovery = None
    if not a.peer:
        from peer_discovery import CommunityDiscovery
        discovery = CommunityDiscovery(ONLINE_ANCHOR,cache_path=a.root/"peers.json")
    while True:
        if discovery:
            client = discovery.poll() or client
        for url in client.urls:
            try:
                state = ingest(client,url,store,backend,a.root/"public-rolling"/"archive",a.pages)
                # Avoid publishing intermediate boundaries during catch-up.
                status = client.request(url,"status")
                if (status["genesis"]==ONLINE_ANCHOR.hex() and status["database_ok"] is True
                        and status["emission_version"]==4 and status["local_tip"]==state.tip.hex()
                        and status["local_height"]==state.head.height):
                    break
            except (OSError,ValueError,TypeError,KeyError,RecursionError):
                store.db.rollback()
        else:
            time.sleep(60)
            continue
        result = coordinate(a.root,store,backend,client,policy,private)
        print("checkpoint",state.head.height,result,flush=True)
        time.sleep(60)
