"""Recover answer-line candidates from new ink on a registered template."""
from math import ceil, floor

import cv2
import numpy as np

from .free_form import same_line
from .ocr_pipeline import EXCLUDED_LINE_WARNINGS, Line, clip_box, coverage
from .recognition import crop


def ink_bands(mask):
    """Find coherent horizontal bands while ignoring specks and rule fragments."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    heights = [h for _, _, w, h, area in stats[1:] if h >= 5 and area >= 8 and w <= 8*h]
    if not heights:
        return []
    typical = float(np.median(heights))
    keep = np.zeros(len(stats), dtype=np.uint8)
    for index, (_, _, w, h, area) in enumerate(stats[1:], 1):
        if area >= 8 and h >= max(3, .24*typical) and w <= 8*h:
            keep[index] = 1
    clean = keep[labels]
    occupied = clean.sum(axis=1) >= 2
    radius = max(1, round(.16*typical))
    busy = cv2.dilate(occupied.astype(np.uint8).reshape(-1, 1), np.ones((2*radius+1, 1), np.uint8)).ravel()
    edges = np.flatnonzero(np.diff(np.r_[False, busy > 0, False]))
    boxes = []
    for top, bottom in zip(edges[::2], edges[1::2], strict=True):
        ys, xs = np.nonzero(clean[top:bottom])
        if not len(xs):
            continue
        height = int(ys.max()-ys.min()+1)
        width = int(xs.max()-xs.min()+1)
        if len(xs) < 22 or height < max(7, .52*typical) or width < max(6, .40*height):
            continue
        pad = max(2, round(.09*height))
        boxes.append((max(0, int(xs.min())-pad), max(0, int(top+ys.min())-pad),
                      min(mask.shape[1], int(xs.max()+1)+pad), min(mask.shape[0], int(top+ys.max()+1)+pad)))
    return boxes


def recover_answer_lines(additions, regions, yolo, paddle):
    answer_regions = [row for row in regions if row["region_role"] == "answer_region"]
    protected = [row["box"] for row in regions if row["region_role"] in {"student_information", "crossed_out_text"}]
    credible = [line for line in yolo if line.text_type == "handwritten_text" and
                EXCLUDED_LINE_WARNINGS.isdisjoint(line.warnings)]
    lines, evidence = [], []
    for region in answer_regions:
        box = clip_box(region["box"], additions.shape)
        if box is None:
            continue
        x, y = floor(box[0]), floor(box[1])
        mask = additions[y:ceil(box[3]), x:ceil(box[2])]
        row = {"question_id": region["question_id"], "bbox": box, "added_pixels": int(np.count_nonzero(mask)),
               "candidates": []}
        evidence.append(row)
        for l, t, r, b in ink_bands(mask):
            bound = (x+l, y+t, x+r, y+b)
            reason = "routed_from_registered_ink"
            competing = {item["question_id"] for item in answer_regions if coverage(bound, item["box"]) >= .25}
            if len(competing) != 1 or any(coverage(bound, area) >= .15 for area in protected):
                reason = "ambiguous_or_protected_answer_region"
            elif any(same_line(bound, line.box) and coverage(bound, line.box) >= .74 for line in credible):
                reason = "covered_by_existing_yolo_line"
            elif not any(line.source == "paddle_detection" and line.text_type != "printed_text" and
                         (same_line(bound, line.box) or coverage(bound, line.box) >= .50) for line in paddle):
                reason = "added_ink_without_independent_text_line_support"
            else:
                line = Line(bound, "template_added_ink", None, "handwritten_text",
                            warnings=["registered_answer_ink_candidate"])
                lines.append(line)
                credible.append(line)
            row["candidates"].append({"bbox": bound, "decision": reason})
    for line in paddle:
        if line.text_type != "printed_text" and any(
                coverage(line.box, recovered.box) >= .48 or same_line(line.box, recovered.box) for recovered in lines):
            line.warnings.append("alternate_answer_line_detection")
    return lines, evidence


def answer_ink_crop(image, additions, box):
    patch = crop(image, box)
    mask = cv2.dilate(crop(additions, box), np.ones((3, 3), np.uint8))
    white = np.full_like(patch, 255)
    white[mask != 0] = patch[mask != 0]
    pad = max(3, round(.12*patch.shape[0]))
    return cv2.copyMakeBorder(white, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255, 255, 255))
