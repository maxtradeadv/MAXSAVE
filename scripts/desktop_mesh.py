"""Configured desktop peers. All ledger changes stay on the miner thread."""
import json
from collections import OrderedDict
from maxsave.public_mempool import package_bytes
from concurrent.futures import ThreadPoolExecutor
from time import time

from peer_v2 import MAX_PAGE, page_limit, blocks_route
from scripts.peer_pipeline import PeerPipeline
from scripts.miner_console import tagged
from scripts.peer_transport import Sessions


class DesktopMesh(PeerPipeline):
    rate = 1048576
    active_first = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sessions = Sessions(self.urls, self.timeout, self.rate)
        for client in (self.status_client, self.package_client, self.sender):
            client.request = self.sessions.request
        self.delivery_pool = ThreadPoolExecutor(max_workers=min(3, len(self.urls)))
        self.events = OrderedDict()
        self.posting = None
        self.revisions = {}
        self.loaded = None
        self.cached = []
        self.next_refresh = self.next_beat = 0
        self.interval = 5
        self.last_tip = None
        self.last_forwarded = None
        self.next_rescue = 0
        self.rescue = None
        self.changed = self.clock()
        self.wall = time()
        self.spacing = 120
        self.stalled = self.skew = False
        self.health = None
        self.next_recovery = 0
        self.initial_alignment = True
        self._branch_status = {}
        self._aligned = {}
        self._page_end = {}
        self.backfilling = set()

    def prepare_verified_gateway(self, journal, url, status):
        from scripts.mesh_release import bootstrap, match_boundary
        def request(route):
            return self.request(url, route)

        advance = self.active_first and self.initial_alignment
        installed = bootstrap(journal, request, status, advance=advance)
        if self.active_first and getattr(journal, "checkpoint", None) is not None:
            self._branch_status[url] = status
        if installed:
            tagged("[net] checkpoint rilis lokal · pemeriksaan jurnal peer", flush=True)

        # A new endpoint must prove its own release boundary even when the
        # local journal was restored. Prefer an existing per-URL resume record.
        if (url not in self.resumed and not self.cursors[url]
                and status.get("branch_locator") is True
                and getattr(journal, "checkpoint", None) is not None
                and journal.load_peer_progress(url) is None):
            boundary = match_boundary(journal, request, status, check_branch=not installed)
            if boundary:
                count, ident = boundary
                journal.save_peer_progress(url, count, ident)
                self.cursors[url] = count

    def sync_branch(self, journal, url, now):
        # Each page goes through PeerClient's linkage, proof and ledger checks.
        status = self._branch_status.get(url)
        pages = 8 if status and self.initial_alignment else 1
        for _ in range(pages):
            before = journal.chain.tip
            entry = super().sync_branch(journal, url, now)
            if entry is not None:
                if (status and entry.block_id == journal.chain.tip
                        and entry.block_id.hex() == status.get("local_tip")
                        and self._verified_peer_tip(journal, status)):
                    self._aligned[url] = entry.block_id
                return entry
            if journal.chain.tip == before:
                break

    def _resume(self, journal, url):
        pending = super()._resume(journal, url)
        if url in self._aligned:
            # Only grant early readiness after ALL eight ordinary pages have
            # advanced through validation. A resume page may be partly consumed.
            status = self._branch_status[url]
            count = status.get("journal_sequence")
            start = self.cursors[url]
            limit = page_limit(status, count, start)
            end = start + (len(pending) if pending else limit) + 7 * limit
            if type(count) is int and end < count:
                self._page_end[url] = end
        return pending

    def _backfill_ready(self, journal):
        added = 0
        for url, end in self._page_end.items():
            if (url not in self.verified_tips and self.cursors[url] == end
                    and self._aligned[url] == journal.chain.tip):
                self.verified_tips[url] = journal.chain.tip
                if url not in self.backfilling:
                    tagged("[net] tip tervalidasi · pemeriksaan jurnal peer berlanjut", flush=True)
                self.backfilling.add(url)
                added += 1
        return added

    def close(self):
        self.sessions.close()
        super().close()
        self.delivery_pool.shutdown(wait=True)

    def request(self, url, path, body=None):
        if body is None:
            item = self.reads.pop((url, path), None)
            if item and self.clock()-item[0] <= 3:
                response = item[1].result()
                self.observe(url, path, response)
                return response
        response = self.sessions.request(url, path, body)
        self.observe(url, path, response)
        return response

    def observe(self, url, path, response):
        if path == "status":
            value = response.get("pool_revision")
            self.revisions[url] = value if isinstance(value, str) and len(value) == 32 else None

    def same_inventory(self, journal):
        if not super().same_inventory(journal):
            return False
        for url in self.urls:
            self.observe(url, "status", self.reads[url, "status"][1].result())
        return True

    def inventory(self):
        return tuple(self.revisions.get(u) for u in self.urls)

    def packages(self, *args, **kwargs):
        revision = self.inventory()
        if not args and not kwargs and all(revision) and self.loaded == revision and self.clock() < self.next_refresh:
            self.discard("mempool?after=0")
            return [json.loads(raw) for raw in self.cached]
        result = super().packages(*args, **kwargs)
        if not args and not kwargs:
            self.cached, self.loaded = [package_bytes(p) for p in result], revision
            self.next_refresh = self.clock()+60
            if all(revision):
                self.next_packages = self.next_refresh-1
        return result

    def offer_package(self, ident, package):
        if ident not in self.events:
            raw = package_bytes(package)
            if len(self.events) >= 64:
                self.events.popitem(last=False)
            self.events[ident] = raw
        self.pump()

    def pump(self):
        if self.sends or self.posting and not self.posting.done():
            return
        for ident, package in self.events.items():
            if package is not None:
                self.events[ident] = None
                self.posting = self.pool.submit(self.sender.publish_package, json.loads(package))
                return

    def prefetch(self):
        self.pump()
        super().prefetch()
        # Only stage bytes, never advance a cursor from an advertised sequence.
        pages = sum(route.startswith("blocks?") for _, route in self.reads)
        for url in self.urls:
            item = self.reads.get((url, "status"))
            if not item or not item[1].done() or pages >= 2 or self.clock()-item[0] > 3:
                continue
            try:
                status = item[1].result()
            except (OSError, ValueError):
                continue
            count, cursor = status.get("journal_sequence"), self.cursors[url]
            if (type(count) is not int or count <= cursor or status.get("genesis") != self.genesis
                    or status.get("database_ok") is not True or status.get("emission_version") != 4):
                continue
            path = blocks_route(cursor, page_limit(status, count, cursor))
            if (url, path) not in self.reads:
                self.reads[url, path] = self.clock(), self.pool.submit(self.sessions.request, url, path)
                pages += 1

    def flush_deliveries(self, journal, *, only=None, finalize=True):
        super().flush_deliveries(journal, only=only, finalize=finalize)
        # A discovered peer may relay a public block after root failure, but its
        # receipt can never retire the configured destinations' durable queue.
        if (not self.directory or only or not finalize or self.clock() < self.next_rescue
                or self.rescue and not self.rescue.done() or self.verified_tips):
            return
        extra = self.directory.peer_client
        if not extra or not extra.public_only:
            return
        for url in extra.urls:
            if (url not in extra.verified_tips or self.directory.policy.blocked(url)
                    or url not in self.directory.known()):
                continue
            parent = extra.verified_tips[url]
            from pow_header_candidate import ResearchHeader
            for _, raw, payload in journal.pending_delivery(limit=8):
                if ResearchHeader.decode(raw).parent == parent:
                    self.next_rescue = self.clock()+30
                    self.rescue = self.delivery_pool.submit(extra.publish, raw, payload, only=url)
                    return

    def offer_tip(self, journal):
        # Best-effort propagation for received tips. Do not extend the durable
        # miner outbox with foreign blocks or acknowledge its entries.
        if self.sends or getattr(self, "forward", None) and not self.forward.done():
            return
        row = journal.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",
                                 (journal.chain.tip,)).fetchone()
        if row and self.last_forwarded != journal.chain.tip:
            self.last_forwarded = journal.chain.tip
            targets = tuple(u for u in self.urls if self.verified_tips.get(u) != journal.chain.tip)
            if targets:
                self.forward = self.delivery_pool.submit(self.send_tip, targets, row)

    def send_tip(self, targets, row):
        for url in targets:
            self.sender.publish(*row, only=url)

    def sync(self, journal, now, *args, **kwargs):
        tick = self.clock()
        before = journal.chain.tip
        drift = abs((now-self.wall)-(tick-self.changed))
        if (drift > 30) != self.skew:
            self.skew = drift > 30
            tagged("[net] periksa jam sistem" if self.skew else "[net] jam kembali stabil", flush=True)
        if (not args and not kwargs and self.online and not self.skew and tick-self.changed < 4*self.spacing and
                tick < self.next_beat and self.last_tip == before and tick < self.full_due):
            return self.last_ready
        self.revisions.clear()
        try:
            # Legacy listeners return eight frames per page. Avoid the outer
            # five-second outage sleep while a single initial peer is advancing
            # by full batches. Keep explicit limits and multi-peer fairness.
            burst = self.initial_alignment and len(self.urls) == 1 and not args and not kwargs
            url = self.urls[0]
            for _ in range(8):
                prior = self.cursors[url]
                self._branch_status.clear()
                self._aligned.clear()
                self._page_end.clear()
                ready = super().sync(journal, now, *args, **kwargs)
                self.backfilling.difference_update(self.verified_tips)
                if self._page_end and not args and not kwargs and not self.skew:
                    ready += self._backfill_ready(journal)
                    self.online = bool(ready)
                if (not burst or ready or self.cursors[url] - prior != 8 * MAX_PAGE
                        or self.clock() - tick >= 4 or self.skew):
                    break
            if ready and not args and not kwargs:
                self.initial_alignment = False
        finally:
            for _, route in list(self.reads):
                if route.startswith("blocks?"):
                    self.discard(route)
        if args or kwargs:
            self.next_beat = 0
            return ready
        tip = journal.chain.tip
        if tip != self.last_tip:
            if self.last_tip is not None:
                self.spacing = min(600, max(30, .75*self.spacing+.25*(tick-self.changed)))
            self.last_tip, self.changed, self.wall = tip, tick, now
            self.loaded = None
        stalled = tick-self.changed >= 4*self.spacing
        if stalled and not self.stalled:
            tagged("[net] tip stagnan · memeriksa jalur alternatif", flush=True)
            self.next_compare = 0
        self.stalled = stalled
        from scripts.mesh_health import condition
        from scripts.independent_directory import address_group
        with self.sessions.lock:
            addresses = dict(self.sessions.observed)
        groups = {u: address_group(ip, getattr(self, "mapping", ())) for u, ip in addresses.items()}
        state = condition(journal.chain, self.verified_tips, groups, stalled)
        if getattr(self, "metrics", None) is not None:
            self.metrics.observe(self.clock(), state, journal.chain.tip, self.verified_tips, groups)
        if self.health != state:
            tagged("[net] jalur peer utama · "+state, flush=True)
            self.health = state
        if state in ("isolated", "fork", "stalled") and tick >= self.next_recovery:
            self.next_recovery = tick+30
            self.next_compare = self.full_due = 0
            if self.directory:
                self.directory.next_refresh = 0
        stable = (ready == len(self.urls) and not self.skew and not stalled and
                  all(self.verified_tips.get(u) == tip for u in self.urls))
        self.interval = min(15, self.interval+5) if stable and tip == before else 5
        self.last_ready = ready
        self.next_beat = min(self.full_due, self.clock()+self.interval)
        self.next_status = max(self.clock(), self.next_beat-1)
        if self.directory and (stalled or not stable):
            self.next_compare = min(self.next_compare, self.clock()+30)
        if tip != before and len(self.urls) > 1:
            self.offer_tip(journal)
        return ready


def adaptive_audit(original):
    """Adjust background cost at audit batch boundaries. Never skip proofs."""
    import os
    def run(*args, **kwargs):
        try:
            pressure = os.getloadavg()[0]/max(1, os.cpu_count() or 1)
        except (AttributeError, OSError):
            try:
                import psutil
                pressure = psutil.cpu_percent(interval=.1)/100
            except (ImportError, OSError):
                pressure = 0
        kwargs["throttle"] = max(kwargs.get("throttle", 0), 29 if pressure >= .95 else 14 if pressure >= .75 else 9)
        return original(*args, **kwargs)
    return run
