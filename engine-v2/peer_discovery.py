"""Operator-owned seeds and bounded public peer discovery."""
import json
from itertools import zip_longest
from peer_policy import Policy, subnet
import re
from concurrent.futures import Future, wait
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore, Thread
from time import monotonic, time
from urllib.parse import urlsplit
from peer_v2 import PeerConnection, PUBLIC_BACKUP_URL, peer_url

MAX_SEEDS=8
MAX_SEED_FILE=16384
DIRECTORIES = (
    "https://raw.githubusercontent.com/maxtradeadv/MAXSAVE/main/pwa/peer-directory.json",
    "https://mobile.maxsave.workers.dev/guide/peer-directory.json",
)
MAX_ADVERTISEMENTS = 8
MAX_OFFERS = 16
MAX_AUTOMATIC = 3
REFRESH_SECONDS = 60
ENTRY_TTL = 900
DISCOVERY_CONNECTIONS = BoundedSemaphore(4)
HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def public_peer_url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 512 or any(not "!" <= c <= "~" for c in value):
        raise ValueError("invalid public peer endpoint")
    url = peer_url(value)
    parsed = urlsplit(url)
    host = parsed.hostname
    labels = host.split(".")
    if (parsed.scheme != "https" or "%" in parsed.netloc or "\\" in url or parsed.port not in (None, 443, 8443, 10000)
            or len(labels) < 2 or len(host) > 253 or labels[-1].isdigit()
            or host.endswith((".local", ".localhost", ".internal", ".home.arpa", ".onion"))
            or any(not HOST_LABEL.fullmatch(label) for label in labels)):
        raise ValueError("automatic peers require a public HTTPS hostname")
    port = "" if parsed.port in (None,443) else f":{parsed.port}"
    return f"https://{host}{port}{parsed.path}"


class Reply(dict):
    group = None


def public_json(url, route="", body=None):
    data = None if body is None else json.dumps(body, separators=(",",":")).encode("ascii")
    transport = PeerConnection(url, 4, public_only=True, max_body=MAX_SEED_FILE)
    if not DISCOVERY_CONNECTIONS.acquire(blocking=False):
        raise TimeoutError("peer discovery connection limit")
    response = Future()

    def fetch():
        try:
            response.set_result(transport.fetch(url, route, data))
        except Exception as error:
            response.set_exception(error)
        finally:
            DISCOVERY_CONNECTIONS.release()

    worker = Thread(target=fetch, daemon=True)
    try:
        worker.start()
    except RuntimeError:
        DISCOVERY_CONNECTIONS.release()
        raise
    if not wait((response,), timeout=4).done:
        transport.abort()
        raise TimeoutError("peer discovery request deadline")
    raw = response.result()
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("invalid peer directory response")
    reply = Reply(value)
    if getattr(transport, "remote_ip", None):
        reply.group = subnet(transport.remote_ip)
    return reply


