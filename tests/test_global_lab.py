from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from maxsave.block_store import BlockStore
from maxsave.discovery_link import StoredReceiver
from maxsave.global_lab import auto_relay, bootstrap, discover
from maxsave.local import wallet_writer
from maxsave.miner import mine_on_tip
from maxsave.network import DISCOVERY_GENESIS
from maxsave.wallet import Wallet


class GlobalLabTests(unittest.TestCase):
    def test_three_nodes_discover_and_sync_after_bootstrap_stops(self):
        with TemporaryDirectory() as tmp, ExitStack() as nodes:
            stores, addresses, ports = [], [], []
            for i in range(3):
                folder = Path(tmp) / str(i)
                folder.mkdir()
                store = BlockStore(folder / "blocks.sqlite3", genesis=DISCOVERY_GENESIS)
                stores.append(store)
                addresses.append(Wallet.generate().address)
                ports.append(nodes.enter_context(StoredReceiver(store.path).listen()))
            def mine(i):
                store = stores[i]
                with wallet_writer(store.path.parent):
                    return mine_on_tip(store.restore(), addresses[i], tier=0,
                                       persist=store.append)
            def converge(block):
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if all(s.restore().tip.block == block for s in stores):
                        return
                    time.sleep(0.05)
                self.fail("three nodes did not converge")
            first = mine(0)
            with bootstrap(ports) as url:
                for i, store in enumerate(stores):
                    self.assertEqual(nodes.enter_context(auto_relay(store.path, ports[i], url)),
                                     tuple(ports))
                converge(first)
            # Existing nodes must continue without bootstrap.
            converge(mine(1))
            converge(mine(2))

    def test_rejects_invalid_bootstrap(self):
        with self.assertRaises(ValueError):
            discover("http://192.0.2.1/peers")
        with bootstrap([0]) as url:
            with self.assertRaises(ValueError):
                discover(url)


if __name__ == "__main__":
    unittest.main()
