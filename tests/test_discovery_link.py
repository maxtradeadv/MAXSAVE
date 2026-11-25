from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from maxsave.block_store import BlockStore
from maxsave.discovery_link import StoredReceiver
from maxsave.lan_sync import relay_lan
from maxsave.local import wallet_writer
from maxsave.miner import mine_on_tip
from maxsave.network import DISCOVERY_GENESIS
from maxsave.peer import HOST
from maxsave.wallet import Wallet


class DiscoveryLinkTests(unittest.TestCase):
    def test_two_way_convergence_and_reconnect(self):
        with TemporaryDirectory() as tmp:
            a = Path(tmp) / "a"
            b = Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            stores = [BlockStore(x / "blocks.sqlite3", genesis=DISCOVERY_GENESIS)
                      for x in (a, b)]
            addresses = [Wallet.generate().address for _ in stores]

            def mine(i):
                store = stores[i]
                with wallet_writer(store.path.parent):
                    return mine_on_tip(store.restore(), addresses[i], tier=0,
                                       persist=store.append)

            def await_tip(i, block):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if stores[i].restore().tip.block == block:
                        return
                    time.sleep(0.05)
                self.fail("node did not converge")

            first = mine(0)
            left, right = [StoredReceiver(store.path) for store in stores]
            with left.listen(host=HOST, vpn=True, allowed_source=HOST) as lp:
                with right.listen(host=HOST, vpn=True, allowed_source=HOST) as rp:
                    with relay_lan(stores[0].path, HOST, rp, genesis=DISCOVERY_GENESIS,
                                   vpn=True, interval=0.05, report=lambda _: None):
                        with relay_lan(stores[1].path, HOST, lp, genesis=DISCOVERY_GENESIS,
                                       vpn=True, interval=0.05, report=lambda _: None):
                            await_tip(1, first)
                            second = mine(1)
                            await_tip(0, second)
                            third = mine(0)
                            await_tip(1, third)
                fourth = mine(0)
                with right.listen(rp, host=HOST, vpn=True, allowed_source=HOST):
                    with relay_lan(stores[0].path, HOST, rp, genesis=DISCOVERY_GENESIS,
                                   vpn=True, interval=0.05, report=lambda _: None):
                        await_tip(1, fourth)
            self.assertEqual(stores[0].restore().tip, stores[1].restore().tip)


if __name__ == "__main__":
    unittest.main()
