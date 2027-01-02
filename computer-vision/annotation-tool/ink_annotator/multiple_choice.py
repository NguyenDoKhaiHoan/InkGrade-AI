"""Recognition of answers marked directly on the printed exam."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import cv2
import numpy as np
import pymupdf

from .exam_matching import quality_warnings
from .imaging import perspective
from .mcq_layout import LABELS, TextLine, build_layout, merge_boxes, metadata
from .mcq_marks import MARK_KIND, STATES, answer_state, assign_marks, ink_evidence, note_regions
from .ocr_pipeline import candidates, clip_box, load_image, map_to_original, reading_order
from .recognition import crop
from .schema import inside

MCQ_MODE = "multiple_choice_exam"
PALETTE = {
    "printed_text": (232, 121, 28), "handwritten_text": (31, 130, 218),
    "question_region": (183, 52, 145), "option_region": (207, 148, 0),
    "selection_mark": (85, 156, 18), "cross_out_mark": (30, 35, 215), "unknown": (118, 118, 118),
}


def pdf_lines(data, number, image_shape):
    """Read visible glyph geometry from an actual vector PDF."""
    if not data:
        return []
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if not 1 <= number <= len(document):
            return []
        page = document[number-1]
        scale = min(150 / 72, 3000 / max(page.rect.width, page.rect.height))
        result = []
        for block in page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
            for line in block.get("lines", []):
                tokens, boxes = [], []
                for span in line["spans"]:
                    if span.get("alpha", 255) < 32:
                        continue
                    for char in span["chars"]:
                        rect = pymupdf.Rect(char["bbox"]) * page.rotation_matrix
                        box = (max(0., rect.x0*scale), max(0., rect.y0*scale),
                               min(float(image_shape[1]), rect.x1*scale), min(float(image_shape[0]), rect.y1*scale))
                        if box[0] < box[2] and box[1] < box[3]:
                            tokens.append(char["c"])
                            boxes.append(box)
                if tokens and "".join(tokens).strip():
                    result.append(TextLine(merge_boxes(boxes), "".join(tokens), tuple(boxes)))
        return result


def _line_corners(polygon):
    if polygon is None:
        return ()
    points = np.asarray(polygon, dtype=np.float32)
    if points.shape == (4, 2) and np.isfinite(points).all():
        left, right = np.split(points[np.argsort(points[:, 0])], 2)
        tl, bl = left[np.argsort(left[:, 1])]
        tr, br = right[np.argsort(right[:, 1])]
        corners = np.float32([tl, tr, br, bl])
        if cv2.isContourConvex(corners):
            return tuple(map(tuple, corners.tolist()))
    return ()


def _printed_line_crop(image, box, corners):
    if corners:
        tl, tr, br, bl = np.asarray(corners, dtype=np.float32)
        width = max(np.linalg.norm(tr-tl), np.linalg.norm(br-bl))
        height = max(np.linalg.norm(bl-tl), np.linalg.norm(br-tr))
        skew = max(abs(tl[1]-tr[1]), abs(bl[1]-br[1]))
        if height >= 2 and width >= 2.5*height and skew >= .16*height:
            corrected, _ = perspective(image, corners)
            return corrected
    return crop(image, box)


def paddle_lines(service, image, *, straighten=False):
    pipeline = service.pipeline
    if pipeline.paddle_detector is None or pipeline.paddle_recognizer is None:
        raise ValueError("PaddleOCR detection and recognition are required for raster MCQ layout.")
    with service.inference_lock:
        detect = getattr(pipeline.paddle_detector, "text_regions", None) if straighten else None
        detected = detect(image) if detect else pipeline.paddle_detector(image)
        polygons = {clip_box(item.xyxy, image.shape): _line_corners(item.polygon) for item in detected} if detect else {}
        proposals = reading_order(candidates(detected, "paddle_detection", image.shape))
        regions = [_printed_line_crop(image, line.box, polygons.get(line.box, ())) for line in proposals]
        strings = pipeline.paddle_recognizer.recognize_crops(regions)
    return [TextLine(item.box, text, quadrilateral=polygons.get(item.box, ()))
            for item, text in zip(proposals, strings, strict=True) if text.strip()]


def _raster_layout(service, image):
    """Compare layout OCR with and without strongly coloured ink on a working copy."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    pen = (hsv[:, :, 1] >= 75) & (hsv[:, :, 2] < 243)
    if float(np.mean(pen)) < .00018:
        return paddle_lines(service, image), "paddleocr"
    masked = image.copy()
    masked[pen] = 255
    lines = paddle_lines(service, masked)
    filtered = build_layout(lines, image.shape[1], image.shape[0])
    if filtered["strong_layout"]:
        return lines, "paddleocr_ink_masked"
    raw = paddle_lines(service, image)
    unfiltered = build_layout(raw, image.shape[1], image.shape[0])
    count = lambda layout: sum(len(q["options"]) for q in layout["questions"])
    return (lines, "paddleocr_ink_masked") if count(filtered) > count(unfiltered) else (raw, "paddleocr")


