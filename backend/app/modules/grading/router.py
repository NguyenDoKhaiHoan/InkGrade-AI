"""Build a grading draft from a reviewed OCR result and a teacher's answer key."""
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.integrations.computer_vision.routes import jobs
from app.integrations.nlp.scoring import grade_reviewed, objective_value, validate_rubric

router = APIRouter(prefix="/api/grading", tags=["grading"])
Kind = Literal["multiple_choice", "true_false", "fill_blank", "rewrite", "written"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Criterion(Input):
    id: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    max_points: Decimal = Field(gt=0, le=100, decimal_places=3)


class Rubric(Input):
    id: str = Field(min_length=1, max_length=120)
    version: int = Field(ge=1)
    criteria: list[Criterion] = Field(min_length=1, max_length=20)


class GradeItem(Input):
    id: str = Field(min_length=1, max_length=120)
    label: str = Field(min_length=1, max_length=200)
    kind: Kind
    candidate_id: str | None = Field(default=None, min_length=1, max_length=160)
    question: str = Field(default="", max_length=5000)
    answer: str | None = Field(default=None, max_length=12000)
    reviewed: bool = False
    references: list[str] = Field(default_factory=list, max_length=20)
    max_points: Decimal = Field(gt=0, le=100, decimal_places=3)
    rubric: Rubric | None = None

    @field_validator("references")
    @classmethod
    def references_have_text(cls, values):
        if any(not value.strip() or len(value) > 5000 for value in values):
            raise ValueError("Each answer key entry must contain 1–5000 characters")
        return values

    @model_validator(mode="after")
    def verify_key(self):
        if self.kind in {"true_false", "multiple_choice"} and any(
            objective_value(value, self.kind) is None for value in self.references
        ):
            raise ValueError("Invalid option in answer key")
        if self.rubric is not None:
            criteria = self.rubric.criteria
            if len({row.id for row in criteria}) != len(criteria) or sum(
                row.max_points for row in criteria
            ) != self.max_points:
                raise ValueError("Rubric criteria must be unique and add up to max_points")
        return self


class Draft(Input):
    recognition_job_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    items: list[GradeItem] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def verify_links(self):
        ids = [row.id for row in self.items]
        candidates = [row.candidate_id for row in self.items if row.candidate_id]
        if len(ids) != len(set(ids)) or len(candidates) != len(set(candidates)):
            raise ValueError("Duplicate grading row or OCR candidate")
        if candidates and self.recognition_job_id is None:
            raise ValueError("OCR candidates require a recognition job")
        return self


def recognition_candidates(job_id):
    if not job_id:
        return {}
    job = jobs.get(job_id)
    if job["status"] != "completed" or not job.get("result"):
        raise HTTPException(409, "Lượt nhận diện chưa có kết quả để chấm.")
    return {item["candidate_id"]: (page["page_number"], item)
            for page in job["result"]["pages"] for item in page["questions"]}


def recognized_answer(candidate):
    if candidate is None:
        return None
    raw = candidate.get("raw_prediction")
    if isinstance(raw, dict) and raw.get("kind") == "true_false_mark":
        value = raw.get("value")
        return ("Đúng" if value else "Sai") if type(value) is bool else None
    if candidate.get("question_type") == "multiple_choice":
        choices = candidate.get("resolved_prediction", {}).get("selected_options", [])
        return choices[0] if len(choices) == 1 else None
    return candidate.get("raw_recognized_answer")


def scoring_rubric(item):
    if item.rubric:
        rubric = item.rubric.model_dump(mode="python")
        for criterion in rubric["criteria"]:
            criterion["max_points"] = float(criterion["max_points"])
    else:
        rubric = {"id": item.id, "version": 1, "criteria": [
            {"id": "answer", "description": "Điểm của câu", "max_points": float(item.max_points)},
        ]}
    return validate_rubric(rubric)


@router.post("/drafts")
def create_draft(request: Draft, response: Response):
    candidates = recognition_candidates(request.recognition_job_id)
    rows = []
    for item in request.items:
        page_number, candidate = candidates.get(item.candidate_id, (None, None))
        if item.candidate_id and candidate is None:
            raise HTTPException(422, f"Không tìm thấy vùng OCR của {item.label}.")
        original = recognized_answer(candidate)
        answer = item.answer if item.answer is not None else original
        points, reason, criteria = None, "ocr_review_required", []
        if item.reviewed:
            if answer is None:
                reason = "answer_missing"
            else:
                points, reason, criteria = grade_reviewed(
                    item.question, answer, item.references, scoring_rubric(item), item.kind,
                )
        rows.append({
            "id": item.id, "label": item.label, "page_number": page_number,
            "candidate_id": item.candidate_id, "recognized_answer": original, "answer": answer,
            "reference_answers": item.references, "suggested_points": points, "max_points": float(item.max_points),
            "status": "needs_review" if points is None else "scored", "reason": reason, "criterion_scores": criteria,
        })
    scored = [row for row in rows if row["status"] == "scored"]
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "draft", "engine": "thuy-nlp", "rows": rows,
        "suggested_points": round(sum(row["suggested_points"] for row in scored), 4),
        "scored_max_points": round(sum(row["max_points"] for row in scored), 4),
        "max_points": round(float(sum(item.max_points for item in request.items)), 4),
        "review_count": len(rows)-len(scored),
    }
