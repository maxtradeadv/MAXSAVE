"""Local research peer daemon. Independent native verification; no cloud calls."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online_node import GENESIS,GENESIS_TIME,INITIAL_TARGET,POW_LIMIT,Verifier
from pow_journal import ResearchJournal
from peer_service import PeerService
from maxsave.local import wallet_writer

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",required=True,type=Path)
    p.add_argument("--data-dir",required=True,type=Path,help="Separate staging directory; never share with running miner")
    p.add_argument("--port",type=int,default=18444)
    a=p.parse_args()
    if not 1024<=a.port<=65535:p.error("invalid port")
    a.data_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    with wallet_writer(a.data_dir),Verifier(a.native) as verify:
        with ResearchJournal(a.data_dir/"v2.sqlite3",GENESIS,GENESIS_TIME,INITIAL_TARGET,verify,pow_limit=POW_LIMIT,disk_index=True) as journal:
            with PeerService(("127.0.0.1",a.port),journal,GENESIS) as server:
                print("Research peer listening on 127.0.0.1:%d; no public listener or cloud calls"%a.port,flush=True)
                try:server.serve_forever()
                except KeyboardInterrupt:pass

if __name__=="__main__":main()
