"""Opt-in automatic block relay for the private LAN test profile."""
from contextlib import contextmanager
import sqlite3
from threading import Event, Thread

from .block_store import BlockStore
from .core import GENESIS


def relay_lan(store_path, host, port, *, genesis=GENESIS, interval=3, report=print, vpn=False, update=lambda **status: None):
    """Retry the active branch while the sending wallet remains open."""
    def load_peer():
        if store_path.is_file():
            return BlockStore(store_path, genesis=genesis).restore()
        return None

    return relay_peer(load_peer, host, port, interval=interval, report=report, vpn=vpn, update=update)


@contextmanager
def relay_peer(load_peer, host, port, *, source=None, interval=3, report=print, vpn=False, update=lambda **status: None):
    """Periodically offer the active branch to a configured peer."""
    stopped = Event()

    def relay():
        last_error = None
        while not stopped.is_set():
            try:
                peer = load_peer()
                if peer is not None:
                    sent = peer.send_active_branch(port, host=host, stopped=stopped.is_set,
                                                   vpn=vpn, source=source)
                    if stopped.is_set():
                        return
                    if peer.tip.height:
                        update(state="delivered", height=peer.tip.height)
                    if sent:
                        report(f"LAN: {sent} blok diterima peer.")
                    if last_error:
                        report("LAN: koneksi kembali.")
                    last_error = None
            except (OSError, ValueError, sqlite3.Error) as exc:
                message = str(exc)
                if stopped.is_set():
                    return
                update(state="retrying")
                if message != last_error:
                    report(f"LAN: sinkronisasi tertunda, akan dicoba lagi ({message}).")
                last_error = message
            stopped.wait(interval)

    worker = Thread(target=relay, daemon=True)
    worker.start()
    try:
        yield
    finally:
        stopped.set()
        worker.join(timeout=3)
