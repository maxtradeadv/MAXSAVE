"""Verify two archive checkpoints with real historical RandomX proofs in a temporary directory."""
import argparse
import base64
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"engine-v2")]
from scripts.archive_guard import operate
from rolling_state import LinearAudit, INTERVAL
from chainstate_store import runtime_checkpoint
from history_audit import AuditStore
from online_node import GENESIS, Verifier
from release_checkpoint import read_release
import ledger_snapshot


class Replica:
    def __init__(self, public):
        self.public = public

    def request(self, url, path):
        return ledger_snapshot.serve(self.public, path.split("?")[1])


def verify(native):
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
        with closing(AuditStore(directory,*auth)) as store:
            for i, encoded in enumerate(frames[::-1][:2*INTERVAL],1):
                frame = base64.b64decode(encoded,validate=True)
                chain.accept(frame[:120],frame[120:],local_time=int(time()))
                if i%INTERVAL:
                    continue
                store.save(chain,candidate=True)
                action = "init" if i == INTERVAL else "update"
                if (operate(root,native,folder,action) != i
                        or operate(root,native,folder,"export",public) != i):
                    raise ValueError("unexpected checkpoint height")
                receipt = store.db.execute("SELECT data FROM last_receipt WHERE id=1").fetchone()[0]
                restored = ledger_snapshot.fetch(Replica(public),"local",*auth,receipt,backend)
                if restored.tip != chain.tip:
                    raise ValueError("restored tip mismatch")
                print("RandomX replica verified",i,restored.tip.hex(),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native",required=True,type=Path)
    verify(parser.parse_args().native.resolve())
