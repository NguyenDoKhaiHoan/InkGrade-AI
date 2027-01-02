from asyncio import sleep
from functools import partial
import json
import os
from pathlib import PureWindowsPath
import re

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.common.errors import ApiError, required
from app.database.models import Classroom, Conversation, ConversationFile, ConversationMessage, Exam, Submission, now
from app.database.session import Db
from app.integrations.computer_vision import routes as cv
from app.integrations.nlp.openai_assessment import AnalysisUnavailable, openai_status, suggest_key
from app.modules.auth.router import Auth

from . import proposal, service as svc
from .answer_files import read_answer_file
from .documents import MAX_UPLOAD, checked_file, extract_notes
from .schemas import (ApproveProposal, Assess, ConfirmRubric, Create, MessageInput, Process, ProposalOptions, Rename,
                      Review, Role, RubricInput, ScoreAnswerKey, StartProposal, SuggestAnswerKey, TeacherReview)


router = APIRouter(prefix="/api/conversations", tags=["conversations"])
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def editable(row):
    if row.state in svc.ACTIVE:
        raise ApiError(409, "JOB_ACTIVE", "Hãy đợi lượt đang chạy hoặc hủy trước khi chỉnh sửa.")


@router.get("/capabilities")
def capabilities(auth: Auth, response: Response):
    response.headers.update(PRIVATE)
    return {"ocr_configured": bool(os.getenv("INKGRADE_CV_MANIFEST")), "openai": openai_status()}


@router.get("/analytics")
def analytics(db: Db, auth: Auth, response: Response):
    response.headers.update(PRIVATE)
    owner = Classroom.teacher_id == auth.teacher_id
    exam_count = db.scalar(select(func.count(Exam.id)).join(Classroom).where(owner))
    statuses = dict(db.execute(select(Submission.status, func.count(Submission.id)).join(Exam).join(Classroom)
                              .where(owner).group_by(Submission.status)).all())
    buckets = {"0–<50%": 0, "50–<65%": 0, "65–<80%": 0, "80–100%": 0}
    confirmed = db.execute(select(Submission.confirmed_points, Exam.questions).select_from(Submission).join(Exam).join(Classroom)
                           .where(owner, Submission.status == "confirmed", Submission.confirmed_points.is_not(None)))
    for points, questions in confirmed:
        maximum = sum(q["max_points"] for q in questions)
        if maximum > 0:
            value = 100*points/maximum
            bucket = "0–<50%" if value < 50 else "50–<65%" if value < 65 else "65–<80%" if value < 80 else "80–100%"
            buckets[bucket] += 1
    return {"exams": exam_count, "submissions": sum(statuses.values()), "status_counts": statuses,
            "score_distribution": buckets}


@router.get("")
def list_conversations(db: Db, auth: Auth, response: Response, search: str = "", offset: int = 0, limit: int = 30):
    response.headers.update(PRIVATE)
    query = select(Conversation).filter_by(teacher_id=auth.teacher_id)
    if text := search.strip()[:120]:
        query = query.where(Conversation.title.icontains(text, autoescape=True))
    window = query.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).offset(max(0, offset))
    return [svc.summary(row) for row in db.scalars(window.limit(max(1, min(60, limit))))]


@router.post("", status_code=201)
def create(body: Create, db: Db, auth: Auth):
    exam, source = svc.context(db, auth, body)
    row = Conversation(teacher_id=auth.teacher_id, title=body.title, state="UPLOADED",
                       exam_id=exam.id if exam else None, submission_id=source.id if source else None)
    db.add(row)
    db.commit()
    return svc.summary(row)


@router.get("/{cid}")
def detail(cid: str, db: Db, auth: Auth, response: Response):
    row = svc.owned(db, auth, cid)
    svc.reconcile(db, row)
    response.headers.update(PRIVATE)
    return svc.row_details(db, row)


