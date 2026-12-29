"""Printed line proposals from known layout and local image evidence."""
import cv2
import numpy as np

from .exam_matching import normalized_ink
from .ocr_pipeline import Line, coverage
from .recognition import crop
from .schema import inside, iou


def validate_printed_anchors(anchors):
    if not isinstance(anchors, list):
        raise ValueError("printed_lines must be a list")
    ids = set()
    for anchor in anchors:
        uid = anchor.get("line_id")
        bbox = anchor.get("box")
        if (not isinstance(uid, str) or not uid or uid in ids or not isinstance(bbox, list)
                or len(bbox) != 4 or any(type(x) not in (float, int) for x in bbox) or not inside(bbox, 1, 1)):
            raise ValueError("Printed anchors need unique IDs and normalized xyxy boxes")
        ids.add(uid)


def template_proposals(reference, aligned, anchors):
    """Verify original ink inside authored line geometry on a registered page."""
    if not anchors:
        return []
    if reference.shape != aligned.shape:
        raise ValueError("Printed line verification requires aligned template dimensions")
    height, width = aligned.shape[:2]
    reference_ink = normalized_ink(reference)
    submitted_ink = cv2.dilate(normalized_ink(aligned), np.ones((5, 5), dtype=np.uint8))
    lines = []
    for anchor in anchors:
        box = tuple(value * scale for value, scale in zip(anchor["box"], (width, height, width, height), strict=True))
        patch = crop(reference_ink, box)
        ink = int(patch.sum())
        if ink >= 10 and np.count_nonzero(patch & crop(submitted_ink, box)) / ink >= .65:
            lines.append(Line(box, "template", None, warnings=["template_reference_ink_verified"]))
    return lines


def hybrid_proposals(anchors, paddle):
    """Prefer verified line crop geometry while preserving unexplained Paddle candidates."""
    unmatched = []
    for candidate in paddle:
        # Coverage from several anchors accounts for a Paddle box spanning adjacent print lines.
        explained = sum(coverage(candidate.box, anchor.box) for anchor in anchors)
        if explained < .60 and not any(iou(candidate.box, anchor.box) >= .5 for anchor in anchors):
            unmatched.append(candidate)
    return [*anchors, *unmatched]


def connected_component_proposals(image):
    """Generic text-line proposals from horizontal morphology after suppressing long rules."""
    mask = normalized_ink(image)
    height, width = mask.shape
    rules = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, max(16, width // 4)), dtype=np.uint8))
    joined = cv2.morphologyEx(mask & (1 - rules), cv2.MORPH_CLOSE,
                              np.ones((max(1, height // 600), max(5, width // 65)), dtype=np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    output = []
    for x, y, w, h, area in stats[1:]:
        if not (width * .018 <= w and height * .004 <= h <= height * .045 and area >= 25):
            continue
        bbox = (float(max(x - 2, 0)), float(max(y - 3, 0)),
                float(min(x + w + 2, width)), float(min(y + h + 3, height)))
        output.append(Line(bbox, "opencv", None))
    return output
