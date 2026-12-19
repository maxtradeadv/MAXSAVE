"""Experimental v2 peer exchange. No remote ledger authority or consensus changes.

Transport uses the existing v2 page format. Automatically discovered peers
are limited to public HTTPS; their blocks are still independently validated.
"""
import base64
import binascii
import json
import socket
from ipaddress import ip_address, ip_network, IPv4Address
import re
from concurrent.futures import Future, wait
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from threading import Lock, Thread
from time import monotonic
from hashlib import sha256
from urllib.parse import urlsplit
from urllib.error import HTTPError
from pow_header_candidate import ResearchHeader
from maxsave.public_mempool import package_bytes, package_id

MAX_PAGE=8
CATCHUP_PAGE=60


def page_limit(status,count,cursor):
    # A transport hint can change batching only, never advance the cursor.
    if (status.get("block_page_limit")==CATCHUP_PAGE and type(count) is int
            and count-cursor>MAX_PAGE):
        return CATCHUP_PAGE
    return MAX_PAGE


def blocks_route(cursor,limit):
    return "blocks?after="+str(cursor)+("&limit=60" if limit==CATCHUP_PAGE else "")

CHECKPOINT_INTERVAL=60


def branch_checkpoint(chain, tip):
    """Header locator only. Never reconstruct a ledger or import peer state."""
    height = tip.height - tip.height % CHECKPOINT_INTERVAL
    if not height:
        return {}
    ident = chain.ancestor_header(tip.block_id, height).block_id.hex()
    return {"checkpoint":{"height":height,"id":ident}}


def check_boundary(chain, tip, message):
    if "checkpoint" not in message:
        return  # Legacy peer
    hint = message["checkpoint"]
    if (not isinstance(hint,dict) or type(hint.get("height")) is not int
            or hint != branch_checkpoint(chain, tip).get("checkpoint")):
        raise ValueError("peer checkpoint does not match verified branch")

MAX_BODY=800000
PUBLIC_BACKUP_URL = "https://mobile.maxsave.workers.dev/backup/api/v2/"


def is_public_address(address):
    ip = ip_address(address)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not getattr(ip, "is_site_local", False))


# MagicDNS can shadow the public Funnel address on the same tailnet.
# Only use this fallback for Tailscale names with a tailnet-only answer.
_TAILNET = (ip_network("100.64.0.0/10"), ip_network("fd7a:115c:a1e0::/48"))
_funnel_cache = {}
_cache_lock = Lock()


def funnel_ipv4(host, timeout):
    with _cache_lock:
        until, cached = _funnel_cache.get(host, (0, ()))
        if monotonic() < until:
            return cached
    connection = HTTPSConnection("dns.google", timeout=min(2, timeout))
    try:
        connection.request("GET", "/resolve?name=" + host + "&type=A")
        with connection.getresponse() as response:
            raw = response.read(16385)
            if response.status != 200 or len(raw) > 16384:
                raise OSError("Funnel DNS unavailable")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("Status") != 0:
            raise OSError("Funnel DNS lookup failed")
        answers = data.get("Answer", [])
        if not isinstance(answers, list):
            raise ValueError("invalid DNS response")
        ttl, ips = 60, []
        for row in answers[:16]:
            if not isinstance(row, dict) or row.get("type") != 1:
                continue
            ip = IPv4Address(str(row.get("data")))
            if is_public_address(str(ip)):
                ips.append(str(ip))
                ttl = min(ttl, max(0, int(row.get("TTL", 0))))
    except (HTTPException, ValueError, TypeError, OverflowError, RecursionError) as e:
        raise OSError("invalid Funnel DNS reply") from e
    finally:
        connection.close()
    if ips and ttl:
        with _cache_lock:
            if len(_funnel_cache) >= 64:
                _funnel_cache.pop(next(iter(_funnel_cache)))
            _funnel_cache[host] = (monotonic()+ttl, tuple(ips))
    return tuple(ips)


def public_targets(address, deadline):
    host, port = address
    rows = socket.getaddrinfo(*address, type=socket.SOCK_STREAM)[:16]
    public = [r for r in rows if r[0] in (socket.AF_INET, socket.AF_INET6)
              and is_public_address(r[4][0])]
    if public:
        return public
    remaining = deadline - monotonic()
    if (remaining > 0 and port in (443, 8443, 10000)
            and re.fullmatch(r"[a-z0-9-]{1,63}\.[a-z0-9-]{1,63}\.ts\.net", host)
            and any(ip_address(r[4][0]) in net for r in rows for net in _TAILNET)):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, port))
                for ip in funnel_ipv4(host, remaining)]
    return []


