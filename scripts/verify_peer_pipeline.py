"""Offline two-journal RandomX check. Only loopback peers, no mining or public writes."""
import argparse
import base64
from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from peer_service import PeerService
from pow_journal import ResearchJournal
from release_checkpoint import read_release
from scripts.peer_pipeline import PeerPipeline


def verify(native):
    release = read_release(GENESIS)
    rows = {row[0]: (row[1], frame) for row, frame in zip(release["entries"], release["frames"])}
    tip, frames = release["tip"], []
    while tip in rows:
        tip, frame = rows.pop(tip)
        frames.append(frame)
    first, second = (base64.b64decode(data, validate=True) for data in frames[::-1][:2])
    with TemporaryDirectory() as folder, ExitStack() as stack:
        def open_journal(name):
            verifier = stack.enter_context(Verifier(native))
            return stack.enter_context(ResearchJournal(
                Path(folder)/name, GENESIS, GENESIS_TIME, INITIAL_TARGET,
                verifier, pow_limit=POW_LIMIT, disk_index=True, check_same_thread=False))
        local, remote = open_journal("local.db"), open_journal("remote.db")
        now = int(time())
        one = remote.accept(first[:120], first[120:], local_time=now)
        server = stack.enter_context(PeerService(("127.0.0.1", 0), remote, GENESIS))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        url = "http://127.0.0.1:%d/api/v2/" % server.server_port
        client = PeerPipeline([url], GENESIS, timeout=15)
        stack.callback(client.close)
        if not client.sync(local, now) or local.chain.tip != one.block_id:
            raise ValueError("first independent block failed")
        two = local.accept(second[:120], second[120:], local_time=now, enqueue=True)
        client.flush_deliveries(local)
        if client.sends[url].result(20) != [two.block_id]:
            raise ValueError("second block delivery failed")
        client.flush_deliveries(local)
        if local.pending_delivery() or remote.chain.tip != two.block_id:
            raise ValueError("independent journals disagree")
        print("Verified two-way loopback with RandomX", two.height, two.block_id.hex())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", required=True, type=Path)
    verify(parser.parse_args().native.resolve())
