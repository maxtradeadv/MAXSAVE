"""HTTPS contract check using only ephemeral simulated atoms, never a wallet."""
import json
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(path, expected, token=None, data=None):
    headers = {"Accept": "application/json", "User-Agent": "MAXSAVE-Exchange-Kit/0.2"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
    method = "POST" if data is not None or path == "/session" else "GET"
    req = Request("https://exchange.maxsave.workers.dev" + path,
                  data=json.dumps(data).encode() if data is not None else None,
                  headers=headers, method=method)
    try:
        result = build_opener(NoRedirect).open(req, timeout=15)
    except HTTPError as exc:
        result = exc
    with result:
        print(method, path, result.status, flush=True)
        if result.status != expected:
            print("HTTP server", result.headers.get("Server"), result.headers.get("Content-Type"))
            if path == "/":
                print("Public service response:", result.read(512).decode(errors="replace"))
            raise RuntimeError(f"{method} {path} returned {result.status}, expected {expected}")
        row = json.loads(result.read(32768))
        if row["mode"] != "sandbox" or row["mainnet"] is not False:
            raise RuntimeError("unexpected network")
        return row


def main():
    call("/", 200)
    call("/balance", 401)
    session = call("/session", 201)
    token = session["token"]
    other = call("/session", 201)["token"]
    if call("/deposit", 200, token)["deposits"][0]["atoms"] != 70:
        raise RuntimeError("missing simulated credit")
    order = dict(request_id="trial-1", destination=session["destination"], atoms=40)
    call("/withdraw", 201, token, order)
    call("/withdraw", 200, token, order)
    call("/withdraw", 409, token, dict(order, atoms=39))
    rows = call("/withdraw", 200, token)["withdrawals"]
    if len(rows) != 1 or rows[0]["stage"] != "reserved":
        raise RuntimeError("reservation mismatch")
    for key, amount in ((token, 30), (other, 70)):
        if call("/balance", 200, key)["available_atoms"] != amount:
            raise RuntimeError("balance mismatch")
    print("PASS isolated sandbox balances 30 and 70, no broadcast")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("::error::" + (str(exc) if type(exc) is RuntimeError else type(exc).__name__))
        raise
