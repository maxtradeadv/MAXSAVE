import base64
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import count
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-v2"))
import online_node
from maxsave import online, online_wallet
from maxsave.ledger import encode_payload
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal


ADDRESS = "a" * 64
PAYLOAD = encode_payload(ADDRESS, 0, [])
START = online_node.GENESIS_TIME + 60
STATUS = {"genesis": online_node.GENESIS.hex(), "database_ok": True,
          "token_required": False, "emission_version": 4}


def digest(key, raw):
    return bytes(32)


def first_block():
    return ResearchHeader(online_node.GENESIS, sha256(PAYLOAD).digest(),
                          online_node.INITIAL_TARGET, START, 0)


def frame(header, payload, sequence):
    return {"seq": sequence, "id": header.block_id.hex(),
            "data": base64.b64encode(header.encode() + payload).decode("ascii")}


class TerminalAuditLog(unittest.TestCase):
    def test_progress_retry_failure_and_unknown_labels(self):
        output = StringIO()
        with redirect_stdout(output):
            for kind, message in (("bg", "verifikasi historis"), ("bg", "audit tertunda"),
                                  ("bg", "validasi gagal"), ("other", "test")):
                online_node.terminal_log(kind, message, lambda label, code: label)
        self.assertEqual([line.split("] ", 1)[1].split() for line in output.getvalue().splitlines()],
                         [["bg", "verifikasi", "historis"], ["bg", "audit", "tertunda"],
                          ["bg", "validasi", "gagal"], ["other", "test"]])


