"""Exercise the local two_nodes --serve sandbox without reading any wallet."""
import argparse
import json
from pathlib import Path

from http_api import Client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("access", type=Path)
    args = parser.parse_args()
    access = json.loads(args.access.read_text(encoding="utf-8"))
    client = Client(access["port"], access["token"])
    request = dict(request_id="sandbox-01", destination=access["destination"], atoms=40)
    for route, body in (("/deposit", None), ("/balance", None), ("/withdraw", request),
                        ("/withdraw", request), ("/withdraw", None), ("/balance", None)):
        code, result = client.request(route, body)
        print("POST" if body else "GET", route, code, json.dumps(result))
        if code not in (200, 201):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
