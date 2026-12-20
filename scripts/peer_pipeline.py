"""Optional desktop network overlap. Only the caller accesses the chain or SQLite."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from time import monotonic
from unittest.mock import patch

from online_node import GENESIS, PUBLIC_BACKUP_URL
from peer_v2 import PeerClient
from pow_header_candidate import ResearchHeader
from scripts.low_traffic import LowTrafficRelay


def deliver(client, url, rows):
    confirmed = []
    for ident, raw, payload in rows:
        if ResearchHeader.decode(raw).block_id != ident:
            break
        if not client.publish(raw, payload, only=url):
            break
        confirmed.append(ident)
    return confirmed


class Pipeline:
    """One status, mempool page and ordered outbox batch per configured endpoint."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reads = {}
        self.sends = {}
        self.next_status = self.next_packages = float("inf")
        self.online = False
        self.status_client, self.package_client, self.sender = (
            PeerClient(self.urls, GENESIS, timeout=self.timeout, public_only=self.public_only)
            for _ in range(3))
        self.pool = ThreadPoolExecutor(max_workers=min(8, 3*len(self.urls)))
        self.clock = monotonic

    def close(self):
        for _, future in self.reads.values():
            future.cancel()
        self.pool.shutdown(wait=True)

    def routes(self, packages):
        if not isinstance(self, LowTrafficRelay):
            return self.urls
        if self.community_url:
            return ()
        if packages:
            if self.coin_full and self.backup_ready:
                return (PUBLIC_BACKUP_URL,)
            return (PUBLIC_BACKUP_URL if self.backup_ready and self.read_backup else self.url,)
        return self.urls if self.backup_active else (self.url,)

    def prefetch(self):
        if not self.online:
            return
        now = self.clock()
        for packages, attr, route, transport in (
                (False, "next_status", "status", self.status_client),
                (True, "next_packages", "mempool?after=0", self.package_client)):
            if now < getattr(self, attr):
                continue
            setattr(self, attr, float("inf"))
            for url in self.routes(packages):
                key = url, route
                if key not in self.reads:
                    self.reads[key] = now, self.pool.submit(transport.request, url, route)

    def request(self, url, path, body=None):
        if body is None:
            item = self.reads.pop((url, path), None)
            if item:
                started, future = item
                response = future.result()
                if self.clock()-started <= 3:
                    return response
        return super().request(url, path, body)

    def discard(self, path):
        for key in list(self.reads):
            if key[1] == path:
                self.reads.pop(key)[1].cancel()

    def sync(self, journal, now, *args, **kwargs):
        try:
            result = super().sync(journal, now, *args, **kwargs)
            self.online = bool(result)
            if not self.online:
                self.discard("mempool?after=0")
            return result
        finally:
            self.next_status = self.clock()+4
            self.discard("status")

    def packages(self, *args, **kwargs):
        self.next_packages = self.clock()+9
        try:
            return super().packages(*args, **kwargs)
        finally:
            self.discard("mempool?after=0")

    def flush_deliveries(self, journal, *, only=None, finalize=True):
        # Completed exact-ID receipts are committed on the journal owner thread.
        # On interruption the durable outbox retries any uncommitted receipt.
        for url, future in list(self.sends.items()):
            if future.done():
                del self.sends[url]
                for ident in future.result():
                    journal.acknowledge_peer_delivery(url, ident)
        urls = self.urls if only is None else (only,)
        if isinstance(self, LowTrafficRelay):
            if self.community_url:
                if self.sends:
                    return
                return super().flush_deliveries(journal)
            if self.coin_full and self.backup_ready:
                urls = (PUBLIC_BACKUP_URL,)
            elif not self.backup_ready and journal.load_peer_progress(PUBLIC_BACKUP_URL) is None:
                urls = (self.url,)
        for url in urls:
            if url not in self.sends:
                rows = tuple(journal.pending_peer_delivery(url, limit=8))
                if rows:
                    self.sends[url] = getattr(self, "delivery_pool", self.pool).submit(deliver, self.sender, url, rows)
        if finalize:
            journal.finish_peer_deliveries(urls)
        if isinstance(self, LowTrafficRelay) and journal.pending_peer_delivery(self.url, limit=1):
            self.backup_active = True


