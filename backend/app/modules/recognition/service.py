"""Bridge the CV release result to the teacher application's recognition DTO."""
import json
import os

from app.integrations.computer_vision import routes as cv


def link_paragraph(item, questions):
    raw = item.get("raw_prediction")
    if not isinstance(raw, dict) or raw.get("kind") != "ruled_writing_task":
        return None
    task = item.get("question_text")
    if not task and len(questions) == 1 and questions[0].get("kind") == "open":
        return questions[0]["id"]
    if task:
        def normalized(text):
            return "".join(char for char in text.casefold() if char.isalnum())

        prompt = normalized(task)
        matches = [q["id"] for q in questions if q.get("kind") == "open" and prompt
                   and normalized(q["prompt"]) == prompt]
        if len(matches) == 1:
            return matches[0]
    return None


def convert(result, sid, questions):
    if result["status"] == "blocked" or not result["pages"]:
        raise ValueError("OCR blocked")
    known = {q["id"] for q in questions}
    regions, answers, matches = [], [], []
    single_answer = sum(len(page["questions"]) for page in result["pages"]) == 1
    for page in result["pages"]:
        for item in page["questions"]:
            qid = item["question_id"]
            if qid is None and single_answer:
                qid = link_paragraph(item, questions)
            text = item["raw_recognized_answer"]
            blank = item.get("resolved_prediction", {}).get("answer_state") == "blank"
            if qid not in known or (not text and not blank):
                continue
            # Keep multiple fragments for the same question together, always for review.
            existing = next((a for a in answers if a["answer_id"] == qid), None)
            if existing is None:
                existing = {"answer_id": qid, "text": "", "region_ids": []}
                answers.append(existing)
                matches.append({"answer_id": qid, "question_id": qid, "confidence": 0.0, "needs_review": True})
            existing["text"] = (existing["text"] + "\n" + (text or "")).strip()
            for box in item["bounding_boxes"]:
                x, y, right, bottom = box["bbox_xyxy"]
                rid = str(len(regions) + 1)
                existing["region_ids"].append(rid)
                regions.append({"region_id": rid, "page_number": page["page_number"],
                                "bbox": {"x": x, "y": y, "width": right - x, "height": bottom - y},
                                "recognized_text": {"kind": "handwritten", "text": text or "",
                                                    "confidence": item["confidence"].get("recognition") or 0.0}})
    return {"submission_id": sid, "regions": regions, "extracted_answers": answers, "question_matches": matches,
            "manual_entry": not matches}


def recognize(row, exam):
    manifest = os.getenv("INKGRADE_CV_MANIFEST")
    manual = {"submission_id": row.id, "regions": [], "extracted_answers": [], "question_matches": [],
              "manual_entry": True}
    if not manifest:
        return manual
    from ink_annotator.cv_release import InputDocument

    snapshot = {"id": exam.id, "title": exam.title, "questions": [
        {"id": q["id"], "number": q["number"], "text": q["prompt"]} for q in exam.questions
    ]}
    request = cv.request_from_exam(json.dumps(snapshot), (InputDocument(row.file_name, row.image),), automatic=True)
    with cv.worker:
        result = cv.configured_service(manifest).run(request)["result"]
    if result["status"] == "blocked" and result["pages"] and not result.get("processing_errors") and all(
        not page.get("processing_errors") for page in result["pages"]
    ):
        return manual
    return convert(result, row.id, exam.questions)
