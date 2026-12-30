from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.common.errors import ApiError, invalid, required
from app.database.models import Exam, Student, Submission, uid
from app.database.session import Db
from app.modules.auth.router import Auth
from app.modules.classrooms.router import classroom, owned

router = APIRouter(prefix="/api/exams", tags=["exams"])
Points = Annotated[float, Field(gt=0, le=100, multiple_of=0.5, strict=True)]
Text = Annotated[str, Field(min_length=1, max_length=10000)]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Criterion(Input):
    id: str | None = None
    description: Text
    max_points: Points


class Rubric(Input):
    criteria: list[Criterion] = Field(min_length=1, max_length=200)


class Question(Input):
    id: str | None = None
    number: int = Field(ge=1, le=999, strict=True)
    kind: Literal["fill_blank", "rewrite", "open"]
    prompt: Text
    hint: str | None = None
    reference_answer: str = ""
    max_points: Points
    rubric: Rubric | None = None


class ExamInput(Input):
    title: Text
    classroom_id: str
    questions: list[Question] = Field(min_length=1, max_length=999)


class ExamOut(BaseModel):
    id: str
    title: str
    classroom_id: str
    questions: list[dict]


def get_exam(db, auth, eid, *, lock=False):
    query = owned(Exam, auth).where(Exam.id == eid)
    return required(db.scalar(query.with_for_update(of=Exam) if lock else query))


def unlocked(db, auth, eid):
    exam = get_exam(db, auth, eid, lock=True)
    if db.scalar(select(Submission.id).filter_by(exam_id=eid)):
        raise ApiError(409, "EXAM_LOCKED", "Bộ đề đã có bài nộp.")
    return exam


def build_rubric(body, old):
    if not body:
        return None
    previous = old["criteria"] if old else []
    available = {item["id"] for item in previous}
    criteria = []
    for item in body.criteria:
        if item.id is not None:
            if item.id not in available:
                invalid("Mã tiêu chí bị trùng hoặc không thuộc câu hỏi.")
            available.remove(item.id)
        criteria.append({**item.model_dump(), "id": item.id or uid()})
    return {"id": old["id"] if old else uid(), "criteria": criteria,
            "version": old["version"] + int(previous != criteria) if old else 1}


def save(db, auth, body, row):
    classroom(db, auth, body.classroom_id)
    previous = {q["id"]: q for q in row.questions or []}
    questions = []
    for index, item in enumerate(body.questions, 1):
        old = previous.pop(item.id, None)
        if item.id is not None and not old:
            invalid("Mã câu hỏi bị trùng hoặc không thuộc bộ đề.")
        if item.number != index:
            invalid("Câu hỏi phải được đánh số liên tiếp từ 1.")
        if item.kind == "fill_blank" and "___" not in item.prompt:
            invalid("Câu điền từ cần có dấu ___.")
        rubric = build_rubric(item.rubric, old and old["rubric"])
        if rubric and sum(c["max_points"] for c in rubric["criteria"]) != item.max_points:
            invalid("Tổng điểm tiêu chí phải bằng điểm tối đa của câu.")
        questions.append({**item.model_dump(), "id": item.id or uid(), "rubric": rubric})
    row.classroom_id, row.title, row.questions = body.classroom_id, body.title, questions
    db.add(row)
    db.commit()
    return row


@router.get("", response_model=list[ExamOut])
def exams(db: Db, auth: Auth):
    return db.scalars(owned(Exam, auth).order_by(Exam.title)).all()


@router.get("/summaries")
def summaries(db: Db, auth: Auth):
    def count(model, *conditions):
        return select(func.count(model.id)).where(*conditions).correlate(Exam).scalar_subquery()

    linked = Submission.exam_id == Exam.id
    stmt = owned(Exam, auth).with_only_columns(
        Exam.id.label("exam_id"),
        count(Student, Student.classroom_id == Exam.classroom_id).label("roster_size"),
        count(Submission, linked).label("submitted"),
        count(Submission, linked, Submission.status == "confirmed").label("confirmed"),
        count(Submission, linked, Submission.status.in_(["recognizing", "grading"])).label("processing"),
    )
    return db.execute(stmt).mappings().all()


@router.post("", response_model=ExamOut, status_code=201)
def create(body: ExamInput, db: Db, auth: Auth):
    return save(db, auth, body, Exam())


@router.put("/{eid}", response_model=ExamOut)
def replace(eid: str, body: ExamInput, db: Db, auth: Auth):
    return save(db, auth, body, unlocked(db, auth, eid))


@router.delete("/{eid}", status_code=204)
def remove(eid: str, db: Db, auth: Auth):
    db.delete(unlocked(db, auth, eid))
    db.commit()
