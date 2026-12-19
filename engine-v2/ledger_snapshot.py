"""Recovery of one previously audited ledger. No peer-provided trust anchor."""
import base64
from hashlib import sha256
import hmac
import struct
from urllib.parse import parse_qs

from archive_io import atomic, CHUNK
from rolling_state import INTERVAL, LIMIT, LinearAudit, block_id

DOMAIN = b"MAXSAVE/local-audit-receipt/v1\0"
HEADER = struct.Struct(">Q32sI32s")  # height, tip, canonical size, SHA-256
FILE = "ledger-latest.bin"


def describe(chain, raw):
    height = chain.head.height
    if not height or height % INTERVAL or not 0 < len(raw) <= LIMIT:
        raise ValueError("invalid snapshot boundary")
    return HEADER.pack(height, chain.tip, len(raw), sha256(raw).digest())


def receipt(secret, rules, description):
    return hmac.digest(secret, DOMAIN + rules + description, "sha256") + description


def authenticate(secret, rules, record):
    if not isinstance(record, bytes) or len(record) != HEADER.size + 32 or not hmac.compare_digest(
            record, receipt(secret, rules, record[32:])):
        raise ValueError("missing or invalid local audit receipt")
    return HEADER.unpack(record[32:])


def publish(directory, description, raw):
    # Never include the device's local MAC or keys.
    atomic(directory / FILE, description + raw)


def serve(directory, query):
    args = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=2)
    if set(args) != {"digest","offset"} or any(len(v)!=1 for v in args.values()):
        raise ValueError("invalid snapshot query")
    wanted = block_id(args["digest"][0])
    offset = int(args["offset"][0])
    with (directory / FILE).open("rb") as stream:
        header = stream.read(HEADER.size)
        if len(header) != HEADER.size:
            raise ValueError("incomplete snapshot")
        height, _, size, digest = HEADER.unpack(header)
        if (not height or height % INTERVAL or digest != wanted or
                not 0 <= offset < size <= LIMIT or offset % CHUNK):
            raise ValueError("stale or invalid snapshot range")
        stream.seek(HEADER.size + offset)
        data = stream.read(min(CHUNK, size-offset))
        return dict(offset=offset, data=base64.b64encode(data).decode("ascii"))


def fetch(client, url, secret, rules, record, backend):
    height, tip, size, digest = authenticate(secret, rules, record)
    if not height or height % INTERVAL or not 0 < size <= LIMIT:
        raise ValueError("invalid receipt bounds")
    raw = bytearray()
    for offset in range(0, size, CHUNK):
        row = client.request(url, "ledger-snapshot?digest=%s&offset=%d" % (digest.hex(),offset))
        expected = min(CHUNK, size-offset)
        if (not isinstance(row,dict) or type(row.get("offset")) is not int or row["offset"] != offset
                or not isinstance(row.get("data"),str) or len(row["data"]) != 4*((expected+2)//3)):
            raise ValueError("invalid snapshot page")
        chunk = base64.b64decode(row["data"],validate=True)
        if len(chunk) != expected:
            raise ValueError("invalid snapshot length")
        raw.extend(chunk)
    if sha256(raw).digest() != digest:
        raise ValueError("snapshot differs from local audit")
    # No remote ledger parsing before local authentication and full byte comparison.
    chain = LinearAudit.from_verified(bytes(raw),backend)
    if chain.head.height != height or chain.tip != tip:
        raise ValueError("wrong audited boundary")
    return chain
