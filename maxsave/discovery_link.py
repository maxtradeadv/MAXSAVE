"""Experimental two-way Discovery block relay over an authenticated private VPN."""
from contextlib import contextmanager
import sqlite3

from .block_store import BlockStore
from .lan_sync import relay_lan
from .local import wallet_writer
from .network import DISCOVERY_GENESIS
from .peer import LocalPeer


class StoredReceiver:
    """Refresh the validated chain for each request; serialize writes with mining."""

    def __init__(self, path):
        self.store = BlockStore(path, genesis=DISCOVERY_GENESIS)
        self.genesis_id = DISCOVERY_GENESIS.header.block_id

    def knows(self, block_id):
        try:
            return self.store.restore_cached().knows(block_id)
        except sqlite3.Error as exc:
            raise OSError(str(exc)) from exc

    def is_active(self, block_id):
        try:
            return self.store.restore_cached().is_active(block_id)
        except sqlite3.Error as exc:
            raise OSError(str(exc)) from exc

    def add(self, block, *, persist=None):
        try:
            with wallet_writer(self.store.path.parent, timeout=1):
                peer = self.store.restore_cached(for_write=True)
                if not peer.knows(block.header.block_id):
                    peer.add(block, persist=self.store.append)
        except sqlite3.Error as exc:
            raise OSError(str(exc)) from exc

    listen = LocalPeer.listen


@contextmanager
def discovery_link(path, bind, peer, port, *, peer_port=None, interval=3,
                   report=print, update=lambda **status: None):
    """One explicit peer per node; VPN authentication is external."""
    receiver = StoredReceiver(path)
    with receiver.listen(port, host=bind, vpn=True, allowed_source=peer) as actual:
        report(f"Discovery P2P listener: {bind}:{actual}")
        with relay_lan(path, peer, peer_port if peer_port is not None else port,
                       genesis=DISCOVERY_GENESIS, interval=interval, vpn=True,
                       report=report, update=update) as wake:
            yield wake
