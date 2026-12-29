"""Geometric mark detection for choices printed on the question paper."""
from dataclasses import dataclass
import math

import cv2
import numpy as np

from .exam_matching import register
from .schema import iou

POSITIVE_MARKS = {"circle", "tick"}
STATES = {"answered", "blank", "multiple_selected", "ambiguous", "unknown"}
MARK_KIND = {"circle", "tick", "cross_out", "underline", "handwritten_note", "unknown"}


@dataclass
class InkEvidence:
    mask: np.ndarray
    mode: str
    warnings: list
    colored: np.ndarray | None = None
    matrix: np.ndarray | None = None


def _gray(image):
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def ink_evidence(image, reference=None):
    gray = _gray(image)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    colored = ((hsv[:, :, 1] >= 65) & (hsv[:, :, 2] < 246)).astype(np.uint8) * 255
    warnings = []
    if reference is not None:
        matrix, diagnostics = register(reference, image)
        if matrix is not None:
            shape = (image.shape[1], image.shape[0])
            aligned = cv2.warpPerspective(reference, matrix, shape, borderValue=(255, 255, 255))
            background = _gray(aligned)
            source_print = cv2.dilate((background < 195).astype(np.uint8), np.ones((3, 3), np.uint8))
            target_print = gray < 195
            support = int(np.count_nonzero(target_print))
            if support >= 150 and np.count_nonzero(source_print & target_print) / support >= .55:
                darker = cv2.subtract(background, gray) >= 32
                contrast = cv2.absdiff(aligned, image).max(axis=2) >= 48
                mask = (darker & target_print & (source_print == 0)) | ((colored > 0) & contrast)
                return InkEvidence(mask.astype(np.uint8) * 255, "registered_difference", [], colored, matrix)
            warnings.append("reference_print_disagrees")
        else:
            warnings.extend(["reference_registration_unverified", *diagnostics])
    black = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                  cv2.THRESH_BINARY_INV, 31, 15)
    warnings.append("reference_absence_or_mismatch_limits_blank_evidence")
    return InkEvidence(cv2.bitwise_or(black, colored), "image_only", warnings, colored)


def _bounds(box, shape):
    return (max(0, math.floor(box[0])), max(0, math.floor(box[1])),
            min(shape[1], math.ceil(box[2])), min(shape[0], math.ceil(box[3])))


def _area(box):
    return max(0., box[2] - box[0]) * max(0., box[3] - box[1])


