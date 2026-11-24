#!/usr/bin/env python3
"""Smoke-test the Cloudflare bootstrap with the stock Python public-testnet miner."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
import http.client
from ipaddress import ip_address
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maxsave.block_store import BlockStore
from maxsave.ledger import MATURITY, encode_payload
from maxsave.local import account_summary
from maxsave.miner import search
from maxsave.network import (PUBLIC_TESTNET, PUBLIC_TESTNET_GENESIS, PUBLIC_TESTNET_MAX_BLOCKS,
                             PUBLIC_TESTNET_REWARD_ATOMS, PUBLIC_TESTNET_TARGET)
from maxsave.public_miner import BootstrapClient, BootstrapUnavailable, GENESIS_HEX, PROTOCOL
from maxsave.wallet import Wallet


WRANGLER = "wrangler@4.166.0"
BLOCKS_PER_MINER = 5
STARTUP_TIMEOUT = 90
MINER_TIMEOUT = 90


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local_client(origin):
    client = BootstrapClient(origin)
    if client.scheme != "http" or not ip_address(client.host).is_loopback:
        raise ValueError("Use a fresh local HTTP loopback Worker. This test writes test blocks.")
    return client


def available_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def stop_worker(process):
    if os.name == "nt":
        if process.poll() is None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, check=False, timeout=10)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


@contextmanager
def running_worker(project, state, log_path):
    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    require(npx, "Node.js and npx are required to start local Wrangler.")
    config = project / "wrangler.bootstrap.jsonc"
    require(config.is_file(), "Missing wrangler.bootstrap.jsonc.")
    port = available_port()
    origin = f"http://127.0.0.1:{port}"
    args = [npx, "--yes", WRANGLER, "dev", "--local", "--config", str(config),
            "--ip", "127.0.0.1", "--port", str(port), "--persist-to", str(state)]
    with log_path.open("wb") as log:
        process = subprocess.Popen(args, cwd=project, stdout=log, stderr=subprocess.STDOUT,
                                   env={**os.environ, "WRANGLER_SEND_METRICS": "false",
                                        "WRANGLER_REGISTRY_PATH": str(project / "registry"),
                                        "WRANGLER_LOG_PATH": str(log_path.with_suffix(".debug.log"))},
                                   start_new_session=os.name != "nt")
        try:
            deadline = monotonic() + STARTUP_TIMEOUT
            while process.poll() is None and monotonic() < deadline:
                if f"Ready on {origin}" in log_path.read_text(encoding="utf-8", errors="replace"):
                    try:
                        local_client(origin).status()
                    except BootstrapUnavailable:
                        pass
                    else:
                        break
                sleep(0.2)
            else:
                raise ValueError(f"Local Wrangler did not start (exit {process.poll()}).")
            yield origin
        except Exception:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if lines:
                print("\n".join(lines[-30:]), file=sys.stderr)
            raise
        finally:
            stop_worker(process)


def run_miners(origin, directories, addresses):
    processes = []
    try:
        for directory, address in zip(directories, addresses):
            args = [sys.executable, "-B", "-m", "maxsave.public_miner", "--bootstrap", origin,
                    "--data-dir", str(directory), "--blocks", str(BLOCKS_PER_MINER), address]
            processes.append(subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE,
                                              stderr=subprocess.PIPE, text=True))
        outputs = []
        deadline = monotonic() + MINER_TIMEOUT
        for process in processes:
            stdout, stderr = process.communicate(timeout=max(0, deadline - monotonic()))
            require(process.returncode == 0, f"Python miner exited {process.returncode}. {stderr.strip()}")
            records = [json.loads(line) for line in stdout.splitlines()]
            require(len(records) == BLOCKS_PER_MINER, "A miner did not confirm its requested block count.")
            outputs.append(records)
        return outputs
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
            process.communicate()


def sync_replica(client, directory):
    directory.mkdir(exist_ok=True)
    store = BlockStore(directory / "blocks.sqlite3", genesis=PUBLIC_TESTNET_GENESIS)
    peer = store.restore()
    while True:
        peer, current = client.sync_batch(peer, store)
        if current:
            break
    restored = store.restore()
    require(restored.tip == peer.tip, "The local replica did not persist the validated tip.")
    return restored


def post_block(client, body, expected, description, error=None):
    connection = http.client.HTTPConnection(client.host, client.port, timeout=5)
    try:
        connection.request("POST", "/v1/blocks", body, {"Content-Type": "application/octet-stream"})
        response = connection.getresponse()
        try:
            require(response.status == expected,
                    f"{description} returned HTTP {response.status}, expected {expected}.")
            if error is not None:
                detail = json.loads(response.read(1024))
                require(detail.get("error") == error, f"{description} did not fail as expected.")
        finally:
            response.close()
    finally:
        connection.close()


def exercise(origin, directory):
    client = local_client(origin)
    status = client.status()
    require(status == {"protocol": PROTOCOL, "genesis": GENESIS_HEX, "height": 0, "tip": GENESIS_HEX,
                       "max_height": PUBLIC_TESTNET_MAX_BLOCKS},
            "The Worker must be empty and serve the expected public-testnet genesis and height cap.")
    directories = [directory / name for name in ("miner-a", "miner-b")]
    addresses = [Wallet.generate().address for _ in directories]
    outputs = run_miners(origin, directories, addresses)
    status = client.status()
    height = 2 * BLOCKS_PER_MINER
    require(status["height"] == height, "Unexpected canonical height after concurrent mining.")

    for replica, address, records in zip(directories, addresses, outputs):
        require(not (replica / "wallet.pem").exists(), "A public miner created an unexpected wallet key.")
        peer = sync_replica(client, replica)
        require(peer.tip.height == height and peer.tip.block.header.block_id.hex() == status["tip"],
                "The Python replicas did not converge on the Worker tip.")
        require(peer.tip.state.issued == height * PUBLIC_TESTNET_REWARD_ATOMS, "Unexpected issued reward.")
        chain = peer.active_blocks()
        for record in records:
            require(record["address"] == address and record["status"] == "accepted"
                    and record["reward_atoms"] == PUBLIC_TESTNET_REWARD_ATOMS
                    and 1 <= record["height"] <= height
                    and chain[record["height"] - 1].header.block_id.hex() == record["block"],
                    "A reported mining result does not match the accepted chain or reward.")
        mature = sum(record["height"] + MATURITY <= height + 1 for record in records)
        balance = account_summary(address, peer.tip, network=PUBLIC_TESTNET)
        require(balance["mature_next_block_atoms"] == mature * PUBLIC_TESTNET_REWARD_ATOMS
                and balance["immature_atoms"] == (BLOCKS_PER_MINER - mature) * PUBLIC_TESTNET_REWARD_ATOMS,
                "A replica did not credit the expected mature and pending test rewards.")
    heights = sorted(record["height"] for records in outputs for record in records)
    require(heights == list(range(1, height + 1)), "Concurrent miners reported non-distinct accepted heights.")

    stale = search(PUBLIC_TESTNET_GENESIS.header.block_id, encode_payload(Wallet.generate().address, 0, ()),
                   PUBLIC_TESTNET_TARGET, attempts=1 << 21)
    require(stale is not None, "Could not prepare the locally valid stale candidate.")
    tip_block = peer.tip.block
    changed_payload = bytearray(tip_block.payload)
    changed_payload[2] = ord("0") if changed_payload[2] != ord("0") else ord("1")
    uncommitted = replace(tip_block, payload=bytes(changed_payload))
    wrong_target = replace(tip_block, header=replace(tip_block.header, target=PUBLIC_TESTNET_TARGET - 1))
    post_block(client, stale.encode(), 409, "Stale-parent block")
    post_block(client, b"short block", 400, "Incomplete block")
    post_block(client, uncommitted.encode(), 400, "Uncommitted payload", "payload commitment mismatch")
    post_block(client, wrong_target.encode(), 400, "Wrong target", "unexpected target")
    post_block(client, tip_block.encode(), 200, "Active duplicate")
    require(client.status() == status, "The Worker changed state for a rejected or duplicate block.")
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", help="Use an already running, empty local HTTP Worker")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="maxsave-worker-test-") as temporary:
        directory = Path(temporary)
        try:
            if args.bootstrap:
                result = exercise(args.bootstrap, directory)
            else:
                project = directory / "worker-project"
                project.mkdir()
                shutil.copy2(ROOT / "wrangler.bootstrap.jsonc", project)
                shutil.copytree(ROOT / "cloudflare", project / "cloudflare")
                state = directory / "wrangler-state"
                with running_worker(project, state, directory / "worker-initial.log") as origin:
                    result = exercise(origin, directory)
                with running_worker(project, state, directory / "worker-restart.log") as origin:
                    client = local_client(origin)
                    require(client.status() == result, "The Durable Object lost its tip after restart.")
                    replica = sync_replica(client, directory / "restart-replica")
                    require(replica.tip.height == result["height"]
                            and replica.tip.block.header.block_id.hex() == result["tip"],
                            "A fresh Python replica could not replay persisted blocks after restart.")
                    post_block(client, replica.tip.block.encode(), 200, "Active duplicate after restart")
                    require(client.status() == result, "An active duplicate changed the persisted chain.")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            parser.exit(1, f"Bootstrap smoke test failed. {exc}\n")
    print(json.dumps({**result, "miners": 2, "blocks_per_miner": BLOCKS_PER_MINER,
                      "durable_restart_verified": not bool(args.bootstrap)}))


if __name__ == "__main__":
    main()
