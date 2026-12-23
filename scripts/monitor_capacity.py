"""Offline placement and transfer scenarios. No network, keys or wallet data."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"research/mobile-miner"))
from public_telemetry_runtime import nearest_origins, relay_ring, _load, HERE
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.startup_capacity import capacity

protocol = _load("telemetry_model", HERE/"public-telemetry.py")


def scenario(devices, relays, limit=20000):
    if not 1 <= devices <= 1000000 or not 4 <= relays <= 256 or limit <= 0:
        raise ValueError("invalid scenario")
    origins = [f"https://r{i}.example" for i in range(relays)]
    ring = relay_ring(origins)
    descriptors = {o: dict(origin=o, relay_key=hashlib.sha256(o.encode()).hexdigest(),
                           shard_count=1, shard=0) for o in origins}
    replicas, contacts = Counter(), Counter()
    for i in range(devices):
        identity = hashlib.sha256(i.to_bytes(8, "big")).digest()
        seeds = nearest_origins(ring, identity)
        contacts.update(seeds)
        replicas.update(protocol.select_relays(identity.hex(), [descriptors[o] for o in seeds]))
    # One descriptor per candidate, one challenge and one submit per selected copy.
    return dict(devices=devices, relays=relays, copies=sum(replicas.values()),
                peak_identities=max(replicas.values()), limit=limit,
                over_capacity=sum(v > limit for v in replicas.values()),
                requests_day=24*(sum(contacts.values())+2*sum(replicas.values())),
                peak_requests_day=24*max(contacts[o]+2*replicas[o] for o in origins))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--devices", type=int, choices=(10000, 100000, 1000000), default=10000)
    parser.add_argument("--relays", type=int, default=128)
    parser.add_argument("--mbps", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(scenario(args.devices, args.relays)))
    for spread in (60, 86400):
        print(json.dumps(capacity(args.devices, 595992, args.mbps, spread)))
