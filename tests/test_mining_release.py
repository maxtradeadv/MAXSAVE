import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
import online_node as node
import release_checkpoint as release
from pow_journal import ResearchJournal


EXPECTED=json.loads(Path(__file__).with_name("release_expectations.json").read_text())


class ReleaseTest(unittest.TestCase):
    def test_release_resume_and_newer_local_progress(self):
        data=release.read_release(node.GENESIS)
        seq=release.COIN_SEQUENCE
        self.assertEqual(seq,data["cursor"])
        self.assertEqual(release.BACKUP_SEQUENCE,len(data["backupOrder"]))
        last=data["entries"][seq-1]
        row=dict(seq=seq,id=last[0],parent=last[1],data=data["frames"][seq-1])
        calls=[]
        def read(path):
            calls.append(path)
            if path=="status":
                return dict(genesis=node.GENESIS.hex(),database_ok=True,token_required=False,
                            emission_version=4,cached_blocks=seq)
            if path=="blocks?after="+str(seq-1):return {"blocks":[row]}
            if path=="blocks?after="+str(seq):return {"blocks":[]}
            self.fail("unexpected relay replay "+path)

        def no_hash(*args):
            self.fail("unexpected RandomX replay")
        with tempfile.TemporaryDirectory() as d:
            for attempt in range(3):
                with ResearchJournal(Path(d)/"journal.db",node.GENESIS,node.GENESIS_TIME,
                                     node.INITIAL_TARGET,no_hash,pow_limit=node.POW_LIMIT,
                                     disk_index=True,checkpoint=(bytes(32),bytes([attempt//2])*32),
                                     checkpoint_interval=32,release_resume=True) as journal:
                    client=node.CloudMinerRelay(node.URL)
                    with patch.object(client,"get",side_effect=read):
                        self.assertTrue(client.sync_coin(journal))
                    self.assertEqual(journal.chain.tip.hex(),data["tip"])
                    tip=journal.chain.entries[journal.chain.tip]
                    self.assertEqual(tip.height,EXPECTED["height"])
                    self.assertEqual(tip.state.issued,EXPECTED["issued"])
                    self.assertEqual(journal.chain.ancestor(journal.chain.tip,0).block_id,node.GENESIS)
                    self.assertFalse(journal.pending_delivery())
                    self.assertEqual(len(calls),3)
                    calls.clear()
                    if attempt:self.assertGreater(journal.restored_sequence,0)
                    if attempt==2:self.assertEqual(journal.release_sequence,release.BACKUP_SEQUENCE)

    def test_post_release_validation_and_newer_local_boundary(self):
        import base64
        from hashlib import sha256
        snapshot=release.read_release(node.GENESIS)
        seq=release.COIN_SEQUENCE
        calls=[]
        def proof(key,raw):
            calls.append(raw)
            return bytes(32)
        with tempfile.TemporaryDirectory() as d:
            def open_db():
                return ResearchJournal(Path(d)/"journal.db",node.GENESIS,node.GENESIS_TIME,
                    node.INITIAL_TARGET,proof,pow_limit=node.POW_LIMIT,disk_index=True,
                    checkpoint=(bytes(32),bytes(32)),checkpoint_interval=32,release_resume=True)
            with open_db() as db:
                release.install(db,snapshot,node.URL)
                tip=db.chain.entries[db.chain.tip]
                target,_=db.chain.context(tip.block_id)
                payload=node.encode_payload("a"*64,0,[])
                header=node.ResearchHeader(tip.block_id,sha256(payload).digest(),target,tip.timestamp+60,0)
                new=dict(seq=seq+1,id=header.block_id.hex(),parent=tip.block_id.hex(),
                         data=base64.b64encode(header.encode()+payload).decode("ascii"))
                prev=dict(seq=seq,id=snapshot["lastId"],parent=snapshot["entries"][seq-1][1],
                          data=snapshot["frames"][seq-1])
                def read(path):
                    if path=="status":
                        return dict(genesis=node.GENESIS.hex(),database_ok=True,token_required=False,
                                    emission_version=4,cached_blocks=seq+1)
                    return {"blocks":{f"blocks?after={seq-1}":[prev,new],f"blocks?after={seq}":[new],
                                      f"blocks?after={seq+1}":[]}[path]}
                miner=node.CloudMinerRelay(node.URL)
                with patch.object(miner,"get",side_effect=read) as get:
                    self.assertTrue(miner.sync_coin(db))
                    self.assertEqual([c.args[0] for c in get.call_args_list],
                                     ["status",f"blocks?after={seq-1}",f"blocks?after={seq+1}"])
                self.assertEqual(calls,[header.encode()])
                self.assertEqual(db.chain.tip,header.block_id)
            with open_db() as db:
                miner=node.CloudMinerRelay(node.URL)
                with patch.object(miner,"get",side_effect=read) as get:
                    self.assertTrue(miner.sync_coin(db))
                    self.assertEqual(get.call_args_list[1].args[0],f"blocks?after={seq}")
                self.assertEqual(calls,[header.encode()])
                self.assertEqual(db.chain.tip,header.block_id)
            with ResearchJournal(Path(d)/"journal.db",node.GENESIS,node.GENESIS_TIME,
                    node.INITIAL_TARGET,proof,pow_limit=node.POW_LIMIT,disk_index=True,
                    checkpoint=(bytes(32),bytes([1])*32),checkpoint_interval=32,release_resume=True) as db:
                self.assertEqual(db.release_sequence,release.BACKUP_SEQUENCE)
                self.assertEqual(db.chain.tip,header.block_id)
                self.assertEqual(calls,[header.encode(),header.encode()])

    def test_backup_bootstraps_at_its_own_boundary(self):
        data=release.read_release(node.GENESIS)
        idx=data["backupOrder"][-1]
        row=dict(seq=release.BACKUP_SEQUENCE,id=data["tip"],parent=data["entries"][idx][1],data=data["frames"][idx])
        def request(url,path):
            self.assertEqual(url,node.PUBLIC_BACKUP_URL)
            if path=="status":
                return dict(genesis=node.GENESIS.hex(),database_ok=True,emission_version=4,
                            journal_sequence=release.BACKUP_SEQUENCE,local_tip=data["tip"],local_height=EXPECTED["height"])
            if path==f"blocks?after={release.BACKUP_SEQUENCE-1}":return {"blocks":[row]}
            if path==f"blocks?after={release.BACKUP_SEQUENCE}":return {"blocks":[]}
            self.fail(path)
        with tempfile.TemporaryDirectory() as d, ResearchJournal(
                Path(d)/"journal.db",node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,
                lambda *_:self.fail("historical proof"),pow_limit=node.POW_LIMIT,
                disk_index=True,checkpoint=(bytes(32),bytes(32)),checkpoint_interval=32) as db:
            client=node.CloudMinerRelay(node.URL)
            with patch.object(client,"request",side_effect=request):
                self.assertEqual(node.PeerClient.sync(client,db,0,only=node.PUBLIC_BACKUP_URL),1)
            self.assertEqual(db.chain.tip.hex(),data["tip"])
            self.assertEqual(client.cursors[node.URL],0)
            self.assertEqual(db.load_peer_progress(node.PUBLIC_BACKUP_URL)[0],release.BACKUP_SEQUENCE)

    def test_partial_local_journal_after_build_change(self):
        import base64
        snapshot=release.read_release(node.GENESIS)
        for count in (52,release.COIN_SEQUENCE):
            with self.subTest(count=count),tempfile.TemporaryDirectory() as d:
                def open_db(version):
                    return ResearchJournal(Path(d)/"journal.db",node.GENESIS,node.GENESIS_TIME,
                        node.INITIAL_TARGET,lambda *_:self.fail("unexpected proof replay"),
                        pow_limit=node.POW_LIMIT,disk_index=True,checkpoint=(bytes(32),bytes([version])*32),
                        checkpoint_interval=32,release_resume=True)
                with open_db(1) as db, db.db:
                    for row,frame in zip(snapshot["entries"][:count],snapshot["frames"]):
                        raw=base64.b64decode(frame)
                        db.db.execute("INSERT INTO lab_blocks(block_id,raw,payload) VALUES(?,?,?)",
                                      (bytes.fromhex(row[0]),raw[:120],raw[120:]))
                with open_db(2) as db:
                    self.assertEqual(db.release_sequence,count)
                    expected=max(snapshot["entries"][:count],key=lambda row:int(row[6]))
                    self.assertEqual(db.chain.tip.hex(),expected[0])
                    self.assertEqual(len(db.chain.entries),count+1)
                with open_db(2) as db:
                    self.assertEqual(db.restored_sequence,count)
                    self.assertEqual(db.release_sequence,0)
                    with db.db:
                        db.db.execute("UPDATE lab_blocks SET raw=zeroblob(120) WHERE seq=12")
                with self.assertRaises(ValueError):
                    open_db(3)

    def test_pin_and_boundary_reject_mismatch(self):
        value=release.read_release(node.GENESIS)
        self.assertFalse(release.matches(value,{},release.COIN_SEQUENCE,release.COIN_SEQUENCE-1))
        self.assertIsNone(release.read_release(bytes(32)))
        with patch.object(release,"PIN","0"*64):
            self.assertIsNone(release.read_release(node.GENESIS))

    def test_coin_batched_catchup_verifies_every_frame_and_stops_at_gap(self):
        import base64
        from test_rolling_audit import frames
        from pow_header_candidate import ResearchHeader
        rows=[]
        for seq,frame in enumerate(frames()[:125],1):
            header=ResearchHeader.decode(frame[:120])
            rows.append(dict(seq=seq,id=header.block_id.hex(),parent=header.parent.hex(),
                             data=base64.b64encode(frame).decode()))
        for gap in (False,True):
            calls=[]
            paths=[]
            def request(path):
                if path=="status":
                    return dict(genesis=node.GENESIS.hex(),database_ok=True,token_required=False,
                                emission_version=4,cached_blocks=125,block_page_limit=60)
                paths.append(path)
                after=int(path.split("=")[1].split("&")[0])
                page=rows[after:after+(60 if "&limit=60" in path else 8)]
                if gap and after==0:page[10]=dict(page[10],seq=12)
                return dict(blocks=page)
            with tempfile.TemporaryDirectory() as root, ResearchJournal(
                    Path(root)/"j",node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,
                    lambda key,raw:calls.append(raw) or bytes(32),pow_limit=node.POW_LIMIT,
                    disk_index=True) as journal:
                miner=node.CloudMinerRelay(node.URL)
                with patch.object(miner,"get",side_effect=request):
                    if gap:
                        with self.assertRaisesRegex(ValueError,"sequence gap"):
                            miner.sync_coin(journal)
                        self.assertEqual(miner.cursors[node.URL],0)
                        self.assertEqual(len(calls),10)
                    else:
                        self.assertTrue(miner.sync_coin(journal))
                        self.assertEqual(len(calls),125)
                        self.assertEqual(paths,["blocks?after=0&limit=60","blocks?after=60&limit=60",
                                                "blocks?after=120","blocks?after=125"])
                        self.assertEqual(journal.chain.tip.hex(),rows[-1]["id"])
