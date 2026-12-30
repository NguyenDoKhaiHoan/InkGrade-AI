"""Grade only exact fill-in matches locally. No simulated NLP scores."""
from app.common.errors import ApiError, required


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
    points = None
    feedback = "Chưa có dịch vụ NLP. Giáo viên vui lòng chấm câu này."
    if not text:
        feedback = "Chưa có câu trả lời. Hãy kiểm tra ảnh và nhập nội dung."
    elif not review(row, q["id"]).get("reviewed"):
        feedback = "Cần kiểm tra chữ nhận diện trước khi chấm."
    elif q["kind"] == "fill_blank" and q["reference_answer"] and q["rubric"]:
        if text == q["reference_answer"].strip():
            points = q["max_points"]
            feedback = "Trùng khớp chính xác với đáp án mẫu. Giáo viên cần xác nhận."
        else:
            feedback = "Khác đáp án mẫu. Giáo viên vui lòng chấm câu này."
    return {"submission_id": row.id, "question_id": q["id"], "suggested_points": points,
            "feedback": feedback, "criterion_scores": [], "security_warnings": []}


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
