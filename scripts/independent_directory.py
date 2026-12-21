"""Peer exchange with no built-in HTTP roots. Directory hints confer no ledger trust."""
import secrets
import json
from ipaddress import ip_network
from archive_io import atomic, read_small
from time import monotonic, time
from urllib.parse import urlsplit

from peer_discovery import (CommunityDiscovery, ENTRY_TTL, MAX_ADVERTISEMENTS,
                            public_json, public_peer_url)
from peer_v2 import PUBLIC_BACKUP_URL


def independent_address(value):
    url = public_peer_url(value)
    host = urlsplit(url).hostname
    if url == PUBLIC_BACKUP_URL or host.endswith((".maxsave.workers.dev", ".githubusercontent.com")) or host == "github.com":
        raise ValueError("official service is not an independent discovery endpoint")
    return url


def load_groups(path, *, precise=False):
    """Optional local prefix-to-ASN map. Never query an external lookup service."""
    if path is None:
        return ()
    rows = json.loads(read_small(path, 262144))
    if not isinstance(rows, dict) or len(rows) > 4096:
        raise ValueError("expected at most 4096 local prefix groups")
    groups = []
    for prefix, asn in rows.items():
        net = ip_network(prefix)
        if ((not precise and net.prefixlen > (16 if net.version == 4 else 32))
                or type(asn) is not int or not 0 < asn < 2**32):
            raise ValueError("invalid network prefix or ASN")
        groups.append((net, asn))
    return sorted(groups, key=lambda pair: pair[0].prefixlen, reverse=True)


def address_group(address, mapping):
    """Use the IP observed on the screened TLS connection, never an advertised ASN."""
    from ipaddress import ip_address
    from peer_policy import subnet
    ip = ip_address(address)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    for prefix, asn in mapping:
        if ip in prefix:
            return asn
    return subnet(ip)


def network_group(group, mapping):
    if type(group) is int:
        return group
    if group is not None:
        for prefix, asn in mapping:
            if prefix.version == group.version and group.subnet_of(prefix):
                return asn
    return group


