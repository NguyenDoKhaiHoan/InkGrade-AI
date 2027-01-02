from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Role = Literal["submission", "original", "answer_key", "rubric"]
Kind = Literal["multiple_choice", "true_false", "fill_blank", "rewrite", "written"]
State = Literal["answered", "blank", "ambiguous", "multiple_selected", "unknown"]
OcrMode = Literal["auto", "free_form", "multiple_choice"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Create(Input):
    title: str = Field(default="Hội thoại mới", min_length=1, max_length=120)
    exam_id: str | None = Field(default=None, min_length=1, max_length=36)
    submission_id: str | None = Field(default=None, min_length=1, max_length=36)


class Rename(Input):
    title: str = Field(min_length=1, max_length=120)


class ProposalOptions(Input):
    allow_openai: bool = False
    writing_rubric: bool = False
    writing_prompt: str = Field(default="", max_length=2000)


class MessageInput(ProposalOptions):
    content: str = Field(min_length=1, max_length=2000)
    candidate_id: str | None = Field(default=None, max_length=160)
    mode: OcrMode = "auto"


class Process(ProposalOptions):
    mode: OcrMode = "auto"
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    grade_after_ocr: bool = False


class StartProposal(ProposalOptions):
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")


class ScoreAnswerKey(StartProposal):
    entries: str = Field(min_length=2, max_length=16000)
    points_per_question: Decimal = Field(gt=0, le=100, decimal_places=2)


class SuggestAnswerKey(Input):
    original_text: str = Field(default="", max_length=30000)


class ApproveProposal(Input):
    assessment_id: str = Field(min_length=1, max_length=120)
    checked_rows: list[str] = Field(default_factory=list, max_length=999)
    student_id: str | None = Field(default=None, min_length=1, max_length=36)


class Correction(Input):
    candidate_id: str = Field(min_length=1, max_length=160)
    question_id: str | None = Field(default=None, min_length=1, max_length=120)
    question_number: int | None = Field(default=None, strict=True, ge=1, le=999)
    kind: Kind
    text: str = Field(default="", max_length=12000)
    state: State
    selected: list[Literal["A", "B", "C", "D"]] = Field(default_factory=list, max_length=4)
    canceled: list[Literal["A", "B", "C", "D"]] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def coherent(self):
        if len(set([*self.selected, *self.canceled])) != len(self.selected) + len(self.canceled):
            raise ValueError("Options must be unique and selected options cannot also be canceled")
        if self.kind == "multiple_choice":
            count = len(self.selected)
            if (self.state == "answered" and count != 1 or self.state == "blank" and count
                    or self.state == "multiple_selected" and count < 2):
                raise ValueError("The answer state must agree with the selected options")
        elif self.selected or self.canceled or (self.state == "answered" and not self.text):
            raise ValueError("A written answer must contain text and cannot have marked options")
        if self.state == "blank" and self.text:
            raise ValueError("A blank answer cannot contain text")
        return self


class Review(Input):
    corrections: list[Correction] = Field(min_length=1, max_length=200)


class Criterion(Input):
    id: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=1000)
    max_points: float = Field(gt=0, le=100)
    levels: list[str] = Field(default_factory=list, max_length=8)
    required_evidence: str = Field(default="", max_length=500)


class RubricInput(Input):
    criteria: list[Criterion] = Field(min_length=1, max_length=20)
    reference_answers: list[str] = Field(default_factory=list, max_length=20)
    teacher_instructions: str = Field(default="", max_length=1500)

    @model_validator(mode="after")
    def verify(self):
        if len({item.id for item in self.criteria}) != len(self.criteria):
            raise ValueError("Criterion IDs must be unique")
        if sum(item.max_points for item in self.criteria) > 100:
            raise ValueError("The rubric total cannot exceed 100")
        if any(not value or len(value) > 4000 for value in self.reference_answers):
            raise ValueError("References must contain 1–4000 characters")
        return self


class ConfirmRubric(Input):
    candidate_id: str = Field(min_length=1, max_length=160)
    rubric: RubricInput


class Assess(Input):
    candidate_id: str = Field(min_length=1, max_length=160)
    allow_openai: bool = False
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")


class TeacherReview(Input):
    assessment_id: str = Field(min_length=1, max_length=120)
    points: float = Field(ge=0, le=100)
    feedback: str = Field(min_length=1, max_length=5000)
