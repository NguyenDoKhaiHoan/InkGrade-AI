"""Bounded local job adapter for testing the draft Backend workflow."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from copy import deepcopy
from threading import Lock
from uuid import uuid4

from .release_review import ReviewLedger


class ReleaseJobs:
    def __init__(self, service, *, capacity=4):
        self.service = service
        self.capacity = capacity
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inkgrade-cv")
        self._rows = {}
        self._lock = Lock()

    def upload_document(self, request):
        with self._lock:
            if len(self._rows) >= self.capacity:
                raise RuntimeError("Local job capacity reached")
            job = uuid4().hex
            self._rows[job] = {"request": deepcopy(request), "future": None, "review": None}
            return job

    def start_processing(self, job):
        with self._lock:
            row = self._rows[job]
            if row["future"] is None:
                row["future"] = self._pool.submit(self.service.run, row.pop("request"))
        return self.processing_status(job)

    def processing_status(self, job):
        with self._lock:
            future = self._rows[job]["future"]
            if future is None:
                return "uploaded"
            if not future.done():
                return "processing" if future.running() else "queued"
            return "failed" if future.exception() else future.result()["result"]["status"]

    def retrieve_result(self, job, *, timeout=0):
        with self._lock:
            future = self._rows[job]["future"]
        if future is None:
            raise ValueError("Start processing before retrieving the result")
        try:
            return deepcopy(future.result(timeout=timeout)["result"])
        except TimeoutError as cause:
            raise TimeoutError("CV worker has not finished; retrieve status before retrying") from cause

    def submit_teacher_correction(self, job, **review):
        result = self.retrieve_result(job)
        with self._lock:
            row = self._rows[job]
            if row["review"] is None:
                row["review"] = ReviewLedger(result)
            return row["review"].revise(**review)

    def retrieve_verified_result(self, job):
        result = self.retrieve_result(job)
        with self._lock:
            ledger = self._rows[job]["review"]
            return (ledger or ReviewLedger(result)).export()

    def close(self):
        self._pool.shutdown(wait=True)