def raster_layout(service, image, *, recover=True):
    lines, source = _raster_layout(service, image)
    if not recover:
        return lines, source
    height, width = image.shape[:2]
    baseline = build_layout(lines, width, height)["questions"]

    def support(questions):
        labels = [set(option["label"] for option in row["options"]) for row in questions]
        duplicates = sum(len(row["options"]) - len(key) for key, row in zip(labels, questions, strict=True))
        return (sum(len(key) == 4 and "duplicate_option_label" not in row["layout_warnings"]
                    for key, row in zip(labels, questions, strict=True)),
                sum(map(len, labels)) - duplicates, len(questions))

    stats = support(baseline)
    # A second pass is reserved for recognizably choice-like pages with incomplete
    # blocks. Answer-only sheets and successful layouts avoid the extra OCR work.
    if width > 1100 or len(baseline) < 3 or stats[1] < 6 or stats[0] >= .75 * len(baseline):
        return lines, source
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    flat = cv2.divide(gray, np.maximum(background, 1), scale=255)
    enlarged = cv2.resize(flat, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    bigger = paddle_lines(service, cv2.cvtColor(enlarged, cv2.COLOR_GRAY2BGR))
    alternate = [TextLine(tuple(value / 2 for value in item.box), item.text) for item in bigger]
    if support(build_layout(alternate, width, height)["questions"]) > stats:
        return alternate, "paddleocr_scaled_background_normalized"
    return lines, source


def _project_lines(lines, matrix, shape):
    output = []
    for line in lines:
        whole = map_to_original(line.box, matrix, shape)
        if whole is None:
            continue
        chars = tuple(map_to_original(char, matrix, shape) if char else None for char in line.characters)
        output.append(TextLine(tuple(whole), line.text, chars))
    return output


def _reproject_page(page, matrix, shape):
    for item in page["printed_regions"]:
        item["bbox"] = map_to_original(item["bbox"], matrix, shape)
    page["printed_regions"] = [item for item in page["printed_regions"] if item["bbox"] is not None]
    for item in page["questions"]:
        item["bbox"] = map_to_original(item["bbox"], matrix, shape)
        item["number_bbox"] = map_to_original(item["number_bbox"], matrix, shape)
        for option in item["options"]:
            option["bbox"] = map_to_original(option["bbox"], matrix, shape)
            option["label_bbox"] = map_to_original(option["label_bbox"], matrix, shape)
        for mark in item["marks"]:
            mark["bbox"] = map_to_original(mark["bbox"], matrix, shape)
    for mark in page["unmapped_marks"]:
        mark["bbox"] = map_to_original(mark["bbox"], matrix, shape)
    return page


def analyze_page(service, path, number, *, source_pdf=None, reference_path=None, reference_pdf=None,
                 rotate=0, auto=False, pdf_page_number=None, recover_open=True, recover_layout=True):
    start = perf_counter()
    original, orientation = load_image(path)
    image, transform = service.pipeline.preprocess(original, orientation, rotate)
    inverse = np.linalg.inv(transform)
    printed_pdf_number = pdf_page_number if pdf_page_number is not None else number
    ref, ref_lines = None, []
    if reference_path:
        ref, ref_orientation = load_image(reference_path)
        ref_lines = pdf_lines(reference_pdf, printed_pdf_number, ref.shape) if ref_orientation == 1 else []
    submitted_lines = _project_lines(pdf_lines(source_pdf, printed_pdf_number, original.shape), transform, image.shape)
    layout_time = perf_counter()
    evidence = ink_evidence(image, ref) if ref is not None else None
    printed_start = perf_counter()
    reference_layout = (_project_lines(ref_lines, evidence.matrix, image.shape)
                        if evidence is not None and evidence.matrix is not None and ref_lines else [])
    verified_lines = submitted_lines or reference_layout
    if verified_lines:
        lines = verified_lines
        layout_source = "submitted_pdf_text" if submitted_lines else "registered_reference_pdf_text"
    else:
        lines, layout_source = raster_layout(service, image, recover=recover_layout)
    layout = build_layout(lines, image.shape[1], image.shape[0])
    if auto and not layout["strong_layout"]:
        return None
    if evidence is None:
        evidence = ink_evidence(image)
    quality = quality_warnings(image)
    reference_failed = ref is not None and evidence.matrix is None
    header_lines = lines if not reference_layout or submitted_lines else []
    if reference_layout and not header_lines:
        try:
            header_lines = paddle_lines(service, image[:round(.23*image.shape[0])])
        except (ValueError, RuntimeError, OSError, cv2.error):
            header_lines = []
    compared = metadata(header_lines, image.shape[1], image.shape[0])
    candidate_code = compared["exam_code"]
    source_code = metadata(reference_layout, image.shape[1], image.shape[0])["exam_code"]
    conflict = candidate_code and source_code and candidate_code != source_code
    warning_codes = list(evidence.warnings) + quality + layout["metadata_warnings"]
    if conflict:
        warning_codes.append("submitted_exam_code_conflicts_with_reference")
    if not layout["strong_layout"]:
        warning_codes.append("mcq_layout_not_confirmed")
    allow_blank = evidence.mode == "registered_difference" and not quality and not conflict
    mark_time = perf_counter()
    for question in layout["questions"]:
        marks = assign_marks(evidence, question, recover_open=recover_open)
        decision = answer_state(question, marks, allow_blank=allow_blank)
        if quality or reference_failed or conflict:
            decision["requires_review"] = True
        if conflict:
            decision.update(status="unknown", selected_options=[])
            decision["warnings"].append("reference_exam_conflict")
        question.update(marks=marks, answer=decision)
    marks = [mark for item in layout["questions"] for mark in item["marks"]]
    notes = note_regions(evidence, layout["questions"], marks)
    page = {"page_number": number, "image_width": original.shape[1], "image_height": original.shape[0],
            "image_sha256": sha256(Path(path).read_bytes()).hexdigest(),
            "exam_code": candidate_code or layout["exam_code"],
            "exam_code_source": "submitted" if candidate_code or lines is not reference_layout else "reference",
            "printed_page_number": compared["printed_page_number"] or layout["printed_page_number"],
            "declared_question_count": layout["declared_question_count"],
            "question_count": len(layout["questions"]), "layout_confirmed": layout["strong_layout"],
            "layout_source": layout_source,
            "ink_evidence": evidence.mode, "questions": layout["questions"], "unmapped_marks": notes,
            "warnings": warning_codes, "requires_review": bool(warning_codes or notes) or any(
                item["answer"]["requires_review"] for item in layout["questions"]),
            "printed_regions": [{"bbox": list(line.box), "text": line.text,
                                 "role": "printed_text" if verified_lines else "text_candidate"} for line in lines],
            "latency_ms": {"initial_layout": (layout_time-start)*1000,
                           "ink_registration": (printed_start-layout_time)*1000,
                           "printed_layout_and_ocr": (mark_time-printed_start)*1000,
                           "reference_and_final_layout": (mark_time-layout_time)*1000,
                           "mark_detection_and_mapping": (perf_counter()-mark_time)*1000,
                           "total": (perf_counter()-start)*1000}}
    return _reproject_page(page, inverse, original.shape)


def analyze_document(service, submitted, *, source_pdf=None, references=(), reference_pdf=None, rotate=0,
                     auto=False, image_page_number=1, recover_open=True, recover_layout=True):
    pages = []
    originals = {}
    for index, item in enumerate(submitted):
        number = item.number if source_pdf or len(submitted) > 1 else image_page_number
        corrected = number-1
        ref = references[corrected].path if 0 <= corrected < len(references) else None
        page = analyze_page(service, item.path, number, source_pdf=source_pdf, reference_path=ref,
                            reference_pdf=reference_pdf, rotate=rotate, auto=auto and not pages,
                            pdf_page_number=number, recover_open=recover_open, recover_layout=recover_layout)
        if page is None:
            return None
        if references and ref is None:
            page["warnings"].append("original_exam_page_not_available")
            page["requires_review"] = True
        pages.append(page)
        originals[number] = Path(item.path).read_bytes()
    result = {"schema_version": "inkgrade.mcq.1", "mode": MCQ_MODE, "coordinate_frame": "original_pixels_xyxy",
              "document_id": f"mcq-{uuid4().hex[:12]}", "annotation_origin": "prediction",
              "question_count": sum(page["question_count"] for page in pages), "pages": pages}
    validate_mcq(result)
    return {"result": result, "originals": originals}


def validate_mcq(result):
    if result.get("schema_version") != "inkgrade.mcq.1" or not result.get("pages"):
        raise ValueError("Expected an MCQ document with pages.")
    page_numbers = [page["page_number"] for page in result["pages"]]
    if len(set(page_numbers)) != len(page_numbers):
        raise ValueError("Duplicate MCQ page number.")
    for page in result["pages"]:
        width, height = page["image_width"], page["image_height"]
        boxes = [region["bbox"] for region in page["printed_regions"] + page["unmapped_marks"]]
        for item in page["questions"]:
            boxes.extend((item["bbox"], item["number_bbox"]))
            boxes.extend(region["bbox"] for region in item["options"] + item["marks"])
            boxes.extend(option["label_bbox"] for option in item["options"])
            answer = item["answer"]
            labels = {option["label"] for option in item["options"]}
            selected = answer["selected_options"]
            status = answer["status"]
            if (not labels <= set(LABELS) or status not in STATES or len(set(selected)) != len(selected) or
                not set(selected) <= labels or any(mark["kind"] not in MARK_KIND for mark in item["marks"]) or
                (status == "answered" and len(selected) != 1) or
                (status == "multiple_selected" and len(selected) < 2) or
                (status not in {"answered", "multiple_selected"} and selected)):
                raise ValueError("Invalid MCQ selection or status.")
        if any(box is None or not inside(box, width, height) for box in boxes):
            raise ValueError("MCQ bounding box lies outside the original page.")
    return result


def review_answers(result, page_number, edits):
    """Preserve raw model evidence and apply explicit answer edits."""
    updated = deepcopy(validate_mcq(result))
    page = next(item for item in updated["pages"] if item["page_number"] == page_number)
    for index, fields in edits.items():
        question = page["questions"][index]
        answer = question["answer"]
        selected = fields["selected_options"]
        if answer["status"] == fields["status"] and answer["selected_options"] == selected:
            continue
        question.setdefault("original_prediction", deepcopy(answer))
        question["answer"] = {**answer, "status": fields["status"], "selected_options": selected,
                              "review_origin": "operator_edit", "requires_review": True,
                              "warnings": list(dict.fromkeys([*answer["warnings"], "operator_edited"]))}
        page["requires_review"] = True
    return validate_mcq(updated)


def overlay(image, page, roles=None):
    output = image.copy()
    regions = [(item["role"], item["bbox"], None) for item in page["printed_regions"]]
    for question in page["questions"]:
        regions.append(("question_region", question["bbox"], str(question["question_number"])))
        for option in question["options"]:
            regions.append(("option_region", option["bbox"], option["label"]))
        for mark in question["marks"]:
            role = ("selection_mark" if mark["kind"] in {"circle", "tick"} else
                    "cross_out_mark" if mark["kind"] == "cross_out" else "unknown")
            regions.append((role, mark["bbox"], mark["kind"]))
    regions.extend(("handwritten_text", item["bbox"], "note?") for item in page["unmapped_marks"])
    for role, bbox, label in regions:
        role = role if role in PALETTE else "unknown"
        if roles is not None and role not in roles:
            continue
        x0, y0, x1, y1 = [round(value) for value in bbox]
        color = PALETTE[role]
        thickness = max(1, round(max(image.shape[:2]) / 650))
        cv2.rectangle(output, (x0, y0), (x1-1, y1-1), color, thickness)
        if label and role in {"question_region", "selection_mark", "cross_out_mark", "handwritten_text"}:
            cv2.putText(output, label, (x0, max(12, y0-4)), cv2.FONT_HERSHEY_SIMPLEX,
                        max(.38, thickness*.20), color, thickness, cv2.LINE_AA)
    return output
