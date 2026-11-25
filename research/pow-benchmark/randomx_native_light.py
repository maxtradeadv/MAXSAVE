"""Explicit native subprocess adapter for the research header contract."""
from pathlib import Path
import re
import subprocess
from itertools import islice

MAX_BATCH = 64

from pow_header_candidate import FORMAT


class NativeLight:
    def __init__(self, executable, *, fast=False):
        if type(fast) is not bool:
            raise ValueError("fast must be boolean")
        self.fast = fast
        self.executable = Path(executable).resolve(strict=True)
        if not self.executable.is_file():
            raise ValueError("native executable required")

    def batch(self, key, headers):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("invalid key")
        headers = tuple(islice(headers, MAX_BATCH + 1))
        if not 1 <= len(headers) <= MAX_BATCH:
            raise ValueError("batch must contain 1-64 headers")
        if any(type(raw) is not bytes or len(raw) != FORMAT.size for raw in headers):
            raise ValueError("invalid header")
        result = subprocess.run([str(self.executable), *(["--fast"] if self.fast else []), key.hex(),
                                 *(raw.hex() for raw in headers)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=600 if self.fast else 120, check=True)
        lines = result.stdout.splitlines()
        if len(lines) != len(headers) or any(
                re.fullmatch(rb"[0-9a-f]{64}", line) is None for line in lines):
            raise ValueError("invalid native digest batch")
        return tuple(bytes.fromhex(line.decode("ascii")) for line in lines)

    def __call__(self, key, raw):
        return self.batch(key, (raw,))[0]