class CloudPipeline(Pipeline, LowTrafficRelay):
    pass


class PeerPipeline(Pipeline, PeerClient):
    directory = None
    next_compare = 0
    index = 0
    full_due = 0

    def same_inventory(self, journal):
        if self.clock() >= self.full_due:
            return False
        for url in self.urls:
            item = self.reads.get((url, "status"))
            if not item or not item[1].done() or self.clock()-item[0] > 3:
                return False
            if self.verified_tips.get(url) != journal.chain.tip:
                return False
            try:
                status = item[1].result()
                seq = status.get("journal_sequence")
                if (status.get("genesis") != self.genesis or status.get("database_ok") is not True
                        or status.get("emission_version") != 4 or status.get("branch_locator") is not True
                        or status.get("local_tip") != journal.chain.tip.hex()
                        or type(seq) is not int or seq != self.cursors[url]
                        or not self._verified_peer_tip(journal, status)):
                    return False
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                return False
        return True

    def sync(self, journal, now, *args, **kwargs):
        extra = self.directory.poll(self.urls) if self.directory else None
        if not args and not kwargs and self.same_inventory(journal):
            ready = len(self.urls)
            self.discard("status")
            self.next_status = self.clock()+4
        else:
            ready = super().sync(journal, now, *args, **kwargs)
            self.full_due = self.clock()+60 if ready == len(self.urls) else 0
        if extra and (not ready or self.clock() >= self.next_compare):
            self.next_compare = self.clock() + (60 if self.directory.policy.concentrated else 300)
            url = extra.urls[self.index % len(extra.urls)]
            self.index += 1
            ready += extra.sync(journal, now, max_pages=2, only=url)
        return ready


@contextmanager
def install(node, independent, *, gossip=False, mapping=(), own_url=None, rate=1048576):
    owner = []
    from scripts.desktop_mesh import DesktopMesh
    base = DesktopMesh if independent else CloudPipeline

    class Active(base):
        def __init__(self, *args, **kwargs):
            self.rate = rate
            self.mapping = mapping
            super().__init__(*args, **kwargs)
            owner.append(self)
            if gossip:
                from pathlib import Path
                from scripts.independent_directory import IndependentDirectory
                if len(self.urls) >= 8:
                    raise ValueError("Reserve at least one discovery slot")
                path = Path.home()/".maxsave-online"/"independent-peer-hints.json"
                self.directory = IndependentDirectory(GENESIS, path, min(2, 8-len(self.urls)), mapping, own_url)

    original = node.MiningScheduler.run_slice

    def run_slice(miner, limit):
        if owner:
            owner[0].prefetch()
        return original(miner, limit)

    try:
        with patch.object(node, "PeerClient" if independent else "CloudMinerRelay", Active), \
                patch.object(node.MiningScheduler, "run_slice", run_slice):
            if independent:
                import peer_service
                import history_audit
                from scripts.peer_listener import Listener
                from scripts.desktop_mesh import adaptive_audit
                auditor = history_audit.audit
                def serve(*args, **kwargs):
                    return Listener(*args, pipeline=owner[0], discovery=owner[0].directory, **kwargs)
                with ExitStack() as hooks:
                    hooks.enter_context(patch.object(peer_service, "PeerService", serve))
                    hooks.enter_context(patch.object(history_audit, "audit", adaptive_audit(auditor)))
                    if gossip:
                        import peer_discovery
                        import peer_v2
                        from scripts.independent_directory import address_group

                        class Metered(peer_v2.PeerConnection):
                            def fetch(self, url, path, data):
                                budget = owner[0].sessions.budget
                                budget.charge(len(data or b""))
                                raw = super().fetch(url, path, data)
                                budget.charge(len(raw))
                                return raw

                        hooks.enter_context(patch.object(peer_discovery, "PeerConnection", Metered))
                        hooks.enter_context(patch.object(peer_v2, "PeerConnection", Metered))
                        hooks.enter_context(patch.object(peer_discovery, "subnet",
                                                         lambda ip: address_group(ip, mapping)))
                    yield Active
            else:
                yield Active
    finally:
        for client in owner:
            client.close()
