"""Relational ownership and versioned exam / submission documents."""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)


class Teacher(Base):
    __tablename__ = "teachers"
    name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class LoginSession(Base):
    __tablename__ = "login_sessions"
    teacher_id: Mapped[str] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"))
    digest: Mapped[str] = mapped_column(unique=True)
    expires: Mapped[int]


class Classroom(Base):
    __tablename__ = "classrooms"
    __table_args__ = (UniqueConstraint("teacher_id", "normalized_code"),)
    teacher_id: Mapped[str] = mapped_column(ForeignKey("teachers.id"), index=True)
    code: Mapped[str]
    normalized_code: Mapped[str]
    name: Mapped[str]


class Student(Base):
    __tablename__ = "students"
    classroom_id: Mapped[str] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]


class Exam(Base):
    __tablename__ = "exams"
    classroom_id: Mapped[str] = mapped_column(ForeignKey("classrooms.id"), index=True)
    title: Mapped[str]
    # Ordered, atomically replaced, locked as soon as an exam has submissions.
    questions: Mapped[list] = mapped_column(JSON)


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("exam_id", "student_id"),)
    exam_id: Mapped[str] = mapped_column(ForeignKey("exams.id"), index=True)
    student_id: Mapped[str | None] = mapped_column(ForeignKey("students.id"), index=True)
    status: Mapped[str]
    auto_grade: Mapped[bool]
    file_name: Mapped[str]
    media_type: Mapped[str]
    image: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    student_match: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[dict | None] = mapped_column(JSON)
    recognition: Mapped[dict | None] = mapped_column(JSON)
    grading: Mapped[list] = mapped_column(JSON, default=list)
    reviews: Mapped[list] = mapped_column(JSON, default=list)
    confirmed_points: Mapped[float | None]
    confirmed_at: Mapped[str | None]
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}


class Confirmation(Base):
    __tablename__ = "confirmations"
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[str] = mapped_column(ForeignKey("teachers.id"))
    student_id: Mapped[str]
    action: Mapped[str]
    points: Mapped[float]
    created_at: Mapped[str] = mapped_column(default=now)


class Conversation(Base):
    __tablename__ = "conversations"
    teacher_id: Mapped[str] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), index=True)
    exam_id: Mapped[str | None] = mapped_column(ForeignKey("exams.id", ondelete="SET NULL"))
    submission_id: Mapped[str | None] = mapped_column(ForeignKey("submissions.id", ondelete="SET NULL"))
    title: Mapped[str]
    state: Mapped[str]
    job: Mapped[dict | None] = mapped_column(JSON)
    raw_result: Mapped[dict | None] = mapped_column(JSON, deferred=True)
    previews: Mapped[list | None] = mapped_column(JSON, deferred=True)
    reviews: Mapped[list] = mapped_column(JSON, default=list)
    rubrics: Mapped[list] = mapped_column(JSON, default=list)
    assessment: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(default=now, onupdate=now)
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str]
    kind: Mapped[str]
    content: Mapped[str]
    data: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(default=now)


class ConversationFile(Base):
    __tablename__ = "conversation_files"
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str]
    file_name: Mapped[str]
    media_type: Mapped[str]
    size: Mapped[int]
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[str] = mapped_column(default=now)
