"""Measure SQLite replay and incremental sync across local node processes."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from .block_store import BlockStore
from .miner import mine_on_tip
from .peer import LocalPeer
from .wallet import Wallet


@contextmanager
def _node(path):
    started = perf_counter()
    command = [sys.executable, "-B", "-m", "maxsave.node", "--store", str(path)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        try:
            readable, _, _ = select.select([process.stdout], [], [], 30)
            if not readable:
                raise RuntimeError("node did not become ready within 30 seconds")
            line = process.stdout.readline()
            if not line:
                raise RuntimeError("node exited before reporting readiness")
            ready = json.loads(line)
            if ready.get("event") != "ready":
                raise RuntimeError("unexpected node startup event")
            yield process, ready, perf_counter() - started
            if process.poll() is None:
                process.terminate()
                process.communicate(timeout=10)
                if process.returncode:
                    raise RuntimeError(f"graceful node stop failed: {process.returncode}")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)


def _extend(peer, wallet, count, recipient=None):
    transfers = 0
    for _ in range(count):
        transactions = []
        if recipient is not None and peer.tip.height >= 3:
            transactions.append(wallet.transfer(peer.tip, recipient, 1))
        tier = int(recipient is not None)
        if mine_on_tip(peer, wallet.address, tier, transactions) is None:
            raise RuntimeError("local nonce search exhausted")
        transfers += len(transactions)
    return transfers


def _sync(source, target, expected):
    started = perf_counter()
    sent = source.send_active_branch(target["port"])
    elapsed = perf_counter() - started
    if sent != expected:
        raise RuntimeError(f"expected {expected} submitted blocks, got {sent}")
    return {"blocks": sent, "seconds": elapsed}


def benchmark(directory, initial, rounds, offline_blocks, *, signed=False):
    if min(initial, rounds, offline_blocks) < 1:
        raise ValueError("benchmark counts must be positive")
    first = directory / "restarting.sqlite3"
    second = directory / "observer.sqlite3"
    if first.exists() or second.exists():
        raise ValueError("benchmark requires fresh databases")

    source = LocalPeer()
    wallet = Wallet.generate()
    payee = Wallet.generate() if signed else None
    recipient = payee.address if payee else None
    transfers = _extend(source, wallet, initial, recipient)
    with _node(second) as (_, observer, _):
        with _node(first) as (process, receiver, startup):
            initial_sync = _sync(source, receiver, initial)
            initial_sync["startup_seconds"] = startup
            _sync(source, observer, initial)
            process.kill()
            process.wait(timeout=10)

        reconnects = []
        for _ in range(rounds):
            expected_tip = source.tip
            transfers += _extend(source, wallet, offline_blocks, recipient)
            _sync(source, observer, offline_blocks)
            with _node(first) as (process, receiver, startup):
                if (receiver["height"] != expected_tip.height
                        or receiver["tip"] != expected_tip.block.header.block_id.hex()):
                    raise RuntimeError("restarted node recovered the wrong tip")
                reconnects.append({
                    "restored_height": receiver["height"],
                    "startup_seconds": startup,
                    "catch_up": _sync(source, receiver, offline_blocks),
                    "repeat": _sync(source, receiver, 0),
                })
                process.kill()
                process.wait(timeout=10)

    for path in (first, second):
        if BlockStore(path).restore().tip != source.tip:
            raise RuntimeError("persisted ledger does not match the miner")
    state = source.tip.state
    if sum(coin.atoms for coin in state.coins.values()) != state.issued:
        raise RuntimeError("ledger balances do not match issuance")
    if payee and payee.balance(source.tip).spendable_next_block != transfers:
        raise RuntimeError("signed workload recipient balance does not match transfer count")
    return {"transfers": transfers, "utxos": len(state.coins), "initial_sync": initial_sync, "reconnects": reconnects,
            "final_height": source.tip.height, "database_bytes": first.stat().st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--offline-blocks", type=int, default=25)
    parser.add_argument("--signed", action="store_true", help="include signed transfers and rewards")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("this benchmark requires POSIX subprocess pipes and signals")
    if min(args.blocks, args.rounds, args.offline_blocks) < 1:
        parser.error("benchmark counts must be positive")
    with TemporaryDirectory(prefix="maxsave-reconnect-") as directory:
        result = benchmark(Path(directory), args.blocks, args.rounds, args.offline_blocks,
                           signed=args.signed)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
