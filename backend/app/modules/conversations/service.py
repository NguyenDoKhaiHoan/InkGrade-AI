"""Teacher-scoped assessment state and adapters for the existing CV and NLP services."""

from base64 import b64encode
from datetime import datetime, timezone
import json
import logging
import os
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.common.errors import ApiError, required
from app.database.models import Conversation, ConversationFile, ConversationMessage, Exam, Submission, now
from app.integrations.computer_vision import routes as cv
from app.integrations.nlp.openai_assessment import AnalysisUnavailable, analyze, redact
from app.integrations.nlp.scoring import detect_prompt_injection, grade_reviewed
from app.modules.exams.router import get_exam
from app.modules.submissions.router import find as find_submission

logger = logging.getLogger(__name__)
INSTANCE = uuid4().hex
ACTIVE = {"QUEUED", "PROCESSING_CV", "ANALYZING"}
JOB_TIMEOUT = 900
LEVEL_POINTS = {"supported": 1., "partial": .5, "insufficient": 0.}
TRANSITIONS = {
    "UPLOADED": {"QUEUED"},
    "QUEUED": {"PROCESSING_CV", "FAILED", "CANCELED"},
    "PROCESSING_CV": {"OCR_REVIEW_REQUIRED", "FAILED", "CANCELED"},
    "OCR_REVIEW_REQUIRED": {"OCR_VERIFIED", "QUEUED", "ANALYZING"},
    "OCR_VERIFIED": {"RUBRIC_REQUIRED", "RUBRIC_VERIFIED", "ANALYZING"},
    "RUBRIC_REQUIRED": {"OCR_VERIFIED", "RUBRIC_VERIFIED", "ANALYZING"},
    "RUBRIC_VERIFIED": {"OCR_VERIFIED", "ANALYZING"},
    "ANALYZING": {"ASSESSMENT_READY", "FAILED", "CANCELED"},
    "ASSESSMENT_READY": {"TEACHER_REVIEW_REQUIRED"},
    "TEACHER_REVIEW_REQUIRED": {"OCR_VERIFIED", "RUBRIC_VERIFIED", "ANALYZING", "COMPLETED"},
    "COMPLETED": {"OCR_VERIFIED", "RUBRIC_VERIFIED", "ANALYZING"},
    "FAILED": {"QUEUED", "OCR_VERIFIED", "RUBRIC_VERIFIED", "ANALYZING"},
    "CANCELED": {"QUEUED", "OCR_VERIFIED", "RUBRIC_VERIFIED", "ANALYZING"},
}


class JobStopped(Exception):
    pass


def advance(row, target):
    if row.state != target and target not in TRANSITIONS.get(row.state, ()):
        raise ApiError(409, "INVALID_TRANSITION", "Bước này chưa sẵn sàng trong hội thoại.")
    row.state = target


def owned(db, auth, cid, *, lock=False):
    query = select(Conversation).filter_by(id=cid, teacher_id=auth.teacher_id)
    return required(db.scalar(query.with_for_update() if lock else query))


def message(db, row, role, kind, content, data=None):
    db.add(ConversationMessage(conversation_id=row.id, role=role, kind=kind, content=content, data=data))
    row.updated_at = now()


def context(db, auth, body):
    source = find_submission(db, auth, body.submission_id) if body.submission_id else None
    exam_id = body.exam_id or (source.exam_id if source else None)
    if source and source.exam_id != exam_id:
        raise ApiError(422, "EXAM_MISMATCH", "Bài nộp và bộ đề phải thuộc cùng một đề.")
    return (get_exam(db, auth, exam_id) if exam_id else None), source


def files_for(db, cid):
    return list(db.scalars(select(ConversationFile).filter_by(conversation_id=cid)
                           .order_by(ConversationFile.created_at, ConversationFile.id)))


def summary(row):
    return {key: getattr(row, key) for key in ("id", "title", "state", "exam_id", "submission_id", "updated_at")}


def status(row):
    job = row.job or {}
    return {"state": row.state, **{key: job.get(key) for key in ("kind", "processed", "total", "error")}}


def reconcile(db, row):
    if row.state not in ACTIVE or not row.job:
        return
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(row.job["started_at"])).total_seconds()
    if row.job["instance"] != INSTANCE or age > JOB_TIMEOUT:
        fail_job(db, row, "Lượt xử lý đã hết thời gian hoặc máy chủ vừa khởi động lại. Hãy thử lại.")
        db.commit()


def candidates(row):
    return {item["candidate_id"]: item for page in (row.raw_result or {}).get("pages", [])
            for item in page["questions"]}


def find_candidate(row, candidate_id):
    return required(candidates(row).get(candidate_id))


def find_review(row, candidate_id):
    return next((item for item in row.reviews if item["candidate_id"] == candidate_id), None)


def find_rubric(row, candidate_id):
    review = find_review(row, candidate_id)
    return next((item for item in reversed(row.rubrics) if item["candidate_id"] == candidate_id
                 and review and item["question_id"] == review["question_id"] and item["kind"] == review["kind"]), None)


