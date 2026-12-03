"""Bounded single-owner mining job scheduler, research only.

Caller supplies validated branch-derived key, target and template. No ledger,
network, or wallet access. Cancellation is cooperative between native hashes.
"""
from dataclasses import dataclass, replace
from threading import Event
from pow_header_candidate import ResearchHeader
from randomx_native_session import NativeSession

MAX_SLICE = 4096
NONCE_END = 1 << 64


@dataclass(frozen=True)
class SliceResult:
    header: object
    attempts: int
    next_nonce: int
    cancelled: bool


class MiningScheduler:
    """Single caller only; one session at a time, no implicit SHA fallback."""
    def __init__(self, executable, *, fast=False, secure_jit=False, threads=1, factory=NativeSession):
        if type(fast) is not bool:
            raise ValueError("invalid mode")
        if type(secure_jit) is not bool or type(threads) is not int or not 1 <= threads <= 4:
            raise ValueError("invalid mining options")
        self.secure_jit = secure_jit
        self.threads = threads
        self.executable = executable
        self.fast = fast
        self.factory = factory
        self.session = None
        self.key = None
        self.template = None
        self.next_nonce = 0
        self.cancel = Event()
        self.solved = False

    def _close_session(self):
        if self.session is not None:
            self.session.close()
            self.session = None
        self.key = None

    def set_job(self, template, key):
        if not isinstance(template, ResearchHeader):
            raise ValueError("invalid template")
        template.encode()
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("invalid key")
        if self.key != key or self.session is None:
            self.template = None
            self._close_session()
            self.session = self.factory(self.executable, key, fast=self.fast,
                                        **({"secure_jit": self.secure_jit, "threads": self.threads}
                                           if self.secure_jit or self.threads != 1 else {}))
            self.key = key
        if self.template != template:
            self.template = template
            self.next_nonce = template.nonce
            self.solved = False
        self.cancel.clear()

    def request_stop(self):
        self.cancel.set()

    def run_slice(self, limit):
        if type(limit) is not int or not 1 <= limit <= MAX_SLICE:
            raise ValueError("invalid work limit")
        if self.template is None or self.session is None:
            raise RuntimeError("no active job")
        if self.solved:
            raise RuntimeError("job already solved")
        attempts = 0
        try:
            while attempts < limit and self.next_nonce < NONCE_END:
                if self.cancel.is_set():
                    break
                n = min(self.threads, limit-attempts, NONCE_END-self.next_nonce)
                headers = tuple(replace(self.template, nonce=self.next_nonce+i) for i in range(n))
                if self.threads == 1:
                    digests = (self.session(self.key, headers[0].encode()),)
                else:
                    digests = self.session.batch(self.key,(header.encode() for header in headers))
                if len(digests) != n or any(type(d) is not bytes or len(d) != 32 for d in digests):
                    raise RuntimeError("invalid native digest batch")
                self.next_nonce += n
                attempts += n
                if self.cancel.is_set():
                    break
                for header,digest in zip(headers,digests):
                    if int.from_bytes(digest,"big") <= header.target:
                        self.solved = True
                        return SliceResult(header, attempts, self.next_nonce, False)
            return SliceResult(None, attempts, self.next_nonce, self.cancel.is_set())
        except BaseException:
            self.template = None
            self._close_session()
            raise

    def close(self):
        self.cancel.set()
        self.template = None
        self._close_session()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
