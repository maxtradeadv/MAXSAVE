import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient
from maxsave.online_wallet import OnlineSession

class WalletPeerTransportTest(unittest.TestCase):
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