def connect_public(address, timeout, source_address=None):
    # Dial the screened numeric address directly and keep TLS verification on
    # the original hostname. A second DNS lookup could resolve differently.
    deadline = monotonic() + timeout
    for family, kind, protocol, _, target in public_targets(address, deadline):
        if family not in (socket.AF_INET, socket.AF_INET6) or not is_public_address(target[0]):
            continue
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("public peer connection deadline exceeded")
        connection = socket.socket(family, kind, protocol)
        try:
            connection.settimeout(remaining)
            if source_address is not None:
                connection.bind(source_address)
            connection.connect(target)
            return connection
        except OSError:
            connection.close()
    raise OSError("no reachable public peer address")


class PeerConnection:
    """Bound the caller's wait and interrupt connected sockets on expiry."""

    def __init__(self, url, timeout, *, public_only=False, max_body=MAX_BODY):
        self.lock = Lock()
        self.expired = False
        self.socket = None
        self.max_body = max_body
        endpoint = urlsplit(url)
        base = HTTPSConnection if endpoint.scheme == "https" else HTTPConnection
        transport = self

        class Connection(base):
            def connect(self):
                super().connect()
                with transport.lock:
                    if transport.expired:
                        self.close()
                        raise TimeoutError("peer request deadline exceeded")
                    transport.socket = self.sock
                    if public_only:
                        transport.remote_ip = self.sock.getpeername()[0]

        self.connection = Connection(endpoint.hostname, endpoint.port, timeout=timeout)
        if public_only:
            if endpoint.scheme != "https":
                raise ValueError("automatic peers require HTTPS")
            self.connection._create_connection = connect_public

    def abort(self):
        with self.lock:
            self.expired = True
            if self.socket is not None:
                try:
                    self.socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def fetch(self, url, path, data):
        target = urlsplit(url + path)
        request_path = target.path
        if target.query:
            request_path += "?" + target.query
        try:
            self.connection.request(
                "GET" if data is None else "POST", request_path, body=data,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            with self.connection.getresponse() as response:
                if 300 <= response.status < 400:
                    raise ValueError("peer redirect rejected")
                if not 200 <= response.status < 300:
                    raise HTTPError(url + path, response.status, response.reason, response.headers, None)
                raw = response.read(self.max_body + 1)
            if len(raw) > self.max_body:
                raise ValueError("peer response too large")
            return raw
        except ConnectionError:
            # A forwarded port can still accept TCP when its receiver is down.
            raise
        except HTTPException as exc:
            raise ValueError("invalid peer HTTP response") from exc
        finally:
            self.connection.close()


def lan_address(value):
    from ipaddress import IPv4Address, IPv4Network
    try:addr=IPv4Address(value)
    except (ValueError,TypeError):return False
    return any(addr in IPv4Network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))

def peer_url(value,*,allow_lan=False):
    u=urlsplit(value)
    recognized_path = u.path.rstrip("/") == "/api/v2" or value.rstrip("/") == PUBLIC_BACKUP_URL.rstrip("/")
    if u.scheme not in ("http","https") or not u.hostname or u.username or u.password or u.query or u.fragment or not recognized_path:
        raise ValueError("invalid configured peer")
    if u.scheme=="http" and u.hostname not in ("127.0.0.1","::1","localhost"):
        if not (allow_lan and lan_address(u.hostname)):raise ValueError("non-loopback peer requires HTTPS or explicit research LAN mode")
    return value.rstrip("/")+"/"

