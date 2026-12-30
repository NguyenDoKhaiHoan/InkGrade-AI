"""Adapter for the NLP package shipped in the repository."""
from pathlib import Path
import sys

ROOT = str(Path(__file__).resolve().parents[4])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from nlp.src.grading import grade_answer
from nlp.src.rubrics import validate_rubric
from nlp.src.security import detect_prompt_injection


def objective_value(text, kind):
    value = text.strip().casefold().removesuffix(".")
    if kind == "multiple_choice":
        if value in {"1", "2", "3", "4"}:
            value = "abcd"[int(value)-1]
        return value.upper() if value in {"a", "b", "c", "d"} else None
    if value in {"t", "true", "đúng", "✓", "√", "✔"}:
        return "A"
    if value in {"f", "false", "sai", "x", "×", "✗", "✘"}:
        return "B"
    return None


def grade_reviewed(question, answer, references, rubric, kind):
    if detect_prompt_injection(answer):
        return None, "student_instruction", []
    if kind in {"multiple_choice", "true_false"}:
        if not references:
            return None, "missing_key", []
        references = [objective_value(value, kind) for value in references]
        answer = objective_value(answer, kind) if answer else ""
        if None in references:
            raise ValueError("Invalid objective reference")
        if answer is None:
            return None, "unclear_option", []
        kind = "multiple_choice"
    if not answer:
        return 0.0, "blank_confirmed", [
            {"criterion_id": row["id"], "suggested_points": 0.0, "feedback": ""}
            for row in rubric["criteria"]
        ]
    if not references:
        return None, "missing_key", []
    results = [grade_answer(question, answer, reference, rubric, question_type=kind,
                            strict_reference=kind == "fill_blank") for reference in references]
    scored = [result for result in results if result["status"] == "graded" and not result["needs_review"]]
    if not scored:
        return None, "teacher_grading_required", []
    best = max(scored, key=lambda result: result["suggested_points"])
    points = best["suggested_points"]
    return points, "matches_key" if points else "different_from_key", best["criterion_scores"]
