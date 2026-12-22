"""Offline Exchange Kit integration exercise using two native RandomX sessions."""
import argparse
import json
import platform
import secrets
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Thread
from zipfile import ZipFile
from io import BytesIO

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sdk import Exchange
from http_api import Client, serve
from exchange import ResearchJournal, Verifier
from maxsave.ledger import encode_payload
from maxsave.native_release import PLATFORMS, ENGINE_LIMIT, signed_digest, find_archive
from maxsave.wallet import Wallet
from peer_service import PeerService
from peer_v2 import PeerClient
from pow_header_candidate import MAX_TARGET, ResearchHeader


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def engine(root, archive):
    variant = PLATFORMS[platform.system()]
    name = f"maxsave-engine-{variant}.zip"
    digest = signed_digest(name)
    cached = name.replace(".zip", ".verified.zip")
    home = Path.home()
    paths = [archive] if archive else [
        Path(__file__).resolve().parents[2] / name, home / "MAXSAVE" / cached,
        home / ".cache" / "maxsave" / "native" / digest / cached, home / "Downloads" / name]
    data = find_archive(paths, digest)
    require(data is not None, f"Need locally signed {name} via --archive")
    target = root / ("maxsave-rx-light.exe" if platform.system()=="Windows" else "maxsave-rx-light")
    with ZipFile(BytesIO(data)) as z:
        item = z.getinfo(target.name)
        require(0 < item.file_size <= ENGINE_LIMIT, "engine size")
        target.write_bytes(z.read(item))
    target.chmod(0o700)
    return target


