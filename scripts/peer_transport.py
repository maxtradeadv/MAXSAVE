"""Bounded HTTP/1.1 sessions for configured desktop peers only."""
from concurrent.futures import Future, wait
from http.client import HTTPException
import json
import socket
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit

from peer_v2 import PeerConnection, MAX_BODY, lan_address
from scripts.mesh_lan import HOST


def connect_lan(address, timeout, source_address=None):
    """Resolve a local service name once and dial only the selected private IP."""
    for _, _, _, _, target in socket.getaddrinfo(*address, socket.AF_INET, socket.SOCK_STREAM):
        if lan_address(target[0]):
            return socket.create_connection(target, timeout, source_address)
    raise OSError("no private LAN address for maxsave.local")


class Budget:
    """Aggregate payload allowance. Reject work instead of blocking the miner."""
    def __init__(self, rate, clock=monotonic):
        if type(rate) is not int or not 16384 <= rate <= 64*1024**2:
            raise ValueError("peer payload rate outside range")
        self.rate, self.clock = rate, clock
        self.capacity = max(MAX_BODY+131072, rate)
        self.left, self.last = self.capacity, clock()
        self.lock = Lock()

    def charge(self, size):
        with self.lock:
            now = self.clock()
            self.left = min(self.capacity, self.left+max(0, now-self.last)*self.rate)
            self.last = now
            if size > self.left:
                raise TimeoutError("peer payload budget exhausted")
            self.left -= size


class Sessions:
    """Coalesce identical in-flight GETs. Never replay a POST on a stale socket."""
    def __init__(self, urls, timeout, rate):
        self.urls, self.timeout = frozenset(urls), timeout
        self.budget = Budget(rate)
        self.slots = BoundedSemaphore(8)
        self.lock = Lock()
        self.pending, self.idle, self.failures = {}, {}, {}
        self.closed = False
        self.observed = {}

    def close(self):
        with self.lock:
            self.closed = True
            for conn, _ in self.idle.values():
                conn.connection.close()
            self.idle.clear()
            for _, _, conn in self.pending.values():
                conn.abort()

    def request(self, url, path, body=None):
        if url not in self.urls:
            raise ValueError("unconfigured peer")
        data = None if body is None else json.dumps(body, separators=(",", ":")).encode("ascii")
        route = path.partition("?")[0]
        if data is not None:
            lane = url, "transaction" if route == "mempool" else "write"
        else:
            lane = url, route if route in ("blocks", "mempool") else "read"
        now = monotonic()
        with self.lock:
            if self.closed or self.failures.get(lane, (0, 0))[1] > now:
                raise TimeoutError("peer lane unavailable")
            item = self.pending.get(lane)
            if item:
                other, result, conn = item
                if data is not None or other != path:
                    raise TimeoutError("peer lane busy")
            else:
                conn, until = self.idle.pop(lane, (None, 0))
                if conn and until <= now:
                    conn.connection.close()
                    conn = None
                conn = conn or PeerConnection(url, self.timeout)
                if HOST.fullmatch(urlsplit(url).hostname.rstrip(".")):
                    conn.connection._create_connection = connect_lan
                if (lane[1] != "write" and len(self.pending) >= 7) or not self.slots.acquire(False):
                    conn.connection.close()
                    raise TimeoutError("outbound peer limit")
                result = Future()
                self.pending[lane] = path, result, conn
                try:
                    Thread(target=self.fetch, args=(lane, path, data, result, conn), daemon=True).start()
                except RuntimeError as exc:
                    self.pending.pop(lane)
                    self.slots.release()
                    conn.connection.close()
                    raise OSError("peer worker unavailable") from exc
        if not wait([result], timeout=self.timeout).done:
            with self.lock:
                if self.pending.get(lane, (None, None))[1] is result:
                    conn.abort()
            raise TimeoutError("peer request deadline")
        return result.result()

    def fetch(self, lane, path, data, result, conn):
        url = lane[0]
        http = conn.connection
        error = None
        address = None
        try:
            self.budget.charge(len(data or b""))
            target = urlsplit(url+path)
            http.request("GET" if data is None else "POST",
                         target.path+("?" + target.query if target.query else ""),
                         body=data, headers={"Content-Type":"application/json", "Accept":"application/json"})
            # Bind a successful status observation to the socket, never reply fields.
            address = http.sock.getpeername()[0] if path == "status" and http.sock is not None else None
            with http.getresponse() as response:
                if 300 <= response.status < 400:
                    raise ValueError("peer redirect rejected")
                if not 200 <= response.status < 300:
                    raise HTTPError(url+path, response.status, response.reason, response.headers, None)
                remaining = response.length
                if remaining is not None and not 0 <= remaining <= MAX_BODY:
                    raise ValueError("invalid peer body size")
                if remaining is not None:
                    self.budget.charge(remaining)
                raw = bytearray()
                while len(raw) <= MAX_BODY:
                    chunk = response.read(min(16384, MAX_BODY+1-len(raw)))
                    if not chunk:
                        break
                    if remaining is None:
                        self.budget.charge(len(chunk))
                    raw.extend(chunk)
                if len(raw) > MAX_BODY or remaining is not None and len(raw) != remaining:
                    raise ValueError("invalid peer body size")
                obj = json.loads(raw)
                if not isinstance(obj, dict):
                    raise ValueError("invalid peer response")
        except Exception as exc:
            error = ValueError("invalid peer frame") if isinstance(exc, (HTTPException, RecursionError)) else exc
        finally:
            with self.lock:
                if error is None and path == "status" and address:
                    self.observed.pop(url, None)
                    if len(self.observed) >= 64:
                        self.observed.pop(next(iter(self.observed)))
                    self.observed[url] = address
                if error is None and not self.closed and not conn.expired and http.sock is not None:
                    if len(self.idle) >= 8:
                        oldest = min(self.idle, key=lambda k: self.idle[k][1])
                        self.idle.pop(oldest)[0].connection.close()
                    self.idle[lane] = conn, monotonic()+20
                else:
                    http.close()
                if isinstance(error, OSError) and not isinstance(error, HTTPError):
                    failures = min(6, self.failures.get(lane, (0, 0))[0]+1)
                    self.failures[lane] = failures, monotonic()+2**(failures-1)
                else:
                    self.failures.pop(lane, None)
                self.pending.pop(lane)
                self.slots.release()
                if error is None:
                    result.set_result(obj)
                else:
                    result.set_exception(error)