def row_details(db, row):
    query = select(ConversationMessage).filter_by(conversation_id=row.id)
    messages = list(reversed(list(db.scalars(query.order_by(ConversationMessage.created_at.desc(),
                                                           ConversationMessage.id.desc()).limit(200)))))
    source = db.get(Submission, row.submission_id) if row.submission_id else None
    official = ({"points": source.confirmed_points, "at": source.confirmed_at}
                if source and source.status == "confirmed" else None)
    proposal = row.assessment if (row.assessment or {}).get("kind") == "proposal" else None
    return {**summary(row), "progress": status(row), "raw_result": row.raw_result, "reviews": row.reviews,
            "rubrics": row.rubrics, "assessment": None if proposal else row.assessment, "proposal": proposal,
            "official": official, "student_required": bool(source and not source.student_id),
            "files": [{key: getattr(file, key) for key in ("id", "role", "file_name", "media_type", "size")}
                      for file in files_for(db, row.id)],
            "messages": [{key: getattr(item, key) for key in ("id", "role", "kind", "content", "data", "created_at")}
                         for item in messages]}


def fail_job(db, row, text):
    advance(row, "FAILED")
    row.job = {**(row.job or {}), "error": text}
    message(db, row, "assistant", "error", text)


def begin(db, row, kind, request_id, state, **extra):
    advance(row, state)
    row.job = {"kind": kind, "request_id": request_id, "token": uuid4().hex, "instance": INSTANCE,
               "started_at": now(), "processed": 0, "total": None, **extra}
    db.commit()
    return row.job["token"]


def current_job(db, cid, token):
    row = db.scalar(select(Conversation).where(Conversation.id == cid).with_for_update())
    if (not row or row.state not in ACTIVE or not row.job or row.job["token"] != token):
        raise JobStopped()
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(row.job["started_at"])).total_seconds()
    if age > JOB_TIMEOUT:
        fail_job(db, row, "Lượt xử lý đã hết thời gian. Hãy thử lại.")
        db.commit()
        raise JobStopped()
    return row


def write_job(bind, cid, token, update):
    for attempt in range(4):
        try:
            with Session(bind) as db:
                update(db, current_job(db, cid, token))
                db.commit()
                return
        except StaleDataError:
            if attempt == 3:
                raise


def release_request(db, row, mode):
    from ink_annotator.cv_release import AUTO, FREE_FORM, MCQ, InputDocument, ReleaseRequest

    files = files_for(db, row.id)
    documents = tuple(InputDocument(file.file_name, file.data) for file in files if file.role == "submission")
    if row.submission_id and not documents:
        submission = required(db.get(Submission, row.submission_id))
        documents = (InputDocument(submission.file_name, submission.image),)
    original = next((InputDocument(file.file_name, file.data) for file in files if file.role == "original"), None)
    exam = db.get(Exam, row.exam_id) if row.exam_id else None
    if exam and not original and mode in {"auto", "free_form"}:
        snapshot = {"id": exam.id, "title": exam.title, "questions": [
            {"id": item["id"], "number": item["number"], "text": item["prompt"]} for item in exam.questions]}
        return cv.request_from_exam(json.dumps(snapshot), documents, automatic=mode == "auto")
    mode = {"auto": AUTO, "free_form": FREE_FORM, "multiple_choice": MCQ}[mode]
    return ReleaseRequest(exam.id if exam else row.id, mode, documents, original)


def run_ocr(bind, cid, token, manifest, mode, queue_progress, proposal_options=None):
    def progress(processed=0, total=None):
        def update(_, row):
            advance(row, "PROCESSING_CV")
            row.job = {**row.job, "processed": processed, "total": total}

        write_job(bind, cid, token, update)
        queue_progress(processed, total)

    try:
        with cv.worker:
            progress()
            with Session(bind) as db:
                req = release_request(db, current_job(db, cid, token), mode)
            output = cv.recognize(cv.configured_service(manifest), req, progress=progress)
        result = output["result"]
        if result.get("processing_errors") or not result["pages"] or all(page.get("processing_errors") for page in result["pages"]):
            raise ApiError(422, "CV_NO_PAGES", "OCR chưa đọc được trang nào. Hãy kiểm tra ảnh và thử lại.")
        sources = output.get("_writing_sources", {})
        previews = [{**item, "source": b64encode(sources[item["page_number"]]).decode("ascii")
                     if item["page_number"] in sources else None} for item in output["previews"]]
        def complete(db, row):
            row.raw_result, row.previews = result, previews
            row.reviews, row.assessment = [], None
            advance(row, "OCR_REVIEW_REQUIRED")
            count = candidates_from_result(result)
            message(db, row, "assistant", "ocr", f"OCR đã tìm thấy {count} vùng trả lời. Hãy đối chiếu với ảnh."
                    if count else "OCR chưa xác định được vùng trả lời. Hãy khoanh vùng chữ trực tiếp trên ảnh.")
            if proposal_options is not None and count:
                advance(row, "ANALYZING")
                row.job = {**row.job, "processed": 0, "total": None}

        write_job(bind, cid, token, complete)
        if proposal_options is not None and candidates_from_result(result):
            from . import proposal

            proposal.run(bind, cid, token, proposal_options)
    except JobStopped:
        pass
    except Exception as error:
        if not isinstance(error, ApiError):
            logger.warning("Conversation OCR failed (%s)", type(error).__name__)
        detail = error.detail["message"] if isinstance(error, ApiError) else "Không nhận diện được bài. Kiểm tra ảnh và cấu hình OCR rồi thử lại."
        record_failure(bind, cid, token, detail)
    return {}


