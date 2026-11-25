"""Single-key native session; research only, local trusted callers.

One native VM per session; bounded waits and explicit process teardown.
No automatic key rotation or parallel dataset allocation.
"""
from pathlib import Path
from queue import Queue, Empty, Full
from threading import Thread, Lock
import re
import subprocess
from pow_header_candidate import FORMAT


class NativeSession:
    def __init__(self, executable, key, *, fast=False, secure_jit=False, startup_timeout=600, hash_timeout=30):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("invalid key")
        if type(fast) is not bool or type(secure_jit) is not bool:
            raise ValueError("invalid mode")
        if not 0 < startup_timeout <= 600 or not 0 < hash_timeout <= 120:
            raise ValueError("invalid timeout")
        self.key = key
        self.hash_timeout = hash_timeout
        self._lock = Lock()
        self._queue = Queue(maxsize=2)
        self._process = subprocess.Popen(
            [str(Path(executable).resolve(strict=True)), *(["--fast"] if fast else []),
             *(["--secure-jit"] if secure_jit else []), key.hex(), "--session"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL)
        self._reader = Thread(target=self._read, daemon=True)
        self._reader.start()
        try:
            if self._receive(startup_timeout) != b"READY":
                raise RuntimeError("invalid native handshake")
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            while True:
                line = self._process.stdout.readline(66)
                value = line.rstrip(b"\r\n") if line.endswith(b"\n") else None
                try:
                    self._queue.put_nowait(value)
                except Full:
                    self._process.kill()
                    return
                if value is None:
                    return
        except (OSError, ValueError):
            try:
                self._queue.put_nowait(None)
            except Full:
                pass

    def _receive(self, timeout):
        try:
            value = self._queue.get(timeout=timeout)
        except Empty:
            raise TimeoutError("native response timeout")
        if value is None:
            raise RuntimeError("native session ended")
        return value

    def __call__(self, key, raw):
        if key != self.key or type(key) is not bytes:
            raise ValueError("session key mismatch")
        if type(raw) is not bytes or len(raw) != FORMAT.size:
            raise ValueError("invalid header")
        with self._lock:
            try:
                if self._process.poll() is not None:
                    raise RuntimeError("native session closed")
                self._process.stdin.write(raw.hex().encode("ascii") + b"\n")
                self._process.stdin.flush()
                line = self._receive(self.hash_timeout)
                if re.fullmatch(rb"[0-9a-f]{64}", line) is None:
                    raise RuntimeError("invalid native digest")
                return bytes.fromhex(line.decode("ascii"))
            except BaseException:
                self._stop()
                raise

    def _stop(self):
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait(timeout=10)
        self._process.stdin.close()
        self._reader.join(timeout=2)
        self._process.stdout.close()

    def close(self):
        with self._lock:
            self._stop()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
