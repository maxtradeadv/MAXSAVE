"""Operator-controlled peer seed discovery, not trust in remote advertisements."""
import json
from pathlib import Path
from urllib.parse import urlsplit
from peer_v2 import peer_url

MAX_SEEDS=8
MAX_SEED_FILE=16384

def configured_peers(explicit,seed_file=None,*,exclude_port=None):
    values=list(explicit)
    if seed_file is not None:
        with Path(seed_file).open("rb") as stream:
            raw=stream.read(MAX_SEED_FILE+1)
        if len(raw)>MAX_SEED_FILE:raise ValueError("seed file too large")
        seeds=json.loads(raw)
        if not isinstance(seeds,list) or len(seeds)>MAX_SEEDS:raise ValueError("invalid seed list")
        values.extend(seeds)
    out=[]
    for value in values:
        if not isinstance(value,str) or not 1<=len(value)<=512 or any(ord(c)<=32 or ord(c)>=127 for c in value):
            raise ValueError("invalid seed endpoint")
        url=peer_url(value)
        u=urlsplit(url)
        # Reject invalid port syntax, ambiguous escaped hostnames and backslashes.
        port=u.port
        if not u.hostname or "%" in u.netloc or "\\" in url:raise ValueError("invalid seed endpoint")
        if exclude_port is not None and u.hostname in ("127.0.0.1","localhost","::1") and port==exclude_port:
            continue
        if url not in out:out.append(url)
    if len(out)>MAX_SEEDS:raise ValueError("too many configured peers")
    return out

def refresh_peers(client,urls,genesis):
    from peer_v2 import PeerClient
    if not urls:return None
    if client is not None and tuple(urls)==client.urls:return client
    replacement = PeerClient(urls, genesis, timeout=client.timeout if client else 5)
    if client is not None:
        retained = set(replacement.urls) & client.cursors.keys()
        for url in retained:
            replacement.cursors[url] = client.cursors[url]
        replacement.resumed.update(retained & client.resumed)
        # Keep a request that timed out but is still closing from being
        # duplicated when an operator adds or removes an unrelated seed.
        with client.request_lock:
            replacement.requests.update(
                (url, client.requests[url]) for url in retained if url in client.requests
            )
            replacement.retry_after.update(
                (url, client.retry_after[url]) for url in retained if url in client.retry_after
            )
    return replacement


def network_peers(explicit,seed_file=None,*,cloud_gateway=None,include_gateway=False,exclude_port=None):
    """Explicit operator peers are independent by default; gateway requires opt-in."""
    urls=configured_peers(explicit,seed_file,exclude_port=exclude_port)
    if include_gateway:
        if not cloud_gateway:raise ValueError("missing optional gateway")
        urls=configured_peers(urls+[cloud_gateway],exclude_port=exclude_port)
    return urls


def bootstrap_peers(explicit,seed_file=None,*,data_dir,cloud_gateway=None,include_gateway=False,exclude_port=None):
    """Load operator-managed default seeds only when no explicit override exists.

    A present empty/malformed file is an error, never a silent cloud fallback.
    No remote advertisements are persisted or automatically trusted.
    """
    explicit=list(explicit)
    if not explicit and seed_file is None:
        candidate=Path(data_dir)/"peer-seeds-v2.json"
        if candidate.exists() or candidate.is_symlink():
            explicit = configured_peers([], candidate, exclude_port=exclude_port)
            if not explicit:
                raise ValueError("default peer seed list has no usable endpoints")
    return network_peers(
        explicit, seed_file, cloud_gateway=cloud_gateway,
        include_gateway=include_gateway, exclude_port=exclude_port,
    )
