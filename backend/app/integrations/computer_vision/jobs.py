"""Bounded, in-process jobs for the local OCR endpoint."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException

logger = logging.getLogger(__name__)


@dataclass
class Job:
    status: str = "queued"
    processed_pages: int = 0
    total_pages: int | None = None
    output: dict | None = None
    error: str | None = None
    finished_at: float | None = None


class RecognitionJobs:
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="http-cv")

    def _prune(self):
        cutoff = monotonic() - 20 * 60
        finished = sorted((row.finished_at, key) for key, row in self._jobs.items() if row.finished_at is not None)
        for index, (finished_at, key) in enumerate(finished):
            if finished_at < cutoff or index < len(finished) - 8:
                del self._jobs[key]

    def add(self, run):
        with self._lock:
            self._prune()
            if sum(row.finished_at is None for row in self._jobs.values()) >= 2:
                raise HTTPException(429, "Hàng đợi nhận diện đang đầy. Hãy thử lại sau khi một lượt kết thúc.")
            job_id = uuid4().hex
            self._jobs[job_id] = Job()
            self._executor.submit(self._run, job_id, run)
        return job_id

    def _run(self, job_id, run):
        def progress(processed=0, total=None):
            with self._lock:
                row = self._jobs[job_id]
                row.status = "processing"
                row.processed_pages = processed
                row.total_pages = total

        output, message = None, None
        try:
            output = run(progress)
        except HTTPException as error:
            message = error.detail
        except Exception:
            logger.exception("Recognition job %s failed", job_id)
            message = "Không xử lý được lượt nhận diện này. Hãy kiểm tra tệp và thử lại."
        with self._lock:
            row = self._jobs[job_id]
            row.status = "failed" if message else "completed"
            row.output = output
            row.error = message
            row.finished_at = monotonic()
            self._prune()

    def get(self, job_id):
        with self._lock:
            self._prune()
            row = self._jobs.get(job_id)
            if row is None:
                raise HTTPException(404, "Lượt nhận diện đã hết hạn hoặc Backend vừa khởi động lại.")
            return {"job_id": job_id, "status": row.status, "processed_pages": row.processed_pages,
                    "total_pages": row.total_pages, "error": row.error, **(row.output or {})}
