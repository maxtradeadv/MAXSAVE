"""Offline two-journal RandomX check. Only loopback peers, no mining or public writes."""
import argparse
import base64
from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from multiprocessing import get_context
from time import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from scripts.peer_listener import Listener
from pow_journal import ResearchJournal
from release_checkpoint import read_release
from scripts.desktop_mesh import DesktopMesh


def open_journal(stack, native, path):
    verifier = stack.enter_context(Verifier(native))
    return stack.enter_context(ResearchJournal(
        path, GENESIS, GENESIS_TIME, INITIAL_TARGET, verifier, pow_limit=POW_LIMIT, disk_index=True))


def serve(native, path, first, pipe):
    with ExitStack() as stack:
        remote = open_journal(stack, native, path)
        one = remote.accept(first[:120], first[120:], local_time=int(time()))
        # Receiving side only. No automatic forwarding outside the fixture.
        class Receiver:
            from scripts.peer_transport import Budget
            budget = Budget(1048576)

            def offer_tip(self, journal):
                pipe.send(journal.chain.tip)

        receiver = Receiver()
        receiver.sessions = receiver
        server = stack.enter_context(Listener(("127.0.0.1", 0), remote, GENESIS, pipeline=receiver))
        server.timeout = .1
        pipe.send((server.server_port, one.block_id))
        while not pipe.poll():
            server.handle_request()


def stop(process, pipe):
    try:
        pipe.send(None)
    except OSError:
        pass
    process.join(10)
    if process.is_alive():
        process.terminate()
        process.join()
    pipe.close()
    if process.exitcode:
        raise RuntimeError("receiver stopped unexpectedly")


def verify(native):
    release = read_release(GENESIS)
    rows = {row[0]: (row[1], frame) for row, frame in zip(release["entries"], release["frames"])}
    tip, frames = release["tip"], []
    while tip in rows:
        tip, frame = rows.pop(tip)
        frames.append(frame)
    first, second = (base64.b64decode(data, validate=True) for data in frames[::-1][:2])
    with TemporaryDirectory() as folder, ExitStack() as stack:
        local = open_journal(stack, native, Path(folder)/"local.db")
        ctx = get_context("spawn")
        parent, child = ctx.Pipe()
        process = ctx.Process(target=serve, args=(native, Path(folder)/"remote.db", first, child))
        process.start()
        child.close()
        stack.callback(stop, process, parent)
        if not parent.poll(90):
            raise TimeoutError("receiver bootstrap")
        port, first_id = parent.recv()
        now = int(time())
        url = "http://127.0.0.1:%d/api/v2/" % port
        client = DesktopMesh([url], GENESIS, timeout=15)
        stack.callback(client.close)
        if not client.sync(local, now) or local.chain.tip != first_id:
            raise ValueError("first independent block failed")
        two = local.accept(second[:120], second[120:], local_time=now, enqueue=True)
        client.flush_deliveries(local)
        if client.sends[url].result(20) != [two.block_id]:
            raise ValueError("second block delivery failed")
        client.flush_deliveries(local)
        if local.pending_delivery() or not parent.poll(10) or parent.recv() != two.block_id:
            raise ValueError("independent journals disagree")
        print("Verified two-process loopback with RandomX", two.height, two.block_id.hex())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", required=True, type=Path)
    verify(parser.parse_args().native.resolve())
