"""Single-key native session; research only, local trusted callers.

One shared dataset, up to four VMs, bounded request and response sizes.
Key rotation is managed by the caller.
"""
from pathlib import Path
from queue import Queue, Empty, Full
from itertools import islice
from time import monotonic
from threading import Thread, Lock
import re
import subprocess
from pow_header_candidate import FORMAT
from memory_budget import DEFAULT_BUDGET, MemoryBudget


class NativeSessionEnded(RuntimeError):
    """The native subprocess can no longer answer requests."""


RECOVERABLE_NATIVE_ERRORS = (TimeoutError, BrokenPipeError, ConnectionResetError, NativeSessionEnded)


class NativeSession:
    def __init__(self, executable, key, *, fast=False, secure_jit=False, threads=1, budget=DEFAULT_BUDGET, startup_timeout=600, hash_timeout=30):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("invalid key")
        if type(fast) is not bool or type(secure_jit) is not bool:
            raise ValueError("invalid mode")
        if type(threads) is not int or not 1 <= threads <= 4:
            raise ValueError("invalid thread count")
        if not 0 < startup_timeout <= 600 or not 0 < hash_timeout <= 120:
            raise ValueError("invalid timeout")
        self.key = key
        self.hash_timeout = hash_timeout
        self._lock = Lock()
        self._queue = Queue(maxsize=65)
        if not isinstance(budget, MemoryBudget):
            raise ValueError("invalid memory budget")
        self._lease = budget.reserve(fast,threads)
        self._process = None
        self._reader = None
        try:
            self._process = subprocess.Popen(
                [str(Path(executable).resolve(strict=True)), *(["--fast"] if fast else []),
                 *(["--secure-jit"] if secure_jit else []),
                 *(["--threads", str(threads)] if threads != 1 else []), key.hex(), "--session"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL)
            self._reader = Thread(target=self._read, daemon=True)
            self._reader.start()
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
            raise NativeSessionEnded("native session ended")
        return value

    def batch(self, key, headers):
        if key != self.key or type(key) is not bytes:
            raise ValueError("session key mismatch")
        headers = tuple(islice(headers,65))
        if not 1 <= len(headers) <= 64:
            raise ValueError("invalid batch size")
        if any(type(raw) is not bytes or len(raw) != FORMAT.size for raw in headers):
            raise ValueError("invalid header")
        with self._lock:
            try:
                if self._process.poll() is not None:
                    raise NativeSessionEnded("native session closed")
                # At most 15361 bytes. Only trusted local callers may use this pipe.
                frame = bytes([len(headers)]) + b"".join(raw.hex().encode("ascii") for raw in headers)
                # Reader thread drains output while native reads the complete request.
                deadline = monotonic() + self.hash_timeout
                sent = Queue(maxsize=1)
                def write_frame():
                    try:
                        self._process.stdin.write(frame)
                        self._process.stdin.flush()
                        sent.put(None)
                    except BaseException as exc:
                        sent.put(exc)
                writer = Thread(target=write_frame, daemon=True)
                writer.start()
                try:
                    error = sent.get(timeout=self.hash_timeout)
                except Empty:
                    raise TimeoutError("native write timeout")
                if error is not None:
                    raise error
                results = []
                for _ in headers:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise TimeoutError("native batch timeout")
                    line = self._receive(remaining)
                    if re.fullmatch(rb"[0-9a-f]{64}", line) is None:
                        raise RuntimeError("invalid native digest")
                    results.append(bytes.fromhex(line.decode("ascii")))
                return tuple(results)
            except BaseException:
                self._stop()
                raise

    def __call__(self, key, raw):
        return self.batch(key,(raw,))[0]

    def _stop(self):
        if self._process is not None:
            if self._process.poll() is None:
                self._process.kill()
            # Retain reservation if we cannot prove child exit.
            self._process.wait(timeout=10)
            self._process.stdin.close()
            if self._reader is not None and self._reader.ident is not None:
                self._reader.join(timeout=2)
            self._process.stdout.close()
        self._lease.close()

    def close(self):
        with self._lock:
            self._stop()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
