import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nlp.src.grading import grade_answer


def evaluate():
    fixture = Path(__file__).with_name("synthetic_grading_cases.json")
    cases = json.loads(fixture.read_text(encoding="utf-8"))
    correct = 0
    rows = []
    for case in cases:
        result = grade_answer(
            case["question_text"],
            case["answer_text"],
            case["reference_answer"],
            case["rubric"],
            question_type=case.get("question_type", "written"),
        )
        suggested = result["suggested_points"]
        scored = suggested is not None
        matched = scored and suggested == float(case["teacher_points"])
        correct += int(matched)
        rows.append({
            "submission_id": case["submission_id"],
            "teacher_points": case["teacher_points"],
            "suggested_points": suggested,
            "status": result["status"],
            "needs_review": result["needs_review"],
            "matched": matched,
            "security_warnings": result["security_warnings"],
        })
    scored_cases = sum(row["suggested_points"] is not None for row in rows)
    return {
        "case_count": len(cases),
        "scored_count": scored_cases,
        "review_count": len(cases) - scored_cases,
        "agreement_count": correct,
        "agreement_rate_on_scored": correct / scored_cases if scored_cases else None,
        "coverage": scored_cases / len(cases) if cases else 0.0,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
