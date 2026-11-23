"""Opt-in automatic block relay for the private LAN test profile."""
from contextlib import contextmanager
import sqlite3
from threading import Event, Thread

from .block_store import BlockStore
from .core import GENESIS


@contextmanager
def relay_lan(store_path, host, port, *, genesis=GENESIS, interval=3, report=print, vpn=False, update=lambda **status: None):
    """Retry the active branch while the sending wallet remains open."""
    stopped = Event()
    wake = Event()

    def relay():
        last_error = None
        store = None
        while not stopped.is_set():
            wake.clear()
            try:
                if store_path.is_file():
                    if store is None:
                        store = BlockStore(store_path, genesis=genesis)
                    peer = store.restore_cached()
                    sent = peer.send_active_branch(port, host=host, stopped=stopped.is_set, vpn=vpn)
                    if stopped.is_set():
                        return
                    if peer.tip.height:
                        try:
                            confirmation = peer.confirm_active_tip(port, host=host, vpn=vpn)
                        except (OSError, ValueError):
                            # The block relay was acknowledged before this optional check failed.
                            confirmation = "unknown"
                        if stopped.is_set():
                            return
                        update(state="delivered", height=peer.tip.height, confirmation=confirmation)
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
            if not stopped.is_set():
                wake.wait(interval)

    worker = Thread(target=relay, daemon=True)
    worker.start()
    try:
        yield wake.set
    finally:
        stopped.set()
        wake.set()
        worker.join(timeout=3)
