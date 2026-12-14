import importlib.util
import json
import sys,unittest
from base64 import b64decode, b64encode
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep, time
from urllib.error import HTTPError
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_service import PeerService
from peer_discovery import CommunityDiscovery
from peer_v2 import PeerClient, PUBLIC_BACKUP_URL
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from maxsave.ledger import encode_payload
from maxsave.local import create_wallet
from maxsave.online_wallet import OnlineSession, node
from maxsave.wallet import Wallet

class WalletPeerTransportTest(unittest.TestCase):
    @staticmethod
    def load_bridge():
        path = Path(__file__).resolve().parents[1]/"research/mobile-miner/imac-relay-bridge.py"
        spec = importlib.util.spec_from_file_location("imac_relay_bridge", path)
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        return bridge

    def test_bridge_probe_waits_past_launchagent_throttle_and_reports_stage(self):
        bridge = self.load_bridge()
        status = {"genesis": bridge.GENESIS, "database_ok": True}
        with patch.object(bridge, "check_bridge", side_effect=[RuntimeError("port 18448 · branch · HTTP 404"), status]), \
                patch.object(bridge.time, "monotonic", side_effect=[0, 16]), \
                patch.object(bridge.time, "sleep") as sleep:
            self.assertEqual(bridge.wait_for_bridge("a"*64), status)
            sleep.assert_called_once_with(2)
        with patch.object(bridge, "relay_request", return_value=(404,b"{}")), \
                self.assertRaisesRegex(RuntimeError, "port 18444 · branch · HTTP 404"):
            bridge.check_health(bridge.UPSTREAM_PORT, "branch")

    def test_monitor_history_bridge_route(self):
        bridge=self.load_bridge()
        token="a"*64
        base="/api/v2/monitor-history"
        with bridge.BridgeServer(token,port=0,upstream_port=18444) as gateway:
            thread=Thread(target=gateway.serve_forever,daemon=True)
            thread.start()
            try:
                request=bridge.relay_request
                with patch.object(bridge,"relay_request",return_value=(200,b'{"schema":1}')) as upstream:
                    for period in ("1h","3h","24h","7d","30d","all"):
                        for suffix in ("","&wallet="+"b"*64):
                            path=base+"?period="+period+suffix
                            self.assertEqual(request("GET",path,None,gateway.server_port,token)[0],200)
                            upstream.assert_called_with("GET",path,None,18444)
                    count=upstream.call_count
                    for query in ("","?period=bad","?period=all&wallet=x","?period=all&extra=1","?period=all&period=1h"):
                        self.assertEqual(request("GET",base+query,None,gateway.server_port,token)[0],400)
                    self.assertEqual(request("GET",base+"?period=all",None,gateway.server_port)[0],401)
                    self.assertEqual(request("POST",base+"?period=all",b"{}",gateway.server_port,token)[0],405)
                    self.assertEqual(upstream.call_count,count)
            finally:
                gateway.shutdown()
                thread.join()

    def test_package_failover(self):
        g=bytes(32)
        p=PeerClient(["https://a.example/api/v2/","https://b.example/api/v2/"],g)
        calls=[]
        def send(api,package,genesis):
            self.assertEqual(genesis,g)
            return api("mempool",{})
        def request(url,path,body=None):
            calls.append(url)
            if "a.example" in url:raise OSError("offline")
            return {}
        p.request=request
        with patch("maxsave.public_mempool.broadcast",side_effect=send):
            self.assertEqual(p.publish_package([{}]),1)
        self.assertEqual(calls,list(p.urls))
    def test_wallet_peer_configuration(self):
        s=OnlineSession(Path("."),peer_urls=["https://a.example/api/v2/"])
        self.assertEqual(s.peer_urls,("https://a.example/api/v2/",))
        self.assertFalse(s._ready("a"*64))
        s.close()

    def test_coin_outage_bootstraps_wallet_and_miner_and_delivers_payment(self):
        self.run_fallback_payment(PUBLIC_BACKUP_URL)

    def test_wallet_uses_discovered_peer_when_both_official_relays_fail(self):
        self.run_fallback_payment("https://node.community.example/api/v2/")

    def run_fallback_payment(self, fallback_url):
        bridge = self.load_bridge()
        token = "a"*64
        password = "fixture-password"
        now = int(time())
        recipient = Wallet.generate()
        coin_recovered = False
        delivered_to_coin = []

        def digest(key, raw):
            return bytes(32)

        def open_journal(path):
            return ResearchJournal(path,node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,digest,
                                   pow_limit=node.POW_LIMIT,disk_index=True,check_same_thread=False)

        def make_block(journal, address, transactions=()):
            parent = journal.chain.entries[journal.chain.tip]
            data = encode_payload(address, 0, list(transactions))
            header = ResearchHeader(parent.block_id, sha256(data).digest(),
                                    journal.chain.context(parent.block_id)[0],
                                    parent.timestamp+60, parent.height)
            return header.encode(), data

        def wait_for_value(read):
            deadline = monotonic()+12
            while monotonic()<deadline:
                if read():
                    return
                sleep(0.2)
            self.fail("wallet did not finish synchronizing or broadcasting")

        with TemporaryDirectory() as folder:
            directory = Path(folder)
            sender = create_wallet(directory/"wallet.pem", password.encode())
            with open_journal(directory/"peer.db") as upstream, open_journal(directory/"miner.db") as mining:
                for _ in range(7):
                    upstream.accept(*make_block(upstream,sender.address),local_time=now)
                initial_tip = upstream.chain.tip
                with PeerService(("127.0.0.1",0),upstream,node.GENESIS) as service, \
                        bridge.BridgeServer(token,port=0,upstream_port=service.server_port) as gateway:
                    servers = (service,gateway)
                    threads = [Thread(target=server.serve_forever,daemon=True) for server in servers]
                    for thread in threads:
                        thread.start()

                    def request(client, url, route, body=None):
                        if url == node.URL:
                            if not coin_recovered:
                                raise HTTPError(url+route, 502, "quota", {}, None)
                            if route == "status":
                                return {"genesis":node.GENESIS.hex(),"emission_version":4,
                                        "database_ok":True,"token_required":False}
                            if route == "blocks":
                                block = ResearchHeader.decode(b64decode(body["data"])[:120])
                                self.assertEqual(block.parent,initial_tip)
                                ident = block.block_id.hex()
                                delivered_to_coin.append(ident)
                                return {"cached":True,"id":ident}
                            if route.startswith("blocks?after="):
                                rows = upstream.db.execute(
                                    "SELECT seq,block_id,raw,payload FROM lab_blocks WHERE seq>? AND seq<=7 ORDER BY seq",
                                    (int(route.split("=")[1]),))
                                return {"blocks":[{"seq":seq,"id":ident.hex(),"data":b64encode(raw+payload).decode()}
                                                  for seq,ident,raw,payload in rows]}
                            self.fail("unexpected Coin request "+route)
                        if url != fallback_url:
                            raise HTTPError(url+route, 502, "offline", {}, None)
                        raw = None if body is None else json.dumps(body).encode()
                        status, data = bridge.relay_request(
                            "GET" if raw is None else "POST", "/api/v2/"+route, raw, gateway.server_port, token)
                        if status != 200:
                            raise HTTPError(url+route, status, data.decode(), {}, None)
                        return json.loads(data)

                    try:
                        with patch.object(bridge, "PORT", gateway.server_port):
                            self.assertEqual(bridge.check_bridge(token)["local_height"], 7)
                        denied, _ = bridge.relay_request(
                            "GET", "/api/v2/branch?id="+node.GENESIS.hex(), None, gateway.server_port)
                        self.assertEqual(denied, 401)
                        with closing(OnlineSession(directory)) as wallet, \
                                patch.object(PeerClient,"request",new=request), \
                                patch.object(CommunityDiscovery,"poll",return_value=PeerClient(
                                    [fallback_url],node.GENESIS,public_only=True)), \
                                patch.object(node,"api",side_effect=HTTPError(node.URL, 502, "quota", {}, None)), \
                                patch("maxsave.online_wallet.ensure_native",return_value=directory/"test-engine"), \
                                patch.object(node,"Verifier") as verify:
                            verify.return_value.__enter__.return_value = digest
                            miner = node.CloudMinerRelay(node.URL)
                            self.assertTrue(miner.sync(mining,now))
                            self.assertEqual(mining.chain.tip,initial_tip)
                            self.assertEqual(miner.cursors[node.URL],0)
                            if fallback_url == PUBLIC_BACKUP_URL:
                                self.assertEqual(miner.cursors[PUBLIC_BACKUP_URL],7)
                            else:
                                self.assertEqual(miner.community.cursors[fallback_url],7)
                            wallet.call("open",{"password":password})
                            wait_for_value(lambda:wallet.snapshot["balance_verified"])
                            result = wallet.call("send-queue", {"request_id":"fallback","atoms":"1",
                                                 "recipient":recipient.address,"password":password})
                            self.assertEqual(result["send_job"]["state"],"queued")
                            wait_for_value(lambda: bool(miner.packages()))
                            package = miner.packages()[0]
                            block = mining.accept(*make_block(mining,sender.address,package),
                                                  local_time=now,enqueue=True)
                            miner.flush_deliveries(mining)
                            self.assertEqual(upstream.chain.tip,block.block_id)
                            self.assertTrue(mining.pending_peer_delivery(node.URL))
                            self.assertFalse(mining.pending_peer_delivery(fallback_url))
                            wait_for_value(lambda:wallet.call("send-status",{"request_id":"fallback"})
                                           ["send_job"]["state"] == "succeeded")
                            coin_recovered = True
                            self.assertTrue(miner.sync(mining,now))
                            miner.flush_deliveries(mining)
                            self.assertEqual(delivered_to_coin,[block.block_id.hex()])
                            self.assertFalse(mining.pending_delivery())
                    finally:
                        for server in reversed(servers):
                            server.shutdown()
                        for thread in threads:
                            thread.join()
