"""Local review endpoint for the Ink Annotator release pipeline."""
from base64 import b64encode
from functools import lru_cache
import json
import logging
import os
from pathlib import Path, PureWindowsPath
from threading import Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .jobs import RecognitionJobs

router = APIRouter(prefix="/api/cv", tags=["computer vision"])
logger = logging.getLogger(__name__)
worker = Lock()
jobs = RecognitionJobs()
MAX_FILE_BYTES = 24 * 1024**2
MAX_BODY_BYTES = 96 * 1024**2
MAX_METADATA_BYTES = 1024**2
MAX_SUBMISSION_FILES = 8
DOCUMENT_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg"}


class UploadTooLarge(MultiPartException):
    pass


class ExamQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=120)
    number: int = Field(strict=True, ge=1, le=999)
    text: str = Field(min_length=1)


class ExamSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1)
    questions: list[ExamQuestion] = Field(min_length=1, max_length=999)


class WritingArea(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    left: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    right: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def check_area(self):
        if self.right-self.left < .006 or self.bottom-self.top < .005:
            raise ValueError("Vùng cần đọc quá nhỏ.")
        return self


async def bounded_upload(request):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise UploadTooLarge("Tổng dung lượng yêu cầu tối đa 96 MiB.")
        yield chunk


@lru_cache(maxsize=1)
def load_service(path: str):
    import cv2
    import torch
    from ink_annotator.cv_release import ReleaseService
    from ink_annotator.ocr_pipeline import PaddleRecognition

    manifest_file = Path(path).resolve(strict=True)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8-sig"))
    work_root = Path(os.environ.get("INKGRADE_CV_WORK_DIR") or "uploads/cv-work")
    writing_recognizer = None
    writing_model_dir = os.environ.get("INKGRADE_CV_WRITING_MODEL_DIR")
    if writing_model_dir:
        try:
            writing_recognizer = PaddleRecognition(Path(writing_model_dir).resolve(strict=True), "cpu")
        except (ImportError, KeyError, TypeError, ValueError, OSError):
            logger.exception("Could not load optional handwriting recognizer; using the release models")
    torch.set_num_threads(3)
    cv2.setNumThreads(2)
    return ReleaseService(manifest, work_root, writing_recognizer=writing_recognizer)


async def read_document(file, *, suffixes=DOCUMENT_SUFFIXES, limit=MAX_FILE_BYTES):
    if not isinstance(file, UploadFile) or not file.filename:
        raise HTTPException(422, "Cần chọn tệp hợp lệ.")
    filename = PureWindowsPath(file.filename).name
    if Path(filename).suffix.lower() not in suffixes:
        raise HTTPException(422, "Định dạng tệp không được hỗ trợ cho trường này.")
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{filename} vượt quá {limit // 1024**2} MiB.")
    if not data:
        raise HTTPException(422, f"{filename} là tệp rỗng.")
    return filename, data


def request_from_exam(snapshot, documents, *, automatic=False):
    from ink_annotator.cv_release import AUTO, FREE_FORM, InputDocument, ReleaseRequest

    try:
        exam = ExamSnapshot.model_validate_json(snapshot)
    except ValidationError as error:
        raise HTTPException(422, "Dữ liệu bộ đề không hợp lệ. Kiểm tra lại nội dung và số thứ tự các câu.") from error

    questions = sorted(exam.questions, key=lambda question: question.number)
    if (len({question.number for question in questions}) != len(questions)
            or len({question.id for question in questions}) != len(questions)):
        raise HTTPException(422, "Bộ đề có câu hỏi trùng số thứ tự hoặc mã câu.")

    text = "\n".join([exam.title, "", *(f"{question.number}. {question.text}" for question in questions)])
    original = InputDocument("exam.txt", text.encode("utf-8"))
    metadata = {
        "exam_id": exam.id,
        "verified": True,
        "original_sha256": original.digest,
        "questions": [
            {"number": str(question.number), "question_id": question.id, "question_text": question.text}
            for question in questions
        ],
    }
    return ReleaseRequest(exam.id, AUTO if automatic else FREE_FORM, documents, original, metadata)


async def release_request(form):
    from ink_annotator.cv_release import AUTO, InputDocument, ReleaseRequest

    files = form.getlist("submission")
    if not 1 <= len(files) <= MAX_SUBMISSION_FILES:
        raise HTTPException(422, "Cần từ 1 đến 8 tệp bài làm.")

    snapshot = form.get("exam")
    if snapshot is not None:
        if not isinstance(snapshot, str) or len(form.getlist("exam")) != 1 or set(form) != {"exam", "submission"}:
            raise HTTPException(422, "Gửi dữ liệu của một bộ đề cùng các tệp bài làm.")
        documents = tuple([InputDocument(*await read_document(file)) for file in files])
        return request_from_exam(snapshot, documents)
    if set(form) <= {"submission", "original"}:
        originals = form.getlist("original")
        if len(originals) > 1:
            raise HTTPException(422, "Chọn một tệp đề gốc.")
        documents = tuple([InputDocument(*await read_document(file)) for file in files])
        original = InputDocument(*await read_document(originals[0])) if originals else None
        return ReleaseRequest(f"upload-{uuid4().hex}", AUTO, documents, original)
    return await release_request_with_template(form, files)


async def release_request_with_template(form, files):
    from ink_annotator.cv_release import FREE_FORM, MCQ, MODES, WRITTEN, InputDocument, ReleaseRequest

    mode = form.get("document_type")
    exam_id = form.get("exam_id")
    if mode not in MODES or not isinstance(exam_id, str) or not 0 < len(exam_id.strip()) <= 120:
        raise HTTPException(422, "Cần mã đề (tối đa 120 ký tự) và dạng tài liệu hợp lệ.")

    original = form.get("original")
    metadata = form.get("metadata")
    reference = form.get("reference")
    if mode in (MCQ, WRITTEN) and original is None:
        raise HTTPException(422, "Cần tệp đề gốc cho chế độ này.")
    if mode == WRITTEN and metadata is None:
        raise HTTPException(422, "Cần tệp JSON định nghĩa mẫu cho bài viết theo mẫu.")
    if mode == FREE_FORM and (original is None) != (metadata is None):
        raise HTTPException(422, "Tải cùng lúc đề gốc và JSON danh sách câu khi đối chiếu bài tự do.")
    if reference is not None and mode != WRITTEN:
        raise HTTPException(422, "Ảnh tham chiếu chỉ áp dụng cho bài viết theo mẫu.")

    documents = tuple([InputDocument(*await read_document(file)) for file in files])
    if original is not None:
        suffixes = DOCUMENT_SUFFIXES | {".txt"} if mode == FREE_FORM else DOCUMENT_SUFFIXES
        original = InputDocument(*await read_document(original, suffixes=suffixes))
    if reference is not None:
        reference = InputDocument(*await read_document(reference, suffixes=DOCUMENT_SUFFIXES - {".pdf"}))
    if metadata is not None:
        _, data = await read_document(metadata, suffixes={".json"}, limit=MAX_METADATA_BYTES)
        try:
            metadata = json.loads(data)
        except ValueError as error:
            raise HTTPException(422, "Tệp định nghĩa mẫu cần chứa JSON hợp lệ.") from error
        if not isinstance(metadata, dict):
            raise HTTPException(422, "Tệp định nghĩa mẫu cần chứa một đối tượng JSON.")
    return ReleaseRequest(exam_id.strip(), mode, documents, original, metadata, reference)


def recognize(service, request, *, progress=None):
    import cv2
    from ink_annotator.demo_workflow import image_from_bytes
    from ink_annotator.release_demo_support import overlay

    run = service.run(request, on_progress=progress) if progress is not None else service.run(request)
    result = run["result"]
    previews, sources = [], {}
    for page in result["pages"]:
        number = page["page_number"]
        payload = run["previews"][number]["submission"]
        image = overlay(payload, page)
        height, width = image.shape[:2]
        scale = min(1, 1200 / max(width, height))
        if scale < 1:
            image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                               interpolation=cv2.INTER_AREA)
        ok, image = cv2.imencode(".jpg", cv2.cvtColor(image, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])
        if ok:
            previews.append({"page_number": number, "jpeg_base64": b64encode(image).decode("ascii")})
        if progress is not None:
            clean = image_from_bytes(payload)
            factor = min(1., 2300/max(clean.shape[:2]))
            if factor < 1.:
                clean = cv2.resize(clean, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
            encoded, data = cv2.imencode(".jpg", clean, [cv2.IMWRITE_JPEG_QUALITY, 93])
            if encoded:
                sources[number] = data.tobytes()
    output = {"result": result, "previews": previews}
    if sources:
        output["_writing_sources"] = sources
    return output


def recognition_manifest(request):
    manifest = os.environ.get("INKGRADE_CV_MANIFEST")
    if not manifest:
        raise HTTPException(503, "Backend chưa cấu hình INKGRADE_CV_MANIFEST để chạy OCR.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Cần gửi biểu mẫu multipart có tệp bài làm.")
    return manifest


def configured_service(manifest):
    try:
        return load_service(manifest)
    except (ImportError, KeyError, TypeError, ValueError, OSError):
        logger.exception("Could not configure the CV worker")
        raise HTTPException(503, "Không khởi tạo được OCR. Kiểm tra manifest và phụ thuộc của CV.") from None


async def read_request(request):
    parser = MultiPartParser(request.headers, bounded_upload(request), max_files=MAX_SUBMISSION_FILES + 3,
                             max_fields=2, max_part_size=MAX_METADATA_BYTES)
    try:
        form = await parser.parse()
    except UploadTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except (MultiPartException, MultipartParseError) as error:
        raise HTTPException(400, "Biểu mẫu tải lên không hợp lệ.") from error
    try:
        return await release_request(form)
    except ImportError as error:
        raise HTTPException(503, "Backend thiếu phụ thuộc để đọc tài liệu OCR.") from error
    finally:
        await form.close()


@router.post("/recognize")
async def recognize_submission(request: Request, response: Response):
    manifest = recognition_manifest(request)
    job = await read_request(request)
    if not worker.acquire(blocking=False):
        raise HTTPException(429, "Bộ nhận diện đang xử lý bài khác. Vui lòng thử lại sau.")
    try:
        service = await run_in_threadpool(configured_service, manifest)
        response.headers["Cache-Control"] = "no-store"
        return await run_in_threadpool(recognize, service, job)
    finally:
        worker.release()


@router.post("/jobs", status_code=202)
async def start_recognition_job(request: Request, response: Response):
    manifest = recognition_manifest(request)
    job = await read_request(request)

    def process(progress):
        with worker:
            progress()
            return recognize(configured_service(manifest), job, progress=progress)

    response.headers["Cache-Control"] = "no-store"
    return {"job_id": jobs.add(process)}


@router.get("/jobs/{job_id}")
def recognition_job(job_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return jobs.get(job_id)


@router.get("/jobs/{job_id}/pages/{page_number}/source")
def writing_source(job_id: str, page_number: int):
    _, image = jobs.writing_page(job_id, page_number)
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/jobs/{job_id}/pages/{page_number}/writing-region")
def reread_writing(job_id: str, page_number: int, area: WritingArea, response: Response):
    from ink_annotator.demo_workflow import image_from_bytes

    page, source = jobs.writing_page(job_id, page_number)
    manifest = os.environ.get("INKGRADE_CV_MANIFEST")
    if not manifest:
        raise HTTPException(503, "Backend chưa cấu hình OCR.")
    if not worker.acquire(blocking=False):
        raise HTTPException(429, "OCR đang xử lý bài khác. Vui lòng thử lại.")
    try:
        service = configured_service(manifest)
        bounds = tuple(round(value, 5) for value in (area.left, area.top, area.right, area.bottom))
        try:
            candidate = service.selected_writing(page, image_from_bytes(source), bounds)
        except ValueError:
            logger.exception("Selected writing OCR could not process the chosen area")
            raise HTTPException(422, "Không đọc được vùng đã chọn. Hãy khoanh riêng phần trả lời của một câu.") from None
        if candidate is None:
            raise HTTPException(422, "Chưa đọc được chữ trong vùng này. Hãy điều chỉnh vùng khoanh.")
        response.headers["Cache-Control"] = "no-store"
        return {"candidate": jobs.add_writing_answer(job_id, page_number, candidate)}
    finally:
        worker.release()
