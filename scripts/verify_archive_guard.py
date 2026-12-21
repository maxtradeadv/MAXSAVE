"""Verify two archive checkpoints with real historical RandomX proofs in a temporary directory."""
import argparse
import json
import base64
from contextlib import closing, contextmanager
from multiprocessing import get_context
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from scripts.archive_guard import operate, replicate_once
from scripts.state_commitment import commitment
from peer_service import PeerService
from peer_v2 import PeerClient
from rolling_state import LinearAudit, INTERVAL
from chainstate_store import runtime_checkpoint
from history_audit import AuditStore
from online_node import GENESIS, Verifier
from release_checkpoint import read_release
import ledger_snapshot


def serve(public, pipe, stop):
    with PeerService(("127.0.0.1", 0), None, GENESIS) as server:
        server.rolling_dir = public
        server.timeout = .1
        pipe.send(server.server_port)
        pipe.close()
        while not stop.is_set():
            server.handle_request()


@contextmanager
def replica(public):
    context = get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    stop = context.Event()
    process = context.Process(target=serve, args=(public,send,stop))
    process.start()
    send.close()
    try:
        if not receive.poll(15):
            raise TimeoutError("replica unavailable")
        url = "http://127.0.0.1:%d/api/v2/" % receive.recv()
        yield PeerClient([url], GENESIS), url
    finally:
        receive.close()
        stop.set()
        process.join(5)
        if process.is_alive():
            process.terminate()
            process.join()


def storage_sample(height, root, guard, public):
    """Logical bytes in the isolated rehearsal, including open SQLite sidecars."""
    def size(directory):
        return sum(p.stat().st_size for p in directory.rglob("*")
                   if not p.is_symlink() and p.is_file())

    return dict(height=height, local_bytes=size(root), guard_bytes=size(guard),
                replica_bytes=size(public))


def verify(native, measure=False):
    release = read_release(GENESIS)
    rows = {row[0]: (row[1], frame) for row, frame in zip(release["entries"], release["frames"])}
    tip, frames = release["tip"], []
    while tip in rows:
        tip, frame = rows.pop(tip)
        frames.append(frame)
    if len(frames) < 2*INTERVAL:
        raise ValueError("two complete intervals required")
    with TemporaryDirectory() as tmp, Verifier(native) as backend:
        root, folder, public = [Path(tmp)/s for s in ("root","guard","public")]
        folder.mkdir()
        public.mkdir()
        auth = runtime_checkpoint(root/"chainstate",native,True)
        directory = root/"archive-audit"
        directory.mkdir()
        chain = LinearAudit(backend)
        with closing(AuditStore(directory,*auth)) as store, replica(public) as (client,url):
            for i, encoded in enumerate(frames[::-1][:2*INTERVAL],1):
                frame = base64.b64decode(encoded,validate=True)
                chain.accept(frame[:120],frame[120:],local_time=int(time()))
                if i%INTERVAL:
                    continue
                store.save(chain,candidate=True)
                if i == INTERVAL:
                    operate(root,native,folder,"init")
                if replicate_once(root,native,folder,public,1) != i:
                    raise ValueError("unexpected checkpoint height")
                receipt = store.db.execute("SELECT data FROM last_receipt WHERE id=1").fetchone()[0]
                started = monotonic()
                restored = ledger_snapshot.fetch(client,url,*auth,receipt,backend)
                restore_seconds = monotonic() - started
                if restored.tip != chain.tip or commitment(restored) != commitment(chain):
                    raise ValueError("restored tip mismatch")
                if measure:
                    sample = storage_sample(i, root, folder, public)
                    sample["restore_s"] = round(restore_seconds, 4)
                    print(json.dumps(sample), flush=True)
                print("RandomX replica verified",i,restored.tip.hex(),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native",required=True,type=Path)
    parser.add_argument("--measure", action="store_true", help="Report temporary storage and fetch time at each verified boundary")
    args = parser.parse_args()
    verify(args.native.resolve(), args.measure)
