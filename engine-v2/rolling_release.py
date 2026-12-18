"""Operator-pinned 2/3 Ed25519 checkpoints. Peer lists never confer trust."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import time
import zlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from rolling_state import INTERVAL, LIMIT, LinearAudit, block_id, canonical, encode, unpack
from pow_chain_candidate import ONLINE_ANCHOR

DOMAIN = b"MAXSAVE/rolling-release/v1\x00"
CHUNK = 256*1024


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temp, path)
            if hasattr(os, "O_DIRECTORY"):
                fd = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        finally:
            if temp.exists():
                temp.unlink()


def read_small(path, limit=16384):
    with Path(path).open("rb") as stream:
        data = stream.read(limit+1)
    if not 0 < len(data) <= limit:
        raise ValueError("invalid file size")
    return data


def policy_keys(policy):
    keys = policy["keys"]
    if (not isinstance(keys, list) or len(keys) != 3 or len(set(keys)) != 3 or
            any(type(policy[k]) is not int or not 1 <= policy[k] < 2**53
                for k in ("epoch","minimum_height"))):
        raise ValueError("require three distinct pinned keys and a local trust floor")
    return {k:Ed25519PublicKey.from_public_bytes(block_id(k)) for k in keys}


def describe(chain, epoch, expires):
    if not chain.head.height or chain.head.height % INTERVAL:
        raise ValueError("expected 60-block checkpoint")
    raw = encode(chain,chain.tip)
    meta = dict(schema=1, genesis=chain.anchor_id.hex(), epoch=epoch, height=chain.head.height,
                tip=chain.tip.hex(), work=str(chain.head.cumulative_work),
                digest=sha256(raw).hexdigest(), expires=expires)
    return meta, zlib.compress(raw, 6)


def endorse(chain, policy, expires, private):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    key = private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
    if key not in policy_keys(policy):
        raise ValueError("unconfigured checkpoint signer")
    meta, _ = describe(chain,policy["epoch"],expires)
    return dict(meta=meta,key=key,signature=private.sign(DOMAIN+canonical(meta)).hex())


def authenticate(manifest, policy, now, previous=None):
    keys = policy_keys(policy)
    meta, votes = manifest["meta"], manifest["signatures"]
    if (set(meta) != {"schema","genesis","epoch","height","tip","work","digest","expires"} or
            any(type(meta[k]) is not int for k in ("schema","epoch","height","expires")) or
            meta["schema"] != 1 or meta["genesis"] != ONLINE_ANCHOR.hex() or
            meta["epoch"] != policy["epoch"] or meta["height"] % INTERVAL or
            not policy["minimum_height"] <= meta["height"] < 2**53 or
            not now < meta["expires"] <= now+30*86400 or
            not isinstance(votes,dict) or not 2 <= len(votes) <= 3):
        raise ValueError("untrusted or expired checkpoint")
    block_id(meta["tip"])
    block_id(meta["digest"])
    if not isinstance(meta["work"],str) or not 1 <= len(meta["work"]) <= 96 or not meta["work"].isdigit():
        raise ValueError("invalid work")
    for key, sig in votes.items():
        if key not in keys or not isinstance(sig,str) or len(sig)!=128:
            raise ValueError("unknown signer")
        try:
            keys[key].verify(bytes.fromhex(sig),DOMAIN+canonical(meta))
        except InvalidSignature as error:
            raise ValueError("invalid checkpoint signature") from error
    if previous:
        check_progress(meta,previous)
    return meta


def check_progress(meta,previous):
    same = previous["digest"] == meta["digest"]
    if (meta["epoch"] < previous["epoch"] or
            (same and meta["expires"] < previous["expires"]) or
            (not same and (meta["height"] <= previous["height"] or
                           int(meta["work"]) <= int(previous["work"])))):
        raise ValueError("checkpoint rollback or conflict")


def restore(manifest, data, policy, backend, now, previous=None):
    meta = authenticate(manifest, policy, now, previous)
    raw = unpack(data)
    if sha256(raw).hexdigest() != meta["digest"]:
        raise ValueError("checkpoint digest mismatch")
    chain = LinearAudit.from_verified(raw, backend)
    if (chain.head.height != meta["height"] or chain.tip.hex() != meta["tip"] or
            str(chain.head.cumulative_work) != meta["work"] or chain.head.timestamp > now+60):
        raise ValueError("checkpoint metadata mismatch")
    return chain


def bundle(path):
    # Header and compressed state share a single atomic rename.
    raw = read_small(path,LIMIT+16384)
    header, data = raw.split(b"\n",1)
    if len(header)>16384:
        raise ValueError("manifest size")
    return json.loads(header),data


def publish(path, policy, manifest, data, backend, now=None):
    now = int(time.time()) if now is None else now
    previous = bundle(path)[0]["meta"] if Path(path).exists() else None
    result = restore(manifest,data,policy,backend,now,previous)
    header = canonical(manifest)
    if len(header)>16383:
        raise ValueError("manifest size")
    atomic(path,header+b"\n"+data)
    return result


def offer(path, offset=None, digest=None):
    with Path(path).open("rb") as stream:
        line = stream.readline(16385)
        if len(line)>16384:
            raise ValueError("manifest size")
        manifest = json.loads(line)
        size = os.fstat(stream.fileno()).st_size-len(line)
        if not 0<size<=LIMIT:
            raise ValueError("checkpoint size")
        if offset is None:
            return dict(manifest=manifest,size=size)
        if digest!=manifest["meta"]["digest"] or not 0<=offset<size or offset%CHUNK:
            raise ValueError("stale checkpoint or invalid offset")
        stream.seek(offset,1)
        return dict(offset=offset,data=base64.b64encode(stream.read(CHUNK)).decode("ascii"))


def fetch_best(client, policy, path, backend, now=None):
    """Use existing PeerClient transport restrictions. Verify before atomic activation."""
    now = int(time.time()) if now is None else now
    previous = bundle(path)[0]["meta"] if Path(path).exists() else None
    offers = []
    errors = (OSError,ValueError,TypeError,KeyError,IndexError,RecursionError,zlib.error,OverflowError)
    for url in client.urls[:8]:
        try:
            reply = client.request(url,"rolling")
            manifest,size = reply["manifest"],reply["size"]
            meta = authenticate(manifest,policy,now)
        except errors:
            continue
        # A valid conflicting quorum must not be treated as an offline peer.
        if (previous and previous["height"]==meta["height"] and
                previous["digest"]!=meta["digest"]):
            raise ValueError("conflicting quorum at same height")
        try:
            if previous:
                check_progress(meta,previous)
            if type(size) is int and 0<size<=LIMIT:
                offers.append((int(meta["work"]),url,manifest,size))
        except errors:
            continue
    seen = {}
    for _, _, manifest, _ in offers:
        meta = manifest["meta"]
        if seen.setdefault(meta["height"],meta["digest"]) != meta["digest"]:
            raise ValueError("conflicting quorum at same height")
    for _,url,manifest,size in sorted(offers,key=lambda x:x[0],reverse=True):
        try:
            if previous == manifest["meta"]:
                try:
                    return restore(manifest,bundle(path)[1],policy,backend,now)
                except errors:
                    pass
            digest = manifest["meta"]["digest"]
            parts = []
            for offset in range(0,size,CHUNK):
                page = client.request(url,"rolling?digest=%s&offset=%d"%(digest,offset))
                data = base64.b64decode(page["data"],validate=True)
                if page["offset"]!=offset or len(data)!=min(CHUNK,size-offset):
                    raise ValueError("partial checkpoint")
                parts.append(data)
            return publish(path,policy,manifest,b"".join(parts),backend,now)
        except errors:
            continue
    if previous is not None:
        # A branch peer need not host snapshots. Recheck expiry, quorum and digest
        # before falling back to the last signed local file.
        manifest,data = bundle(path)
        return restore(manifest,data,policy,backend,now,previous)
    raise ValueError("no compatible signed snapshot")


def serve(root, route, query):
    if route=="rolling-vote" and not query:
        return json.loads(read_small(root/"vote.json"))
    from urllib.parse import parse_qs
    args = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    if any(len(v)!=1 for v in args.values()):
        raise ValueError("duplicate argument")
    end = None
    if route == "archive":
        end = int(args.pop("end")[0])
    elif route != "rolling":
        raise ValueError("unknown resource")
    offset = digest = None
    if args:
        if set(args) != {"offset","digest"}:
            raise ValueError("invalid range")
        offset, digest = int(args["offset"][0]), args["digest"][0]
        block_id(digest)
    if end is not None:
        from rolling_archive import offer as segment
        return segment(root/"archive",end,offset,digest)
    return offer(root/"latest.bin",offset,digest)
