import importlib.util
import json
from pathlib import Path
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "research/mobile-miner/imac-relay-bridge.py"
spec = importlib.util.spec_from_file_location("imac_bridge", path)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class ImacTelemetryTests(unittest.TestCase):
    def test_authenticated_ephemeral_storage(self):
        token = "a" * 64
        with bridge.BridgeServer(token, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def call(method="GET", report=None, auth=token, query=""):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        headers = {"Authorization": "Bearer " + auth}
                        body = json.dumps(report).encode() if report is not None else None
                        conn.request(method, "/api/v2/monitor-telemetry"+query, body, headers)
                        res = conn.getresponse()
                        return res.status, json.loads(res.read())
                    finally:
                        conn.close()
                now = int(time.time())
                report = dict(schema=1, source="miner-reported", ledger_authority=False,
                              worker="iMac", address="b"*64, timestamp=now, total_hashes=500,
                              rate_10s=500, rate_60s=None, rate_15m=None, peak_hs=520)
                with patch.object(bridge, "relay_request", side_effect=AssertionError("Never access native relay")):
                    self.assertEqual(call(auth="c"*64)[0], 401)
                    self.assertEqual(call(query="?x=1")[0], 400)
                    self.assertEqual(call("POST", dict(report, total_hashes=-1))[0], 400)
                    self.assertEqual(call("POST", dict(report, timestamp=now-301))[0], 400)
                    self.assertEqual(call("POST", report)[0], 200)
                    self.assertEqual(call("POST", report)[0], 429)
                    status, snapshot = call()
                    self.assertEqual(status, 200)
                    self.assertFalse(snapshot["ledger_authority"])
                    self.assertEqual(snapshot["workers"][0]["rate_10s"], 500)
                    with patch.object(bridge.time, "time", return_value=now+901):
                        self.assertEqual(call()[1]["workers"], [])
            finally:
                server.shutdown()
                thread.join(5)

    def test_direct_credentials_are_scoped(self):
        with bridge.BridgeServer("a"*64, port=0, telemetry_tokens={"GET":"b"*64,"POST":"c"*64}) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def call(method, path, token, headers=None):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        conn.request(method, path, headers=dict(headers or {}, Authorization="Bearer "+token))
                        res = conn.getresponse()
                        return res.status, dict(res.getheaders()), res.read()
                    finally:
                        conn.close()
                route = "/api/v2/monitor-telemetry"
                self.assertEqual(call("GET", route, "b"*64)[0], 200)
                self.assertEqual(call("GET", route, "c"*64)[0], 401)
                self.assertEqual(call("POST", route, "b"*64)[0], 401)
                self.assertEqual(call("POST", route, "c"*64)[0], 400)
                self.assertEqual(call("GET", "/api/v2/status", "b"*64)[0], 401)
                self.assertEqual(call("GET", "/api/v2/status", "c"*64)[0], 401)
                headers = {"Origin":"https://mobile.maxsave.workers.dev",
                           "Access-Control-Request-Method":"GET",
                           "Access-Control-Request-Headers":"authorization"}
                self.assertEqual(call("OPTIONS", route, "", headers)[0], 204)
                headers["Origin"] = "https://example.invalid"
                self.assertEqual(call("OPTIONS", route, "", headers)[0], 403)
            finally:
                server.shutdown()
                thread.join(5)

    def test_standalone_assets_do_not_expose_telemetry(self):
        with bridge.BridgeServer("a"*64, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for path, status in (("/monitor/",200),("/monitor/?utm_source=chatgpt.com",200),("/monitor/telemetry.js",200),("/monitor/telemetry.js?v=1",200),("/monitor/telemetry.css",200),("/api/v2/monitor-telemetry",401),("/api/v2/monitor-telemetry?utm_source=chatgpt.com",401),("/monitor/unknown?utm_source=chatgpt.com",401)):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        conn.request("GET",path)
                        res = conn.getresponse()
                        self.assertEqual(res.status,status)
                        body=res.read()
                        self.assertNotIn(b"a"*64,body)
                        if status==200:
                            self.assertIn("default-src 'none'",res.getheader("Content-Security-Policy"))
                            if path.endswith(".css"):
                                self.assertTrue(res.getheader("Content-Type").startswith("text/css"))
                                self.assertIn("style-src 'self'",res.getheader("Content-Security-Policy"))
                    finally:
                        conn.close()
            finally:
                server.shutdown()
                thread.join(5)


class PublicDiskTelemetryTests(unittest.TestCase):
    def test_signed_hourly_retention_restart_and_wallet(self):
        import tempfile
        import hashlib
        from urllib.parse import urlsplit
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key=Ed25519PrivateKey.generate()
        identity=key.public_key().public_bytes_raw().hex()
        wallet="b"*64
        token="a"*64
        base=1800000000//3600*3600+100
        with tempfile.TemporaryDirectory() as directory:
            store=bridge.LocalPublicTelemetry(Path(directory),token)
            def call(op,now,body=b"",method="GET",query=""):
                return store.handle(method,urlsplit("/telemetry/v1/"+op+query),body,now)
            def envelope(now,rate=500000,address=wallet):
                r=dict(schema=2,genesis=bridge.GENESIS,identity=identity,wallet=address,
                       timestamp=now,rate_milli_hs=rate,device="iMac",source="miner-reported",ledger_authority=False)
                return bridge.public_json(dict(report=r,signature=key.sign(b"MAXSAVE/public-telemetry/v1\x00"+bridge.public_json(r)).hex()))
            def submission(raw,now):
                status,g=call("challenge",now,raw,"POST")
                self.assertEqual(status,200)
                for n in range(100000):
                    if int.from_bytes(hashlib.sha256(bytes.fromhex(g["tag"])+n.to_bytes(8,"big")).digest(),"big")<1<<246:break
                else:self.fail("admission work exhausted")
                return bridge.public_json(dict(raw=raw.decode("ascii"),challenge=g,nonce=n))
            self.assertEqual(call("snapshot",base)[1]["observed_identities"],0)
            raw=envelope(base)
            payload=submission(raw,base)
            self.assertEqual(call("submit",base,payload,"POST")[0],200)
            # Previously empty snapshot reflects committed report without a rescan.
            with patch.object(store,"connection",side_effect=AssertionError("Unexpected SQLite rescan")):
                status,fresh=call("snapshot",base+1,query="?wallet="+wallet)
                self.assertEqual(status,200)
                self.assertEqual(fresh["observed_identities"],1)
                self.assertEqual(fresh["rate_milli_hs"],"500000")
                self.assertEqual(fresh["reports"][0]["report"]["identity"],identity)
                self.assertEqual(call("snapshot",base+1,query="?wallet="+"c"*64)[1]["reports"],[])
            self.assertEqual(call("submit",base,payload,"POST")[0],429)
            self.assertEqual(call("challenge",base,raw.replace(b"500000",b"600000"),"POST")[0],400)
            self.assertEqual(call("submit",base+180,payload,"POST")[0],400)
            other="c"*64
            for delta,address,expected in [(60,other,200),(61,other,429),(62,wallet,429),(63,"d"*64,429)]:
                stamp=base+delta
                body=submission(envelope(stamp,address=address),stamp)
                self.assertEqual(call("submit",stamp,body,"POST")[0],expected)
            self.assertEqual(call("snapshot",base+64,query="?wallet="+wallet)[1]["reports"],[])
            self.assertEqual(call("snapshot",base+64,query="?wallet="+other)[1]["active_identities"],1)
            for address in (wallet,other):
                query="?identity="+identity+"&wallet="+address
                rows=call("history",base+64,query=query)[1]["samples"]
                self.assertEqual([x["envelope"]["report"]["wallet"] for x in rows],[address])
            for i in range(1,75):
                now=base+i*3600
                self.assertEqual(call("submit",now,submission(envelope(now),now),"POST")[0],200)
            now=base+74*3600
            store=bridge.LocalPublicTelemetry(Path(directory),token)
            status,data=call("snapshot",now,query="?wallet="+wallet)
            self.assertEqual(status,200)
            self.assertEqual(data["observed_identities"],1)
            self.assertEqual(data["rate_milli_hs"],"500000")
            self.assertEqual(call("snapshot",now,query="?wallet="+"c"*64)[1]["reports"],[])
            samples=call("history",now,query="?identity="+identity)[1]["samples"]
            self.assertEqual(len(samples),72)
            self.assertEqual(samples[0]["timestamp"],base+3*3600)
            self.assertEqual(samples[-1]["timestamp"],now)
            self.assertEqual(call("snapshot",now,query="?token=secret")[0],400)
            self.assertEqual(call("snapshot",now+4560)[1]["active_identities"],1)
            expired=call("snapshot",now+4561)[1]
            self.assertEqual((expired["active_identities"],expired["rate_milli_hs"],expired["observed_identities"]),(0,"0",1))
            self.assertEqual(call("snapshot",now+72*3600)[1]["observed_identities"],0)
            with store.connection() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM samples").fetchone()[0],0)

    def test_public_bridge_auth_and_slot_limit(self):
        with bridge.BridgeServer("a"*64,port=0) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def call(token):
                    conn=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                    try:
                        conn.request("GET","/telemetry/v1/snapshot",headers={"Authorization":"Bearer "+token})
                        res=conn.getresponse()
                        res.read()
                        return res.status
                    finally:conn.close()
                self.assertEqual(call("b"*64),401)
                server.public_slots.acquire()
                server.public_slots.acquire()
                try:self.assertEqual(call("a"*64),429)
                finally:
                    server.public_slots.release()
                    server.public_slots.release()
            finally:
                server.shutdown()
                thread.join(5)
