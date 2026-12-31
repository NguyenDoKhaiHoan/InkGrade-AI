from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.common.errors import ApiError, required
from app.database.models import Classroom, Exam, Student, Submission
from app.database.session import Db
from app.modules.auth.router import Auth

router = APIRouter(prefix="/api", tags=["classrooms & students"])


class Named(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=250)


class ClassInput(Named):
    code: str = Field(min_length=1, max_length=100)


class ClassroomOut(ClassInput):
    id: str


class Roster(BaseModel):
    students: list[Named] = Field(min_length=1, max_length=200)


class StudentOut(Named):
    id: str
    classroom_id: str


def classroom(db, auth, cid):
    return required(db.scalar(select(Classroom).filter_by(id=cid, teacher_id=auth.teacher_id)))


def owned(model, auth):
    return select(model).join(Classroom).where(Classroom.teacher_id == auth.teacher_id)


@router.get("/classrooms", response_model=list[ClassroomOut])
def classrooms(db: Db, auth: Auth):
    return db.scalars(select(Classroom).filter_by(teacher_id=auth.teacher_id).order_by(Classroom.code)).all()


def save_class(db, auth, body, row):
    key = body.code.casefold()
    duplicate = select(Classroom.id).filter_by(teacher_id=auth.teacher_id, normalized_code=key)
    if db.scalar(duplicate.where(Classroom.id != row.id)):
        raise ApiError(409, "CLASSROOM_CODE_TAKEN", "Mã lớp đã được sử dụng.")
    row.code, row.normalized_code, row.name = body.code, key, body.name
    db.add(row)
    db.commit()
    return row


@router.post("/classrooms", response_model=ClassroomOut, status_code=201)
def create(body: ClassInput, db: Db, auth: Auth):
    return save_class(db, auth, body, Classroom(teacher_id=auth.teacher_id))


@router.put("/classrooms/{cid}", response_model=ClassroomOut)
def update(cid: str, body: ClassInput, db: Db, auth: Auth):
    return save_class(db, auth, body, classroom(db, auth, cid))


@router.delete("/classrooms/{cid}", status_code=204)
def remove(cid: str, db: Db, auth: Auth):
    row = classroom(db, auth, cid)
    if db.scalar(select(Exam.id).filter_by(classroom_id=cid)):
        raise ApiError(409, "CLASSROOM_IN_USE", "Lớp đã có bộ đề.")
    db.delete(row)
    db.commit()


@router.get("/students", response_model=list[StudentOut])
def students(db: Db, auth: Auth):
    return db.scalars(owned(Student, auth).order_by(Student.name)).all()


@router.post("/classrooms/{cid}/students", response_model=list[StudentOut], status_code=201)
def add_students(cid: str, body: Roster, db: Db, auth: Auth):
    classroom(db, auth, cid)
    rows = [Student(classroom_id=cid, name=item.name) for item in body.students]
    db.add_all(rows)
    db.commit()
    return rows


def student(db, auth, sid):
    return required(db.scalar(owned(Student, auth).where(Student.id == sid)))


@router.patch("/students/{sid}", response_model=StudentOut)
def rename(sid: str, body: Named, db: Db, auth: Auth):
    row = student(db, auth, sid)
    row.name = body.name
    db.commit()
    return row


@router.delete("/students/{sid}", status_code=204)
def delete_student(sid: str, db: Db, auth: Auth):
    row = student(db, auth, sid)
    if db.scalar(select(Submission.id).filter_by(student_id=sid)):
        raise ApiError(409, "STUDENT_IN_USE", "Học viên đã có bài nộp.")
    db.delete(row)
    db.commit()
