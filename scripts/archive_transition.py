"""One-time archive-only upgrade from #229. Never accept old MACs in normal reads."""
from hashlib import sha256
from pathlib import Path
import zlib

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "engine-v2/archive_node.py": (
        "2d2d58e81ef230eb82b29f9d8dd32fcd7f4a8195ec1af4187d1d0d8fbbf3b146",
        '646f11fd57b87fc67ae5c6265eafad8255bbf7b6e7bc470cd4bee428b0387ae3'),
    "engine-v2/peer_policy.py": (
        "ba9eef1fefe8ee207ee1cea72739942100d30cba6a4be4d952b84bde0edadd5e",
        None),
    "engine-v2/peer_discovery.py": (
        "f982d73ee4805045c9f97f832fe8a0ac378aa1f2553ec15832ba368530dacd7b",
        '4a138b584d7bcf792852ef7d98f620634b441292df39a1168f5607d3e6fc5298'),
    "engine-v2/peer_v2.py": (
        "d74041a4005e6513e16ecd1b0b38d02577edc19c719d3c7764cc95fd16c9530d",
        '256090c320f7802d3472188e46a250940e1560deba357834d62bba144f810085'),
    "engine-v2/online_node.py": (
        "11d1f12ad3c262ad7ae217cadeff5015e422d75b79682f42cd30318d374ee8ee",
        'f4d074c52febc98259dd18b584fe525f35b4577d4ac4111574edc67b7162f0ac'),
}

def previous_rules(native, root=ROOT):
    # Reconstruct the exact earlier rules fingerprint. All other files, wallet
    # configuration and native binary must still match the authenticated inputs.
    digest = sha256(b"MSV-local-state-rules-v2\x00")
    pending = set(PINS)
    for folder in ("engine-v2", "maxsave"):
        for path in sorted((root/folder).rglob("*.py")):
            name = path.relative_to(root).as_posix()
            if name in ("engine-v2/monitor_index.py", "engine-v2/test_monitor_index.py"):
                continue
            value = sha256(path.read_bytes()).hexdigest()
            if name in PINS:
                expected, prior = PINS[name]
                if value != expected:
                    return None
                pending.remove(name)
                if prior is None:
                    continue
                value = prior
            raw = name.encode()
            digest.update(len(raw).to_bytes(4, "big") + raw + bytes.fromhex(value))
    if pending:
        return None
    digest.update(sha256((root/"maxsave"/"online-wallet-upgrade.mjs").read_bytes()).digest())
    binary = sha256()
    with Path(native).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            binary.update(chunk)
    digest.update(binary.digest())
    return digest.digest()


def upgrade(store, backend, native):
    """Caller owns the archive writer lock. Reseal valid records atomically."""
    import ledger_snapshot as ledger
    from rolling_state import LIMIT, resume, seal
    if not store.db.execute("SELECT 1 FROM slots UNION ALL SELECT 1 FROM last_receipt LIMIT 1").fetchone():
        return
    store.db.execute("CREATE TABLE IF NOT EXISTS archive_upgrades(version TEXT PRIMARY KEY)")
    if store.db.execute("SELECT 1 FROM archive_upgrades WHERE version='229'").fetchone():
        return
    old = previous_rules(native)
    if not old or old == store.rules:
        return
    migrated = False
    with store.db as db:
        for name in ("progress", "candidate", "archive"):
            row = db.execute("SELECT data FROM slots WHERE name=? AND length(data)<=?",
                             (name, LIMIT+32)).fetchone()
            if row:
                try:
                    chain = resume(row[0], store.secret, old, backend)
                except (ValueError, TypeError, KeyError, zlib.error):
                    continue
                blob = seal(chain, store.secret, store.rules)
                resume(blob, store.secret, store.rules, backend)
                migrated = True
                db.execute("UPDATE slots SET data=? WHERE name=?", (blob, name))
        row = db.execute("SELECT data FROM last_receipt WHERE id=1 AND length(data)=?",
                         (32+ledger.HEADER.size,)).fetchone()
        if row:
            try:
                ledger.authenticate(store.secret, old, row[0])
            except ValueError:
                pass
            else:
                migrated = True
                db.execute("UPDATE last_receipt SET data=? WHERE id=1",
                       (ledger.receipt(store.secret, store.rules, row[0][32:]),))
        if migrated:
            db.execute("INSERT INTO archive_upgrades VALUES ('229')")
