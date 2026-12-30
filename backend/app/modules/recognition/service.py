"""Bridge the CV release result to the teacher application's recognition DTO."""
import json
import os

from app.integrations.computer_vision import routes as cv


def convert(result, sid, questions):
    if result["status"] == "blocked" or not result["pages"]:
        raise ValueError("OCR blocked")
    known = {q["id"] for q in questions}
    regions, answers, matches = [], [], []
    for page in result["pages"]:
        for item in page["questions"]:
            qid = item["question_id"]
            text = item["raw_recognized_answer"]
            if qid not in known or not text:
                continue
            # Keep multiple fragments for the same question together, always for review.
            existing = next((a for a in answers if a["answer_id"] == qid), None)
            if existing is None:
                existing = {"answer_id": qid, "text": "", "region_ids": []}
                answers.append(existing)
                matches.append({"answer_id": qid, "question_id": qid, "confidence": 0.0, "needs_review": True})
            existing["text"] = (existing["text"] + "\n" + text).strip()
            for box in item["bounding_boxes"]:
                x, y, right, bottom = box["bbox_xyxy"]
                rid = str(len(regions) + 1)
                existing["region_ids"].append(rid)
                regions.append({"region_id": rid, "page_number": page["page_number"],
                                "bbox": {"x": x, "y": y, "width": right - x, "height": bottom - y},
                                "recognized_text": {"kind": "handwritten", "text": text,
                                                    "confidence": item["confidence"].get("recognition") or 0.0}})
    return {"submission_id": sid, "regions": regions, "extracted_answers": answers, "question_matches": matches}


def recognize(row, exam):
    manifest = os.getenv("INKGRADE_CV_MANIFEST")
    if not manifest:
        return {"submission_id": row.id, "regions": [], "extracted_answers": [], "question_matches": [],
                "manual_entry": True}
    from ink_annotator.cv_release import InputDocument

    snapshot = {"id": exam.id, "title": exam.title, "questions": [
        {"id": q["id"], "number": q["number"], "text": q["prompt"]} for q in exam.questions
    ]}
    request = cv.request_from_exam(json.dumps(snapshot), (InputDocument(row.file_name, row.image),))
    with cv.worker:
        result = cv.configured_service(manifest).run(request)["result"]
    return convert(result, row.id, exam.questions)
