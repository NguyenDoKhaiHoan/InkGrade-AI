"""Normalize CV evidence and gate grading on an authenticated Backend review."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from .free_form import DOCUMENT_TYPES
from .mcq_layout import merge_boxes
from .multiple_choice import validate_mcq
from .submission_contract import validate_submission


def _digest(prediction):
    raw = json.dumps(prediction, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


def _page_candidates(page, mcq):
    if mcq:
        for index, item in enumerate(page["questions"], 1):
            yield (f"choice:{index}", "choice", item["question_number"], item["bbox"],
                   item.get("original_prediction", item["answer"]))
        return
    if page["matching_status"] == "matched":
        for index, item in enumerate(page["questions"], 1):
            boxes = item.get("bounding_boxes", [])
            yield (f"template:{index}", "text", item["question_id"], list(merge_boxes(boxes)) if boxes else None,
                   {"status": item["answer_status"], "text": item["recognized_answer"]})
    elif page.get("document_type") == DOCUMENT_TYPES[1]:
        for index, item in enumerate(page.get("free_form_answers", []), 1):
            boxes = item.get("bounding_boxes", [])
            yield (f"free-form:{index}", "text", item.get("detected_question_number"),
                   list(merge_boxes(boxes)) if boxes else None,
                   {"status": "candidate", "text": item.get("recognized_answer")})


def prepare_handoff(prediction, *, trusted_review=None, reviewer_id=None):
    """The caller authenticates reviewer_id and resolves question IDs against the exam."""
    mcq = prediction.get("schema_version") == "inkgrade.mcq.1"
    (validate_mcq if mcq else validate_submission)(prediction)
    if mcq and (prediction.get("annotation_origin") != "prediction" or any(
            "original_prediction" in item for page in prediction["pages"] for item in page["questions"])):
        raise ValueError("Load the original inference artifact; attach review as a separate revision.")
    digest = _digest(prediction)
    candidates = {}
    for page in prediction["pages"]:
        for key, kind, detected, bbox, response in _page_candidates(page, mcq):
            key = f"page:{page['page_number']}:{key}"
            candidates[key] = {"candidate_id": key, "page_number": page["page_number"], "kind": kind,
                               "detected_question": detected, "bbox_xyxy": bbox,
                               "prediction": response, "requires_review": True}

    reviews, requests = [], []
    if trusted_review is not None:
        if (not isinstance(reviewer_id, str) or not reviewer_id.strip() or
                trusted_review.get("prediction_sha256") != digest):
            raise ValueError("Review requires an authenticated actor and the exact source prediction digest.")
        seen = set()
        for entry in trusted_review["decisions"]:
            key, disposition = entry["candidate_id"], entry["disposition"]
            if key not in candidates or key in seen or disposition not in {"verified", "rejected", "needs_review"}:
                raise ValueError("Invalid, stale or duplicate review decision.")
            seen.add(key)
            approved = {"candidate_id": key, "disposition": disposition, "reviewer_id": reviewer_id}
            if disposition == "verified":
                target = entry["question_id"]
                if not isinstance(target, str) or not target.strip() or target != target.strip():
                    raise ValueError("Verified answers require a canonical Backend question ID.")
                status, value = entry["status"], entry.get("answer")
                kind = candidates[key]["kind"]
                if status not in {"answered", "blank"}:
                    raise ValueError("Resolve uncertain and multiple selections before verifying.")
                if status == "blank" and value is not None:
                    raise ValueError("Verified blank answers cannot carry a response.")
                if status == "answered" and (not isinstance(value, str) or not value.strip() or
                                             (kind == "choice" and value not in {"A", "B", "C", "D"})):
                    raise ValueError("Verified answers require a response of the expected type.")
                approved.update(question_id=target, status=status, answer=value)
                if status == "answered":
                    requests.append({"candidate_id": key, "question_id": target,
                                     "answer_type": kind, "answer": value})
                candidates[key]["requires_review"] = False
            reviews.append(approved)
        if any(count > 1 for count in Counter(r["question_id"] for r in reviews
                                               if r["disposition"] == "verified").values()):
            raise ValueError("Resolve multiple verified candidates for the same Backend question.")

    return deepcopy({"schema_version": "inkgrade.cv.handoff.1", "content_trust": "untrusted_text_data",
                     "submission_id": prediction.get("submission_id") or prediction["document_id"],
                     "prediction_sha256": digest, "original_prediction": prediction,
                     "candidates": list(candidates.values()), "review_revisions": reviews,
                     "grading_candidates": requests})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prediction", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    handoff = prepare_handoff(json.loads(args.prediction.read_text(encoding="utf-8-sig")))
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(handoff, output, indent=2, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
