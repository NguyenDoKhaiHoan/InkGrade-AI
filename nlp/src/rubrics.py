import json
from pathlib import Path


def load_rubric(path: str | Path) -> dict:
    rubric_path = Path(path)
    data = json.loads(rubric_path.read_text(encoding="utf-8"))
    validate_rubric(data)
    return data


def validate_rubric(rubric: dict) -> dict:
    if not isinstance(rubric, dict):
        raise ValueError("Rubric must be an object")
    if not isinstance(rubric.get("id"), str) or not rubric["id"].strip():
        raise ValueError("Rubric id is required")
    if type(rubric.get("version")) is not int or rubric["version"] < 1:
        raise ValueError("Rubric version must be a positive integer")
    criteria = rubric.get("criteria")
    if not isinstance(criteria, list) or not criteria:
        raise ValueError("Rubric requires at least one criterion")
    total = 0
    ids = set()
    for criterion in criteria:
        if not isinstance(criterion, dict):
            raise ValueError("Each rubric criterion must be an object")
        identifier = criterion.get("id")
        description = criterion.get("description")
        points = criterion.get("max_points")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in ids:
            raise ValueError("Rubric criterion ids must be unique non-empty strings")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Rubric criterion description is required")
        if type(points) not in {int, float} or points < 0:
            raise ValueError("Rubric max_points must be non-negative")
        ids.add(identifier)
        total += points
    rubric["max_points"] = rubric.get("max_points", total)
    if type(rubric["max_points"]) not in {int, float} or rubric["max_points"] != total:
        raise ValueError("Rubric max_points must equal the sum of criterion max_points")
    return rubric


def validate_llm_score(rubric: dict, result: dict) -> dict:
    validate_rubric(rubric)
    criteria = {item["id"]: item["max_points"] for item in rubric["criteria"]}
    rows = result.get("criterion_scores") if isinstance(result, dict) else None
    if not isinstance(rows, list):
        raise ValueError("LLM result requires criterion_scores")
    scored = set()
    total = 0
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid criterion score")
        identifier = row.get("criterion_id")
        points = row.get("suggested_points")
        if identifier not in criteria or identifier in scored:
            raise ValueError("Unknown or duplicate LLM criterion score")
        if type(points) not in {int, float} or not 0 <= points <= criteria[identifier]:
            raise ValueError("LLM criterion score outside rubric bounds")
        scored.add(identifier)
        total += points
    if scored != set(criteria):
        raise ValueError("LLM result must score every rubric criterion")
    if total > rubric["max_points"]:
        raise ValueError("LLM total score exceeds rubric")
    return {**result, "suggested_points": total}
