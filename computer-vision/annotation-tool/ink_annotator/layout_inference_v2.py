"""Review-only MCQ inference using explicitly localized submission options."""
from collections import Counter
from math import ceil, floor

import cv2
import numpy as np

from .answer_state_resolver_v2 import CLASSES, _valid_box, resolve_answer
from .layout_parser_v2 import LABELS, LayoutConfig, parse_layout, project_layout


def verified_template(payload, *, source_sha256, page, width, height):
    """Accept operational metadata only when bound to the approved original raster or PDF."""
    if (payload.get("schema") != "inkgrade.verified-mcq-template.1" or payload.get("approved") is not True
            or not isinstance(payload.get("approved_by"), str) or not payload["approved_by"].strip()
            or payload.get("source_sha256") != source_sha256 or payload.get("page_number") != page
            or payload.get("coordinate_frame") != "original_pixels_xyxy"
            or payload.get("image_width") != width or payload.get("image_height") != height):
        raise ValueError("Original source, page, coordinate frame and teacher approval must match")
    questions = []
    for row in payload.get("questions", []):
        qid = row.get("question_id")
        regions = row.get("options", [])
        if (not isinstance(qid, str) or not qid.strip() or not _valid_box(row.get("bbox"), width, height)
                or len(regions) != len(LABELS) or {o.get("label") for o in regions} != set(LABELS)):
            raise ValueError("Approved metadata requires a valid question and exactly four labeled options")
        options = []
        for item in regions:
            if not all(_valid_box(item.get(key), width, height) for key in ("bbox", "label_bbox")):
                raise ValueError("Approved metadata has invalid option geometry")
            options.append({key: item[key] for key in ("label", "bbox", "label_bbox")})
        number = row.get("number_bbox")
        if number is not None and not _valid_box(number, width, height):
            raise ValueError("Approved metadata has invalid question number geometry")
        questions.append({"question_id": qid, "bbox": row["bbox"], "number_bbox": number, "options": options,
                          "complete": True, "warnings": []})
    if not questions or len({q["question_id"] for q in questions}) != len(questions):
        raise ValueError("Approved template must name each question once")
    return {"questions": questions, "warnings": []}


def layout_from_images(submission, lines, *, config=LayoutConfig(), template=None, support_floor=.65,
                       unpaired_review=False, retry_alignment=False):
    """For L2/L3, pass the original image and the independently obtained original layout."""
    if template is not None:
        image, original_layout = template
        return project_layout(image, submission, original_layout, support_floor=support_floor,
                              retry_alignment=retry_alignment)
    height, width = submission.shape[:2]
    return parse_layout(lines, width, height, gray=cv2.cvtColor(submission, cv2.COLOR_BGR2GRAY), config=config,
                        unpaired_review=unpaired_review)


def classify_layout(image, layout, infer_option_crops, policy):
    """Batch original submission crops and resolve using the unchanged C-V2 policy."""
    height, width = image.shape[:2]
    flattened, pictures = [], []
    for question in layout["questions"]:
        for item in question["options"]:
            if not all(_valid_box(item.get(key), width, height) for key in ("bbox", "label_bbox")):
                continue
            x, y, r, b = item["bbox"]
            label = item["label_bbox"]
            unit = max(5., label[3]-label[1])
            bounds = (max(0, floor(x-unit)), max(0, floor(y-unit//2)),
                      min(width, ceil(r+unit//2)), min(height, ceil(b+unit//2)))
            pictures.append(bounds)
            flattened.append(id(item))
    seen = dict(zip(flattened, infer_option_crops(image, pictures), strict=True)) if pictures else {}
    counts = Counter(q["question_id"] for q in layout["questions"])
    questions = []
    for question in layout["questions"]:
        options = [{"label": item["label"], "bbox": item["bbox"], "usable": id(item) in seen,
                    "probabilities": seen.get(id(item))} for item in question["options"]]
        if not question.get("complete") or question["question_id"] is None or counts[question["question_id"]] != 1:
            options = [{**row, "usable": False} for row in options]
        outcome = resolve_answer(options, width=width, height=height, policy=policy)
        observed = {name: question[name] for name in
                    ("question_id", "bbox", "number_bbox", "text", "number_source", "column", "complete", "warnings",
                     "focused_ocr", "option_style")
                    if name in question}
        observed["options"] = [{name: item[name] for name in
                                ("label", "bbox", "label_bbox", "text", "label_geometry", "label_origin") if name in item}
                               for item in question["options"]]
        questions.append({**observed, "answer": outcome["resolved_prediction"], "raw_classifier": outcome["raw_prediction"],
                          "resolver_audit": outcome["audit"], "human_review_revisions": []})
    return {"schema": "inkgrade.layout-inference.2", "coordinate_frame": "original_pixels_xyxy",
            "image_width": width, "image_height": height, "questions": questions,
            **{name: layout[name] for name in ("registration", "warnings", "orphan_options", "column_borders") if name in layout},
            "requires_review": True, "grading_eligible": False}


def torch_classifier(model, resolution):
    """Adapt the frozen MobileNetV3 to the existing C-V2 resize, pad and normalization."""
    import torch
    from scripts.training.train_option_states import pixels

    def infer(image, crops):
        with torch.inference_mode():
            batch = torch.stack([pixels(image, box, resolution) for box in crops])
            return [dict(zip(CLASSES, p.tolist(), strict=True)) for p in model(batch).softmax(dim=1)]
    return infer


def read_original_page(path, page):
    """Render pages with the same scale expected by the existing PDF glyph reader."""
    from .imaging import read_image

    if path.suffix.casefold() != ".pdf":
        if page != 1:
            raise ValueError("A raster file has only one page")
        return read_image(path)[0], None
    import pymupdf

    data = path.read_bytes()
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if not 1 <= page <= len(document):
            raise ValueError("PDF page outside document")
        obj = document[page-1]
        scale = min(150/72, 3000/max(obj.rect.width, obj.rect.height))
        pixmap = obj.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, colorspace=pymupdf.csRGB)
        rgba = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width, 3)
        return cv2.cvtColor(rgba, cv2.COLOR_RGB2BGR), data
