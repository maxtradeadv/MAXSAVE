"""Process-local admission policy; estimates, not OS memory enforcement."""
from threading import Lock

def estimate_mib(fast,threads):
    if type(fast) is not bool or type(threads) is not int or not 1 <= threads <= 4:
        raise ValueError("invalid resource options")
    return (2560 if fast else 320) + 16*threads

class MemoryBudget:
    def __init__(self,limit_mib):
        if type(limit_mib) is not int or limit_mib <= 0:
            raise ValueError("invalid memory budget")
        self.limit_mib = limit_mib
        self._used = 0
        self._lock = Lock()
    @property
    def used_mib(self):
        with self._lock:
            return self._used
    def reserve(self,fast,threads):
        size = estimate_mib(fast,threads)
        with self._lock:
            if self._used+size > self.limit_mib:
                raise MemoryError("RandomX session exceeds configured budget")
            self._used += size
        return Lease(self,size)

class Lease:
    def __init__(self,budget,size):
        self._budget,self._size=budget,size
        self._released=False
    def close(self):
        with self._budget._lock:
            if not self._released:
                self._budget._used -= self._size
                self._released=True

DEFAULT_BUDGET=MemoryBudget(3072)
