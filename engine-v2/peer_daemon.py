"""Local research peer daemon. Independent native verification; no cloud calls."""
import argparse
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online_node import GENESIS,GENESIS_TIME,INITIAL_TARGET,POW_LIMIT,Verifier
from pow_journal import ResearchJournal
from peer_service import PeerService, browser_origin
from peer_v2 import lan_address
from peer_discovery import bootstrap_peers,refresh_peers
from maxsave.local import wallet_writer

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",required=True,type=Path)
    p.add_argument("--data-dir",required=True,type=Path,help="Separate staging directory; never share with running miner")
    p.add_argument("--port",type=int,default=18444)
    p.add_argument("--peer",action="append",default=[],help="Explicit independent peer endpoint; repeat for failover")
    p.add_argument("--peer-seeds",type=Path,help="Operator-managed JSON endpoint list; reload during polling")
    p.add_argument("--secure-resume",action="store_true",help="Experimental authenticated local checkpoint and suffix replay")
    p.add_argument("--verified-proof-cache",action="store_true",help="Experimental local HMAC proof cache")
    p.add_argument("--lan-bind",help="Experimental trusted WiFi: explicit private IPv4 interface")
    p.add_argument("--lan-client",help="Only accept this private IPv4 client in LAN mode")
    p.add_argument("--cors-origin",help="Allow an exact HTTPS mobile PWA origin through a TLS reverse proxy")
    a=p.parse_args()
    if a.cors_origin is not None:
        try:browser_origin(a.cors_origin)
        except ValueError as exc:p.error(str(exc))
    if a.lan_bind or a.lan_client:
        if not (lan_address(a.lan_bind) and lan_address(a.lan_client)) or a.peer or a.peer_seeds:
            p.error("LAN trial requires private bind and client addresses and no upstream peers")
    if not 1024<=a.port<=65535:p.error("invalid port")

    def load_peers():
        if a.lan_bind:
            return []
        return bootstrap_peers(
            a.peer, a.peer_seeds, data_dir=a.data_dir, exclude_port=a.port,
        )

    try:
        peers = refresh_peers(None, load_peers(), GENESIS)
    except (OSError, ValueError, TypeError) as exc:
        p.error("invalid peer seed configuration: " + str(exc))
    a.data_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    from verified_proof_cache import VerifiedProofCache
    from chainstate_store import runtime_checkpoint
    with wallet_writer(a.data_dir):
        cache=VerifiedProofCache(a.data_dir/"verified-proof-cache",a.native) if a.verified_proof_cache else None
        with Verifier(a.native,cache) as verify:
            with ResearchJournal(a.data_dir/"v2.sqlite3",GENESIS,GENESIS_TIME,INITIAL_TARGET,verify,pow_limit=POW_LIMIT,disk_index=True,checkpoint=runtime_checkpoint(a.data_dir/"chainstate",a.native,a.secure_resume),checkpoint_interval=32 if a.secure_resume else 0) as journal:
                with PeerService((a.lan_bind or "127.0.0.1",a.port),journal,GENESIS,lan_client=a.lan_client,cors_origin=a.cors_origin) as server:
                    print("Research peer listening on %s:%d; no cloud calls; allowed client %s"%(a.lan_bind or "127.0.0.1",a.port,a.lan_client or "loopback"),flush=True)
                    server.timeout=0.5
                    next_poll=0.0
                    try:
                        while True:
                            server.handle_request()
                            if time.monotonic()>=next_poll:
                                # Only local operator-managed configuration; never dial advertised addresses.
                                try:
                                    peers = refresh_peers(peers, load_peers(), GENESIS)
                                except (OSError,ValueError,TypeError):
                                    print("Invalid peer seed configuration; retaining last valid set",flush=True)
                                if peers:
                                    before=journal.chain.tip
                                    ready=peers.sync(journal,int(time.time()),max_pages=2)
                                    server.import_packages(peers.packages())
                                    if journal.chain.tip!=before:
                                        entry=journal.chain.entries[journal.chain.tip]
                                        print("Peer sync · height %d · tip %s · caught-up sources %d"%(entry.height,entry.block_id.hex(),ready),flush=True)
                                next_poll=time.monotonic()+5
                    except KeyboardInterrupt:pass

if __name__=="__main__":main()
