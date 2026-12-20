"""Peer exchange with no built-in HTTP roots. Directory hints confer no ledger trust."""
import secrets
import json
from ipaddress import ip_network
from archive_io import read_small
from time import monotonic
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


def load_groups(path):
    """Optional local prefix-to-ASN map. Never query an external lookup service."""
    if path is None:
        return ()
    rows = json.loads(read_small(path, 262144))
    if not isinstance(rows, dict) or len(rows) > 4096:
        raise ValueError("expected at most 4096 local prefix groups")
    groups = []
    for prefix, asn in rows.items():
        net = ip_network(prefix)
        if (net.prefixlen > (16 if net.version == 4 else 32)
                or type(asn) is not int or not 0 < asn < 2**32):
            raise ValueError("expected IPv4 /16 or IPv6 /32 or broader with a positive ASN")
        groups.append((net, asn))
    return sorted(groups, key=lambda pair: pair[0].prefixlen, reverse=True)


def network_group(group, mapping):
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
        self.retry = {}
        self.roots_due = []
        self.limit = limit
        self.mapping = mapping
        self.rng = secrets.SystemRandom()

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
        sources = self.roots_due[:2] + list(previous[:2])
        del self.roots_due[:2]
        # Interleave untrusted lists. Keep a slot for locally remembered peers.
        lists = [list(offers)]
        for source in sources:
            try:
                items = list(self.read_list(source, "peers"))
            except (OSError, ValueError, RecursionError):
                continue
            self.rng.shuffle(items)
            lists.append(items)
        candidates = list(previous) + list(self.cached_hints())[:2]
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
        selected = self.policy.choose(alive, groups, self.limit)
        self.confirmed = {u: alive[u] for u in selected}
        if groups:
            self.save_hints()
