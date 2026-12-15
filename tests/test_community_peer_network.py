import json
import socket
import sys
import unittest
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import time
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-v2"))
import online_node
from peer_discovery import CommunityDiscovery, DIRECTORIES, public_peer_url
from peer_funnel import publish_funnel
from peer_service import PeerService
from peer_v2 import PeerClient, PeerConnection, PUBLIC_BACKUP_URL, connect_public
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from maxsave.ledger import encode_payload

GENESIS = online_node.GENESIS
HOSTED = "https://node-a.community.example:8443/api/v2/"


@contextmanager
def serve(journal, discovery):
    with PeerService(("127.0.0.1",0),journal,GENESIS,discovery=discovery) as service:
        worker = Thread(target=service.serve_forever,daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{service.server_port}/api/v2/"
        finally:
            service.shutdown()
            worker.join()


def journal(path):
    return ResearchJournal(path,GENESIS,online_node.GENESIS_TIME,online_node.INITIAL_TARGET,
                           lambda key, raw: bytes(32),pow_limit=online_node.POW_LIMIT,
                           disk_index=True,check_same_thread=False)


def append(chain, now, *, enqueue=False):
    parent = chain.chain.entries[chain.chain.tip]
    data = encode_payload("a"*64,0,[])
    header = ResearchHeader(parent.block_id,sha256(data).digest(),chain.chain.context(parent.block_id)[0],
                            parent.timestamp+60,parent.height)
    return chain.accept(header.encode(),data,local_time=now,enqueue=enqueue)


class CommunityPeerNetworkTests(unittest.TestCase):
    def test_validate_automatic_addresses_and_dial_only_screened_ip(self):
        for url in ("http://node.example/api/v2/", "https://127.0.0.1/api/v2/",
                    "https://[::1]/api/v2/", "https://foo.localhost/api/v2/",
                    "https://a:b@node.example/api/v2/", "https://node.example:9090/api/v2/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_peer_url(url)
        addresses = [
            (socket.AF_INET,socket.SOCK_STREAM,0,"",("127.0.0.1",443)),
            (socket.AF_INET6,socket.SOCK_STREAM,0,"",("::ffff:100.65.151.7",443,0,0)),
            (socket.AF_INET,socket.SOCK_STREAM,0,"",("1.1.1.1",443)),
        ]
        with patch("peer_v2.socket.getaddrinfo",return_value=addresses) as dns, \
                patch("peer_v2.socket.socket") as create:
            self.assertIs(connect_public(("node.example",443),2),create.return_value)
            dns.assert_called_once()
            create.return_value.connect.assert_called_once_with(("1.1.1.1",443))

    def test_discovery_uses_both_directories_without_trusting_another_genesis(self):
        discovery = CommunityDiscovery(GENESIS)
        wrong = "https://wrong.community.example/api/v2/"
        status = {"genesis":GENESIS.hex(),"database_ok":True,"emission_version":4,
                  "branch_locator":True,"local_height":6}
        def request(url, route="", body=None):
            if url == DIRECTORIES[0]: return {"genesis":GENESIS.hex(),"peers":[wrong]}
            if url == DIRECTORIES[1]: return {"genesis":GENESIS.hex(),"peers":[HOSTED]}
            if url == PUBLIC_BACKUP_URL: return {"genesis":GENESIS.hex(),"peers":[]}
            if url == wrong: return {**status,"genesis":"0"*64}
            return status
        with patch("peer_discovery.public_json",side_effect=request) as transport:
            discovery.refresh((),())
        self.assertEqual(discovery.known(),(HOSTED,))
        self.assertEqual(transport.call_args_list[0].args,(DIRECTORIES[0],""))
        self.assertEqual(transport.call_args_list[1].args,(DIRECTORIES[1],""))
        discovery.next_refresh = float("inf")
        self.assertTrue(discovery.poll().public_only)
        self.assertIsNone(discovery.poll(("https://NODE-A.community.example:8443/api/v2/",)))

    def test_recent_disk_hint_requires_a_healthy_status_after_restart(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"peer-discovered-v2.json"
            path.write_text(json.dumps({"genesis":GENESIS.hex(),"peers":[HOSTED]}),encoding="ascii")
            discovery = CommunityDiscovery(GENESIS,cache_path=path)
            self.assertEqual(discovery.known(),())
            status = {"genesis":GENESIS.hex(),"database_ok":True,"emission_version":4,
                      "branch_locator":True,"local_height":6}
            def request(url, route="", body=None):
                if url == HOSTED and route == "status":return status
                raise TimeoutError("directory offline")
            with patch("peer_discovery.public_json",side_effect=request):
                discovery.refresh((),())
            self.assertEqual(discovery.known(),(HOSTED,))

    def test_monitor_and_discovery_quotas_leave_archive_available(self):
        with TemporaryDirectory() as folder, journal(Path(folder)/"peer.db") as db:
            tip = append(db,int(time()))
            with serve(db,CommunityDiscovery(GENESIS)) as url, \
                    patch("peer_service.MONITOR_ADMISSION_LIMITS", (1,1)), \
                    patch("peer_service.PEER_ADMISSION_LIMITS", (1,1)):
                client = PeerClient([url],GENESIS)
                self.assertEqual(client.request(url,"monitor-history?period=24h")["tip"],tip.block_id.hex())
                self.assertEqual(client.request(url,"peers")["peers"],[])
                for route in ("monitor-stats", "peers"):
                    with self.assertRaises(HTTPError) as error:
                        client.request(url,route)
                    self.assertEqual(error.exception.code,429)
                self.assertEqual(client.request(url,"status")["local_height"],1)
                self.assertEqual(client.request(url,"blocks?after=0")["blocks"][0]["id"],tip.block_id.hex())

    def test_publish_announce_discover_sync_and_deliver_with_official_relays_down(self):
        now = int(time())
        mediator = CommunityDiscovery(GENESIS)
        hosted = CommunityDiscovery(GENESIS,HOSTED)
        entrant = CommunityDiscovery(GENESIS)
        with TemporaryDirectory() as folder:
            base = Path(folder)
            with journal(base/"hub.db") as hub, journal(base/"host.db") as remote, journal(base/"miner.db") as local:
                expected = append(remote,now)
                with serve(hub,mediator) as hub_url, serve(remote,hosted) as remote_url:
                    def request(url, route="", body=None):
                        if url in DIRECTORIES:
                            return {"genesis":GENESIS.hex(),"peers":[]}
                        target = {PUBLIC_BACKUP_URL:hub_url, HOSTED:remote_url}[url]
                        data = None if body is None else json.dumps(body).encode("ascii")
                        response = PeerConnection(target,2).fetch(target,route,data)
                        return json.loads(response)

                    with patch("peer_discovery.public_json",side_effect=request):
                        hosted.refresh((),(),announce=True)
                        self.assertIn(HOSTED,mediator.offers)
                        self.assertEqual(mediator.advertise()["peers"],[])
                        mediator.refresh((),tuple(mediator.offers))
                        entrant.refresh((),())
                        self.assertEqual(entrant.known(),(HOSTED,))

                    def mining_request(client, url, route, body=None):
                        if url != HOSTED:
                            raise HTTPError(url + route,502,"offline",{},None)
                        return request(url,route,body)

                    entrant.next_refresh = float("inf")
                    miner = online_node.CloudMinerRelay(online_node.URL)
                    miner.discovery = entrant
                    with patch.object(PeerClient,"request",new=mining_request):
                        self.assertTrue(miner.sync(local,now))
                        self.assertEqual(local.chain.tip,expected.block_id)
                        found = append(local,now,enqueue=True)
                        miner.flush_deliveries(local)
                    self.assertEqual(remote.chain.tip,found.block_id)
                    self.assertFalse(local.pending_peer_delivery(HOSTED))
                    self.assertTrue(local.pending_peer_delivery(online_node.URL))

    def test_foreground_funnel_owns_its_route_and_leaves_other_routes_alone(self):
        host = "community.example.ts.net"
        address = host+":8443"
        existing = {"TCP":{"443":{"HTTPS":True}}}
        started = {**existing, "Foreground":{"session":{
            "AllowFunnel":{address:True},
            "Web":{address:{"Handlers":{"/":{"Proxy":"http://127.0.0.1:18445"}}}},
        }}}
        active = {"BackendState":"Running","Self":{"DNSName":host+"."}}
        child = MagicMock()
        child.poll.return_value = None
        with patch("peer_funnel.tailscale_binary",return_value="tailscale"), \
                patch("peer_funnel.tailscale_state",side_effect=[active,existing,started]), \
                patch("peer_funnel.subprocess.Popen",return_value=child) as spawn:
            with publish_funnel(18445,8443) as url:
                self.assertEqual(url,f"https://{host}:8443/api/v2/")
            self.assertEqual(spawn.call_args.args[0],
                             ["tailscale","funnel","--https=8443","http://127.0.0.1:18445"])
            child.terminate.assert_called_once()
        with patch("peer_funnel.tailscale_binary",return_value="tailscale"), \
                patch("peer_funnel.tailscale_state",side_effect=[active,existing]), \
                patch("peer_funnel.subprocess.Popen") as spawn, self.assertRaisesRegex(RuntimeError,"sudah dipakai"):
            with publish_funnel(18445,443):
                self.fail("would replace an existing Serve route")
            spawn.assert_not_called()

    def test_magicdns_fallback_pins_public_ip_only(self):
        host = "node.tail123.ts.net"
        rows = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("100.64.42.7",8443))]
        with patch("peer_v2.socket.getaddrinfo",return_value=rows), \
                patch("peer_v2.HTTPSConnection") as dns, patch("peer_v2.socket.socket") as sock:
            response = dns.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps({"Status":0,"Answer":[
                {"type":1,"data":ip,"TTL":30} for ip in ("127.0.0.1","100.64.42.7","1.1.1.1")
            ]}).encode()
            with self.assertRaises(OSError):
                connect_public(("node.example",8443),4)
            dns.assert_not_called()
            for _ in range(2):
                connect_public((host,8443),4)
            self.assertEqual(dns.call_count,1)
            self.assertEqual(sock.return_value.connect.call_count,2)
            sock.return_value.connect.assert_called_with(("1.1.1.1",8443))
            sock.reset_mock()
            response.read.return_value=b'{"Status":0,"Answer":[{"type":1,"data":"192.168.1.1"}]}'
            with self.assertRaises(OSError):
                connect_public(("other.tail123.ts.net",8443),4)
            sock.assert_not_called()

    def test_funnel_eof_backoff_and_recovery(self):
        import peer_funnel
        from threading import Event
        online = Event()
        online.set()
        discovery=CommunityDiscovery(GENESIS,HOSTED)
        discovery.publication=online
        stop=MagicMock()
        checks=[]
        def wait(delay):
            checks.append((delay,discovery.advertise()["peers"]))
            return len(checks)==4
        stop.wait.side_effect=wait
        old,failed,new=MagicMock(),MagicMock(),MagicMock()
        failed.__enter__.side_effect=OSError("offline")
        new.__enter__.return_value=(HOSTED,lambda:True)
        with patch.object(peer_funnel,"_session",side_effect=[failed,new]):
            peer_funnel._supervise(18449,8443,stop,online,old,HOSTED,lambda:False)
        self.assertEqual(checks,[(10,[HOSTED]),(5,[]),(10,[]),(10,[HOSTED])])
        old.__exit__.assert_called_once()
        new.__exit__.assert_called_once()
        self.assertFalse(online.is_set())