class PeerClient:
    def __init__(self,urls,genesis,timeout=5,*,allow_lan=False,public_only=False):
        self.urls=tuple(dict.fromkeys(peer_url(u,allow_lan=allow_lan) for u in urls))
        if not self.urls or len(self.urls)>8: raise ValueError("configure 1 to 8 peers")
        self.genesis=genesis.hex()
        self.timeout=timeout
        self.public_only=public_only
        self.requests = {}
        self.retry_after = {}
        self.request_lock = Lock()
        self.cursors={u:0 for u in self.urls}
        self.resumed=set()
        self.verified_tips={}
        self.policy = None

    def request(self,url,path,body=None):
        data=None if body is None else json.dumps(body,separators=(",",":")).encode("ascii")
        if url not in self.cursors:
            raise ValueError("unconfigured peer")
        with self.request_lock:
            failures, retry_at = self.retry_after.get(url, (0, 0))
            if monotonic() < retry_at:
                raise TimeoutError("peer request cooldown")
            previous = self.requests.get(url)
            if previous is not None and not previous.done():
                raise TimeoutError("previous peer request is still closing")
            timeout = max(self.timeout, 10) if url == PUBLIC_BACKUP_URL else self.timeout
            transport = PeerConnection(url, timeout, public_only=self.public_only)
            result = Future()
            self.requests[url] = result

            def fetch():
                try:
                    result.set_result(transport.fetch(url, path, data))
                except Exception as exc:
                    result.set_exception(exc)

            # System DNS can block beyond the socket timeout. Keep at most one
            # outstanding request per configured peer, including during DNS.
            Thread(target=fetch, daemon=True).start()
        try:
            # Python 3.8 futures raise a different TimeoutError from sockets.
            done, _ = wait((result,), timeout=timeout)
            if not done:
                raise TimeoutError("peer request deadline exceeded")
            raw = result.result()
        except HTTPError:
            # Application responses such as a missing block are not transport failures.
            raise
        except OSError as exc:
            if isinstance(exc, TimeoutError):
                transport.abort()
            with self.request_lock:
                failures = min(failures + 1, 6)
                self.retry_after[url] = (failures, monotonic() + 2 ** (failures - 1))
            raise
        with self.request_lock:
            self.retry_after.pop(url, None)
        obj=json.loads(raw)
        if not isinstance(obj,dict): raise ValueError("invalid peer response")
        return obj

    def _resume(self,journal,url):
        # Only real journals opt into persistence; checkpoints are transport hints.
        from pow_journal import ResearchJournal
        if not isinstance(journal,ResearchJournal) or url in self.resumed:return
        if self.cursors[url]==0:
            saved=journal.load_peer_progress(url)
            if saved is not None:
                seq,ident,raw=saved
                # A restarted/replaced peer can reuse its sequence numbers.
                # Match the saved boundary against independently replayed local bytes.
                rows=self.request(url,"blocks?after="+str(seq-1)).get("blocks")
                if isinstance(rows,list) and 0<len(rows)<=MAX_PAGE:
                    row=rows[0]
                    if (isinstance(row,dict) and type(row.get("seq")) is int and row["seq"]==seq and row.get("id")==ident.hex() and row.get("parent")==ResearchHeader.decode(raw[:120]).parent.hex() and row.get("data")==base64.b64encode(raw).decode("ascii")):
                        self.cursors[url]=seq
                        self.resumed.add(url)
                        return rows[1:]
        self.resumed.add(url)

    def branch_locator(self,journal):
        """Sparse recent-to-old local active IDs, always ending at genesis."""
        chain=journal.chain
        tip=chain._header_entry(chain.tip)
        heights=[]
        height=tip.height
        step=1
        while height>0 and len(heights)<11:
            heights.append(height)
            if len(heights) >= 6:
                # Spend the remaining slots across older history, even when
                # the chain is too long for fixed doubling to reach it.
                height = max(0, height - max(step, (height + 1) // 2))
            else:
                height = max(0, height - step)
            if 3 <= len(heights) < 6:
                step *= 2
        # Include the nearest 60-block boundary without exceeding 12 IDs.
        boundary=tip.height-tip.height%CHECKPOINT_INTERVAL
        if boundary:heights.append(boundary)
        heights=sorted(set(heights),reverse=True)[:11]
        return [chain.ancestor_header(tip.block_id,h).block_id.hex() for h in heights]+[self.genesis]

    def sync_branch(self,journal,url,now):
        """One bounded active suffix page; never changes sequence cursor."""
        from pow_journal import ResearchJournal
        if not isinstance(journal,ResearchJournal):return
        locator=self.branch_locator(journal)
        try:
            response=self.request(url,"branch?"+"&".join("id="+x for x in locator))
        except HTTPError as exc:
            if exc.code==404:return  # Legacy endpoint.
            raise
        if response.get("genesis")!=self.genesis or response.get("common") not in locator:
            raise ValueError("invalid branch locator response")
        parent=bytes.fromhex(response["common"])
        rows=response.get("blocks")
        if not isinstance(rows,list) or len(rows)>MAX_PAGE:raise ValueError("invalid branch page")
        for row in rows:
            data=row["data"]
            if not isinstance(data,str) or len(data)>87600:raise ValueError("branch frame")
            raw=base64.b64decode(data,validate=True)
            if not 120<=len(raw)<=65656:raise ValueError("branch length")
            header=ResearchHeader.decode(raw[:120])
            if header.parent!=parent or header.block_id.hex()!=row["id"]:
                if self.policy:
                    self.policy.invalid(url)
                raise ValueError("branch linkage")
            journal.accept(raw[:120],raw[120:],local_time=now)
            parent=header.block_id
        if "checkpoint" in response and response.get("tip")==parent.hex():
            check_boundary(journal.chain,journal.chain._header_entry(parent),response)

        if response.get("tip") == parent.hex():
            return journal.chain._header_entry(parent)

    def recover_ancestors(self,journal,parent,now,budget):
        """Bounded hash-addressed backfill from configured sources only."""
        from pow_journal import ResearchJournal
        if not isinstance(journal,ResearchJournal):return
        pending=[]
        seen=set()
        while parent not in journal.chain.entries:
            if parent in seen or len(pending)>=8:raise ValueError("ancestor depth limit")
            seen.add(parent)
            found=None
            for url in self.urls:
                if budget[0]<=0:raise ValueError("ancestor request budget")
                budget[0]-=1
                try:
                    row=self.request(url,"block?id="+parent.hex())
                    if row.get("genesis")!=self.genesis or row.get("id")!=parent.hex():raise ValueError("ancestor identity")
                    data=row["data"]
                    if not isinstance(data,str) or len(data)>87600:raise ValueError("ancestor frame")
                    raw=base64.b64decode(data,validate=True)
                    if not 120<=len(raw)<=65656:raise ValueError("ancestor length")
                    header=ResearchHeader.decode(raw[:120])
                    if header.block_id!=parent or sha256(raw[120:]).digest()!=header.payload_hash:raise ValueError("ancestor content")
                    if header.timestamp>now+60:raise ValueError("ancestor future timestamp")
                    found=(header,raw)
                    break
                except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):
                    continue
            if found is None:raise ValueError("missing ancestor")
            header,raw=found
            pending.append(raw)
            parent=header.parent
        for raw in reversed(pending):
            journal.accept(raw[:120],raw[120:],local_time=now)

    def _verified_peer_tip(self, journal, status):
        # Legacy gateways can serve journal pages without a native tip attestation.
        if status.get("branch_locator") is not True and not {"local_tip", "local_height"} <= status.keys():
            return True
        tip, height = status.get("local_tip"), status.get("local_height")
        if not isinstance(tip, str) or len(tip) != 64 or type(height) is not int or height < 0:
            return False
        block_id = bytes.fromhex(tip)
        if len(block_id) != 32:
            return False
        # A valid peer can be behind or on another validated branch.
        entry=journal.chain._header_entry(block_id)
        if entry.height!=height:return False
        check_boundary(journal.chain,entry,status)
        return True

    def prepare_verified_gateway(self, journal, url, status):
        """Optional local bootstrap after checking network identity, before branch lookup."""

    def sync(self,journal,now,max_pages=8,*,only=None):
        """Independent cursors; only advance after validation. Other peers survive failure."""
        reachable=0
        ancestor_budget=[16]
        for url in self.urls if only is None else (only,):
            self.verified_tips.pop(url, None)
            if self.policy and self.policy.blocked(url):
                continue
            try:
                status=self.request(url,"status")
                if status.get("genesis")!=self.genesis or status.get("emission_version")!=4 or status.get("database_ok") is not True:
                    if self.policy and status.get("genesis") != self.genesis:
                        self.policy.invalid(url)
                    raise ValueError("wrong peer network")
                pending=self.prepare_verified_gateway(journal,url,status)
                if status.get("branch_locator") is True:
                    self.sync_branch(journal,url,now)
                pending=pending or self._resume(journal,url)
                advertised=status.get("journal_sequence")
                if type(advertised) is int and 0<=advertised<self.cursors[url]:
                    # A peer whose local archive shrank must not appear caught up.
                    # Sequence is untrusted transport metadata; replay validates every block.
                    self.cursors[url]=0
                    pending=None
                caught_up=False
                for _ in range(max_pages):
                    # Keep short polling budgets (including peer daemon) bounded to eight frames per read.
                    limit=MAX_PAGE if max_pages<=2 else page_limit(status,advertised,self.cursors[url])
                    try:
                        if pending:
                            rows,pending=pending,None
                        else:
                            rows=self.request(url,blocks_route(self.cursors[url],limit)).get("blocks")
                    except HTTPError as error:
                        if limit==MAX_PAGE or error.code!=400:raise
                        # A legacy bridge may reject the new query parameter.
                        status=dict(status,block_page_limit=MAX_PAGE)
                        limit=MAX_PAGE
                        rows=self.request(url,blocks_route(self.cursors[url],limit)).get("blocks")
                    if not isinstance(rows,list) or len(rows)>limit: raise ValueError("invalid peer page")
                    # Cursor is transport metadata, never a statement of chain validity.
                    if not rows:
                        caught_up=not (type(advertised) is int and advertised>self.cursors[url])
                        break
                    for row in rows:
                        seq=row["seq"]
                        if type(seq) is not int or seq!=self.cursors[url]+1: raise ValueError("invalid cursor")
                        data=row["data"]
                        if not isinstance(data,str) or len(data)>87600: raise ValueError("invalid frame")
                        raw=base64.b64decode(data,validate=True)
                        if not 120<=len(raw)<=65656: raise ValueError("invalid frame length")
                        header=ResearchHeader.decode(raw[:120])
                        if header.block_id.hex()!=row["id"] or header.parent.hex()!=row["parent"]:
                            if self.policy:
                                self.policy.invalid(url)
                            raise ValueError("peer identity mismatch")
                        self.recover_ancestors(journal,header.parent,now,ancestor_budget)
                        journal.accept(raw[:120],raw[120:],local_time=now)
                        from pow_journal import ResearchJournal
                        if isinstance(journal,ResearchJournal):journal.save_peer_progress(url,seq,header.block_id)
                        self.cursors[url]=seq
                if caught_up and self._verified_peer_tip(journal, status):
                    if {"local_tip", "local_height"} <= status.keys():
                        self.verified_tips[url] = bytes.fromhex(status["local_tip"])
                        if self.policy:
                            entry = journal.chain._header_entry(self.verified_tips[url])
                            self.policy.validated(url, entry, journal.chain._header_entry(journal.chain.tip))
                    reachable += 1
            except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):
                # Do not skip failed row. Other peers can supply missing ancestors.
                continue
        return reachable

    def publish(self,raw,payload,*,only=None):
        ident=ResearchHeader.decode(raw).block_id.hex()
        body={"genesis":self.genesis,"emission_version":4,"type":"block","data":base64.b64encode(raw+payload).decode("ascii")}
        accepted=0
        urls=self.urls if only is None else (only,)
        if only is not None and only not in self.urls:raise ValueError("unconfigured delivery peer")
        for url in urls:
            try:
                result=self.request(url,"blocks",body)
                if result.get("cached") is True and result.get("id")==ident: accepted+=1
            except (OSError,ValueError,KeyError,TypeError): continue
        return accepted

    def flush_deliveries(self,journal,*,only=None, finalize=True):
        """Bounded per-peer retry; one failed endpoint cannot block another."""
        urls = self.urls if only is None else (only,)
        for url in urls:
            for ident,raw,payload in journal.pending_peer_delivery(url):
                if not self.publish(raw,payload,only=url):break
                journal.acknowledge_peer_delivery(url,ident)
        if finalize:
            journal.finish_peer_deliveries(urls)

    def publish_package(self,package):
        from maxsave.public_mempool import broadcast
        accepted=0
        for url in self.urls:
            try:
                broadcast(lambda path,body:self.request(url,path,body),package,bytes.fromhex(self.genesis))
                accepted+=1
            except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):continue
        return accepted

    def packages(self, *, only=None):
        from maxsave.public_mempool import fetch_packages
        seen=set(); out=[]
        for url in self.urls if only is None else (only,):
            try:
                packages=fetch_packages(lambda path:self.request(url,path),bytes.fromhex(self.genesis))
                for package in packages:
                    ident=package_id(package)
                    if ident not in seen and len(out)<64:
                        seen.add(ident);out.append(package)
            except (OSError,ValueError,KeyError,TypeError,RecursionError): continue
        return out