def candidates_from_result(result):
    return sum(len(page["questions"]) for page in result["pages"])


def record_failure(bind, cid, token, detail):
    try:
        write_job(bind, cid, token, lambda db, row: fail_job(db, row, detail))
    except (JobStopped, StaleDataError):
        pass


def assess_review(review, rubric, prompt, allow_openai, student_name=None):
    rubric_data = rubric["rubric"]
    refs = rubric_data["reference_answers"]
    text = review["text"]
    base = {"candidate_id": review["candidate_id"], "question_id": review["question_id"],
            "rubric_id": rubric["id"], "rubric_version": rubric["version"], "requires_teacher_review": True,
            "provider": "local", "model": None, "suggested_points": None,
            "criteria": [], "detected_errors": [], "uncertainty": "", "suggested_improvements": []}
    if detect_prompt_injection(text):
        return {**base, "feedback": "Bài chứa chỉ dẫn bất thường. Giáo viên hãy đối chiếu với ảnh trước khi phân tích.",
                "warning": "student_instruction"}
    if review["state"] in {"ambiguous", "unknown", "multiple_selected"}:
        return {**base, "feedback": "Trạng thái câu trả lời cần giáo viên xác định trước khi đối chiếu đáp án."}
    if review["kind"] in {"multiple_choice", "true_false", "fill_blank"} or review["state"] == "blank":
        answer = (review["selected"] or [""])[0] if review["kind"] == "multiple_choice" else text
        points, reason, criteria = grade_reviewed(prompt, answer, refs, rubric_data, review["kind"])
        feedback = {"matches_key": "Khớp đáp án đã xác nhận.", "different_from_key": "Khác đáp án đã xác nhận.",
                    "blank_confirmed": "Giáo viên đã xác nhận bỏ trống.", "missing_key": "Cần đáp án mẫu để đối chiếu."}
        return {**base, "suggested_points": points, "criteria": criteria,
                "feedback": feedback.get(reason, "Cần giáo viên đối chiếu câu trả lời."), "reason": reason}
    if allow_openai:
        try:
            if student_name:
                import re

                text = re.sub(re.escape(student_name), "[student]", text, flags=re.IGNORECASE)
            result = analyze(prompt, text, rubric_data)
            maxima = {criterion["id"]: criterion["max_points"] for criterion in rubric_data["criteria"]}
            for entry in result["criteria"]:
                entry["suggested_points"] = round(maxima[entry["criterion_id"]] * LEVEL_POINTS[entry["finding"]], 3)
            points = round(sum(entry["suggested_points"] for entry in result["criteria"]), 3)
            return {**base, **result, "suggested_points": points}
        except AnalysisUnavailable as error:
            feedback = ("Dự án OpenAI đã hết hạn mức. Bản chép và rubric đã sẵn sàng để chấm lại."
                        if str(error) == "quota_exhausted" else
                        "Chưa có phân tích OpenAI. Giáo viên có thể đối chiếu nội dung với rubric đã lưu.")
            return {**base, "feedback": feedback,
                    "provider_error": str(error), "evidence": redact(text)[:500]}
    return {**base, "feedback": "Đã lưu bản chép và rubric. Với câu mở, giáo viên đối chiếu từng tiêu chí để chấm.",
            "evidence": redact(text)[:500]}


def run_assessment(bind, cid, token, candidate_id, allow_openai):
    from app.database.models import Student

    try:
        with Session(bind) as db:
            row = current_job(db, cid, token)
            review = find_review(row, candidate_id)
            rubric = find_rubric(row, candidate_id)
            raw = find_candidate(row, candidate_id)
            saved = db.get(Submission, row.submission_id) if row.submission_id else None
            student = db.get(Student, saved.student_id) if saved and saved.student_id else None
            name = student.name if student else None
            exam = db.get(Exam, row.exam_id) if row.exam_id else None
            matched = next((q for q in exam.questions if q["id"] == review["question_id"]), None) if exam else None
            prompt = matched["prompt"] if matched else raw.get("question_text") or ""
        evidence = assess_review(review, rubric, prompt, allow_openai, name)
        def complete(db, row):
            result = {**evidence, "assessment_id": uuid4().hex, "submission_id": row.submission_id}
            advance(row, "ASSESSMENT_READY")
            row.assessment = result
            message(db, row, "assistant", "assessment", result["feedback"], result)
            advance(row, "TEACHER_REVIEW_REQUIRED")

        write_job(bind, cid, token, complete)
    except JobStopped:
        pass
    except Exception as error:
        logger.warning("Conversation assessment failed (%s)", type(error).__name__)
        record_failure(bind, cid, token, "Không hoàn thành được phân tích. Hãy kiểm tra rubric và thử lại.")