@router.patch("/{cid}")
def rename(cid: str, body: Rename, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    row.title = body.title
    db.commit()
    return svc.summary(row)


@router.delete("/{cid}", status_code=204)
def delete(cid: str, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    editable(row)
    db.delete(row)
    db.commit()


async def upload_body(request):
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_UPLOAD + 64 * 1024:
            raise cv.UploadTooLarge("Tệp vượt quá 24 MiB.")
        yield chunk


async def read_conversation_file(request, role):
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise ApiError(415, "UPLOAD_FORMAT", "Dùng biểu mẫu multipart để tải tệp.")
    try:
        form = await MultiPartParser(request.headers, upload_body(request), max_files=1, max_fields=0).parse()
    except cv.UploadTooLarge as error:
        raise ApiError(413, "FILE_TOO_LARGE", "Tệp vượt quá 24 MiB.") from error
    except (MultiPartException, cv.MultipartParseError) as error:
        raise ApiError(422, "BAD_UPLOAD", "Biểu mẫu tải tệp không hợp lệ.") from error
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise ApiError(422, "FILE_REQUIRED", "Hãy chọn tệp.")
        return checked_file(file.filename, await file.read(MAX_UPLOAD+1), role)
    finally:
        await form.close()


@router.post("/{cid}/files/{role}", status_code=201)
async def upload(cid: str, role: Role, request: Request, db: Db, auth: Auth):
    svc.owned(db, auth, cid)
    name, media, data = await read_conversation_file(request, role)
    if role == "answer_key" and name == proposal.ANSWER_KEY_NAME:
        raise ApiError(422, "BAD_FILE_NAME", "Dùng ô nhập đáp án trắc nghiệm để cập nhật đáp án của hội thoại.")
    row = svc.owned(db, auth, cid, lock=True)
    editable(row)
    if role in {"submission", "original"} and (row.raw_result or row.reviews):
        raise ApiError(409, "DOCUMENT_LOCKED", "Tạo hội thoại mới để phân tích bộ ảnh khác.")
    existing = svc.files_for(db, cid)
    limit = {"submission": 8, "original": 1, "answer_key": 2, "rubric": 2}[role]
    if sum(file.role == role for file in existing) >= limit or sum(file.size for file in existing)+len(data) > 96*1024**2:
        raise ApiError(422, "FILE_LIMIT", "Hội thoại đã đạt giới hạn số tệp hoặc dung lượng.")
    item = ConversationFile(conversation_id=cid, role=role, file_name=name, media_type=media, size=len(data), data=data)
    db.add(item)
    row.updated_at = now()
    db.commit()
    return {key: getattr(item, key) for key in ("id", "role", "file_name", "media_type", "size")}


def own_file(db, auth, cid, fid):
    svc.owned(db, auth, cid)
    return required(db.scalar(select(ConversationFile).filter_by(conversation_id=cid, id=fid)))


@router.get("/{cid}/files/{fid}")
def file_data(cid: str, fid: str, db: Db, auth: Auth):
    file = own_file(db, auth, cid, fid)
    return Response(file.data, media_type=file.media_type, headers=PRIVATE)


@router.get("/{cid}/files/{fid}/notes")
def file_notes(cid: str, fid: str, db: Db, auth: Auth, response: Response):
    file = own_file(db, auth, cid, fid)
    if file.role not in {"rubric", "answer_key"}:
        raise ApiError(422, "BAD_ROLE", "Tệp này dành cho OCR.")
    response.headers.update(PRIVATE)
    return {"text": extract_notes(file.data, PureWindowsPath(file.file_name).suffix.lower())}


@router.delete("/{cid}/files/{fid}", status_code=204)
def remove_file(cid: str, fid: str, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    editable(row)
    file = own_file(db, auth, cid, fid)
    if row.raw_result and file.role in {"submission", "original"}:
        raise ApiError(409, "DOCUMENT_LOCKED", "Tệp đã được dùng để tạo bản chép OCR.")
    db.delete(file)
    row.updated_at = now()
    db.commit()


@router.get("/{cid}/pages/{number}")
def page_image(cid: str, number: int, db: Db, auth: Auth, overlay: bool = True):
    from base64 import b64decode

    row = svc.owned(db, auth, cid)
    item = required(next((item for item in row.previews or [] if item["page_number"] == number), None))
    data = item["jpeg_base64"] if overlay else item.get("source") or item["jpeg_base64"]
    return Response(b64decode(data), media_type="image/jpeg", headers=PRIVATE)


@router.post("/{cid}/pages/{number}/writing-region")
def read_area(cid: str, number: int, body: cv.WritingArea, db: Db, auth: Auth):
    from base64 import b64decode
    from ink_annotator.demo_workflow import image_from_bytes

    row = svc.owned(db, auth, cid, lock=True)
    editable(row)
    if row.reviews:
        raise ApiError(409, "OCR_LOCKED", "Hãy khoanh các vùng cần đọc thêm trước khi xác nhận bản chép.")
    pages = (row.raw_result or {}).get("pages", [])
    page = required(next((item for item in pages if item["page_number"] == number), None))
    preview = required(next((item for item in row.previews or [] if item["page_number"] == number and item.get("source")), None))
    if len(page["questions"]) >= 200:
        raise ApiError(422, "REGION_LIMIT", "Trang đã đạt giới hạn vùng OCR.")
    bounds = tuple(round(getattr(body, field), 5) for field in ("left", "top", "right", "bottom"))
    for item in page["questions"]:
        raw = item.get("raw_prediction")
        if isinstance(raw, dict) and raw.get("selected_area") == list(bounds):
            return item
    manifest = os.getenv("INKGRADE_CV_MANIFEST")
    if not manifest:
        raise ApiError(503, "CV_NOT_CONFIGURED", "Backend chưa cấu hình OCR.")
    if not cv.worker.acquire(blocking=False):
        raise ApiError(429, "OCR_BUSY", "OCR đang đọc tài liệu khác. Hãy thử lại.", True)
    try:
        try:
            candidate = cv.configured_service(manifest).selected_writing(page, image_from_bytes(b64decode(preview["source"])), bounds)
        except ValueError as error:
            raise ApiError(422, "REGION_UNREADABLE", "Vùng đã chọn chưa đọc được. Hãy điều chỉnh khung.") from error
        if candidate is None:
            raise ApiError(422, "REGION_UNREADABLE", "OCR chưa đọc được chữ trong vùng đã chọn.")
        row.raw_result = {**row.raw_result, "pages": [{**item, "questions": [*item["questions"], candidate]}
                        if item is page else item for item in pages]}
        svc.message(db, row, "assistant", "ocr", f"Đã đọc lại một vùng chữ ở trang {number}.")
        db.commit()
        return candidate
    finally:
        cv.worker.release()


@router.get("/{cid}/status")
def status(cid: str, db: Db, auth: Auth, response: Response):
    row = svc.owned(db, auth, cid)
    svc.reconcile(db, row)
    response.headers.update(PRIVATE)
    return svc.status(row)


@router.get("/{cid}/events")
def events(cid: str, db: Db, auth: Auth):
    svc.owned(db, auth, cid)
    bind, owner = db.get_bind(), auth.teacher_id

    def load_progress():
        with Session(bind) as session:
            row = session.scalar(select(Conversation).filter_by(id=cid, teacher_id=owner))
            return svc.status(row) if row else None

    async def stream():
        previous = None
        for _ in range(24):
            data = await run_in_threadpool(load_progress)
            if data is None:
                break
            if data != previous:
                yield "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"
                previous = data
            if data["state"] not in svc.ACTIVE:
                break
            await sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={**PRIVATE, "X-Accel-Buffering": "no"})


def start_ocr(db, row, mode, request_id, options=None):
    svc.reconcile(db, row)
    if row.job and row.job["request_id"] == request_id and row.job["kind"] == "ocr":
        return svc.status(row)
    editable(row)
    if row.reviews:
        raise ApiError(409, "OCR_LOCKED", "Bản chép đã được duyệt. Tạo hội thoại khác để đọc lại toàn bộ bài.")
    files = svc.files_for(db, row.id)
    if not row.submission_id and not any(file.role == "submission" for file in files):
        raise ApiError(422, "SUBMISSION_REQUIRED", "Thêm ít nhất một tệp có vai trò Bài làm.")
    if mode == "multiple_choice" and not any(file.role == "original" for file in files):
        raise ApiError(422, "ORIGINAL_REQUIRED", "Tải đề gốc để căn trang trắc nghiệm hoặc chọn chế độ tự động.")
    manifest = os.getenv("INKGRADE_CV_MANIFEST")
    if not manifest:
        raise ApiError(503, "CV_NOT_CONFIGURED", "Backend chưa cấu hình OCR.")
    token = svc.begin(db, row, "ocr", request_id, "QUEUED")
    try:
        cv.jobs.add(partial(svc.run_ocr, db.get_bind(), row.id, token, manifest, mode, proposal_options=options))
    except HTTPException as error:
        svc.record_failure(db.get_bind(), row.id, token, "Hàng đợi OCR đang đầy. Hãy thử lại.")
        raise ApiError(429, "CV_QUEUE_FULL", "Hàng đợi OCR đang đầy. Hãy thử lại.", True) from error
    db.refresh(row)
    return svc.status(row)


@router.post("/{cid}/process", status_code=202)
def process(cid: str, body: Process, db: Db, auth: Auth):
    options = body.model_dump(include=set(ProposalOptions.model_fields)) if body.grade_after_ocr else None
    return start_ocr(db, svc.owned(db, auth, cid, lock=True), body.mode, body.request_id, options)


@router.post("/{cid}/cancel")
def cancel(cid: str, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    if row.state in svc.ACTIVE:
        svc.advance(row, "CANCELED")
        svc.message(db, row, "assistant", "status", "Đã hủy lượt xử lý. Trang đang đọc sẽ dừng ở điểm kiểm tra tiếp theo.")
        db.commit()
    return svc.status(row)


@router.post("/{cid}/reviews")
def confirm_ocr(cid: str, body: Review, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    editable(row)
    if not row.raw_result:
        raise ApiError(409, "OCR_REQUIRED", "Chạy OCR trước khi duyệt.")
    if len({item.candidate_id for item in body.corrections}) != len(body.corrections):
        raise ApiError(422, "DUPLICATE_ANSWER", "Một vùng chỉ được duyệt một lần trong mỗi lần lưu.")
    exam = db.get(Exam, row.exam_id) if row.exam_id else None
    available = {q["id"]: q for q in exam.questions} if exam else {}
    previous = {item["candidate_id"]: item for item in row.reviews}
    changes = []
    for item in body.corrections:
        svc.find_candidate(row, item.candidate_id)
        q = available.get(item.question_id)
        if item.question_id and not q:
            raise ApiError(422, "UNKNOWN_QUESTION", "Câu hỏi đã chọn không thuộc bộ đề của hội thoại.")
        kind = "written" if q and q["kind"] == "open" else q["kind"] if q else item.kind
        if item.kind != kind:
            raise ApiError(422, "QUESTION_KIND_MISMATCH", "Dạng câu cần khớp câu hỏi trong bộ đề.")
        after = {**item.model_dump(), "question_number": q["number"] if q else item.question_number,
                 "verified_at": now()}
        changes.append({"before": previous.get(item.candidate_id), "after": after})
        previous[item.candidate_id] = after
    row.reviews = list(previous.values())
    row.assessment = None
    svc.advance(row, "OCR_VERIFIED")
    svc.advance(row, "RUBRIC_VERIFIED" if all(svc.find_rubric(row, item.candidate_id) for item in body.corrections)
                else "RUBRIC_REQUIRED")
    svc.message(db, row, "teacher", "ocr_review", f"Đã đối chiếu {len(changes)} vùng trả lời.", {"corrections": changes})
    db.commit()
    return svc.status(row)


def store_rubric(db, row, candidate_id, rubric):
    editable(row)
    if not svc.find_review(row, candidate_id):
        raise ApiError(409, "OCR_REVIEW_REQUIRED", "Xác nhận chữ của câu này trước khi xác nhận rubric.")
    review = svc.find_review(row, candidate_id)
    previous = next((item for item in reversed(row.rubrics) if item["candidate_id"] == candidate_id), None)
    from uuid import uuid4

    identity = previous["id"] if previous else uuid4().hex
    version = previous["version"]+1 if previous else 1
    entry = {"id": identity, "version": version, "candidate_id": candidate_id, "question_id": review["question_id"],
             "kind": review["kind"],
             "rubric": {**rubric.model_dump(), "id": identity, "version": version}}
    row.rubrics = [*row.rubrics, entry]
    svc.advance(row, "RUBRIC_VERIFIED")
    row.assessment = None
    svc.message(db, row, "teacher", "rubric", f"Đã xác nhận rubric phiên bản {version}.", entry)
    db.commit()
    return entry


@router.post("/{cid}/rubrics")
def confirm_rubric(cid: str, body: ConfirmRubric, db: Db, auth: Auth):
    return store_rubric(db, svc.owned(db, auth, cid, lock=True), body.candidate_id, body.rubric)


@router.post("/{cid}/rubrics/{candidate_id}/from-exam")
def rubric_from_exam(cid: str, candidate_id: str, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    review = svc.find_review(row, candidate_id)
    if not review:
        raise ApiError(409, "OCR_REVIEW_REQUIRED", "Xác nhận chữ trước khi chọn rubric từ bộ đề.")
    exam = db.get(Exam, row.exam_id) if row.exam_id else None
    q = next((q for q in exam.questions if q["id"] == review["question_id"]), None) if exam else None
    if not q or not q["rubric"]:
        raise ApiError(409, "RUBRIC_REQUIRED", "Câu đã chọn chưa có rubric trong bộ đề.")
    reference = q["reference_answer"].strip()
    rubric = RubricInput(criteria=q["rubric"]["criteria"], reference_answers=[reference] if reference else [])
    return store_rubric(db, row, candidate_id, rubric)


@router.post("/{cid}/assessment", status_code=202)
def assess(cid: str, body: Assess, db: Db, auth: Auth, tasks: BackgroundTasks):
    row = svc.owned(db, auth, cid, lock=True)
    svc.reconcile(db, row)
    if row.job and row.job["kind"] == "assessment" and row.job["request_id"] == body.request_id:
        return svc.status(row)
    editable(row)
    if not svc.find_review(row, body.candidate_id):
        raise ApiError(409, "OCR_REVIEW_REQUIRED", "Cần xác nhận bản chép trước khi phân tích.")
    if not svc.find_rubric(row, body.candidate_id):
        raise ApiError(409, "RUBRIC_REQUIRED", "Cần xác nhận rubric trước khi phân tích.")
    token = svc.begin(db, row, "assessment", body.request_id, "ANALYZING", candidate_id=body.candidate_id)
    tasks.add_task(svc.run_assessment, db.get_bind(), cid, token, body.candidate_id, body.allow_openai)
    return svc.status(row)


@router.get("/{cid}/assessment")
def read_assessment(cid: str, db: Db, auth: Auth, response: Response):
    response.headers.update(PRIVATE)
    return required(svc.owned(db, auth, cid).assessment)


def start_proposal(db, row, tasks, request_id, options):
    svc.reconcile(db, row)
    if row.job and row.job["kind"] == "proposal" and row.job["request_id"] == request_id:
        return svc.status(row)
    editable(row)
    if not row.raw_result:
        raise ApiError(409, "OCR_REQUIRED", "Tải và nhận diện bài làm trước khi chấm.")
    token = svc.begin(db, row, "proposal", request_id, "ANALYZING")
    tasks.add_task(proposal.run, db.get_bind(), row.id, token, options)
    return svc.status(row)


@router.post("/{cid}/proposal", status_code=202)
def create_proposal(cid: str, body: StartProposal, db: Db, auth: Auth, tasks: BackgroundTasks):
    options = body.model_dump(include=set(ProposalOptions.model_fields))
    return start_proposal(db, svc.owned(db, auth, cid, lock=True), tasks, body.request_id, options)


def standalone_choices(row):
    candidates = svc.candidates(row)
    if row.exam_id or row.submission_id or not candidates or any(
        item.get("question_type") != "multiple_choice" for item in candidates.values()
    ):
        raise ApiError(409, "ANSWER_KEY_UNAVAILABLE", "Ô đáp án này dành cho bài trắc nghiệm được tải trực tiếp vào hội thoại.")


@router.put("/{cid}/proposal/answer-key", status_code=202)
def score_answer_key(cid: str, body: ScoreAnswerKey, db: Db, auth: Auth, tasks: BackgroundTasks):
    row = svc.owned(db, auth, cid, lock=True)
    svc.reconcile(db, row)
    editable(row)
    standalone_choices(row)
    proposal.save_answer_key(db, row, body)
    options = body.model_dump(include=set(ProposalOptions.model_fields))
    return start_proposal(db, row, tasks, body.request_id, options)


@router.post("/{cid}/proposal/import-answer-key")
async def import_answer_key(cid: str, request: Request, db: Db, auth: Auth):
    standalone_choices(svc.owned(db, auth, cid))
    name, _, data = await read_conversation_file(request, "answer_key")
    return read_answer_file(name, data)


@router.post("/{cid}/proposal/suggest-answer-key")
def suggest_answer_key(cid: str, body: SuggestAnswerKey, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid)
    standalone_choices(row)
    original = body.original_text
    if not original:
        source = next((file for file in svc.files_for(db, row.id) if file.role == "original"), None)
        if source:
            original = "\n".join(line["text"] for page in row.raw_result["pages"]
                                 for line in page.get("original_ocr_lines", []) if line.get("text"))
            if not original and source.file_name.lower().endswith(".pdf"):
                original = extract_notes(source.data, ".pdf")
    if not original.strip():
        raise ApiError(422, "ORIGINAL_TEXT_REQUIRED", "Dán nội dung đề gốc, gồm số câu, phương án và đoạn đọc nếu có.")
    try:
        return suggest_key(original[:30000])
    except AnalysisUnavailable as error:
        text = {"quota_exhausted": "Dự án OpenAI đã hết số dư. Bạn vẫn có thể nhập đáp án để chấm.",
                "missing_question_numbers": "Chưa thấy số câu trong đề gốc. Dán nội dung có số câu và các phương án."}
        status = 422 if str(error) == "missing_question_numbers" else 503
        raise ApiError(status, str(error), text.get(str(error), "GPT-4o chưa tạo được đáp án. Kiểm tra cấu hình OpenAI và đề gốc.")) from error


@router.post("/{cid}/proposal/approve")
def approve_proposal(cid: str, body: ApproveProposal, db: Db, auth: Auth):
    return proposal.approve(db, auth, svc.owned(db, auth, cid, lock=True), body)


@router.post("/{cid}/assessment/review")
def teacher_review(cid: str, body: TeacherReview, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    if (row.state != "TEACHER_REVIEW_REQUIRED" or not row.assessment or row.assessment.get("kind") == "proposal"
            or row.assessment["assessment_id"] != body.assessment_id):
        raise ApiError(409, "ASSESSMENT_CHANGED", "Mở bản phân tích mới nhất để lưu đánh giá.")
    rubric = required(svc.find_rubric(row, row.assessment["candidate_id"]))
    if body.points > sum(item["max_points"] for item in rubric["rubric"]["criteria"]):
        raise ApiError(422, "TEACHER_POINTS_OUT_OF_RANGE", "Điểm giáo viên vượt tổng điểm rubric.")
    review = {"points": body.points, "feedback": body.feedback, "reviewed_at": now()}
    row.assessment = {**row.assessment, "teacher_review": review}
    svc.advance(row, "COMPLETED")
    svc.message(db, row, "teacher", "teacher_review", body.feedback, {"assessment_id": body.assessment_id, **review})
    db.commit()
    return row.assessment


@router.delete("/{cid}/messages/{message_id}", status_code=204)
def delete_message(cid: str, message_id: str, db: Db, auth: Auth):
    row = svc.owned(db, auth, cid, lock=True)
    item = required(db.scalar(select(ConversationMessage).filter_by(
        id=message_id, conversation_id=row.id, role="teacher", kind="chat",
    )))
    if row.title == item.content[:120]:
        row.title = "Hội thoại mới"
    db.delete(item)
    db.commit()


@router.post("/{cid}/messages", status_code=201)
def chat(cid: str, body: MessageInput, db: Db, auth: Auth, tasks: BackgroundTasks):
    row = svc.owned(db, auth, cid, lock=True)
    topic = body.content.casefold()
    grading = bool(re.search(r"\bchấm\s+(?:lại|bài|điểm|toàn bộ|giúp|hộ|cho|câu)\b", topic) or topic.strip() == "chấm")
    explaining = bool(re.search(r"\b(?:vì sao|tại sao|giải thích|bao nhiêu|đã chấm|kết quả chấm)\b", topic))
    if grading and not explaining and row.state not in svc.ACTIVE:
        from uuid import uuid4

        options = body.model_dump(include=set(ProposalOptions.model_fields))
        if row.raw_result:
            text = "Mình đang lập bảng điểm đề xuất từ bài đã nhận diện."
            svc.message(db, row, "teacher", "chat", body.content)
            svc.message(db, row, "assistant", "chat", text)
            start_proposal(db, row, tasks, uuid4().hex, options)
            return {"content": text}
        if row.submission_id or any(file.role == "submission" for file in svc.files_for(db, row.id)):
            text = "Mình sẽ nhận diện bài rồi chấm theo đáp án hoặc rubric đã chọn."
            svc.message(db, row, "teacher", "chat", body.content)
            svc.message(db, row, "assistant", "chat", text)
            start_ocr(db, row, body.mode, uuid4().hex, options)
            return {"content": text}
    candidate_id = body.candidate_id
    question_lookup = re.search(r"\bcâu\s+(\d{1,3})\b", topic)
    choices = []
    if question_lookup:
        number = int(question_lookup[1])
        by_review = {item["candidate_id"]: item.get("question_number") for item in row.reviews}
        choices = [key for key, item in svc.candidates(row).items()
                   if (by_review.get(key) == number or (by_review.get(key) is None
                       and isinstance(item.get("raw_prediction"), dict)
                       and str(item["raw_prediction"].get("detected_question_number")) == str(number)))]
        if len(choices) == 1:
            candidate_id = choices[0]
    if candidate_id:
        svc.find_candidate(row, candidate_id)
    svc.message(db, row, "teacher", "chat", body.content)
    review = svc.find_review(row, candidate_id) if candidate_id else None
    rubric = svc.find_rubric(row, candidate_id) if candidate_id else None
    assessment = row.assessment if row.assessment and (
        not candidate_id or row.assessment["candidate_id"] == candidate_id) else None
    if row.assessment and row.assessment.get("kind") == "proposal" and row.state not in svc.ACTIVE:
        draft = row.assessment
        item = next((item for item in draft["rows"] if question_lookup and item["number"] == int(question_lookup[1])), None)
        if item:
            point = item["suggested_points"]
            text = (f"Câu {item['number']} được đề xuất {point:g}/{item['maximum']:g} điểm. " if point is not None else "") + item["feedback"]
            if quote := next((quote for criterion in item["criteria"] for quote in criterion.get("evidence", [])), None):
                text += f"\n\nBằng chứng đã lưu: “{quote}”"
        elif question_lookup:
            text = "Câu này chưa có trong bảng điểm."
        elif draft.get("teacher_review"):
            text = f"Giáo viên đã xác nhận {draft['teacher_review']['points']:g}/{draft['maximum']:g} điểm."
        elif draft["suggested_points"] is not None:
            text = f"Điểm đề xuất là {draft['suggested_points']:g}/{draft['maximum']:g}. Hãy kiểm tra bảng điểm rồi xác nhận."
        else:
            text = draft["feedback"] + " Hãy mở các câu được đánh dấu để xử lý trước khi xác nhận."
    elif question_lookup and row.raw_result and candidate_id not in choices:
        text = "Chưa xác định được vùng của câu này. Chọn vùng trên ảnh và kiểm tra số câu ở phần đối chiếu OCR."
    elif assessment:
        text = assessment["feedback"]
        quotes = [quote for criterion in assessment["criteria"] for quote in criterion.get("evidence", [])]
        if sample := next(iter(quotes), assessment.get("evidence")):
            text += f"\n\nBằng chứng đã lưu: “{sample}”"
    elif row.state in svc.ACTIVE:
        text = "Lượt xử lý đang chạy. Bạn có thể theo dõi trạng thái trong hội thoại."
    elif not row.raw_result:
        if re.search(r"nhận diện|nhận dạng|đọc (?:ảnh|bài)|\bocr\b", topic) and (
            row.submission_id or any(file.role == "submission" for file in svc.files_for(db, row.id))
        ):
            from uuid import uuid4

            text = "Đã gửi bài vào hàng đợi OCR. Mình sẽ hiển thị các vùng cần đối chiếu khi có kết quả."
            svc.message(db, row, "assistant", "chat", text)
            start_ocr(db, row, body.mode, uuid4().hex)
            return {"content": text}
        else:
            text = "Thêm ảnh hoặc PDF bài làm, sau đó bấm Nhận diện và chấm hoặc gửi yêu cầu chấm bài."
    elif not review:
        text = "Chọn vùng trả lời và xác nhận bản chép trong phần Đối chiếu OCR."
    elif not rubric:
        text = "Bản chép đã được xác nhận. Hãy chọn hoặc nhập rubric ở khu vực đối chiếu."
    else:
        text = f"Câu đã có rubric phiên bản {rubric['version']}. Chọn Phân tích câu để tạo nhận xét tham khảo."
    svc.message(db, row, "assistant", "chat", text)
    db.commit()
    return {"content": text}
