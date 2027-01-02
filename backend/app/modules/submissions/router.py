from copy import deepcopy

from fastapi import APIRouter, BackgroundTasks, Form, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.common.errors import ApiError, invalid, required
from app.database.models import Classroom, Confirmation, Exam, Student, Submission, now
from app.database.session import Db
from app.modules.auth.router import Auth
from app.modules.classrooms.router import classroom
from app.modules.exams.router import get_exam
from app.modules.grading.service import check_status, grade, patch, question, review, total
from app.modules.submissions.service import dto, process, read_image

router = APIRouter(prefix="/api", tags=["submissions & results"])


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer_text: str | None = Field(default=None, max_length=50000)
    feedback: str | None = Field(default=None, max_length=10000)
    points: float | None = Field(default=None, ge=0, strict=True, allow_inf_nan=False)
    reviewed: bool | None = None


class Answer(BaseModel):
    answer_text: str = Field(min_length=1, max_length=50000)


class Target(BaseModel):
    target_question_id: str


class Assignment(BaseModel):
    student_id: str


def find(db, auth, sid, *, lock=False):
    query = (select(Submission).join(Exam).join(Classroom)
             .where(Submission.id == sid, Classroom.teacher_id == auth.teacher_id))
    return required(db.scalar(query.with_for_update(of=Submission) if lock else query))


def save(db, row):
    db.commit()
    return dto(row)


def enqueue(db, row, tasks):
    data = save(db, row)
    tasks.add_task(process, db.get_bind(), row.id, row.status)
    return data


@router.get("/exams/{eid}/submissions")
def submissions(eid: str, db: Db, auth: Auth):
    get_exam(db, auth, eid)
    return [dto(row) for row in db.scalars(select(Submission).filter_by(exam_id=eid).order_by(Submission.id))]


@router.post("/exams/{eid}/submissions", status_code=202)
def upload(eid: str, file: UploadFile, db: Db, auth: Auth, tasks: BackgroundTasks,
           auto_grade: bool = Form(True)):
    get_exam(db, auth, eid, lock=True)
    row = Submission(exam_id=eid, auto_grade=auto_grade, status="recognizing", **read_image(file))
    db.add(row)
    return enqueue(db, row, tasks)