class IndependentDirectory(CommunityDiscovery):
    """Keep configured roots separate from two optional outbound discovery slots."""
    def __init__(self, genesis, cache_path, limit, mapping=(), own_url=None):
        if own_url:
            own_url = independent_address(own_url)
        super().__init__(genesis, own_url=own_url, cache_path=cache_path)
        self.next_announcement = 0
        self.penalty_path = cache_path.with_suffix(".penalties.json") if cache_path else None
        self.saved = {}
        self.restore_penalties()
        self.tried = self.restore_tried()
        self.retry = {}
        self.roots_due = []
        self.limit = limit
        self.mapping = mapping
        self.rng = secrets.SystemRandom()

    def restore_tried(self):
        # Persist addresses only. Every restart requires fresh local validation.
        if self.cache_path is None:
            return {}
        try:
            record = json.loads(read_small(self.cache_path.with_suffix(".tried.json")))
            if not isinstance(record, dict) or record.get("genesis") != self.network:
                return {}
            rows = record.get("tried")
            if not isinstance(rows, dict) or len(rows) > 8:
                return {}
            return {independent_address(u): stamp for u, stamp in rows.items()
                    if type(stamp) is int and 0 <= time()-stamp < 7*86400}
        except (OSError, ValueError, RecursionError):
            return {}

    def remember(self):
        now = int(time())
        with self.policy.lock:
            recent = [u for u, (_, _, gap) in self.policy.good.items()
                      if gap <= 2 and monotonic()-self.policy.last_seen[u] < 600]
        rows = {u: t for u, t in self.tried.items()
                if 0 <= now-t < 7*86400 and not self.policy.blocked(u)}
        for u in recent:
            if u not in rows or now-rows[u] >= 3600:
                rows[u] = now
        rows = dict(sorted(rows.items(), key=lambda item: -item[1])[:8])
        if self.cache_path and rows != self.tried:
            try:
                atomic(self.cache_path.with_suffix(".tried.json"),
                       json.dumps(dict(genesis=self.network, tried=rows)).encode())
            except OSError:
                return
        self.tried = rows

    def restore_penalties(self):
        """Restore only active exclusions. Never add an address or trust a tip."""
        if self.penalty_path is None:
            return
        try:
            record = json.loads(read_small(self.penalty_path, 65536))
            if not isinstance(record, dict) or record.get("genesis") != self.network:
                return
            rows = record.get("rows")
            wall, now = time(), monotonic()
            saved = record.get("saved")
            if (type(saved) is not int or not 0 <= wall-saved < 86400
                    or not isinstance(rows, list) or len(rows) > 64):
                return
            active = {}
            for row in rows:
                if not isinstance(row, list) or len(row) != 3:
                    return
                url, count, end = row
                if (not isinstance(url, str) or independent_address(url) != url
                        or type(count) is not int or not 2 <= count <= 9
                        or type(end) is not int or not 0 < end-saved <= min(86400, 900*2**(count-2))):
                    return
                if end > wall:
                    active[url] = count, now+(end-wall)
            self.policy.penalties.update(active)
            self.saved = active
        except (OSError, ValueError, RecursionError):
            return

    def save_penalties(self):
        # Only the discovery worker writes, once per changed refresh at most.
        if self.penalty_path is None:
            return
        now, wall = monotonic(), int(time())
        with self.policy.lock:
            active = {u: (n, end) for u, (n, end) in self.policy.penalties.items()
                      if n >= 2 and end-now >= 1}
        if active == self.saved:
            return
        rows = [[u, n, wall+min(int(end-now), 900*2**(n-2), 86400)]
                for u, (n, end) in active.items()]
        data = json.dumps(dict(genesis=self.network, saved=wall, rows=rows)).encode()
        try:
            if len(data) <= 65536:
                atomic(self.penalty_path, data)
                self.saved = active
        except OSError:
            pass

    def defer(self, url):
        # Transient unavailability is not evidence of invalid blocks.
        count = min(4, self.retry.pop(url, (0, 0))[0]+1)
        if len(self.retry) >= 64:
            del self.retry[min(self.retry, key=lambda u: self.retry[u][1])]
        self.retry[url] = count, monotonic()+self.rng.uniform(90, 110)*2**(count-1)

    def accept_offer(self, url):
        return super().accept_offer(independent_address(url))

    def refresh(self, roots, offers, announce=False):
        public = []
        for root in roots:
            try:
                source = independent_address(root)
                if source != self.own_url:
                    public.append(source)
            except ValueError:
                continue
        configured = set(public)
        if self.own_url and monotonic() >= self.next_announcement:
            self.next_announcement = monotonic()+self.rng.uniform(540, 660)
            for root in public[:2]:
                try:
                    public_json(root, "peers", {"genesis": self.network, "url": self.own_url})
                except (OSError, ValueError, RecursionError):
                    pass
        previous = self.known()
        # Sample without replacement so an offline pair cannot starve another seed.
        self.roots_due = [u for u in self.roots_due if u in configured]
        if not self.roots_due:
            self.roots_due = list(dict.fromkeys(public))
            self.rng.shuffle(self.roots_due)
        sources = self.roots_due[:2] + [u for u in previous[:2] if not self.policy.blocked(u)]
        del self.roots_due[:2]
        # Interleave untrusted lists. Keep a slot for locally remembered peers.
        lists = []
        for source in sources:
            try:
                items = list(self.read_list(source, "peers"))
            except (OSError, ValueError, RecursionError):
                continue
            self.rng.shuffle(items)
            lists.append(items)
        lists.append(list(offers))
        self.remember()
        tried = [u for u in self.tried if u not in previous and u not in configured]
        self.rng.shuffle(tried)
        candidates = list(previous) + tried[:2] + list(self.cached_hints())[:1]
        candidates.extend(items[i] for i in range(MAX_ADVERTISEMENTS)
                          for items in lists if i < len(items))
        checked = configured
        groups = {}
        alive = {}
        budget = MAX_ADVERTISEMENTS
        for hint in candidates:
            try:
                url = independent_address(hint)
                if url == self.own_url or url in checked or self.policy.blocked(url):
                    continue
                if self.retry.get(url, (0, 0))[1] > monotonic():
                    continue
                if not budget:
                    break
                checked.add(url)
                budget -= 1
            except (ValueError, OSError, RecursionError):
                continue
            try:
                reply = public_json(url, "status")
                if not isinstance(reply, dict):
                    raise ValueError("invalid status")
            except (ValueError, OSError, RecursionError):
                self.defer(url)
                continue
            if reply.get("genesis") != self.network:
                self.policy.invalid(url)
                self.defer(url)
                continue
            if (reply.get("database_ok") is True and reply.get("branch_locator") is True
                    and reply.get("emission_version") == 4 and type(reply.get("local_height")) is int
                    and reply["local_height"] > 0):
                groups[url] = network_group(getattr(reply, "group", None), self.mapping)
                alive[url] = monotonic()+ENTRY_TTL
                self.retry.pop(url, None)
            else:
                self.defer(url)
        order = list(alive)
        self.rng.shuffle(order)
        from scripts.mesh_health import select_routes
        selected = select_routes(self.policy, order, groups, self.limit, self.rng)
        self.confirmed = {u: alive[u] for u in selected}
        self.save_penalties()
        if groups:
            self.save_hints()
