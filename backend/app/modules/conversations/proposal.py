"""Prepare a score proposal from OCR and commit it only after teacher approval."""

import json
from collections import defaultdict
from math import fsum
import re
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.errors import ApiError, required
from app.database.models import ConversationFile, Exam, Student, Submission, now
from app.modules.exams.router import get_exam
from app.modules.grading.service import check_status, patch, total
from app.modules.submissions.router import find as find_submission, history

from . import service as svc
from .schemas import RubricInput


ANSWER_KEY_NAME = "inkgrade-answer-key.json"


def parse_answer_entries(entries):
    text = re.sub(r"(?<=\d)\s*[:.)=-]?\s*(?=[A-D]\b)", ":", entries.upper())
    answers = {}
    for entry in re.split(r"[\s;,]+", text):
        if not entry:
            continue
        match = re.fullmatch(r"([1-9]\d{0,2}):([A-D](?:/[A-D]){0,3})", entry)
        if not match or match[1] in answers:
            raise ApiError(422, "BAD_ANSWER_KEY", "Nhập mỗi số câu một lần theo mẫu 1:A 2:C 3:B.")
        answers[match[1]] = "/".join(dict.fromkeys(match[2].split("/")))
    if not answers:
        raise ApiError(422, "BAD_ANSWER_KEY", "Nhập ít nhất một đáp án theo mẫu 1:A.")
    return answers


def save_answer_key(db, conversation, body):
    answers = parse_answer_entries(body.entries)
    data = json.dumps({"answers": answers, "points_per_question": float(body.points_per_question)}).encode("utf-8")
    existing = db.scalar(select(ConversationFile).filter_by(
        conversation_id=conversation.id, role="answer_key", file_name=ANSWER_KEY_NAME,
    ).order_by(ConversationFile.id))
    if existing:
        existing.data, existing.size = data, len(data)
    else:
        db.add(ConversationFile(conversation_id=conversation.id, role="answer_key", file_name=ANSWER_KEY_NAME,
                                media_type="application/json", size=len(data), data=data))


def saved_answer_key(db, conversation):
    file = db.scalar(select(ConversationFile).filter_by(
        conversation_id=conversation.id, role="answer_key", file_name=ANSWER_KEY_NAME,
    ).order_by(ConversationFile.id))
    return json.loads(file.data) if file else None


def numbered_choices(candidates, verified, key):
    by_number = defaultdict(list)
    for raw in candidates.values():
        correction = verified.get(raw["candidate_id"])
        if (correction or raw).get("kind" if correction else "question_type") != "multiple_choice":
            continue
        number = str(correction["question_number"] if correction else raw.get("question_id"))
        if number in key["answers"]:
            by_number[number].append((raw, correction))
    points = key["points_per_question"]
    specs = []
    for number, option in sorted(key["answers"].items(), key=lambda item: int(item[0])):
        regions = by_number[number]
        confirmed = [item for item in regions if item[1]]
        unique = confirmed or regions
        raw, correction = unique[0] if len(unique) == 1 else (None, None)
        criterion = {"id": "answer", "description": "Chọn đúng phương án.", "max_points": points}
        specs.append({"id": number, "question_id": None, "number": int(number), "kind": "multiple_choice",
                      "prompt": (raw or {}).get("question_text") or "", "maximum": points,
                      "rubric": rubric_entry({"criteria": [criterion]}, number, option.split("/")),
                      "raw": raw, "review": correction,
                      "missing": "Có nhiều vùng cùng khớp câu. Hãy đối chiếu lại số câu." if regions
                      else "OCR chưa ghép được vùng trả lời cho số câu này."})
    return specs


WRITING_RUBRIC = {
    "criteria": [
        {"id": "content", "description": "Bám sát đề và phát triển các ý bằng chi tiết phù hợp.", "max_points": 4},
        {"id": "organization", "description": "Sắp xếp ý mạch lạc và sử dụng liên kết phù hợp.", "max_points": 2},
        {"id": "vocabulary", "description": "Dùng từ tiếng Anh chính xác và phù hợp ngữ cảnh.", "max_points": 2},
        {"id": "language", "description": "Dùng cấu trúc câu, ngữ pháp và chính tả phù hợp.", "max_points": 2},
    ],
    "reference_answers": [],
    "teacher_instructions": "Áp dụng thang điểm bài viết tiếng Anh. Dựa trên bản chép và đề bài đã đọc được.",
}