@router.get("/submissions/{sid}/image")
def image(sid: str, db: Db, auth: Auth):
    row = find(db, auth, sid)
    return Response(row.image, media_type=row.media_type,
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/submissions/{sid}/recognize", status_code=202)
def retry(sid: str, db: Db, auth: Auth, tasks: BackgroundTasks):
    row = find(db, auth, sid)
    check_status(row, "recognition_failed")
    row.status, row.error = "recognizing", None
    return enqueue(db, row, tasks)


@router.post("/submissions/{sid}/grade", status_code=202)
def start_grading(sid: str, db: Db, auth: Auth, tasks: BackgroundTasks):
    row = find(db, auth, sid)
    check_status(row, "recognized")
    row.status = "grading"
    return enqueue(db, row, tasks)


@router.patch("/submissions/{sid}/questions/{qid}")
def edit(sid: str, qid: str, body: Edit, db: Db, auth: Auth):
    row = find(db, auth, sid)
    check_status(row, "recognized", "in_review")
    q = question(db.get(Exam, row.exam_id), qid)
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(value is None and key != "points" for key, value in changes.items()):
        invalid("Dữ liệu chỉnh sửa không hợp lệ.")
    if row.status == "recognized" and {"points", "feedback"}.intersection(changes):
        raise ApiError(409, "NOT_GRADED", "Bài chưa được chấm.")
    if body.points is not None and body.points > q["max_points"]:
        invalid("Điểm vượt quá điểm tối đa của câu.")
    if row.status == "in_review" and ("answer_text" in changes or changes.get("reviewed") is False):
        changes.setdefault("points", None)
    patch(row, qid, changes)
    return save(db, row)


@router.post("/submissions/{sid}/questions/{qid}/regrade")
def regrade(sid: str, qid: str, body: Answer, db: Db, auth: Auth):
    row = find(db, auth, sid)
    check_status(row, "in_review")
    exam = db.get(Exam, row.exam_id)
    question(exam, qid)
    if not body.answer_text.strip():
        invalid("Cần nhập câu trả lời.")
    patch(row, qid, {"answer_text": body.answer_text.strip(), "reviewed": True}, reset=True)
    grade(row, exam, {qid})
    return save(db, row)


@router.post("/submissions/{sid}/questions/{qid}/reassign")
def reassign(sid: str, qid: str, body: Target, db: Db, auth: Auth):
    row = find(db, auth, sid)
    check_status(row, "recognized", "in_review")
    exam = db.get(Exam, row.exam_id)
    other = body.target_question_id
    if qid == other:
        invalid("Hãy chọn một câu khác.")
    swap = {qid: other, other: qid}
    prior = {}
    for key in swap:
        question(exam, key)
        prior[key] = review(row, key)
    result = deepcopy(row.recognition)
    for match in result["question_matches"]:
        if match["question_id"] in swap:
            match["question_id"] = swap[match["question_id"]]
    row.recognition = result
    for key, source in swap.items():
        changes = {"reviewed": prior[source].get("reviewed", False)}
        if (text := prior[source].get("answer_text")) is not None:
            changes["answer_text"] = text
        patch(row, key, changes, reset=True)
    if row.status == "in_review":
        grade(row, exam, swap)
    return save(db, row)


@router.put("/submissions/{sid}/student")
def assign(sid: str, body: Assignment, db: Db, auth: Auth):
    row = find(db, auth, sid)
    exam = get_exam(db, auth, row.exam_id, lock=True)
    db.refresh(row)
    if row.status == "confirmed":
        raise ApiError(409, "SUBMISSION_LOCKED", "Mở lại bài trước khi đổi học viên.")
    student = required(db.scalar(select(Student).filter_by(id=body.student_id, classroom_id=exam.classroom_id)))
    other = db.scalar(select(Submission).filter_by(exam_id=row.exam_id, student_id=student.id)
                      .where(Submission.id != row.id))
    match = {"name_text": "", "confidence": 0}
    if other:
        if other.status == "confirmed":
            raise ApiError(409, "STUDENT_LOCKED", "Học viên này đã có bài được xác nhận.")
        previous = row.student_id
        other.student_id = None
        db.flush()
    row.student_id = student.id
    row.student_match = {**(row.student_match or match), "needs_review": False}
    if other:
        db.flush()
        other.student_id = previous
        other.student_match = {**(other.student_match or match), "needs_review": True}
    db.commit()
    return [dto(row)] + ([dto(other)] if other else [])


def history(db, auth, row, action):
    db.add(Confirmation(submission_id=row.id, teacher_id=auth.teacher_id,
                        student_id=row.student_id, points=row.confirmed_points, action=action))


@router.post("/submissions/{sid}/confirm")
def confirm(sid: str, db: Db, auth: Auth):
    row = find(db, auth, sid)
    check_status(row, "in_review")
    if not row.student_id:
        raise ApiError(409, "STUDENT_REQUIRED", "Chọn học viên trước khi xác nhận.")
    row.confirmed_points = total(row, db.get(Exam, row.exam_id))
    row.status, row.confirmed_at = "confirmed", now()
    history(db, auth, row, "confirm")
    return save(db, row)


@router.post("/submissions/{sid}/reopen")
def reopen(sid: str, db: Db, auth: Auth):
    row = find(db, auth, sid)
    check_status(row, "confirmed")
    history(db, auth, row, "reopen")
    row.status, row.confirmed_points, row.confirmed_at = "in_review", None, None
    return save(db, row)


@router.delete("/submissions/{sid}", status_code=204)
def remove(sid: str, db: Db, auth: Auth):
    row = find(db, auth, sid)
    if row.status == "confirmed":
        raise ApiError(409, "SUBMISSION_LOCKED", "Mở lại bài trước khi xóa.")
    db.delete(row)
    db.commit()


@router.get("/classrooms/{cid}/results")
def results(cid: str, db: Db, auth: Auth):
    classroom(db, auth, cid)
    query = select(Submission, Exam).join(Exam).where(
        Exam.classroom_id == cid, Submission.status == "confirmed", Submission.student_id.is_not(None))
    return [{"submission_id": row.id, "exam_id": row.exam_id, "student_id": row.student_id,
             "confirmed_points": row.confirmed_points, "confirmed_at": row.confirmed_at,
             "max_points": sum(q["max_points"] for q in exam.questions)} for row, exam in db.execute(query)]
