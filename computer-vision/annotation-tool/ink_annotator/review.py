from dataclasses import replace
from math import isfinite

from .quality import BLOCKING, inspect
from .schema import TASKS, Box, Sample


def save_review(project, sample: Sample, rows: list[dict], classes, confidence, overlap, approve,
                linkage=None):
    boxes = []
    for row in rows:
        decision = (row.get("annotation_decision") or "keep") if sample.review_state is not None else "keep"
        if decision == "reject":
            continue
        if decision not in {"keep", "approve"}:
            raise ValueError("Invalid row review decision")
        index = row["id"]
        previous = sample.boxes[int(index) - 1] if index and isfinite(float(index)) else None
        coordinates = ("x0", "y0", "x1", "y1")
        if any(row[key] is None for key in coordinates):
            raise ValueError("Hãy nhập đủ bốn tọa độ cho mỗi bounding box.")
        rect = tuple(float(row[key]) for key in coordinates)
        number = next((key for key, name in classes.items() if name == row["class"]), None)
        if number is None:
            raise ValueError("Hãy chọn class cho mỗi bounding box.")
        text = row.get("ground_truth_text") or None
        question_id = row.get("question_id") or None
        text_type = row.get("text_type", previous.text_type if previous else "unknown") or "unknown"
        region_role = row.get("region_role", previous.region_role if previous else "unknown") or "unknown"
        answer_status = row.get("answer_status", previous.answer_status if previous else "unknown") or "unknown"
        if answer_status not in {"unknown", "answered", "blank", "crossed_out", "unreadable"}:
            raise ValueError("Invalid answer status")
        if previous and previous.xyxy == rect and previous.class_id == number:
            status = previous.review_status
            if (text, question_id, text_type, region_role) != (
                    previous.ground_truth_text, previous.question_id, previous.text_type, previous.region_role):
                status = "pending"
            text_origin = previous.ground_truth_origin
            if text != previous.ground_truth_text:
                text_origin = "human_review" if text else None
            box = replace(previous, ground_truth_text=text, ground_truth_origin=text_origin,
                          question_id=question_id, text_type=text_type, region_role=region_role,
                          review_status=status, answer_status=answer_status)
        else:
            box = Box(number, rect, "manual", question_id=question_id, ground_truth_text=text,
                      ground_truth_origin="human_review" if text else None, review_status="pending",
                      text_type=text_type, region_role=region_role, answer_status=answer_status,
                      annotation_id=previous.annotation_id if previous else None,
                      source_provenance=previous.source_provenance if previous else None)
        boxes.append(replace(box, review_status="approved") if approve or decision == "approve" else box)

    # An explicit review resolves input-level errors after the editor repairs the boxes.
    notes = [note for note in sample.notes if note["code"] not in BLOCKING] if approve else sample.notes
    linkage = linkage or {}
    allowed = {"exam_id", "template_version", "submission_id", "page_number", "template_image_path",
               "template_definition_path", "template_fingerprint", "question_ids", "complete_tasks"}
    if set(linkage) - allowed:
        raise ValueError("Unknown exam linkage field")
    if "complete_tasks" in linkage:
        tasks = linkage["complete_tasks"]
        if not approve or not isinstance(tasks, list) or not set(tasks) <= TASKS:
            raise ValueError("Xác nhận coverage phải đi cùng annotation đã duyệt.")
        if set(tasks) & {"exam-layout", "exam-matching", "exam-printed-question"} and sample.annotation_level != "exam":
            raise ValueError("Coverage bố cục chỉ áp dụng cho nguồn có cấp nhãn exam.")
    edited = replace(sample, boxes=boxes, notes=notes, reviewed_empty=approve and not boxes, **linkage)
    if sample.review_state is not None:
        retained = {box.annotation_id for box in boxes}
        removed = {box.annotation_id for box in sample.boxes if box.annotation_id} - retained
        edited = replace(edited, review_state="human_verified" if approve else "pending_review",
                         rejected_annotations=sorted(set(sample.rejected_annotations) | removed))
    errors = [problem for problem in inspect(edited, classes, confidence, overlap)
              if problem["code"] in BLOCKING]
    if errors:
        raise ValueError("Annotation chưa hợp lệ: " + ", ".join(
            f"dòng {problem['box_index']+1}: {problem['code']}" if problem["box_index"] is not None
            else problem["code"] for problem in errors
        ))
    project.update(edited)
    return edited
