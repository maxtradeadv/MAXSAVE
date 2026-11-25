"""Explicit native subprocess adapter for the research header contract."""
from pathlib import Path
import re
import subprocess

from pow_header_candidate import FORMAT


class NativeLight:
    def __init__(self, executable):
        self.executable = Path(executable).resolve(strict=True)
        if not self.executable.is_file():
            raise ValueError("native executable required")

    def __call__(self, key, raw):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("invalid key")
        if type(raw) is not bytes or len(raw) != FORMAT.size:
            raise ValueError("invalid header")
        result = subprocess.run([str(self.executable), key.hex(), raw.hex()],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=60, check=True)
        if re.fullmatch(rb"[0-9a-f]{64}\r?\n", result.stdout) is None:
            raise ValueError("invalid native digest")
        return bytes.fromhex(result.stdout.decode("ascii").strip())