class DesktopOfflineMiningTest(unittest.TestCase):
    def setUp(self):
        discovery = patch.object(online_node.CommunityDiscovery, "poll", return_value=None)
        discovery.start()
        self.addCleanup(discovery.stop)

    def test_coin_resume_across_restarts_and_replacement(self):
        first = first_block()
        second = ResearchHeader(first.block_id, sha256(PAYLOAD).digest(), first.target, START + 60, 1)
        third = ResearchHeader(second.block_id, sha256(PAYLOAD).digest(), first.target, START + 120, 2)
        rows = [dict(frame(h, PAYLOAD, i), parent=h.parent.hex())
                for i,h in enumerate([first,second,third],1)]
        with TemporaryDirectory() as folder:
            def open_db():
                return ResearchJournal(Path(folder)/"test.sqlite",online_node.GENESIS,online_node.GENESIS_TIME,
                                       online_node.INITIAL_TARGET,digest,pow_limit=online_node.POW_LIMIT)
            def run(journal, available, offline=False):
                client=online_node.CloudMinerRelay(online_node.URL)
                offsets=[]
                def request(url,path,body=None):
                    if path=="status":
                        return dict(STATUS,cached_blocks=len(available))
                    offset=int(path.split("=")[1])
                    offsets.append(offset)
                    if offline:raise TimeoutError
                    return {"blocks":available[offset:offset+8]}
                with patch.object(client,"request",side_effect=request):
                    self.assertEqual(client.sync_coin(journal),not offline)
                return offsets
            with open_db() as journal:
                self.assertEqual(run(journal,rows[:2]),[0,2])
            with open_db() as journal:
                self.assertEqual(run(journal,rows,offline=True),[1])
                self.assertEqual(run(journal,rows),[1,3])  # The boundary read already returned block 3.
                self.assertFalse(journal.pending_delivery())
                self.assertEqual(journal.chain.tip,third.block_id)
            with open_db() as journal:
                replacement=ResearchHeader(second.block_id,sha256(PAYLOAD).digest(),first.target,START+120,9)
                changed=rows[:2]+[dict(frame(replacement,PAYLOAD,3),parent=second.block_id.hex())]
                self.assertEqual(run(journal,changed),[2,0,3])
                self.assertEqual([row[0] for row in journal.pending_delivery()],[third.block_id])
                self.assertEqual(run(journal,rows[:1]),[0,1])
                self.assertEqual(journal.coin_prefix(online_node.URL)[0],1)
                with self.assertRaises(ValueError):
                    run(journal,[rows[0],rows[2]])
                self.assertEqual(journal.coin_prefix(online_node.URL)[0],1)

    def test_full_coin_verified_backup_alone_can_ack_outbox(self):
        a = first_block()
        b = ResearchHeader(a.block_id,sha256(PAYLOAD).digest(),a.target,START+60,1)
        posts = []
        def request(url,path,body=None):
            if body is not None:
                if url==online_node.URL:raise OSError("HTTP 507")
                posts.append(url)
                return {"cached":True,"id":a.block_id.hex() if len(posts)==1 else b.block_id.hex()}
            if url==online_node.URL:
                if path=="status":
                    return dict(STATUS,cache_limit=4096,cached_blocks=4096)
                self.assertEqual(path,"blocks?after=4096")
                return {"blocks":[]}
            self.assertEqual(url,online_node.PUBLIC_BACKUP_URL)
            if path=="status":
                return dict(STATUS,local_tip=a.block_id.hex(),local_height=1,journal_sequence=1)
            return {"blocks":[dict(frame(a,PAYLOAD,1),parent=a.parent.hex())] if path=="blocks?after=0" else []}
        with TemporaryDirectory() as folder, ResearchJournal(
                Path(folder)/"v2.sqlite3",online_node.GENESIS,online_node.GENESIS_TIME,
                online_node.INITIAL_TARGET,digest,pow_limit=online_node.POW_LIMIT) as journal:
            journal.accept(a.encode(),PAYLOAD,local_time=START+120)
            miner=online_node.CloudMinerRelay(online_node.URL)
            miner.coin_checked=True
            miner.cursors[miner.url]=4096
            miner.cached_blocks=None
            with patch.object(miner,"request",side_effect=request), patch.object(miner.discovery,"poll",return_value=None):
                self.assertTrue(miner.sync(journal,START+120))
                self.assertTrue(miner.backup_ready and miner.coin_full)
                journal.accept(b.encode(),PAYLOAD,local_time=START+120,enqueue=True)
                miner.flush_deliveries(journal)
                self.assertEqual(len(journal.pending_delivery()),1)
                miner.flush_deliveries(journal)
                self.assertEqual(journal.pending_delivery(),[])
                self.assertEqual(posts,[online_node.PUBLIC_BACKUP_URL]*2)

    def test_healthy_coin_still_checks_competing_backup(self):
        a = first_block()
        b = ResearchHeader(online_node.GENESIS, sha256(PAYLOAD).digest(), a.target, START, 1)
        c = ResearchHeader(b.block_id, sha256(PAYLOAD).digest(), a.target, START + 60, 2)
        def request(url, path, body=None):
            primary = url == online_node.URL
            if path == "status":
                return STATUS if primary else dict(STATUS, local_tip=c.block_id.hex(), local_height=2,
                                                   journal_sequence=2, cumulative_work="0")
            headers = [a] if primary else [b,c]
            rows = [dict(frame(h, PAYLOAD, i),parent=h.parent.hex()) for i,h in enumerate(headers,1)]
            return {"blocks": rows[int(path.split("=")[1]):]}
        with TemporaryDirectory() as folder, ResearchJournal(
                Path(folder)/"v2.sqlite3",online_node.GENESIS,online_node.GENESIS_TIME,
                online_node.INITIAL_TARGET,digest,pow_limit=online_node.POW_LIMIT) as journal:
            miner=online_node.CloudMinerRelay(online_node.URL)
            with patch.object(miner,"request",side_effect=request):
                self.assertTrue(miner.sync(journal,START+120))
                self.assertEqual(journal.chain.tip,c.block_id)
                self.assertEqual(miner.cursors[online_node.URL],1)
                self.assertEqual(miner.cursors[online_node.PUBLIC_BACKUP_URL],2)

    def test_launcher_starts_miner_without_cloud_preflight(self):
        with TemporaryDirectory() as folder:
            args = ["maxsave.online", "--mine", ADDRESS, "--data-dir", folder, "--light", "--threads", "1"]
            with patch.object(sys, "argv", args), \
                    patch.object(online_wallet.node, "api", side_effect=TimeoutError) as api, \
                    patch.object(online_wallet, "ensure_native") as ensure_native, \
                    patch.object(online.subprocess, "call", return_value=0) as spawn:
                self.assertEqual(online.main(), 0)
            api.assert_not_called()
            ensure_native.assert_called_once_with()
            self.assertIn(ADDRESS, spawn.call_args.args[0])
            self.assertEqual(spawn.call_args.args[0][-3:], ["--light", "--threads", "1"])

    def test_default_miner_continues_during_outage_and_delivers_after_recovery(self):
        self.run_outage_scenario(start_offline=False)

    def test_default_miner_restarts_with_validated_legacy_journal_while_offline(self):
        self.run_outage_scenario(start_offline=True)

    def test_default_cloud_checkpoint_skips_previously_verified_proofs_on_restart(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            native = root / "test-engine"
            native.write_bytes(b"test fingerprint")
            with ResearchJournal(root / "v2.sqlite3", online_node.GENESIS, online_node.GENESIS_TIME,
                                 online_node.INITIAL_TARGET, digest, pow_limit=online_node.POW_LIMIT) as journal:
                journal.accept(first_block().encode(), PAYLOAD, local_time=START)

            args = ["miner", "--native", str(native), "--address", ADDRESS,
                    "--data-dir", folder, "--wallet-data-dir", folder]
            with patch.object(sys, "argv", args), \
                    patch.object(online_node.CloudMinerRelay, "request", side_effect=TimeoutError), \
                    patch.object(online_node, "Verifier") as verifier, \
                    patch.object(online_node, "MiningScheduler") as scheduler:
                proof = verifier.return_value.__enter__.return_value
                proof.side_effect = digest
                scheduler.return_value.__enter__.return_value.set_job.side_effect = KeyboardInterrupt
                with redirect_stdout(StringIO()), self.assertRaises(KeyboardInterrupt):
                    online_node.main()
                proof.assert_called_once()
                proof.reset_mock()

                output = StringIO()
                with redirect_stdout(output), self.assertRaises(KeyboardInterrupt):
                    online_node.main()
                proof.assert_not_called()
                self.assertIn("authenticated checkpoint sequence 1", output.getvalue())
                self.assertIn("local provisional · height 1", output.getvalue())

    def test_native_timeout_during_outage_keeps_journal_and_retries_mining(self):
        self.run_outage_scenario(start_offline=False, interrupt_mining=True)

    def run_outage_scenario(self, *, start_offline, interrupt_mining=False):
        with TemporaryDirectory() as folder:
            journal_path = Path(folder) / "v2.sqlite3"
            header = first_block()
            relay_frames = [] if start_offline else [frame(header, PAYLOAD, 1)]
            delivered = []
            slices = []
            online = not start_offline
            interrupted = False
            job = None
            wall_clock = count(START + 120)
            monotonic_clock = count(0, 6)

            def open_journal():
                return ResearchJournal(journal_path, online_node.GENESIS, online_node.GENESIS_TIME,
                                       online_node.INITIAL_TARGET, digest, pow_limit=online_node.POW_LIMIT)

            if start_offline:
                with open_journal() as journal:
                    # A previous desktop version persisted this block before its POST.
                    journal.accept(header.encode(), PAYLOAD, local_time=START)

            def request(url, path, body=None):
                if url != online_node.URL or not online:
                    raise TimeoutError("relay unavailable")
                if path == "status":
                    return STATUS
                if path.startswith("blocks?after="):
                    return {"blocks": relay_frames[int(path.split("=")[1]):]}
                if path.startswith("mempool"):
                    return {"genesis": STATUS["genesis"], "packages": []}
                if path == "blocks":
                    raw = base64.b64decode(body["data"])
                    block = ResearchHeader.decode(raw[:120])
                    expected_parent = relay_frames[-1]["id"] if relay_frames else STATUS["genesis"]
                    self.assertEqual(block.parent.hex(), expected_parent)
                    delivered.append(block.block_id)
                    relay_frames.append(frame(block, raw[120:], len(relay_frames) + 1))
                    return {"id": block.block_id.hex(), "cached": True}
                self.fail("unexpected request " + path)

            def set_job(header, key):
                nonlocal job
                job = header
                miner.next_nonce = header.nonce

            def run_slice(budget):
                nonlocal online, interrupted
                if interrupt_mining and not online and not interrupted:
                    interrupted = True
                    miner.next_nonce += 2
                    raise TimeoutError("native response timeout")
                slices.append(online)
                if len(slices) == 1:
                    online = False
                if len(slices) == 2:
                    return SimpleNamespace(attempts=128, header=job)
                if len(slices) == 3:
                    self.assertEqual(delivered, [])
                    online = True
                if len(slices) == 4:
                    raise KeyboardInterrupt
                return SimpleNamespace(attempts=128, header=None, next_nonce=128)

            args = ["miner", "--native", "test-engine", "--address", ADDRESS,
                    "--data-dir", folder, "--wallet-data-dir", folder]
            output = StringIO()
            with patch.object(sys, "argv", args), redirect_stdout(output), \
                    patch.object(online_node.CloudMinerRelay, "request", side_effect=request), \
                    patch.object(online_node, "Verifier") as verifier, \
                    patch.object(online_node, "MiningScheduler") as scheduler, \
                    patch.object(online_node.time, "time", side_effect=wall_clock), \
                    patch.object(online_node.time, "monotonic", side_effect=monotonic_clock), \
                    patch.object(online_node.time, "sleep") as sleep:
                verifier.return_value.__enter__.return_value = digest
                miner = scheduler.return_value.__enter__.return_value
                miner.set_job.side_effect = set_job
                miner.run_slice.side_effect = run_slice
                with self.assertRaises(KeyboardInterrupt):
                    online_node.main()

            self.assertEqual(slices, [not start_offline, False, False, True])
            self.assertIn("loading local journal", output.getvalue())
            self.assertIn("initializing RandomX mining session", output.getvalue())
            if start_offline:
                self.assertIn("local journal replay · verified sequence 1", output.getvalue())
            else:
                self.assertIn("relay replay · processed sequence 1", output.getvalue())
            self.assertIn("mining verified local branch; rewards provisional", output.getvalue())
            self.assertIn("peer recovered · reconciled local branch", output.getvalue())
            if interrupt_mining:
                self.assertIn("RandomX mining interrupted · native response timeout · retry in 2s", output.getvalue())
                self.assertIn("130 hashes", output.getvalue())
                sleep.assert_called_once_with(2)
            with open_journal() as journal:
                active = journal.chain.active_path()
                self.assertEqual(len(active), 2)
                self.assertEqual(delivered, list(active if start_offline else active[1:]))
                self.assertEqual(journal.pending_delivery(), [])

    def test_default_miner_with_empty_journal_waits_for_bootstrap_while_offline(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            args = ["miner", "--native", "test-engine", "--address", ADDRESS,
                    "--data-dir", folder, "--wallet-data-dir", folder]
            with patch.object(sys, "argv", args), \
                    patch.object(online_node.CloudMinerRelay, "request", side_effect=TimeoutError), \
                    patch.object(online_node, "MiningScheduler") as scheduler, \
                    patch.object(online_node.time, "sleep", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    online_node.main()
                scheduler.assert_not_called()
