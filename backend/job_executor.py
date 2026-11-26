"""Bound the actual worker queue independently of mutable persisted job status."""
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from fastapi import HTTPException


class BoundedExecutor:
    def __init__(self, *, max_workers=1, capacity=4):
        if max_workers < 1 or capacity < max_workers:
            raise ValueError("Worker capacity must cover the positive worker count.")
        self.slots = BoundedSemaphore(capacity)
        self.pool = ThreadPoolExecutor(max_workers=max_workers)

    def submit(self, function, *args, **kwargs):
        if not self.slots.acquire(blocking=False):
            raise HTTPException(429, "Four calculations are already admitted. Wait for a calculation to finish before submitting another.")
        try:
            future = self.pool.submit(function, *args, **kwargs)
        except BaseException:
            self.slots.release()
            raise
        future.add_done_callback(lambda _future: self.slots.release())
        return future

    def shutdown(self, wait=True, *, cancel_futures=False):
        return self.pool.shutdown(wait=wait, cancel_futures=cancel_futures)