def rubric_entry(rubric, identity, references=()):
    rubric_id, version = rubric.get("id", identity), rubric.get("version", 1)
    return {"id": rubric_id, "version": version, "rubric": {
        **rubric, "id": rubric_id, "version": version, "reference_answers": rubric.get("reference_answers", list(references)),
        "teacher_instructions": rubric.get("teacher_instructions", ""),
    }}


def exam_rubric(question):
    reference = question.get("reference_answer", "").strip()
    rubric = question.get("rubric")
    if not rubric and not reference:
        return None
    rubric = rubric or {"criteria": [{"id": "answer", "description": "Độ chính xác so với đáp án và yêu cầu của câu.",
                                      "max_points": question["max_points"]}]}
    return rubric_entry(rubric, question["id"], [reference] if reference else [])


def attached_rubric(db, row):
    files = [file for file in svc.files_for(db, row.id) if file.role == "rubric" and file.file_name.lower().endswith(".json")]
    if len(files) != 1 or files[0].size > 128 * 1024:
        return None
    try:
        rubric = RubricInput.model_validate(json.loads(files[0].data.decode("utf-8-sig")))
    except ValueError:
        return None
    return rubric_entry(rubric.model_dump(), files[0].id)


def raw_fields(raw):
    value = raw.get("raw_prediction")
    return value if isinstance(value, dict) else {}


def as_review(raw, spec):
    prediction = raw.get("resolved_prediction") or {}
    selected = prediction.get("selected_options") or []
    return {"candidate_id": raw["candidate_id"], "question_id": spec["question_id"], "kind": spec["kind"],
            "text": raw.get("raw_recognized_answer") or "", "selected": selected,
            "state": prediction.get("answer_state", "unknown")}


def needs_ocr_check(raw, review):
    if review["kind"] == "multiple_choice":
        return bool((raw.get("resolved_prediction") or {}).get("ambiguous_options"))
    lines = raw_fields(raw).get("answer_lines") or []
    if lines:
        return any(line.get("needs_review") or not line.get("text") for line in lines)
    confidence = (raw.get("confidence") or {}).get("recognition")
    return confidence is None or confidence < .8 or "missing_transcript" in " ".join(raw.get("review_reasons", []))


def configuration(db, row, options, answer_key=None):
    candidates = svc.candidates(row)
    verified = {answer["candidate_id"]: answer for answer in row.reviews}
    exam = db.get(Exam, row.exam_id) if row.exam_id else None
    if exam:
        matched = defaultdict(list)
        for raw in candidates.values():
            correction = verified.get(raw["candidate_id"])
            matched[correction["question_id"] if correction else raw.get("question_id")].append(raw)
        specs = []
        for q in exam.questions:
            regions = matched[q["id"]]
            raw = regions[0] if len(regions) == 1 else None
            custom = svc.find_rubric(row, raw["candidate_id"]) if raw else None
            if custom and abs(fsum(c["max_points"] for c in custom["rubric"]["criteria"]) - q["max_points"]) > 1e-6:
                custom = None
            specs.append({"id": q["id"], "question_id": q["id"], "number": q["number"], "kind": "written" if q["kind"] == "open" else q["kind"],
                          "prompt": q["prompt"], "maximum": q["max_points"], "rubric": custom or exam_rubric(q),
                          "raw": raw, "review": verified.get(raw["candidate_id"]) if raw else None,
                          "missing": "Có nhiều vùng cùng khớp câu. Hãy ghép lại vùng đúng." if regions else "Chưa ghép được vùng trả lời với câu trong bộ đề."})
        return specs, exam.title

    if answer_key:
        return numbered_choices(candidates, verified, answer_key), "Đáp án trắc nghiệm đã nhập"

    single_rubric = attached_rubric(db, row)
    use_preset = options["writing_rubric"] and single_rubric is None and len(candidates) == 1
    if use_preset:
        single_rubric = rubric_entry(WRITING_RUBRIC, "english-writing-10")
    specs = []
    for index, (identity, raw) in enumerate(candidates.items(), 1):
        review = verified.get(identity)
        kind = review["kind"] if review else (
            "fill_blank" if raw_fields(raw).get("kind") == "inline_fill" else raw.get("question_type", "written")
        )
        rubric = svc.find_rubric(row, identity)
        if len(candidates) == 1 and kind in {"written", "rewrite"}:
            rubric = rubric or single_rubric
        number = review.get("question_number") if review else raw_fields(raw).get("detected_question_number")
        specs.append({"id": identity, "question_id": None, "number": int(number or index) if str(number or index).isdigit() else index,
                      "kind": kind, "prompt": options["writing_prompt"] or raw.get("question_text") or "", "maximum": fsum(c["max_points"] for c in rubric["rubric"]["criteria"]) if rubric else None,
                      "rubric": rubric, "raw": raw, "review": review, "missing": "Chưa đọc được bài làm."})
    preset_applied = use_preset and specs[0]["rubric"] is single_rubric
    return specs, "Rubric viết tiếng Anh · 10 điểm" if preset_applied else "Tiêu chí của hội thoại"


