"""Adapt the CV contract to the shared Backend recognition draft."""
import json
from pathlib import Path

from .exam_service import PageInput
from .ocr_pipeline import EXCLUDED_LINE_WARNINGS
from .submission_contract import validate_submission


def as_backend_recognition(result):
    validate_submission(result)
    regions, answers, matches = [], [], []
    for page in result["pages"]:
        if page["matching_status"] != "matched":
            continue
        number = page["page_number"]
        eligible = [question for question in page["questions"]
                    if question["answer_status"] == "answered" and question["matching_status"] == "matched"]
        answer_line_ids = {line_id for question in eligible for line_id in question["line_ids"]}
        region_ids = {}
        for line in page["lines"]:
            if (not EXCLUDED_LINE_WARNINGS.isdisjoint(line["warnings"]) or not line["recognized_text"]
                    or (line["text_type"] != "printed_text" and line["line_id"] not in answer_line_ids)):
                continue
            line_id = line["line_id"]
            region_id = f"page-{number}-line-{line_id}"
            region_ids[line_id] = region_id
            left, top, right, bottom = line["bounding_box"]
            regions.append({
                "region_id": region_id, "page_number": number,
                "bbox": {"x": left, "y": top, "width": right - left, "height": bottom - top},
                "recognized_text": {"kind": "printed" if line["text_type"] == "printed_text" else "handwritten",
                                    "text": line["recognized_text"], "confidence": line["recognition_confidence"],
                                    "text_source": line.get("text_source")},
                "text_type": line["text_type"], "region_role": line.get("region_role", "unknown"),
                "requires_review": line.get("requires_review", True), "warnings": line["warnings"],
            })
        for position, question in enumerate(eligible, start=1):
            if not all(line_id in region_ids for line_id in question["line_ids"]):
                continue
            answer_id = f"page-{number}-answer-{position}"
            answers.append({"answer_id": answer_id, "text": question["recognized_answer"],
                            "text_source": question.get("text_source"),
                            "region_ids": [region_ids[line_id] for line_id in question["line_ids"]]})
            matches.append({"answer_id": answer_id, "question_id": question["question_id"],
                            "confidence": None, "needs_review": True, "matching_status": question["matching_status"],
                            "warnings": question["warnings"]})
    return {"_status": "draft", "submission_id": result["submission_id"],
            "content_trust": result["content_trust"], "status": result["status"],
            "processing_time_ms": result["processing_time_ms"], "warnings": result["warnings"],
            "pages": [{"page_number": page["page_number"], "matching_status": page["matching_status"],
                       "requires_review": page["requires_review"], "warnings": page["warnings"]}
                      for page in result["pages"]], "regions": regions,
            "extracted_answers": answers, "question_matches": matches}


def handle_recognition(service, request, *, template_version, resolve_image, resolve_template):
    """Resolve opaque Backend references with caller-supplied access checks."""
    exam_id = request["exam_id"]
    pages = []
    for row in request["pages"]:
        number = row["page_number"]
        reference, definition = map(Path, resolve_template(exam_id, template_version, number))
        metadata = json.loads(definition.read_text(encoding="utf-8"))
        if (metadata["exam_id"], metadata["template_version"], metadata["page_number"]) != (
                exam_id, template_version, number):
            raise ValueError("Resolved template identity does not match the requested exam version and page")
        pages.append(PageInput(Path(resolve_image(row["image_ref"])), number, reference, definition))
    return as_backend_recognition(service.process_submission(pages, request["submission_id"]))
