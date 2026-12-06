"""Isolated RandomX acceptance on a runner or physical machine."""
import argparse
import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from threading import Thread
from hashlib import sha256
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chainstate_store import runtime_checkpoint
from online_node import GENESIS,GENESIS_TIME,INITIAL_TARGET,POW_LIMIT,Verifier
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from mining_scheduler import MiningScheduler
from peer_discovery import bootstrap_peers
from peer_service import PeerService
from peer_v2 import PeerClient
from maxsave.ledger import encode_payload
from maxsave.wallet import Wallet
from maxsave.online_payments import Basket
from maxsave.public_mempool import validated_packages
from maxsave.online_wallet import ensure_native

def require(condition,message):
    if not condition:raise RuntimeError(message)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote-peer",help="Isolated remote receiver HTTPS URL or SSH-forwarded loopback URL; must start at genesis")
    parser.add_argument("--remote-outage",action="store_true",help="Coordinate an isolated receiver stop and restart with the remote operator")
    parser.add_argument("--lan",action="store_true",help="Explicit trusted private IPv4 WiFi trial; no encryption or peer identity authentication")
    parser.add_argument("--threads",type=int,choices=range(1,5),default=2)
    parser.add_argument("--launcher-smoke",action="store_true",help="Run the real desktop launcher with staged seeds (POSIX loopback)")
    parser.add_argument("--fast",action="store_true",help="Opt-in dataset mode; needs several GiB free RAM")
    parser.add_argument("--max-blocks",type=int,default=12)
    parser.add_argument("--seconds",type=int,default=1800,help="Cooperative mining deadline; native calls may overrun")
    a=parser.parse_args()
    require(not a.launcher_smoke or (os.name=="posix" and not a.remote_peer),"launcher smoke requires POSIX loopback")
    require(not a.remote_outage or bool(a.remote_peer),"remote outage requires --remote-peer")
    require(not a.lan or bool(a.remote_peer),"LAN requires an explicit remote peer")
    require(4<=a.max_blocks<=100 and a.seconds>=60,"invalid run budget")
    require(time.time()>GENESIS_TIME,"system clock precedes MAXSAVE genesis")
    native=ensure_native()
    sender,recipient=Wallet.generate(),Wallet.generate()
    report={"network":"isolated-remote-peer" if a.remote_peer else "isolated-loopback","genesis":GENESIS.hex(),"native":str(native),"threads":a.threads,"fast":a.fast,"blocks":[],"checks":{}}
    child=None
    deadline=time.monotonic()+a.seconds
    with tempfile.TemporaryDirectory(prefix="maxsave-genchi-") as tmp:
        root=Path(tmp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        url=a.remote_peer or "http://127.0.0.1:%d/api/v2/"%port
        peer=PeerClient([url],GENESIS,timeout=120,allow_lan=a.lan)
        def start_peer():
            proc=subprocess.Popen([sys.executable,str(Path(__file__).with_name("peer_daemon.py")),"--native",str(native),"--data-dir",str(root/"receiver"),"--port",str(port)])
            try:
                until=time.monotonic()+180
                while time.monotonic()<until:
                    require(proc.poll() is None,"receiver exited")
                    try:
                        status=peer.request(url,"status")
                        if status.get("genesis")==GENESIS.hex():return proc
                    except (OSError,ValueError):pass
                    time.sleep(1)
                raise RuntimeError("receiver startup timeout")
            except BaseException:
                stop_peer(proc)
                raise
        def stop_peer(proc):
            if proc is None:return
            if proc.poll() is None:proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        def parity(entry):
            status=peer.request(url,"status")
            require(status.get("local_tip")==entry.block_id.hex() and status.get("local_height")==entry.height and status.get("local_issued_atoms")==str(entry.state.issued),"independent receiver tip/emission mismatch")
        def probe_receiver():
            remaining = deadline - time.monotonic()
            require(remaining > 0, "deadline reached while waiting for receiver")
            # Use a separate client so retry cooldown does not look like an outage.
            probe = PeerClient([url], GENESIS, timeout=min(remaining, 3), allow_lan=a.lan)
            try:
                return probe.request(url, "status")
            except HTTPError as exc:
                # HTTPS proxies remain reachable while the receiver is stopped.
                if exc.code not in (502, 503, 504):
                    raise
                return None
            except (ConnectionError, TimeoutError):
                return None

        def wait_for_receiver(online):
            while True:
                status = probe_receiver()
                if (status is not None) == online:
                    return status
                time.sleep(min(2, max(0, deadline - time.monotonic())))

        def verify_launcher_bootstrap(expected, seed_url, test_ca):
            wallet_dir = root / "launcher-wallet"
            wallet_dir.mkdir()
            (wallet_dir / "peer-seeds-v2.json").write_text(json.dumps([seed_url]), encoding="utf-8")
            data_dir = root / "launcher-miner"
            log_path = root / "launcher.log"
            command = [
                sys.executable, "-u", "-m", "maxsave.online",
                "--mine", recipient.address,
                "--data-dir", str(wallet_dir), "--miner-data-dir", str(data_dir),
            ]
            # Block the launcher's urllib cloud path. The pinned engine is already cached.
            env = dict(os.environ, PYTHONIOENCODING="utf-8", https_proxy="http://127.0.0.1:1",
                       no_proxy="127.0.0.1,localhost", SSL_CERT_FILE=str(test_ca))
            with log_path.open("wb") as log:
                proc = subprocess.Popen(
                    command, cwd=Path(__file__).resolve().parents[1], env=env,
                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                )
                try:
                    until = min(deadline, time.monotonic() + 180)
                    while time.monotonic() < until and proc.poll() is None:
                        output = log_path.read_text(encoding="utf-8", errors="replace")
                        if (f"synchronized · height {expected.height}" in output
                                and f"new job · height {expected.height+1}" in output):
                            require("configured peer mode" in output, "launcher did not select seed peer mode")
                            report["checks"]["desktop_launcher_seed_bootstrap"] = "PASS"
                            print(output, end="", flush=True)
                            return
                        time.sleep(0.25)
                    print(log_path.read_text(encoding="utf-8", errors="replace"), flush=True)
                    raise RuntimeError("desktop launcher did not start mining from the verified archive")
                finally:
                    try:
                        os.killpg(proc.pid, signal.SIGINT)
                        proc.wait(timeout=10)
                    except ProcessLookupError:
                        proc.wait()
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        proc.wait()

        def verify_https_launcher(expected):
            nonlocal child
            stop_peer(child)
            child = None
            cert = root / "peer-cert.pem"
            key = root / "peer-key.pem"
            config = root / "peer-tls.cnf"
            config.write_text(
                "[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
                "[dn]\nCN=127.0.0.1\n[ext]\nsubjectAltName=IP:127.0.0.1\n",
                encoding="ascii",
            )
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                 "-days", "1", "-config", str(config), "-keyout", str(key), "-out", str(cert)],
                check=True, capture_output=True, timeout=30,
            )
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            with Verifier(native) as verify, ResearchJournal(
                root / "receiver" / "v2.sqlite3", GENESIS, GENESIS_TIME, INITIAL_TARGET,
                verify, pow_limit=POW_LIMIT, disk_index=True, check_same_thread=False,
            ) as archive, PeerService(("127.0.0.1", 0), archive, GENESIS) as service:
                service.socket = tls.wrap_socket(service.socket, server_side=True)
                thread = Thread(target=service.serve_forever, daemon=True)
                thread.start()
                try:
                    https_seed = f"https://127.0.0.1:{service.server_port}/api/v2/"
                    verify_launcher_bootstrap(expected, https_seed, cert)
                    report["checks"]["desktop_launcher_https_bootstrap"] = "PASS"
                finally:
                    service.shutdown()
                    thread.join()

        def verify_fresh_bootstrap(expected):
            nonlocal child
            print("Fresh receiver · pulling and verifying the peer archive", flush=True)
            fresh_dir = root / "fresh"
            fresh_dir.mkdir()
            checkpoint_dir = fresh_dir / "chainstate"
            checkpoint = None
            if a.remote_peer:
                urls = [url]
            else:
                (fresh_dir / "peer-seeds-v2.json").write_text(json.dumps([url]), encoding="utf-8")
                urls = bootstrap_peers([], data_dir=fresh_dir)
                require(urls == [url], "default peer seed was not loaded")
                report["checks"]["default_seed_bootstrap"] = "PASS"
                checkpoint = runtime_checkpoint(checkpoint_dir, native, True)

            def verify_tip_and_balance(journal):
                actual = journal.chain.entries[journal.chain.tip]
                require(
                    (actual.block_id, actual.height, actual.cumulative_work, actual.state.issued)
                    == (expected.block_id, expected.height, expected.cumulative_work, expected.state.issued),
                    "fresh receiver chain or issuance mismatch",
                )
                require(recipient.balance(actual).spendable_next_block == 1,
                        "fresh receiver did not verify the signed payment balance")

            fresh_path = fresh_dir / "v2.sqlite3"
            fresh_peer = PeerClient(urls, GENESIS, timeout=120, allow_lan=a.lan)
            with Verifier(native) as verify, ResearchJournal(
                fresh_path, GENESIS, GENESIS_TIME, INITIAL_TARGET, verify,
                pow_limit=POW_LIMIT, disk_index=True, checkpoint=checkpoint, checkpoint_interval=32,
            ) as fresh:
                require(fresh.chain.tip == GENESIS, "fresh receiver did not start at genesis")
                ready = fresh_peer.sync(fresh, int(time.time()), max_pages=16)
                require(ready == 1, "fresh receiver could not finish archive sync")
                verify_tip_and_balance(fresh)
                saved_sequence = fresh.db.execute("SELECT MAX(seq) FROM lab_blocks").fetchone()[0]
                report["checks"]["fresh_archive_bootstrap"] = "PASS"

            if a.remote_peer:
                return
            stop_peer(child)
            child = None

            def unexpected_proof(key, raw):
                raise RuntimeError("checkpoint restart recomputed a RandomX proof")

            with ResearchJournal(
                fresh_path, GENESIS, GENESIS_TIME, INITIAL_TARGET, unexpected_proof,
                pow_limit=POW_LIMIT, disk_index=True,
                checkpoint=runtime_checkpoint(checkpoint_dir, native, True),
            ) as reopened:
                require(saved_sequence > 0 and reopened.restored_sequence == saved_sequence,
                        "restart did not restore the latest local checkpoint")
                verify_tip_and_balance(reopened)
                report["checks"]["offline_checkpoint_restart"] = "PASS"
                report["checkpoint_restored_sequence"] = reopened.restored_sequence
                print("Local checkpoint restored without RandomX or receiver access", flush=True)
                child = start_peer()
                resumed_peer = PeerClient(urls, GENESIS, timeout=120)
                require(resumed_peer.sync(reopened, int(time.time())) == 1,
                        "checkpoint receiver failed to sync after peer restart")
                verify_tip_and_balance(reopened)
                report["checks"]["checkpoint_peer_reconnect"] = "PASS"

        try:
            if a.remote_peer:
                status=peer.request(peer.urls[0],"status")
                require(status.get("genesis")==GENESIS.hex() and status.get("emission_version")==4 and status.get("database_ok") is True and status.get("local_height")==0 and status.get("local_tip")==GENESIS.hex() and status.get("journal_sequence")==0,"remote receiver must be an empty isolated research journal")
                url=peer.urls[0]
            else:child=start_peer()
            with Verifier(native) as verify,ResearchJournal(root/"source.sqlite",GENESIS,GENESIS_TIME,INITIAL_TARGET,verify,pow_limit=POW_LIMIT,disk_index=True) as journal,MiningScheduler(native,fast=a.fast,secure_jit=a.fast,threads=a.threads) as miner:
                basket=Basket(root/"basket.sqlite")
                def mine(transactions=(),deliver=True):
                    require(len(report["blocks"])<a.max_blocks,"block budget exhausted")
                    parent=journal.chain.entries[journal.chain.tip]
                    while int(time.time())<=parent.timestamp:time.sleep(1)
                    now=int(time.time())
                    target,key=journal.chain.context(parent.block_id)
                    payload=encode_payload(sender.address,0,list(transactions))
                    header=ResearchHeader(parent.block_id,sha256(payload).digest(),target,now,0)
                    print("Preparing RandomX job · height %d · difficulty %s"%(parent.height+1,format((1<<256)//(target+1),",")),flush=True)
                    miner.set_job(header,key)
                    print("RandomX ready · mining started",flush=True)
                    started=last_report=time.monotonic()
                    attempts=0
                    while True:
                        require(time.monotonic()<deadline,"mining deadline reached")
                        result=miner.run_slice(32);attempts+=result.attempts
                        tick=time.monotonic()
                        if tick-last_report>=10:
                            rate=attempts/max(tick-started,1e-9)
                            mean=((1<<256)/(target+1))/max(rate,1e-9)
                            print("Mining height %d · %.2f H/s · %s hashes · %.0fs elapsed · expected mean %.0fs/block (not ETA)"%(parent.height+1,rate,format(attempts,","),tick-started,mean),flush=True)
                            last_report=tick
                        if result.header is not None:break
                        require(not result.cancelled and result.next_nonce<1<<64,"mining stopped")
                    raw=result.header.encode()
                    print("Proof found · verifying locally",flush=True)
                    entry=journal.accept(raw,payload,local_time=int(time.time()),enqueue=True)
                    if deliver:
                        print("Sending block to independent receiver · awaiting native validation",flush=True)
                        require(peer.publish(raw,payload)==1,"receiver did not accept native proof")
                        journal.acknowledge_delivery(entry.block_id)
                        parity(entry)
                    report["blocks"].append({"height":entry.height,"id":entry.block_id.hex(),"attempts":attempts,"issued_atoms":str(entry.state.issued),"delivered":deliver})
                    print("REAL RandomX block",entry.height,entry.block_id.hex(),attempts,"hashes",flush=True)
                    return entry
                print("Isolated physical run; no Cloudflare, no production wallet or balance.",flush=True)
                tip=mine()
                while sender.balance(tip).spendable_next_block<1:tip=mine()
                report["checks"]["native_reward_and_peer_validation"]="PASS"
                job=basket.submit(sender,tip,recipient.address,1,"genchi-payment",GENESIS)
                require(job["state"]=="queued","basket not queued")
                require(peer.publish_package(basket.pending()[0])==1,"peer mempool rejected signed payment")
                packages=peer.packages()
                transactions=validated_packages(tip,packages,GENESIS,sender.address)
                require(bool(transactions),"remote signed package unavailable")
                tip=mine(transactions)
                rows=basket.reconcile(sender.address,journal.chain,journal,GENESIS)
                require(rows[0][0]["state"]=="succeeded" and recipient.balance(tip).spendable_next_block==1,"payment not settled")
                report["checks"]["signed_payment_basket"]="PASS"
                if a.remote_peer and not a.remote_outage:
                    miner.close()
                    verify.close()
                    verify_fresh_bootstrap(tip)
                    report["checks"]["receiver_restart_and_delivery"]="NOT_RUN_REMOTE"
                    report["result"]="PASS_REMOTE_PAYMENT_ONLY"
                    return
                if a.remote_outage:
                    expected = tip
                    print("Stop the remote staging receiver now. Keep the proxy or tunnel running.", flush=True)
                    wait_for_receiver(online=False)
                else:
                    stop_peer(child)
                    child = None
                print("Receiver offline · mining one block locally", flush=True)
                tip=mine(deliver=False)
                require(journal.pending_delivery(),"missing durable outbox during outage")
                if a.remote_outage:
                    require(probe_receiver() is None, "receiver restarted before the offline block was ready")
                    print("Offline block queued. Restart receiver with the SAME staging journal now.", flush=True)
                    status = wait_for_receiver(online=True)
                    require(
                        status.get("genesis") == GENESIS.hex() and status.get("database_ok") is True
                        and status.get("local_tip") == expected.block_id.hex()
                        and status.get("local_height") == expected.height
                        and status.get("local_issued_atoms") == str(expected.state.issued),
                        "receiver did not recover its pre-outage journal",
                    )
                else:
                    print("Restarting independent receiver · recovering pending delivery",flush=True)
                    child=start_peer()
                for ident,raw,payload in journal.pending_delivery():
                    require(peer.publish(raw,payload)==1,"outbox recovery failed")
                    journal.acknowledge_delivery(ident)
                parity(tip)
                require(not journal.pending_delivery(),"outbox not cleared")
                report["checks"]["receiver_restart_and_delivery"]="PASS"
                miner.close()
                verify.close()
                verify_fresh_bootstrap(tip)
                if a.launcher_smoke:
                    verify_https_launcher(tip)
                report["result"]="PASS"
        except BaseException as exc:
            report["result"]="INCOMPLETE_OR_FAILED"
            report["error"]=str(exc)
            raise
        finally:
            stop_peer(child)
            print("GENCHI REPORT "+json.dumps(report,separators=(",",":")),flush=True)

if __name__=="__main__":main()
