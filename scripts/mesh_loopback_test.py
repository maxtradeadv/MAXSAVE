"""Test-only entry point. Restrict this Python launcher's network to one fixture."""
from pathlib import Path
import runpy
import sys


def check_target(event, args, port):
    if event == "socket.getaddrinfo":
        target = args[:2]
    elif event in ("socket.connect", "socket.sendto"):
        target = args[1]
    elif event in ("socket.gethostbyname", "socket.gethostbyaddr", "socket.sendmsg"):
        raise PermissionError("unexpected lookup or datagram")
    else:
        return
    if target != ("127.0.0.1", port):
        raise PermissionError("unexpected network destination")


def main():
    port = int(sys.argv.pop(1))
    failed = Path("unexpected-network")

    def audit(event, args):
        try:
            check_target(event, args, port)
        except PermissionError:
            failed.touch()
            raise

    sys.addaudithook(audit)
    runpy.run_path(str(Path(__file__).with_name("mesh_miner.py")), run_name="__main__")


if __name__ == "__main__":
    main()
