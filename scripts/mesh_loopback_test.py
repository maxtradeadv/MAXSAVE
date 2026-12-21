"""Test-only entry point. Restrict this Python launcher's network to local fixtures."""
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
    ports = (port,) if isinstance(port, int) else port
    if target not in [("127.0.0.1", p) for p in ports]:
        raise PermissionError("unexpected network destination")


def main():
    ports = tuple(map(int, sys.argv.pop(1).split(",")))
    offline = ports[:int(sys.argv.pop(1))]
    attempted = set()
    failed = Path("unexpected-network")

    def audit(event, args):
        try:
            check_target(event, args, ports)
            if event == "socket.connect" and args[1][1] in offline:
                attempted.add(args[1][1])
                Path("offline-attempts").write_text(str(len(attempted)), encoding="ascii")
        except PermissionError:
            failed.touch()
            raise

    sys.addaudithook(audit)
    runpy.run_path(str(Path(__file__).with_name("mesh_miner.py")), run_name="__main__")


if __name__ == "__main__":
    main()