def grade_row(spec, options, student_name):
    raw, rubric = spec["raw"], spec["rubric"]
    row = {key: spec[key] for key in ("id", "question_id", "number", "prompt", "maximum")}
    row.update(candidate_id=raw["candidate_id"] if raw else None, suggested_points=None, check_ocr=False,
               feedback="", transcript="", criteria=[], rubric_snapshot=rubric["rubric"] if rubric else None)
    if not raw:
        return {**row, "feedback": spec["missing"]}
    review = spec["review"] or as_review(raw, spec)
    text = (review["selected"] or [""])[0] if review["kind"] == "multiple_choice" else review["text"]
    row["transcript"] = text
    if not rubric:
        return {**row, "feedback": "Cần đáp án hoặc rubric trước khi chấm."}
    if rubric["id"] == "english-writing-10" and not spec["prompt"]:
        return {**row, "feedback": "OCR chưa đọc được đề bài. Nhập đề bài trong tùy chọn chấm rồi thử lại."}
    if review["state"] not in {"answered", "blank"} or (review["state"] == "blank" and not spec["review"]):
        if review["kind"] == "multiple_choice" and not spec["review"]:
            reasons = set(raw.get("review_reasons", ()))
            if "missing_option_label_or_text" in reasons:
                return {**row, "feedback": "OCR đọc thiếu nhãn hoặc nội dung phương án. Đối chiếu dấu khoanh trên ảnh."}
            if reasons & {"insufficient_visible_circle_evidence", "competing_visible_circle_evidence"}:
                return {**row, "feedback": "OCR chưa xác định chắc chắn phương án được khoanh. Đối chiếu dấu khoanh trên ảnh."}
        return {**row, "feedback": "Cần xác nhận vùng này có câu trả lời hay bỏ trống."}
    if (review["state"] == "answered" and not text.strip()) or (review["kind"] == "multiple_choice" and review["state"] == "answered" and len(review["selected"]) != 1):
        return {**row, "feedback": "OCR chưa đọc rõ câu trả lời."}
    if review["kind"] in {"written", "rewrite"} and review["state"] == "answered" and not options["allow_openai"]:
        return {**row, "feedback": "Bật cho phép OpenAI trong Tùy chọn chấm để hệ thống đề xuất điểm câu tự luận."}
    try:
        result = svc.assess_review(review, rubric, spec["prompt"], options["allow_openai"], student_name)
    except ValueError:
        return {**row, "feedback": "Đáp án của câu chưa đúng định dạng."}
    return {**row, **{key: result.get(key) for key in ("feedback", "suggested_points", "provider", "model", "criteria",
                                                     "uncertainty", "provider_error", "detected_errors", "suggested_improvements")},
            "check_ocr": not spec["review"] and needs_ocr_check(raw, review)}


def run(bind, cid, token, options):
    try:
        with Session(bind) as db:
            conversation = svc.current_job(db, cid, token)
            answer_key = saved_answer_key(db, conversation) if not conversation.exam_id else None
            specs, label = configuration(db, conversation, options, answer_key)
            submission = db.get(Submission, conversation.submission_id) if conversation.submission_id else None
            student = db.get(Student, submission.student_id) if submission and submission.student_id else None
            student_name = student.name if student else None
            version = submission.version if submission else None

        rows = []
        for index, spec in enumerate(specs, 1):
            def progress(_, row):
                row.job = {**row.job, "processed": index-1, "total": len(specs)}

            svc.write_job(bind, cid, token, progress)
            rows.append(grade_row(spec, options, student_name))
        scored = [row for row in rows if row["suggested_points"] is not None]
        ready = bool(rows) and len(scored) == len(rows)
        result = {"kind": "proposal", "assessment_id": uuid4().hex, "rows": rows, "label": label,
                  "suggested_points": round(fsum(row["suggested_points"] for row in scored), 2) if ready else None,
                  "answer_key": answer_key,
                  "submission_version": version, "maximum": fsum(row["maximum"] or 0 for row in rows),
                  "candidate_id": None, "feedback": f"Đã đề xuất điểm cho {len(scored)}/{len(rows)} câu." if rows else
                  "Chưa tìm được vùng trả lời. Hãy khoanh vùng trên ảnh để đọc lại.", "criteria": []}

        def complete(db, row):
            svc.advance(row, "ASSESSMENT_READY")
            row.assessment = result
            svc.message(db, row, "assistant", "proposal", result["feedback"], {"assessment_id": result["assessment_id"]})
            svc.advance(row, "TEACHER_REVIEW_REQUIRED")

        svc.write_job(bind, cid, token, complete)
    except svc.JobStopped:
        pass
    except Exception as error:
        svc.logger.warning("Conversation score proposal failed (%s)", type(error).__name__)
        svc.record_failure(bind, cid, token, "Không tạo được điểm đề xuất. Hãy kiểm tra rubric và thử lại.")