def _intersection(a, b):
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def _center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _component_type(component, box, anchor, strong):
    h, w = component.shape
    x0, y0, x1, y1 = box
    cx, cy = _center(anchor)
    ah = max(1, anchor[3] - anchor[1])
    if h < .38 * ah and w > 1.15 * ah:
        return "underline" if y0 >= anchor[3] - .12 * ah else "cross_out"
    contours, hierarchy = cv2.findContours(component, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is not None and w >= .65 * ah and h >= .70 * ah:
        for contour, links in zip(contours, hierarchy[0], strict=True):
            if links[3] < 0:
                continue
            if cv2.contourArea(contour) >= .18 * w * h and cv2.pointPolygonTest(
                    contour, (float(cx-x0), float(cy-y0)), True) >= -.13 * ah:
                return "circle"
    if not strong:
        return "unknown"
    points = np.argwhere(component != 0)
    if len(points) < 7 or w < .40 * ah or h < .40 * ah:
        return "unknown"
    # A tick has one trace per column with a short descending arm and a
    # longer rising arm. An X usually has two separated strokes per column.
    columns = [(x, points[points[:, 1] == x, 0]) for x in np.unique(points[:, 1])]
    if np.mean([np.ptp(values) <= .38*h for _, values in columns]) >= .72:
        segments = [[float(np.median(values)) for x, values in columns if a*w <= x < b*w]
                    for a, b in ((0., .19), (.22, .61), (.79, 1.))]
        if all(segments):
            left, valley, right = np.median(segments[0]), max(segments[1]), np.median(segments[2])
            if valley-left >= .13*h and valley-right >= .40*h and left-right >= .14*h:
                return "tick"
        bands = [points[(points[:, 1] >= a*w) & (points[:, 1] < b*w), 0]
                 for a, b in ((0., .22), (.19, .57), (.76, 1.))]
        if all(len(values) for values in bands):
            left, middle, right = map(np.median, bands)
            if middle-max(left, right) >= .20*h and left-right >= .12*h:
                return "tick"
    # An X contains opposing long diagonals. A single slash over a letter is
    # recorded as a deletion candidate, never interpreted as a selection.
    edges = cv2.HoughLinesP(component, 1, np.pi/180, max(7, round(.32 * ah)),
                            minLineLength=max(6, round(.50 * ah)), maxLineGap=max(2, round(.13 * ah)))
    angles = []
    for edge in edges if edges is not None else []:
        ax, ay, bx, by = map(int, edge[0])
        angle = math.degrees(math.atan2(by-ay, bx-ax))
        angles.append((angle+90) % 180-90)
    if any(24 <= angle <= 77 for angle in angles) and any(-77 <= angle <= -24 for angle in angles):
        return "cross_out"
    if angles and _intersection(box, anchor) >= .22 * _area(anchor):
        if h >= .75 * ah and w >= .42 * ah and any(24 <= abs(angle) <= 82 for angle in angles):
            return "cross_out"
    return "unknown"


def _open_ring(component, box, anchor):
    """Recover a mostly closed arc on added or coloured ink near its label."""
    h, w = component.shape
    x, y, _, _ = box
    cx, cy = _center(anchor)
    size = max(5., anchor[3] - anchor[1])
    if not (.66 * size <= min(h, w) and max(h, w) <= 3.2 * size and .47 <= w / h <= 2.15):
        return False
    if abs(cx - x - w / 2) > .28 * w or abs(cy - y - h / 2) > .24 * h:
        return False
    ys, xs = np.nonzero(component)
    rx = (xs - (w - 1) / 2) / (w / 2)
    ry = (ys - (h - 1) / 2) / (h / 2)
    radial = np.hypot(rx, ry)
    if np.mean(radial < .48) > .07 or np.mean(radial >= .60) < .82:
        return False
    angles = np.arctan2(ry[radial >= .60], rx[radial >= .60])
    sectors = np.floor((angles + np.pi) * (12 / (2 * np.pi))).astype(int) % 12
    populated = np.bincount(sectors, minlength=12) >= 2
    if np.count_nonzero(populated) < 9:
        return False
    # A diagonal from centre to rim is common with cancellation strokes.
    return bool(np.count_nonzero(radial < .33) < max(2, round(.025 * len(radial))))


def option_marks(evidence, option, *, recover_open=True):
    anchor = option["label_bbox"]
    x, y, right, bottom = anchor
    ah = max(5., bottom-y)
    right_edge = max(right + .80*ah, option["bbox"][2]+.12*ah)
    bounds = _bounds((x-.98*ah, y-.72*ah, right_edge, bottom+.73*ah), evidence.mask.shape)
    left, top, x1, y1 = bounds
    primary = evidence.mask[top:y1, left:x1]
    if min(primary.shape, default=0) < 3:
        return []
    channels = [(primary, evidence.mode == "registered_difference")]
    if evidence.mode == "image_only" and evidence.colored is not None:
        channels.insert(0, (evidence.colored[top:y1, left:x1], True))
    found = []
    for mask, strong in channels:
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for index in range(1, count):
            px, py, w, h, area = (int(val) for val in stats[index])
            if area < max(7., .022 * ah * ah) or min(w, h) < 2:
                continue
            region = (left+px, top+py, left+px+w, top+py+h)
            if not strong:
                # Printed character components are confined to the text band.
                if region[1] >= y-.07*ah and region[3] <= bottom+.07*ah:
                    continue
                if w > .50 * primary.shape[1] and h > 1.9 * ah:
                    continue
            component = ((labels[py:py+h, px:px+w] == index).astype(np.uint8) * 255)
            if any(iou(region, item["bbox"]) >= .65 for item in found):
                continue
            kind = _component_type(component, region, anchor, strong)
            recovered = (recover_open and strong and kind in {"unknown", "cross_out"}
                         and _open_ring(component, region, anchor))
            if recovered:
                kind = "circle"
            near_label = region[0] < right+.43*ah and region[2] > x-.55*ah
            # Notes at the right of a choice are only associated with the page.
            if kind in POSITIVE_MARKS and not near_label:
                continue
            if kind in {"cross_out", "underline"} and not near_label and (
                    _intersection(region, option["bbox"]) <= .1 * _area(region)):
                continue
            if kind == "unknown" and (not near_label or min(w, h) < .42 * ah):
                continue
            if not strong and kind not in POSITIVE_MARKS and kind != "unknown":
                # Black evidence without registration is only reliable for a
                # clearly closed shape around the option.
                continue
            found.append({"kind": kind, "bbox": list(region), "option_label": option["label"],
                          "evidence": "open_contour" if recovered else
                          "added_or_colored_ink" if strong else "unregistered_contour",
                          "requires_review": bool(recovered or kind in {"unknown", "cross_out"} or not strong)})
    return found


def assign_marks(evidence, question, *, recover_open=True):
    # An ink component can appear in adjacent windows. Keep the best spatial link,
    # and abstain if two nearby labels can explain the exact same shape.
    all_marks = [(option, mark) for option in question["options"]
                 for mark in option_marks(evidence, option, recover_open=recover_open)]
    result = []
    while all_marks:
        option, mark = all_marks.pop(0)
        if mark["kind"] in {"underline", "cross_out"} or mark["kind"] in POSITIVE_MARKS:
            matches = [(other, other_mark) for other, other_mark in all_marks
                       if iou(mark["bbox"], other_mark["bbox"]) > .58]
        else:
            matches = [(other, other_mark) for other, other_mark in all_marks
                       if other_mark["kind"] == "unknown" and iou(mark["bbox"], other_mark["bbox"]) > .58]
        for item in matches:
            all_marks.remove(item)
        competitors = [item for item in [(option, mark), *matches] if item[1]["kind"] != "unknown"]
        members = competitors or [(option, mark), *matches]
        if len({item[0]["label"] for item in members}) > 1:
            selected = [item for item in members if item[1]["kind"] in POSITIVE_MARKS]
            if len(selected) == 1 and all(item[1]["kind"] == "unknown" or item in selected for item in
                                          [(option, mark), *matches]):
                result.append(selected[0][1])
            else:
                result.append({**mark, "kind": "unknown", "option_label": None, "requires_review": True})
        else:
            result.append(members[0][1])
    return result


def answer_state(question, marks, *, allow_blank):
    options = {option["label"] for option in question["options"]}
    choices = sorted({mark["option_label"] for mark in marks if mark["kind"] in POSITIVE_MARKS
                     and mark["option_label"] in options})
    crossed = {mark["option_label"] for mark in marks if mark["kind"] == "cross_out"}
    warnings = list(question["layout_warnings"])
    if warnings and any(code != "question_text_unavailable" for code in warnings):
        status = "unknown"
    elif any(mark["kind"] == "unknown" for mark in marks) or crossed.intersection(choices):
        status = "ambiguous"
    elif len(choices) > 1:
        status = "multiple_selected"
    elif len(choices) == 1:
        status = "answered"
    elif crossed:
        status = "ambiguous"
    elif allow_blank:
        status = "blank"
    else:
        status = "unknown"
        warnings.append("blank_not_confirmed_without_reference")
    if status == "ambiguous":
        warnings.append("final_selection_not_resolved")
    if status == "multiple_selected":
        warnings.append("multiple_positive_marks")
    review = (bool(warnings) or status not in {"answered", "blank"} or
              any(mark["requires_review"] for mark in marks) or
              any(option["label_geometry"] in {"estimated_inline", "ocr_missing_punctuation"}
                  for option in question["options"]))
    return {"status": status, "selected_options": choices if status in {"answered", "multiple_selected"} else [],
            "candidate_options": choices, "requires_review": review, "warnings": warnings}


def note_regions(evidence, questions, marks):
    source = evidence.mask if evidence.mode == "registered_difference" else evidence.colored
    if source is None:
        return []
    regions = [item["bbox"] for item in marks]
    regions.extend(item["bbox"] for question in questions for item in question["options"])
    heights = [item["label_bbox"][3] - item["label_bbox"][1] for question in questions for item in question["options"]]
    unit = float(np.median(heights)) if heights else 18.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, round(.46*unit)), max(2, round(.13*unit))))
    spread = cv2.dilate(source, kernel)
    _, _, stats, _ = cv2.connectedComponentsWithStats(spread, connectivity=8)
    notes = []
    for x, y, w, h, area in stats[1:]:
        if w < 1.05*unit or h < .35*unit or area < .26*unit**2 or w >= .60 * source.shape[1]:
            continue
        box = [int(x), int(y), int(x+w), int(y+h)]
        if any(_intersection(box, region) >= .18*_area(box) or
               _intersection(box, region) >= .34*_area(region) for region in regions):
            continue
        notes.append({"kind": "handwritten_note", "bbox": box, "option_label": None,
                      "evidence": "unmapped_ink", "requires_review": True})
    return notes