class CommunityDiscovery:
    """Treat directories and gossip as address hints, even on a verified relay."""

    def __init__(self, genesis, own_url=None, *, cache_path=None):
        self.network = genesis.hex()
        self.genesis = genesis
        self.publication = None
        self.own_url = public_peer_url(own_url) if own_url else None
        self.confirmed = {}
        self.policy = Policy()
        self.offset = 0
        self.offers = {}
        self.next_refresh = 0
        self.worker = None
        self.peer_client = None
        self.cache_path = cache_path
        self.later_offers_first = False

    def cached_hints(self):
        if self.cache_path is None:
            return ()
        try:
            age = time() - self.cache_path.stat().st_mtime
            if not 0 <= age < 7 * 86400:
                return ()
            with self.cache_path.open("rb") as stream:
                raw = stream.read(MAX_SEED_FILE + 1)
            if len(raw) <= MAX_SEED_FILE:
                record = json.loads(raw)
                peers = self.parse_list(record)
                if age < ENTRY_TTL:
                    return peers
                anchors = record.get("anchors", []) if peers else []
                if isinstance(anchors, list) and len(anchors) <= 2:
                    return tuple(u for u in anchors if u in peers)
        except (OSError, ValueError, RecursionError):
            pass
        return ()

    def save_hints(self):
        if self.cache_path is None or not self.confirmed:
            return
        temporary = None
        try:
            with NamedTemporaryFile("w", dir=self.cache_path.parent, encoding="ascii", delete=False) as handle:
                temporary = Path(handle.name)
                anchors = [u for u in self.policy.anchors() if u in self.confirmed]
                json.dump({"genesis": self.network, "peers": list(dict.fromkeys(anchors + list(self.confirmed))),
                           "anchors": anchors}, handle)
            temporary.replace(self.cache_path)
        except OSError:
            pass
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def accept_offer(self, url):
        candidate = public_peer_url(url)
        now = monotonic()
        self.offers = {key: expiry for key, expiry in self.offers.items() if expiry > now}
        if candidate in (self.own_url, PUBLIC_BACKUP_URL):
            return True
        if candidate in self.offers or len(self.offers) < MAX_OFFERS:
            self.offers[candidate] = now + ENTRY_TTL
            return True
        return False

    def known(self):
        now = monotonic()
        return tuple(url for url, expiry in self.confirmed.items() if expiry > now)

    def publishing(self):
        return self.own_url and (self.publication is None or self.publication.is_set())

    def advertise(self):
        return {"genesis": self.network, "peers": ([self.own_url] if self.publishing() else []) + list(self.known())}

    def poll(self, roots=(), *, announce=False):
        roots = tuple(roots)
        now = monotonic()
        if now >= self.next_refresh and (self.worker is None or not self.worker.is_alive()):
            self.next_refresh = now + REFRESH_SECONDS
            offers = tuple(key for key, expiry in self.offers.items() if expiry > now)
            # Alternate halves so a full inbox doesn't starve later offers.
            if self.later_offers_first:
                offers = offers[MAX_ADVERTISEMENTS:] + offers[:MAX_ADVERTISEMENTS]
            self.later_offers_first = not self.later_offers_first
            self.worker = Thread(target=self.refresh, args=(roots, offers, announce), daemon=True)
            self.worker.start()
        explicit = set()
        for root in roots:
            try:
                explicit.add(public_peer_url(root))
            except ValueError:
                continue
        urls = [url for url in self.known() if url not in explicit]
        self.peer_client = refresh_peers(self.peer_client, urls[:MAX_AUTOMATIC], self.genesis, public_only=True)
        if self.peer_client:
            self.peer_client.policy = self.policy
        return self.peer_client

    def read_list(self, url, route):
        return self.parse_list(public_json(url, route))

    def parse_list(self, reply):
        if not isinstance(reply, dict) or reply.get("genesis") != self.network:
            return ()
        entries = reply.get("peers")
        if not isinstance(entries, list) or len(entries) > MAX_ADVERTISEMENTS:
            return ()
        return entries

    def refresh(self, roots, offers, announce=False):
        previous = self.known()
        sources = set()
        candidates = []
        for directory in DIRECTORIES:
            try:
                candidates.append(self.read_list(directory,""))
            except (OSError, ValueError, RecursionError):
                continue
        for source in (PUBLIC_BACKUP_URL, *roots, *previous):
            try:
                source = public_peer_url(source)
            except ValueError:
                continue
            if source == self.own_url or source in sources or self.policy.blocked(source):
                continue
            sources.add(source)
            if announce and self.publishing():
                try:
                    public_json(source,"peers",{"genesis": self.network, "url": self.own_url})
                except (OSError, ValueError, RecursionError):
                    pass
            try:
                candidates.append(self.read_list(source,"peers"))
            except (OSError, ValueError, RecursionError):
                pass
            if len(sources) == 4:
                break
        verified = {key: expiry for key, expiry in self.confirmed.items() if expiry > monotonic()}
        checked = set()
        updated = False
        groups = {}
        # Interleave independent lists and rotate within each, without extra requests.
        lists = [list(offers)] + [list(items) for items in candidates]
        rotated = [items[self.offset % len(items):] + items[:self.offset % len(items)]
                   for items in lists if items]
        self.offset += 1
        hints = [u for row in zip_longest(*rotated) for u in row if u is not None]
        for candidate in list(previous) + list(self.cached_hints())[:MAX_AUTOMATIC] + hints:
            try:
                url = public_peer_url(candidate)
                if url in checked or url in (self.own_url, PUBLIC_BACKUP_URL) or self.policy.blocked(url):
                    continue
                if len(checked) == MAX_ADVERTISEMENTS:
                    break
                checked.add(url)
                status = public_json(url,"status")
            except (OSError, ValueError, RecursionError):
                continue
            if (status.get("genesis") == self.network and status.get("database_ok") is True
                    and status.get("emission_version") == 4 and status.get("branch_locator") is True
                    and type(status.get("local_height")) is int and status["local_height"] > 0):
                groups[url] = getattr(status, "group", None)
                verified[url] = monotonic() + ENTRY_TTL
                updated = True
            elif status.get("genesis") != self.network:
                self.policy.invalid(url)
                verified.pop(url, None)
        selected = self.policy.choose(verified, groups, MAX_AUTOMATIC)
        self.confirmed = {url: verified[url] for url in selected}
        if updated:
            self.save_hints()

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

def refresh_peers(client,urls,genesis,*,public_only=False):
    from peer_v2 import PeerClient
    if not urls:return None
    if client is not None and tuple(urls)==client.urls:return client
    replacement = PeerClient(urls, genesis, timeout=client.timeout if client else 5, public_only=public_only)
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