@contextmanager
def loopback(source, genesis):
    with PeerService(("127.0.0.1", 0), source, genesis) as service:
        url = f"http://127.0.0.1:{service.server_port}/api/v2/"
        thread = Thread(target=service.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield PeerClient([url], genesis, timeout=20)
        finally:
            service.shutdown()
            thread.join()


def exercise(root, native, serve_port=None):
    genesis = sha256(b"MSV exchange local lab"+secrets.token_bytes(32)).digest()
    start = int(time.time())-3600
    hot, payer, deposit, recipient = [Wallet.generate() for _ in range(4)]
    with ExitStack() as stack:
        verifiers = []

        def node(name):
            verifier = stack.enter_context(Verifier(native))
            verifiers.append(verifier)
            return stack.enter_context(ResearchJournal(
                root / name, genesis, start, MAX_TARGET, verifier, pow_limit=MAX_TARGET,
                check_same_thread=False, disk_index=True))
        a, b = node("a.sqlite3"), node("b.sqlite3")

        def tip():
            return a.chain.entries[a.chain.tip]

        def append(owner, txs=()):
            parent = tip()
            target, _ = a.chain.context(parent.block_id)
            payload = encode_payload(owner, 0, list(txs))
            header = ResearchHeader(parent.block_id, sha256(payload).digest(), target,
                                    parent.timestamp+60, 0)
            a.accept(header.encode(), payload, local_time=int(time.time()))

        def sync(peer):
            require(peer.sync(b,int(time.time()))==1 and a.chain.tip==b.chain.tip, "sync failed")

        def ledger():
            return Exchange(root/"book.sqlite3", {deposit.address:"demo"}, hot.address,
                            depth=2,max_age=7200,genesis=genesis)
        book = ledger()
        token = secrets.token_hex(32)
        port = stack.enter_context(serve(book, "demo", token, serve_port or 0))
        client = Client(port, token)
        print("1/4 Native RandomX · creating test rewards",flush=True)
        for n in range(42):
            append(hot.address if n%2 else payer.address)
            head = tip()
            if all(any(c.owner==w.address and c.atoms>=100 and c.unlock_height<=head.height+1
                       for c in head.state.coins.values()) for w in (payer,hot)):
                break
        else:
            raise RuntimeError("no mature test rewards; rerun with new test genesis")
        with loopback(a,genesis) as peer:
            sync(peer)
            require(book.sync(a,b)=="synced","initial accounting")
            print("2/4 Two nodes synchronized · testing deposit",flush=True)
            status, info = client.request("/deposit")
            require(status == 200 and info["addresses"] == [deposit.address], "deposit address")
            payment = payer.transfer(tip(),info["addresses"][0],70,genesis_id=genesis)
            require(peer.publish_package([payment])==1,"deposit admission")
            require(peer.packages()==[[payment]],"deposit missing")
            append(payer.address,[payment])
            try:
                book.sync(a,b)
            except ValueError as exc:
                require(str(exc)=="node disagreement","unexpected sync failure")
            else:
                raise RuntimeError("accepted divergent tips")
            sync(peer)
            require(book.sync(a,b)=="synced" and book.report("demo")["available"]==0,"early credit")
            append(payer.address)
            sync(peer)
            for _ in range(2):
                require(book.sync(a,b)=="synced" and book.report("demo")["available"]==70,"credit")
            require(client.request("/balance")[1]["available_atoms"] == 70, "HTTP balance")
            require(client.request("/deposit")[1]["deposits"][0]["credited"], "HTTP credit")
            if serve_port:
                # Interactive sandbox never signs user requests or broadcasts payments.
                access = root / "access.json"
                with access.open("x", encoding="utf-8") as output:
                    json.dump(dict(port=port, token=token, destination=recipient.address), output)
                print("Sandbox access file:", access, flush=True)
                try:
                    while True:
                        time.sleep(1)
                except KeyboardInterrupt:
                    return dict(result="stopped", mainnet=False)
            request = dict(request_id="withdraw", destination=recipient.address, atoms=40)
            require(client.request("/withdraw", request)[0] == 201, "HTTP reservation")
            require(client.request("/withdraw", request)[0] == 200, "HTTP retry")
            signed = hot.transfer(tip(),recipient.address,40,genesis_id=genesis)
            txid = book.approve("withdraw",tip(),signed)
        print("3/4 Relay stopped · testing recovery and lost acknowledgement",flush=True)
        try:
            book.submit("withdraw",peer)
        except RuntimeError as exc:
            require(str(exc)=="no relay acknowledgement","unexpected relay failure")
        else:
            raise RuntimeError("stopped relay acknowledged")
        book = ledger()
        with loopback(a,genesis) as live:
            class LostAck:
                def publish_package(self, package):
                    require(live.publish_package(package)==1,"relay admission failed")
                    raise TimeoutError("simulated lost acknowledgement")
            lost = LostAck()
            lost.genesis = live.genesis
            try:
                book.submit("withdraw",lost)
            except TimeoutError as exc:
                require(str(exc)=="simulated lost acknowledgement","unexpected timeout")
            else:
                raise RuntimeError("missing simulated timeout")
            book = ledger()
            require(not book.reserve("withdraw","demo",recipient.address,40),"duplicate reservation")
            require(book.submit("withdraw",live)==txid,"payment changed")
            require(live.packages()==[[signed]],"duplicate or missing payment")
            append(payer.address,[signed])
            sync(live)
            require(book.sync(a,b)=="synced" and book.report("demo")["payouts"][0][-1]=="included","inclusion")
            append(payer.address)
            sync(live)
        print("4/4 Verifying settlement on both journals",flush=True)
        require(book.sync(a,b)=="synced","settlement")
        require(client.request("/withdraw")[1]["withdrawals"][0]["stage"] == "settled",
                "HTTP settlement")
        require(client.request("/balance")[1]["available_atoms"] == 30, "HTTP final balance")
        report = ledger().report("demo")
        require(report["available"]==30 and len(report["deposits"])==1 and
                report["payouts"]==[("withdraw",40,txid,"settled")],"accounting")
        for journal in (a,b):
            entry = journal.chain.entries[journal.chain.tip]
            require(sum(c.atoms for c in entry.state.coins.values() if c.owner==recipient.address)==40,
                    "incorrect recipient balance")
        require(book.coverage(tip())["liabilities"]==30,"liabilities")
        pids = {v.session._process.pid for v in verifiers}
        require(len(pids)==2, "expected distinct native processes")
        return dict(result="PASS",randomx_processes=len(pids),mode="loopback",height=tip().height,tip=a.chain.tip.hex(),
                    nodes=2,deposit_atoms=70,withdrawal_atoms=40,available_atoms=30,mainnet=False)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path)
    parser.add_argument("--serve", type=int, metavar="PORT", help="interactive local reservation sandbox")
    args = parser.parse_args()
    if args.serve is not None and not 1024 <= args.serve <= 65535:
        parser.error("choose a port from 1024 to 65535")
    with tempfile.TemporaryDirectory(prefix="msv-exchange-") as tmp:
        root = Path(tmp)
        result = exercise(root,engine(root,args.archive),args.serve)
    print(json.dumps(result))
