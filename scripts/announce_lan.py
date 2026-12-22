"""Opt-in DNS-SD announcement of an existing local HTTPS relay."""
import argparse
from contextlib import contextmanager
from http.client import HTTPSConnection
import json
from pathlib import Path
import socket
import ssl
import sys
from time import sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]
from scripts.relay_readiness import check_status
from peer_v2 import lan_address
from scripts.mesh_lan import HOST, SERVICE


def verify(host, address):
    if not HOST.fullmatch(host) or not lan_address(address):
        raise ValueError("expected maxsave[-name].local and a private IPv4 address")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as local:
        local.bind((address, 0))
    # Pin the destination to the chosen interface while checking the DNS name.
    context = ssl.create_default_context()
    conn = HTTPSConnection(host, 8443, timeout=5, context=context)
    try:
        with socket.create_connection((address, 8443), timeout=5) as sock:
            conn.sock = context.wrap_socket(sock, server_hostname=host)
            conn.request("GET", "/api/v2/status", headers={"Connection": "close"})
            response = conn.getresponse()
            raw = response.read(65537)
            if response.status != 200 or len(raw) > 65536:
                raise ValueError("relay status unavailable")
            status = json.loads(raw)
            tip, reason = check_status(status)
            if not tip:
                raise ValueError("unready relay: " + reason)
    finally:
        conn.close()


@contextmanager
def publish(host, address):
    from zeroconf import IPVersion, ServiceInfo, Zeroconf
    verify(host, address)
    info = ServiceInfo(SERVICE, host.split(".")[0]+"."+SERVICE, port=8443,
                       server=host+".", addresses=[socket.inet_aton(address)])
    zc = Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
    try:
        zc.register_service(info)
        try:
            yield
        finally:
            zc.unregister_service(info)
    finally:
        zc.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--interface", required=True, help="local private IPv4")
    args = parser.parse_args()
    try:
        with publish(args.host, args.interface):
            print("LAN relay announcement active", flush=True)
            while True:
                sleep(60)
                verify(args.host, args.interface)
    except KeyboardInterrupt:
        pass
