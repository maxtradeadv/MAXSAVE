import sys,unittest,tempfile,time
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_service import PeerService
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload
from maxsave.wallet import Wallet
from maxsave.public_mempool import package_id

class GossipTest(unittest.TestCase):
    def test_valid_package_relay_dedup_and_prune_after_mining(self):
        genesis=sha256(b"gossip-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        sender,recipient=Wallet.generate(),Wallet.generate()
        with tempfile.TemporaryDirectory() as tmp:
            with ResearchJournal(Path(tmp)/"j.sqlite",genesis,now-100,target,lambda k,r:bytes(32),pow_limit=target) as db:
                def mine(txs=()):
                    parent=db.chain.entries[db.chain.tip]
                    payload=encode_payload(sender.address,0,list(txs))
                    h=ResearchHeader(parent.block_id,sha256(payload).digest(),db.chain.context(parent.block_id)[0],parent.timestamp+1,1)
                    return db.accept(h.encode(),payload,local_time=now)
                tip=mine()
                for _ in range(30):
                    if sender.balance(tip).spendable_next_block>=1:break
                    tip=mine()
                self.assertGreaterEqual(sender.balance(tip).spendable_next_block,1)
                package=[sender.transfer(tip,recipient.address,1,genesis_id=genesis)]
                with PeerService(("127.0.0.1",0),db,genesis) as service:
                    service.import_packages([package,package,[["invalid"]]])
                    self.assertEqual(service.pending_packages(),[package])
                    self.assertEqual(service.sequence,1)
                    self.assertIn(package_id(package),service.packages)
                    mine(package)
                    self.assertEqual(service.pending_packages(),[])

if __name__=="__main__":unittest.main()
