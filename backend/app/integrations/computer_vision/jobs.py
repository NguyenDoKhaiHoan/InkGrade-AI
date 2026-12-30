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
    writing_sources: dict[int, bytes] | None = None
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
            row.writing_sources = output.pop("_writing_sources", None) if output is not None else None
            row.status = "failed" if message else "completed"
            row.output = output
            row.error = message
            row.finished_at = monotonic()
            self._prune()

    def get(self, job_id):
        with self._lock:
            row = self._get(job_id)
            return {"job_id": job_id, "status": row.status, "processed_pages": row.processed_pages,
                    "total_pages": row.total_pages, "error": row.error, **(row.output or {})}

    def _get(self, job_id):
        self._prune()
        row = self._jobs.get(job_id)
        if row is None:
            raise HTTPException(404, "Lượt nhận diện đã hết hạn hoặc Backend vừa khởi động lại.")
        return row

    def _page(self, row, page_number):
        if row.status != "completed" or not row.output:
            raise HTTPException(409, "Trang chưa xử lý xong.")
        for page in row.output["result"]["pages"]:
            if page["page_number"] == page_number:
                return page
        raise HTTPException(404, "Không tìm thấy trang đã chọn.")

    def writing_page(self, job_id, page_number):
        with self._lock:
            row = self._get(job_id)
            page = self._page(row, page_number)
            image = (row.writing_sources or {}).get(page_number)
            if image is None:
                raise HTTPException(404, "Không có ảnh trang để đọc lại. Hãy nhận diện lại bài làm.")
            return page, image

    def add_writing_answer(self, job_id, page_number, candidate):
        with self._lock:
            row = self._get(job_id)
            page = self._page(row, page_number)
            selection = candidate["raw_prediction"]["selected_area"]
            selected = [answer for answer in page["questions"] if isinstance(answer.get("raw_prediction"), dict)
                        and "selected_area" in answer["raw_prediction"]]
            for answer in selected:
                if answer["raw_prediction"]["selected_area"] == selection:
                    return answer
            if len(selected) >= 40:
                raise HTTPException(422, "Trang đã có tối đa 40 vùng đọc lại.")
            result = row.output["result"]
            updated = {**page, "questions": [*page["questions"], candidate]}
            pages = [updated if item is page else item for item in result["pages"]]
            status = result["status"] if result.get("processing_errors") else "review_required"
            row.output = {**row.output, "result": {**result, "pages": pages, "status": status}}
            return candidate
