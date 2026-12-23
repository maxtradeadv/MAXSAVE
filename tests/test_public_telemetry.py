import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

path = Path(__file__).resolve().parents[1] / "research/mobile-miner/public-telemetry.py"
spec = importlib.util.spec_from_file_location("public_telemetry", path)
protocol = importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)

class PublicTelemetryTests(unittest.TestCase):
    def test_identity_persists_without_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "telemetry.key"
            first = protocol.identity(path)
            second = protocol.identity(path)
            self.assertEqual(first.public_key().public_bytes_raw(), second.public_key().public_bytes_raw())
            self.assertTrue(protocol.verify(protocol.sign(first, 450000, 1000), 1000))

    def test_tampering_wrong_network_and_expiration(self):
        key = protocol.Ed25519PrivateKey.generate()
        message = protocol.sign(key, 450000, 1000)
        self.assertFalse(protocol.verify(message, 1301))
        message["report"]["rate_milli_hs"] = 999999
        self.assertFalse(protocol.verify(message, 1000))
        message = protocol.sign(key, 450000, 1000)
        message["report"]["genesis"] = "a"*64
        self.assertFalse(protocol.verify(message, 1000))

    def test_replay_rate_limit_capacity_and_expiry(self):
        key = protocol.Ed25519PrivateKey.generate()
        second = protocol.Ed25519PrivateKey.generate()
        store = protocol.ResearchStore(capacity=1)
        def send(k,t):
            return store.ingest(json.dumps(protocol.sign(k,450000,t)).encode(),t)
        self.assertTrue(send(key,1000))
        self.assertFalse(send(key,1000))
        self.assertFalse(send(key,1059))
        self.assertFalse(send(key,1060))
        self.assertFalse(send(second,1060))
        self.assertFalse(store.ingest(b"x"*2049,1060))
        self.assertTrue(send(second,1000+protocol.RETENTION_SECONDS+1))
        self.assertEqual(len(store.rows),1)

    def test_no_wallet_authority_or_invalid_rates(self):
        key = protocol.Ed25519PrivateKey.generate()
        for value in (-1, True, 1.5, 10**15+1):
            self.assertFalse(protocol.verify(protocol.sign(key,value,1000),1000))
        message=protocol.sign(key,450000,1000)
        message["report"]["ledger_authority"]=True
        self.assertFalse(protocol.verify(message,1000))

    def test_stateless_admission_and_envelope_binding(self):
        gate=protocol.AdmissionGate(b"a"*32,bits=8)
        key=protocol.Ed25519PrivateKey.generate()
        raw=json.dumps(protocol.sign(key,450000,1000)).encode()
        challenge=gate.challenge(raw,1000)
        nonce=protocol.solve_challenge(challenge,65536)
        self.assertIsNotNone(nonce)
        self.assertTrue(gate.accepts(raw,challenge,nonce,1000))
        self.assertFalse(gate.accepts(raw+b" ",challenge,nonce,1000))
        self.assertFalse(gate.accepts(raw,challenge,nonce,1140))
        self.assertFalse(gate.accepts(raw,dict(challenge,bits=1),nonce,1000))
        self.assertFalse(protocol.AdmissionGate(b"b"*32,bits=8).accepts(raw,challenge,nonce,1000))
        store=protocol.AdmissionStore(gate,capacity=1)
        self.assertTrue(store.ingest_admitted(raw,challenge,nonce,1000))
        self.assertFalse(store.ingest_admitted(raw,challenge,nonce,1000))
        self.assertFalse(store.ingest_admitted(raw,challenge,-1,1000))
        self.assertFalse(store.ingest_admitted(b"x"*2049,challenge,nonce,1000))

    def test_admission_budget_bounds(self):
        with self.assertRaises(ValueError):
            protocol.AdmissionGate(b"x",bits=8)
        with self.assertRaises(ValueError):
            protocol.AdmissionGate(b"x"*32,bits=25)
        gate=protocol.AdmissionGate(b"x"*32,bits=8)
        with self.assertRaises(ValueError):
            protocol.solve_challenge(gate.challenge(b"test",1000),0)
        with self.assertRaises(ValueError):
            protocol.solve_challenge(gate.challenge(b"test",1000),2**24+1)

    def test_independent_relay_seed_policy(self):
        self.assertEqual(protocol.relay_seeds(["https://relay-a.example/","https://relay-b.example:8443","https://relay-a.example:443"]),["https://relay-a.example","https://relay-b.example:8443"])
        for value in ("http://relay.example","https://user@relay.example","https://relay.example/api","https://relay.example?token=x","https://relay.example:1234"):
            with self.assertRaises(ValueError):
                protocol.relay_seeds([value])

    def test_cross_relay_deduplication_and_conflicts(self):
        a=protocol.Ed25519PrivateKey.generate()
        b=protocol.Ed25519PrivateKey.generate()
        old=protocol.sign(a,450000,1000)
        new=protocol.sign(a,500000,1060)
        other=protocol.sign(b,300000,1060)
        merged=protocol.merge_signed_snapshots([[old,other],[new,other]],1060)
        self.assertEqual(merged["observed_identities"],2)
        self.assertEqual(merged["rate_milli_hs"],800000)
        self.assertFalse(merged["ledger_authority"])
        conflict=protocol.sign(a,999000,1060)
        for snapshots in ([[new,other],[conflict]],[[conflict],[other,new]]):
            merged=protocol.merge_signed_snapshots(snapshots,1060)
            self.assertEqual(merged["observed_identities"],1)
            self.assertEqual(merged["conflicts"],1)
            self.assertEqual(merged["rate_milli_hs"],300000)
        newer=protocol.sign(a,600000,1120)
        self.assertEqual(protocol.merge_signed_snapshots([[new,conflict],[newer]],1120)["rate_milli_hs"],600000)
        self.assertEqual(protocol.merge_signed_snapshots([[old]],1000+protocol.RETENTION_SECONDS+1)["observed_identities"],0)
        with self.assertRaises(ValueError):
            protocol.merge_signed_snapshots([[new],[other]],1060,capacity=1)

    def test_disk_relay_persistence_pagination_and_capacity(self):
        gate=protocol.AdmissionGate(b"a"*32,bits=8)
        keys=[protocol.Ed25519PrivateKey.generate() for _ in range(3)]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"reports.sqlite3"
            store=protocol.DiskRelayStore(path,gate,capacity=2)
            def send(key,t):
                raw=json.dumps(protocol.sign(key,450000,t)).encode()
                challenge=gate.challenge(raw,t)
                nonce=protocol.solve_challenge(challenge,65536)
                self.assertIsNotNone(nonce)
                return store.ingest(raw,challenge,nonce,t)
            try:
                self.assertTrue(send(keys[0],1000))
                self.assertTrue(send(keys[1],1000))
                self.assertFalse(send(keys[2],1000))
                self.assertFalse(send(keys[0],1000))
                page=store.page(1000,limit=1)
                self.assertEqual(len(page["reports"]),1)
                self.assertIsNotNone(page["next_cursor"])
                next_page=store.page(1000,after=page["next_cursor"],limit=1)
                self.assertEqual(len(next_page["reports"]),1)
                self.assertIsNone(next_page["next_cursor"])
                self.assertEqual(protocol.merge_signed_snapshots([page["reports"],next_page["reports"]],1000)["observed_identities"],2)
            finally:
                store.close()
            store=protocol.DiskRelayStore(path,gate,capacity=2)
            try:
                self.assertEqual(len(store.page(1000)["reports"]),2)
                self.assertFalse(send(keys[0],1000))
                self.assertEqual(len(store.page(1400)["reports"]),2)
                expiry=1000+protocol.RETENTION_SECONDS+1
                self.assertTrue(send(keys[2],expiry))
                self.assertEqual(len(store.page(expiry)["reports"]),1)
                with self.assertRaises(ValueError):
                    store.page(1900,limit=257)
                with self.assertRaises(ValueError):
                    store.page(1900,after="bad")
            finally:
                store.close()
            with self.assertRaises(ValueError):
                protocol.DiskRelayStore(path,gate,shard=1,shard_count=2)

    def test_disk_relay_shard_ownership(self):
        gate=protocol.AdmissionGate(b"b"*32,bits=8)
        key=protocol.Ed25519PrivateKey.generate()
        raw=json.dumps(protocol.sign(key,1000,1000)).encode()
        challenge=gate.challenge(raw,1000)
        nonce=protocol.solve_challenge(challenge,65536)
        self.assertIsNotNone(nonce)
        owner=int(key.public_key().public_bytes_raw().hex()[:8],16)%2
        with tempfile.TemporaryDirectory() as directory:
            for shard in range(2):
                store=protocol.DiskRelayStore(Path(directory)/str(shard),gate,shard=shard,shard_count=2)
                try:
                    self.assertEqual(store.ingest(raw,challenge,nonce,1000),shard==owner)
                finally:
                    store.close()

    def test_signed_relay_discovery_and_failover(self):
        a=protocol.Ed25519PrivateKey.generate()
        b=protocol.Ed25519PrivateKey.generate()
        origins=["https://relay-a.example","https://relay-b.example","https://relay-c.example"]
        da=protocol.relay_descriptor(a,origins[0],0,1,1000)
        db=protocol.relay_descriptor(b,origins[1],0,1,1000)
        self.assertIsNotNone(protocol.verify_descriptor(da,origins[0],1000))
        self.assertIsNone(protocol.verify_descriptor(da,origins[1],1000))
        self.assertIsNone(protocol.verify_descriptor(da,origins[0],1300))
        forged=json.loads(json.dumps(da))
        forged["descriptor"]["shard_count"]=2
        self.assertIsNone(protocol.verify_descriptor(forged,origins[0],1000))
        calls=[]
        def fetch(origin):
            calls.append(origin)
            if origin==origins[2]:
                raise OSError("relay offline")
            return json.dumps(da if origin==origins[0] else db).encode()
        found=protocol.discover_relays(origins,fetch,1000)
        self.assertEqual(calls,origins)
        self.assertEqual(len(found),2)
        worker="a"*64
        selected=protocol.select_relays(worker,found)
        self.assertEqual(set(selected),set(origins[:2]))
        self.assertEqual(selected,protocol.select_relays(worker,list(reversed(found))))
        self.assertEqual(protocol.select_relays(worker,found[1:]),[origins[1]])

    def test_relay_replica_key_deduplication_and_shard(self):
        key=protocol.Ed25519PrivateKey.generate()
        worker="a"*64
        owner=int(worker[:8],16)%2
        descriptors=[]
        for host,shard in (("a",owner),("b",owner),("c",1-owner)):
            origin="https://relay-"+host+".example"
            env=protocol.relay_descriptor(key,origin,shard,2,1000)
            descriptors.append(protocol.verify_descriptor(env,origin,1000))
        selected=protocol.select_relays(worker,descriptors)
        self.assertEqual(len(selected),1)
        self.assertIn(selected[0],["https://relay-a.example","https://relay-b.example"])
        self.assertEqual(protocol.select_relays(worker,descriptors[2:]),[])

    def test_desktop_reporter_failover_and_nonblocking_queue(self):
        from unittest.mock import patch
        import threading
        origins=["https://relay-a.example","https://relay-b.example","https://relay-c.example"]
        gate=protocol.AdmissionGate(b"z"*32,bits=8)
        descriptors={origin:json.dumps(protocol.relay_descriptor(protocol.Ed25519PrivateKey.generate(),origin,0,1,1000)).encode() for origin in origins}
        class Transport:
            def __init__(self):
                self.calls=[]
                self.reports=[]
            def descriptor(self,origin):
                return descriptors[origin]
            def challenge(self,origin,raw):
                self.calls.append(origin)
                if len(self.calls)==1:
                    raise OSError("offline")
                return gate.challenge(raw,1000)
            def submit(self,origin,raw,challenge,nonce):
                if not gate.accepts(raw,challenge,nonce,1000):
                    return False
                envelope=json.loads(raw)
                if not protocol.verify(envelope,1000):
                    return False
                self.reports.append(envelope)
                return True
        transport=Transport()
        reporter=protocol.DesktopReporter(protocol.Ed25519PrivateKey.generate(),origins,transport,clock=lambda:1000,monotonic=lambda:0)
        try:
            accepted=reporter.deliver(456000)
            self.assertEqual(len(accepted),2)
            self.assertEqual(len(transport.calls),3)
            self.assertEqual(protocol.merge_signed_snapshots([transport.reports],1000)["rate_milli_hs"],456000)
            entered=threading.Event()
            release=threading.Event()
            def blocked(rate):
                entered.set()
                release.wait(2)
            with patch.object(reporter,"deliver",side_effect=blocked):
                self.assertTrue(reporter.offer(456000))
                self.assertTrue(entered.wait(1))
                self.assertFalse(reporter.offer(457000))
                self.assertFalse(reporter.offer(-1))
                release.set()
                reporter.pending.join()
        finally:
            reporter.close()
        self.assertFalse(reporter.offer(456000))

    def test_desktop_retry_after_failure_and_fresh_sample_after_sleep(self):
        from unittest.mock import patch
        mono=[0]
        wall=[1000]
        def advance(seconds,wall_extra=0):
            mono[0]+=seconds
            wall[0]+=seconds+wall_extra
        origins=["https://relay-a.example"]
        reporter=protocol.DesktopReporter(protocol.Ed25519PrivateKey.generate(),origins,object(),
            clock=lambda:wall[0],monotonic=lambda:mono[0])
        try:
            with patch.object(reporter,"deliver",side_effect=[[],[],origins,origins]) as deliver:
                def attempt(rate):
                    self.assertTrue(reporter.offer(rate))
                    reporter.pending.join()
                attempt(1000)
                advance(59)
                self.assertFalse(reporter.offer(2000))
                advance(1)
                attempt(3000)
                advance(299)
                self.assertFalse(reporter.offer(4000))
                advance(1)
                attempt(5000)
                self.assertEqual(deliver.call_count,3)
                # During sleep wall time advances but monotonic may not.
                advance(1,3600)
                self.assertFalse(reporter.offer(6000))
                advance(59)
                self.assertFalse(reporter.offer(7000))
                advance(1)
                attempt(8000)
                self.assertEqual(deliver.call_args.args,(8000,))
                self.assertFalse(reporter.offer(9000))
                self.assertEqual(deliver.call_count,4)
        finally:
            reporter.close()

    def test_loopback_http_end_to_end(self):
        import threading
        from urllib.error import HTTPError
        http_path=Path(__file__).resolve().parents[1]/"research/mobile-miner/public-telemetry-http.py"
        http_spec=importlib.util.spec_from_file_location("public_telemetry_http",http_path)
        http=importlib.util.module_from_spec(http_spec)
        http_spec.loader.exec_module(http)
        origins=["https://relay-a.example","https://relay-b.example"]
        with tempfile.TemporaryDirectory() as directory:
            servers=[]
            threads=[]
            try:
                for i,origin in enumerate(origins):
                    server=http.ResearchServer(origin,Path(directory)/str(i),protocol.Ed25519PrivateKey.generate(),protocol.AdmissionGate(bytes([i+1])*32,bits=8),clock=lambda:1000)
                    servers.append(server)
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    threads.append(thread)
                transport=http.LoopbackTransport({origin:server.server_port for origin,server in zip(origins,servers)})
                reporter=protocol.DesktopReporter(protocol.Ed25519PrivateKey.generate(),origins,transport,clock=lambda:1000)
                try:
                    self.assertEqual(set(reporter.deliver(456000)),set(origins))
                    pages=[transport.page(origin)["reports"] for origin in origins]
                    for origin in origins:
                        snap=json.loads(transport.request(origin,"/telemetry/v1/snapshot?limit=20",limit=262144))
                        self.assertEqual(snap["reports"],pages[0])
                        self.assertEqual(snap["observed_at"],1000)
                        self.assertFalse(snap["ledger_authority"])
                    self.assertEqual([len(p) for p in pages],[1,1])
                    merged=protocol.merge_signed_snapshots(pages,1000)
                    self.assertEqual(merged["observed_identities"],1)
                    self.assertEqual(merged["rate_milli_hs"],456000)
                    with self.assertRaises(HTTPError) as error:
                        transport.request(origins[0],"/telemetry/v1/submit",b"{}")
                    self.assertEqual(error.exception.code,400)
                    error.exception.close()
                    with self.assertRaises(HTTPError) as error:
                        transport.request(origins[0],"/telemetry/v1/reports?limit=257")
                    self.assertEqual(error.exception.code,400)
                    error.exception.close()
                    servers[0].shutdown()
                    servers[0].server_close()
                    reporter.clock=lambda:4600
                    servers[1].clock=lambda:4600
                    self.assertEqual(reporter.deliver(1500),[origins[1]])
                    self.assertEqual(transport.page(origins[1])["reports"][0]["report"]["rate_milli_hs"],1500)
                finally:
                    reporter.close()
            finally:
                for server in servers:
                    server.shutdown()
                    server.server_close()
                for thread in threads:
                    thread.join(5)

    def test_transactional_count_migrates_and_bounds_cleanup(self):
        import sqlite3
        gate=protocol.AdmissionGate(b"a"*32,bits=8)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"legacy.sqlite3"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE reports(identity TEXT PRIMARY KEY, stamp INTEGER NOT NULL, envelope BLOB NOT NULL) WITHOUT ROWID")
                db.executemany("INSERT INTO reports VALUES(?,?,?)",[(format(i,"064x"),1000,b"{}") for i in range(300)])
            db.close()
            store=protocol.DiskRelayStore(path,gate,capacity=301)
            try:
                self.assertEqual(store.db.execute("SELECT count FROM report_count").fetchone()[0],300)
                key=protocol.Ed25519PrivateKey.generate()
                def send(t):
                    raw=json.dumps(protocol.sign(key,450000,t)).encode()
                    challenge=gate.challenge(raw,t)
                    nonce=protocol.solve_challenge(challenge,65536)
                    self.assertIsNotNone(nonce)
                    self.assertLess(nonce,2**53)
                    return store.ingest(raw,challenge,nonce,t)
                expiry=1000+protocol.RETENTION_SECONDS+1
                self.assertTrue(send(expiry))
                self.assertEqual(store.db.execute("SELECT count FROM report_count").fetchone()[0],45)
                self.assertTrue(send(expiry+3600))
                self.assertEqual(store.db.execute("SELECT count FROM report_count").fetchone()[0],1)
                self.assertFalse(send(expiry+3600))
                self.assertEqual(store.db.execute("SELECT count FROM report_count").fetchone()[0],1)
                store.db.execute("BEGIN")
                store.db.execute("DELETE FROM reports")
                store.db.execute("ROLLBACK")
                self.assertEqual(store.db.execute("SELECT count FROM report_count").fetchone()[0],1)
            finally:
                store.close()
            store=protocol.DiskRelayStore(path,gate,capacity=301)
            try:
                self.assertEqual(store.db.execute("SELECT count FROM report_count").fetchone()[0],1)
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0],1)
            finally:
                store.close()

    def test_hourly_retention_keeps_block_claims(self):
        history_path=Path(__file__).resolve().parents[1]/"research/mobile-miner/public-telemetry-history.py"
        spec=importlib.util.spec_from_file_location("public_telemetry_history",history_path)
        history=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(history)
        key=protocol.Ed25519PrivateKey.generate()
        worker=key.public_key().public_bytes_raw().hex()
        claim=history.sign_block_claim(key,"a"*64,"b"*64)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"history.sqlite3"
            store=history.HourlyHistory(path)
            try:
                self.assertTrue(store.ingest_claim(claim))
                self.assertFalse(store.ingest_claim(claim))
                forged=json.loads(json.dumps(claim))
                forged["report"]["block_id"]="c"*64
                self.assertFalse(store.ingest_claim(forged))
                start=3600*1000
                for i in range(73):
                    t=start+i*3600
                    report=protocol.sign(key,456000,t)
                    self.assertTrue(store.ingest_rate(report,t))
                    self.assertFalse(store.ingest_rate(report,t))
                rows=store.samples(worker,t)
                self.assertEqual(len(rows),72)
                self.assertEqual(rows[0]["report"]["timestamp"],start+3600)
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM hourly").fetchone()[0],72)
                self.assertEqual(store.claims_for("a"*64),[claim])
            finally:
                store.close()
            store=history.HourlyHistory(path)
            try:
                self.assertEqual(store.samples(worker,t+72*3600),[])
                self.assertEqual(store.claims_for("a"*64),[claim])
            finally:
                store.close()

    def test_desktop_block_log_attribution_requires_unique_committed_payload(self):
        import sqlite3
        import hashlib
        path=Path(__file__).resolve().parents[1]/"research/mobile-miner/desktop-block-history.py"
        spec=importlib.util.spec_from_file_location("desktop_history",path)
        desktop=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(desktop)
        address="a"*64
        payload=json.dumps([address,0,[]],separators=(",",":")).encode()
        raw=b"MSVPOW02"+bytes(32)+hashlib.sha256(payload).digest()+bytes(48)
        block_id=hashlib.sha256(hashlib.sha256(raw).digest()).digest()
        line="accepted block 12 · "+block_id.hex()[:12]+" · Dust"
        db=sqlite3.connect(":memory:")
        try:
            db.execute("CREATE TABLE lab_blocks(block_id BLOB UNIQUE,raw BLOB,payload BLOB)")
            db.execute("INSERT INTO lab_blocks VALUES(?,?,?)",(block_id,raw,payload))
            self.assertEqual(desktop.resolve_claim(line,db,address),block_id.hex())
            self.assertIsNone(desktop.resolve_claim(line,db,"b"*64))
            self.assertIsNone(desktop.resolve_claim("new block "+block_id.hex()[:12],db,address))
            db.execute("UPDATE lab_blocks SET payload=?",(b"[]",))
            self.assertIsNone(desktop.resolve_claim(line,db,address))
            db.execute("UPDATE lab_blocks SET payload=?",(payload,))
            collision=block_id[:6]+bytes(26)
            db.execute("INSERT INTO lab_blocks VALUES(?,?,?)",(collision,raw,payload))
            self.assertIsNone(desktop.resolve_claim(line,db,address))
        finally:
            db.close()

    def test_public_https_rejects_nonpublic_dns_and_unconfigured_relays(self):
        import socket
        from unittest.mock import patch
        path=Path(__file__).resolve().parents[1]/"research/mobile-miner/public-telemetry-https.py"
        spec=importlib.util.spec_from_file_location("public_https",path)
        https=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(https)
        def answer(ip):
            return (socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",(ip,443))
        def resolver(*args,**kwargs):
            return [answer("93.184.216.34")]
        self.assertEqual(https.public_addresses("relay.example",443,resolver)[0][3],("93.184.216.34",443))
        for ip in ("127.0.0.1","10.0.0.1","169.254.169.254","192.168.1.1","100.64.0.1","224.0.0.1"):
            with self.assertRaises(ValueError):
                https.public_addresses("relay.example",443,lambda *a,**k:[answer("93.184.216.34"),answer(ip)])
        client=https.PublicHTTPS(["https://relay.example"],resolver)
        with self.assertRaises(ValueError):
            client.descriptor("https://unknown.example")
        with patch.object(https.socket,"socket") as create,patch.object(https.ssl,"create_default_context") as context:
            conn=https.PinnedHTTPS("relay.example",443,https.public_addresses("relay.example",443,resolver))
            conn.connect()
            create.return_value.connect.assert_called_once_with(("93.184.216.34",443))
            context.return_value.wrap_socket.assert_called_once_with(create.return_value,server_hostname="relay.example")
        for error in (socket.timeout(),socket.gaierror(11001,"lookup failed")):
            with patch.object(client,"_request",side_effect=[error,b"{}"]) as request:
                self.assertEqual(client.descriptor("https://relay.example"),b"{}")
                self.assertEqual(request.call_count,2)
        with patch.object(https,"PinnedHTTPS") as factory:
            response=factory.return_value.getresponse.return_value.__enter__.return_value
            response.status=302
            with self.assertRaises(OSError):
                client.descriptor("https://relay.example")
            response.status=200
            response.getheader.side_effect=lambda name,default=None:{"Content-Type":"application/json","Content-Length":"2049"}.get(name,default)
            with self.assertRaises(ValueError):
                client.descriptor("https://relay.example")
            response.getheader.side_effect=lambda name,default=None:{"Content-Type":"application/json","Content-Length":"2"}.get(name,default)
            response.read.return_value=b"{}"
            self.assertEqual(client.descriptor("https://relay.example"),b"{}")

    def test_trial_export_contains_only_signed_matching_wallet_claims(self):
        path=Path(__file__).resolve().parents[1]/"research/mobile-miner/export-device-claims.py"
        spec=importlib.util.spec_from_file_location("trial_export",path)
        exporter=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        h=exporter.history
        key=protocol.Ed25519PrivateKey.generate()
        with tempfile.TemporaryDirectory() as directory:
            database=Path(directory)/"claims.sqlite3"
            store=h.HourlyHistory(database)
            claim=h.sign_block_claim(key,"a"*64,"b"*64)
            try:
                self.assertTrue(store.ingest_claim(claim))
                self.assertTrue(store.ingest_claim(h.sign_block_claim(key,"c"*64,"d"*64)))
                bundle=exporter.export_claims(database,"b"*64)
                self.assertEqual(bundle,{"schema":1,"genesis":protocol.GENESIS,"address":"b"*64,"claims":[claim]})
                self.assertEqual(exporter.export_claims(database,"e"*64)["claims"],[])
                store.db.execute("UPDATE claims SET envelope=? WHERE block_id=?",(b"{}", "a"*64))
                store.db.commit()
                with self.assertRaises(ValueError):
                    exporter.export_claims(database,"b"*64)
            finally:
                store.close()

    def test_peer_only_runtime_never_creates_cloud_telemetry(self):
        from unittest.mock import patch
        runtime_path=Path(__file__).resolve().parents[1]/"research/mobile-miner/public_telemetry_runtime.py"
        spec=importlib.util.spec_from_file_location("telemetry_runtime_test",runtime_path)
        runtime=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runtime)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(runtime,"_load",side_effect=AssertionError("Cloud telemetry initialized")):
                self.assertIsNone(runtime.create_reporter(directory,allow_cloudflare=False))
            self.assertEqual(list(Path(directory).iterdir()),[])

    def test_public_wallet_association_signed_and_tamper_rejected(self):
        key=protocol.Ed25519PrivateKey.generate()
        old=protocol.sign(key,456000,1000)
        scoped=protocol.sign(key,456000,1000,"iMac","a"*64)
        self.assertTrue(protocol.verify(old,1000))
        self.assertTrue(protocol.verify(scoped,1000))
        self.assertEqual(scoped["report"]["schema"],2)
        self.assertEqual(scoped["report"]["wallet"],"a"*64)
        scoped["report"]["wallet"]="b"*64
        self.assertFalse(protocol.verify(scoped,1000))
        with self.assertRaises(ValueError):
            protocol.sign(key,456000,1000,"iMac","not-a-wallet")

    def test_desktop_local_claims_persist_without_network(self):
        from unittest.mock import patch
        runtime_path=Path(__file__).resolve().parents[1]/"research/mobile-miner/public_telemetry_runtime.py"
        spec=importlib.util.spec_from_file_location("claim_runtime_test",runtime_path)
        runtime=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runtime)
        with tempfile.TemporaryDirectory() as directory:
            with patch("socket.create_connection",side_effect=AssertionError("Unexpected network")):
                recorder=runtime.LocalClaimRecorder(directory)
                try:
                    self.assertTrue(recorder.record("a"*64,"b"*64))
                    self.assertFalse(recorder.record("a"*64,"b"*64))
                    key=recorder.key.public_key().public_bytes_raw()
                finally:recorder.close()
                recorder=runtime.LocalClaimRecorder(directory)
                try:
                    self.assertEqual(recorder.key.public_key().public_bytes_raw(),key)
                    self.assertEqual(recorder.db.execute("SELECT COUNT(*) FROM claims").fetchone()[0],1)
                    envelope=json.loads(recorder.db.execute("SELECT envelope FROM claims").fetchone()[0])
                    self.assertTrue(recorder.history.verify_block_claim(envelope))
                finally:recorder.close()
