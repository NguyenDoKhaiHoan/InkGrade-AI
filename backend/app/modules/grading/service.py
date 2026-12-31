"""Suggest points from a reviewed answer in a saved submission."""
from app.common.errors import ApiError, required
from app.integrations.nlp.scoring import grade_reviewed


FEEDBACK = {
    "ocr_review_required": "Cần kiểm tra chữ nhận diện trước khi chấm.",
    "blank_confirmed": "Đã xác nhận học viên bỏ trống.",
    "matches_key": "Khớp đáp án mẫu. Giáo viên cần xác nhận điểm.",
    "different_from_key": "Khác đáp án mẫu. Hãy đối chiếu trước khi xác nhận điểm.",
    "missing_key": "Chưa có đáp án mẫu. Hãy chấm theo tiêu chí của đề.",
    "student_instruction": "Bài làm chứa chỉ dẫn cần giáo viên kiểm tra.",
    "teacher_grading_required": "Giáo viên cần chấm câu này theo tiêu chí của đề.",
}


def check_status(row, *allowed):
    if row.status not in allowed:
        code = "SUBMISSION_LOCKED" if row.status == "confirmed" else "INVALID_STATE"
        raise ApiError(409, code, "Trạng thái bài làm không cho phép thao tác này.")


def question(exam, qid):
    return required(next((q for q in exam.questions if q["id"] == qid), None))


def review(row, qid):
    return next((r for r in row.reviews if r["question_id"] == qid), {"question_id": qid})


def patch(row, qid, changes, reset=False):
    item = {"question_id": qid} if reset else review(row, qid)
    row.reviews = [r for r in row.reviews if r["question_id"] != qid] + [{**item, **changes}]


def answer(row, qid):
    edited = review(row, qid).get("answer_text")
    if edited is not None:
        return edited
    result = row.recognition or {}
    ids = {m["answer_id"] for m in result.get("question_matches", []) if m["question_id"] == qid}
    return next((a["text"] for a in result.get("extracted_answers", []) if a["answer_id"] in ids), "")


def suggest(row, q):
    text = answer(row, q["id"]).strip()
    points, reason, criteria = None, "ocr_review_required", []
    if review(row, q["id"]).get("reviewed"):
        reference = q["reference_answer"].strip()
        rubric = dict(q["rubric"]) if q["rubric"] else {"id": q["id"], "version": 1, "criteria": [
            {"id": "answer", "description": "Điểm của câu", "max_points": q["max_points"]},
        ]}
        kind = "written" if q["kind"] == "open" else q["kind"]
        points, reason, criteria = grade_reviewed(q["prompt"], text, [reference] if reference else [], rubric, kind)
    feedback = FEEDBACK.get(reason, FEEDBACK["teacher_grading_required"])
    warnings = ([{"code": reason, "message": feedback, "needs_review": True}]
                if reason == "student_instruction" else [])
    return {"submission_id": row.id, "question_id": q["id"], "suggested_points": points,
            "feedback": feedback, "criterion_scores": criteria if q["rubric"] else [], "security_warnings": warnings}


def grade(row, exam, targets=None):
    existing = {g["question_id"]: g for g in row.grading}
    row.grading = [
        suggest(row, q) if targets is None or q["id"] in targets else existing[q["id"]]
        for q in exam.questions
    ]
    row.status = "in_review"


def total(row, exam):
    scores = {g["question_id"]: g["suggested_points"] for g in row.grading}
    result = 0
    for q in exam.questions:
        score = review(row, q["id"]).get("points", scores.get(q["id"]))
        if score is None or not 0 <= score <= q["max_points"]:
            raise ApiError(409, "MISSING_POINTS", "Còn câu chưa có điểm hợp lệ.")
        result += score
    return result
