"""Offline two-journal RandomX check. Only loopback peers, no mining or public writes."""
import argparse
import base64
from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from multiprocessing import get_context
from time import time, monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from online_node import GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, Verifier
from scripts.peer_listener import Listener
from scripts.peer_transport import Budget
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from release_checkpoint import read_release
from scripts.desktop_mesh import DesktopMesh


def open_journal(stack, native, path):
    verifier = stack.enter_context(Verifier(native))
    return stack.enter_context(ResearchJournal(
        path, GENESIS, GENESIS_TIME, INITIAL_TARGET, verifier, pow_limit=POW_LIMIT, disk_index=True))


class Receiver:
    """Do not forward outside the temporary fixture."""
    def __init__(self, pipe=None):
        self.pipe = pipe
        self.budget = Budget(1048576)
        self.sessions = self

    def offer_tip(self, journal):
        if self.pipe is not None:
            self.pipe.send(journal.chain.tip)

    def offer_package(self, ident, package):
        pass


def serve(native, path, first, pipe):
    with ExitStack() as stack:
        remote = open_journal(stack, native, path)
        one = remote.accept(first[:120], first[120:], local_time=int(time()))
        receiver = Receiver(pipe)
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


def fixture():
    release = read_release(GENESIS)
    rows = {row[0]: (row[1], frame) for row, frame in zip(release["entries"], release["frames"])}
    tip, frames = release["tip"], []
    while tip in rows:
        tip, frame = rows.pop(tip)
        frames.append(frame)
    first, second = (base64.b64decode(data, validate=True) for data in frames[::-1][:2])
    return first, second


def exchange(local, port, first_id, second):
    url = "http://127.0.0.1:%d/api/v2/" % port
    client = DesktopMesh([url], GENESIS, timeout=30)
    try:
        if not client.sync(local, int(time())) or local.chain.tip != first_id:
            raise ValueError("first independent block failed")
        two = local.accept(second[:120], second[120:], local_time=int(time()), enqueue=True)
        client.flush_deliveries(local)
        if client.sends[url].result(35) != [two.block_id]:
            raise ValueError("second block delivery failed")
        client.flush_deliveries(local)
        if local.pending_delivery():
            raise ValueError("receipt not committed")
        return two
    finally:
        client.close()


def paired(native, listen, connect, timeout):
    first, second = fixture()
    with TemporaryDirectory() as folder, ExitStack() as stack:
        db = open_journal(stack, native, Path(folder)/"pair.db")
        if connect:
            two = exchange(db, connect, ResearchHeader.decode(first[:120]).block_id, second)
            print("Sender ACK", two.height, two.block_id.hex())
            return
        one = db.accept(first[:120], first[120:], local_time=int(time()))
        expected = ResearchHeader.decode(second[:120]).block_id

        receiver = Receiver()
        server = stack.enter_context(Listener(("127.0.0.1", listen), db, GENESIS, pipeline=receiver))
        server.timeout = .2
        print("Receiver ready", server.server_port, one.block_id.hex(), flush=True)
        deadline = monotonic()+timeout
        while db.chain.tip == one.block_id:
            if monotonic() >= deadline:
                raise TimeoutError("no verified second block before deadline")
            server.handle_request()
        if db.chain.tip != expected:
            raise ValueError("unexpected fixture tip")
        print("Receiver verified", 2, expected.hex())


def verify(native):
    first, second = fixture()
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
        two = exchange(local, port, first_id, second)
        if not parent.poll(10) or parent.recv() != two.block_id:
            raise ValueError("independent journals disagree")
        print("Verified two-process loopback with RandomX", two.height, two.block_id.hex())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", required=True, type=Path)
    role = parser.add_mutually_exclusive_group()
    role.add_argument("--listen", type=int, help="Temporary receiver on 127.0.0.1")
    role.add_argument("--connect", type=int, help="Local SSH forwarded port")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    port = args.listen if args.listen is not None else args.connect
    if port is None:
        verify(args.native.resolve())
    elif not 1024 <= port <= 65535 or not 1 <= args.timeout <= 1800:
        parser.error("port 1024..65535 and timeout 1..1800 required")
    else:
        paired(args.native.resolve(), args.listen, args.connect, args.timeout)
