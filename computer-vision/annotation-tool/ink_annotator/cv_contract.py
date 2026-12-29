"""Validate the local draft CV result contract, including geometric invariants."""
import json
import math
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "cv-result.schema.json"


def validate_result(result, question_ids=None):
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(result)
    if result["matching_status"] != "matched" and not result["requires_review"]:
        raise ValueError("Uncertain or unmatched pages require review")
    for region in result["regions"]:
        x0, y0, x1, y1 = region["bounding_box"]
        if not all(math.isfinite(value) for value in (x0, y0, x1, y1)):
            raise ValueError("Bounding box must be finite")
        if not (0 <= x0 < x1 <= result["image_width"] and 0 <= y0 < y1 <= result["image_height"]):
            raise ValueError("Bounding box must be inside submission image")
        if question_ids is not None and region["question_id"] is not None and region["question_id"] not in question_ids:
            raise ValueError("Unknown question_id")
        confidence = region["recognition_confidence"]
        if confidence is not None and not math.isfinite(confidence):
            raise ValueError("Recognition confidence must be finite")
        if region["matching_status"] != "mapped" and not region["requires_review"]:
            raise ValueError("Uncertain regions require review")
        if region["requires_review"] and not result["requires_review"]:
            raise ValueError("Page must propagate region review requirements")
    return result
