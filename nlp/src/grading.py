import re

from .answer_matching import evaluate_answer
from .prompts import build_grading_prompt
from .rubrics import validate_llm_score, validate_rubric
from .security import inspect_student_data


class GradingProviderError(RuntimeError):
    """A configured grading provider failed or returned an invalid response."""


def _criterion_rows(rubric, *, full_credit, feedback):
    return [
        {
            "criterion_id": criterion["id"],
            "suggested_points": float(criterion["max_points"]) if full_credit else 0.0,
            "feedback": feedback,
        }
        for criterion in rubric["criteria"]
    ]


def grade_answer(question: str, answer: str, reference_answer: str, rubric: dict, *,
                 question_type="written", provider=None, embedder=None, strict_reference=False):
    """Grade exact answers locally and abstain when evidence is not sufficient."""
    rubric = validate_rubric(dict(rubric))
    if question_type not in {"multiple_choice", "fill_blank", "rewrite", "written"}:
        raise ValueError("Unsupported question_type")
    security = inspect_student_data(question, answer, reference_answer)
    warnings = list(security["warnings"])
    injection_detected = "prompt_injection_or_instruction_override" in warnings
    if injection_detected:
        return {
            "status": "needs_review",
            "suggested_points": None,
            "criterion_scores": [],
            "feedback": "",
            "security_warnings": warnings,
            "needs_review": True,
            "matching": None,
        }

    matching = evaluate_answer(answer, reference_answer, rubric=rubric, embedder=embedder)
    normalized_answer = matching["normalized_answer"]
    normalized_reference = matching["normalized_reference"]
    mcq_answer = normalized_answer.upper()
    mcq_reference = normalized_reference.upper()
    if (question_type == "multiple_choice"
            and re.fullmatch(r"[A-D1-4]", mcq_answer)
            and re.fullmatch(r"[A-D1-4]", mcq_reference)):
        correct = mcq_answer == mcq_reference
        criteria = _criterion_rows(
            rubric, full_credit=correct,
            feedback="Correct option." if correct else "Incorrect option.",
        )
        warnings = [warning for warning in warnings if warning != "answer_unrelated_to_question"]
        return {
            "status": "graded",
            "suggested_points": sum(row["suggested_points"] for row in criteria),
            "criterion_scores": criteria,
            "feedback": criteria[0]["feedback"] if len(criteria) == 1 else "",
            "security_warnings": warnings,
            "needs_review": bool(warnings),
            "matching": matching,
        }

    if matching["matching_status"] == "exact":
        criteria = _criterion_rows(
            rubric, full_credit=True, feedback="Matches the reference answer."
        )
        return {
            "status": "graded",
            "suggested_points": sum(row["suggested_points"] for row in criteria),
            "criterion_scores": criteria,
            "feedback": "Matches the reference answer.",
            "security_warnings": warnings,
            "needs_review": bool(warnings),
            "matching": matching,
        }

    if strict_reference and question_type == "fill_blank" and normalized_answer and normalized_reference:
        warnings = [warning for warning in warnings if warning != "answer_unrelated_to_question"]
        return {
            "status": "graded", "suggested_points": 0.0,
            "criterion_scores": _criterion_rows(rubric, full_credit=False, feedback="Incorrect answer."),
            "feedback": "Incorrect answer.", "security_warnings": warnings,
            "needs_review": bool(warnings), "matching": matching,
        }

    if provider is not None and security["safe_to_send_to_llm"]:
        request = build_grading_prompt(
            question=question,
            reference_answer=reference_answer,
            rubric=rubric,
            student_answer=answer,
        )
        try:
            response = provider(request)
            if not isinstance(response, dict):
                raise ValueError("Provider response must be an object")
            response = validate_llm_score(rubric, response)
        except (TypeError, ValueError) as error:
            raise GradingProviderError(
                f"Grading provider failed validation ({type(error).__name__})"
            ) from error
        return {
            "status": "graded",
            "suggested_points": float(response["suggested_points"]),
            "criterion_scores": response["criterion_scores"],
            "feedback": str(response.get("feedback", "")),
            "security_warnings": warnings,
            "needs_review": bool(response.get("needs_review", False) or warnings),
            "matching": matching,
        }

    if "answer_unrelated_to_question" not in warnings:
        warnings.append("answer_requires_review")
    return {
        "status": "needs_review",
        "suggested_points": None,
        "criterion_scores": [],
        "feedback": "",
        "security_warnings": warnings,
        "needs_review": True,
        "matching": matching,
    }
