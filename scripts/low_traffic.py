"""Opt-in desktop polling policy. Only verified unchanged tips can skip empty pages."""
import random
from time import monotonic

from online_node import CloudMinerRelay, GENESIS, PUBLIC_BACKUP_URL, coin_at_capacity
from peer_discovery import CommunityDiscovery, DIRECTORIES
from peer_v2 import PeerClient, check_boundary


class CachedDirectories(CommunityDiscovery):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.list_cache = {}

    def read_list(self, url, route):
        if route or url not in DIRECTORIES:
            return super().read_list(url, route)
        now = monotonic()
        due, entries = self.list_cache.get(url, (0, ()))
        if now < due:
            return entries
        try:
            entries = tuple(super().read_list(url, route))
        except (OSError, ValueError, RecursionError):
            # Do not hammer an unavailable directory. Cached hints still need fresh status.
            self.list_cache[url] = now + random.uniform(900, 1200), entries
            return entries
        hours = 24 if url.startswith("https://raw.githubusercontent.com/") else 1
        self.list_cache[url] = now + 3600 * hours * random.uniform(1, 1.1), entries
        return entries


class LowTrafficRelay(CloudMinerRelay):
    def __init__(self, url, *, cache_path=None):
        super().__init__(url, cache_path=cache_path)
        self.discovery = CachedDirectories(GENESIS, cache_path=cache_path)
        self.full_due = 0
        self.checked_tip = None
        self.pending_status = {}
        self.read_backup = False

    def request(self, url, path, body=None):
        # Reuse status once within this same sync, including a failed read.
        if path == "status" and body is None and url in self.pending_status:
            value = self.pending_status.pop(url)
            if isinstance(value, Exception):
                raise value
            return value
        return super().request(url, path, body)

    def unchanged(self, journal):
        for url in (self.url, PUBLIC_BACKUP_URL):
            try:
                status = self.request(url, "status")
            except (OSError, ValueError, TypeError, RecursionError) as error:
                self.pending_status[url] = error
                return False
            self.pending_status[url] = status
            if (not isinstance(status, dict) or status.get("genesis") != self.genesis
                    or status.get("database_ok") is not True or status.get("emission_version") != 4):
                return False
            if url == self.url:
                count = status.get("cached_blocks")
                if status.get("token_required") is not False or coin_at_capacity(status):
                    return False
            else:
                count = status.get("journal_sequence")
                if status.get("branch_locator") is not True or status.get("local_tip") != journal.chain.tip.hex():
                    return False
                entry = journal.chain._header_entry(journal.chain.tip)
                if type(status.get("local_height")) is not int or status["local_height"] != entry.height:
                    return False
                try:
                    check_boundary(journal.chain, entry, status)
                except (ValueError, KeyError, TypeError):
                    return False
            if type(count) is not int or count != self.cursors[url]:
                return False
        return True

    def sync(self, journal, now):
        tick = monotonic()
        try:
            if (tick < self.full_due and self.backup_ready and self.coin_checked
                    and self.checked_tip == journal.chain.tip and not self.coin_full
                    and tick < self.discovery.next_refresh
                    and (not self.community or tick < self.next_probe)
                    and self.unchanged(journal)):
                return True
            self.full_due = 0
            ready = super().sync(journal, now)
            if (ready and self.backup_ready and not self.coin_full and
                    self.verified_tips.get(PUBLIC_BACKUP_URL) == journal.chain.tip):
                self.checked_tip = journal.chain.tip
                self.full_due = tick + 60
            return ready
        finally:
            self.pending_status.clear()

    def packages(self):
        if self.community_url or not self.backup_ready:
            return super().packages()
        if self.coin_full:
            return PeerClient.packages(self, only=PUBLIC_BACKUP_URL)
        url = PUBLIC_BACKUP_URL if self.read_backup else self.url
        self.read_backup = not self.read_backup
        return PeerClient.packages(self, only=url)