def approve(db, auth, conversation, body):
    result = conversation.assessment or {}
    if result.get("kind") != "proposal" or result.get("assessment_id") != body.assessment_id:
        raise ApiError(409, "ASSESSMENT_CHANGED", "Hãy mở bảng điểm đề xuất mới nhất.")
    if result.get("teacher_review"):
        return result
    if conversation.state != "TEACHER_REVIEW_REQUIRED" or result["suggested_points"] is None:
        raise ApiError(409, "MISSING_POINTS", "Còn câu cần xử lý trước khi xác nhận điểm.")
    rows = result["rows"]
    if not {row["id"] for row in rows if row["check_ocr"]}.issubset(body.checked_rows):
        raise ApiError(409, "OCR_REVIEW_REQUIRED", "Hãy kiểm tra các vùng OCR được đánh dấu.")
    points = result["suggested_points"]
    if conversation.submission_id:
        exam = get_exam(db, auth, conversation.exam_id, lock=True)
        submission = find_submission(db, auth, conversation.submission_id, lock=True)
        check_status(submission, "recognized", "in_review", "recognition_failed")
        if submission.version != result["submission_version"] or submission.exam_id != conversation.exam_id:
            raise ApiError(409, "SUBMISSION_CHANGED", "Bài nộp đã thay đổi. Hãy chấm lại để cập nhật điểm.")
        if any(file.role == "submission" for file in svc.files_for(db, conversation.id)):
            raise ApiError(409, "SUBMISSION_DOCUMENT_CHANGED", "Mở hội thoại từ bài nộp và chấm ảnh của bài nộp đó để ghi điểm lớp.")
        if not submission.student_id and body.student_id:
            student = required(db.scalar(select(Student).filter_by(id=body.student_id, classroom_id=exam.classroom_id)))
            if db.scalar(select(Submission.id).filter_by(exam_id=exam.id, student_id=student.id)):
                raise ApiError(409, "STUDENT_LOCKED", "Học viên đã có bài cho bộ đề này.")
            submission.student_id = student.id
            match = submission.student_match or {"name_text": "", "confidence": 0}
            submission.student_match = {**match, "needs_review": False}
        if not submission.student_id:
            raise ApiError(409, "STUDENT_REQUIRED", "Chọn học viên để lưu điểm vào lớp.")
        submission.grading = [{"submission_id": submission.id, "question_id": row["question_id"], "suggested_points": row["suggested_points"],
                               "feedback": row["feedback"], "criterion_scores": row["criteria"], "security_warnings": []} for row in rows]
        for row in rows:
            patch(submission, row["question_id"], {"reviewed": True, "answer_text": row["transcript"],
                                                      "points": row["suggested_points"], "feedback": row["feedback"]}, reset=True)
        submission.confirmed_points = round(total(submission, exam), 2)
        submission.status, submission.confirmed_at = "confirmed", now()
        history(db, auth, submission, "confirm")

    teacher_review = {"points": points, "reviewed_at": now(), "saved_to_class": bool(conversation.submission_id)}
    conversation.assessment = {**result, "teacher_review": teacher_review}
    svc.advance(conversation, "COMPLETED")
    svc.message(db, conversation, "teacher", "teacher_review", f"Đã xác nhận điểm đề xuất {points:g}/{result['maximum']:g}.",
                {"assessment_id": result["assessment_id"], **teacher_review})
    db.commit()
    return conversation.assessment
