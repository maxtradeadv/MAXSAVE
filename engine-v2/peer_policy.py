"""Local routing preferences. No peer vote or remote work enters fork choice."""
from ipaddress import ip_address, ip_network
from threading import Lock
from time import monotonic


def subnet(address):
    ip = ip_address(address)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip_network((ip, 16 if ip.version == 4 else 32), strict=False)


class Policy:
    def __init__(self):
        self.lock = Lock()
        self.good = {}
        self.last_seen = {}
        self.penalties = {}
        self.groups = {}
        self.concentrated = False
        self.round = 0
        self.next_rotation = 0

    def invalid(self, url):
        with self.lock:
            count, until = self.penalties.get(url, (0, 0))
            now = monotonic()
            if until > now:
                return
            if len(self.penalties) >= 64 and url not in self.penalties:
                del self.penalties[min(self.penalties, key=lambda k: self.penalties[k][1])]
            count = min(9, count + 1)
            self.penalties[url] = count, now + (0 if count == 1 else min(86400, 900 * 2**(count-2)))
            self.good.pop(url, None)
            self.last_seen.pop(url, None)

    def blocked(self, url):
        with self.lock:
            return self.penalties.get(url, (0, 0))[1] > monotonic()

    def validated(self, url, entry, head):
        with self.lock:
            self.penalties.pop(url, None)
            self.last_seen[url] = monotonic()
            self.good[url] = (entry.cumulative_work, entry.block_id, head.height - entry.height)
            if len(self.good) > 32:
                victim = min(self.last_seen, key=self.last_seen.get)
                del self.good[victim], self.last_seen[victim]

    def anchors(self):
        with self.lock:
            return sorted((u for u in self.good if self.good[u][2] <= 2),
                          key=lambda u: self.good[u][0], reverse=True)[:2]

    def choose(self, urls, groups, limit):
        now = monotonic()
        with self.lock:
            for url in list(self.good):
                if now - self.last_seen[url] > 7200:
                    del self.good[url], self.last_seen[url]
            self.groups = {u: groups.get(u, self.groups.get(u)) for u in urls}
            available = [u for u in urls if self.penalties.get(u, (0, 0))[1] <= now]
            stale = {u for u, (_, _, gap) in self.good.items() if gap > 2}
            if now >= self.next_rotation:
                self.round += 1
                self.next_rotation = now + 600
            offset = (self.round-1) % max(1, len(available))
            pool = available[offset:] + available[:offset]
            selected, seen = [], set()
            while pool and len(selected) < limit:
                def rank(u):
                    return (u in stale, self.groups[u] in seen,
                            len(selected) < 2 and u not in self.good,
                            -self.good[u][0] if len(selected) < 2 and u in self.good else 0)
                best = min(pool, key=rank)
                pool.remove(best)
                selected.append(best)
                seen.add(self.groups[best])
            self.concentrated = bool(selected) and len(seen - {None}) < 2
            return selected
