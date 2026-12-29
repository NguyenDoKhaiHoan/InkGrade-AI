"""Experimental option-crop ink recovery. Proposals always require human review."""
import cv2
import numpy as np

from .mcq_marks import assign_marks, ink_evidence
from .schema import iou


def _samples(binary, coordinates):
    x, y = np.rint(coordinates).astype(np.int32).transpose(2, 0, 1)
    inside = (x >= 0) & (x < binary.shape[1]) & (y >= 0) & (y < binary.shape[0])
    return inside & binary[np.clip(y, 0, binary.shape[0]-1), np.clip(x, 0, binary.shape[1]-1)]


def ring_proposal(gray, option):
    """Search plausible ellipses near a printed label without removing its glyph."""
    x, y, r, b = option["label_bbox"]
    h = max(5., b-y)
    left, top = max(0, int(x-h)), max(0, int(y-h))
    right, bottom = min(gray.shape[1], int(r+h)+1), min(gray.shape[0], int(b+h)+1)
    patch = gray[top:bottom, left:right]
    if min(patch.shape, default=0) < 7:
        return None
    s = 2
    local = cv2.resize(patch, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
    local_paper = cv2.GaussianBlur(local, (0, 0), max(2., h*s*.42))
    dark = local.astype(np.int16) <= local_paper.astype(np.int16)-8
    cx, cy = (x+r)/2-left, (y+b)/2-top
    fraction = np.array([(dx, dy, a, c) for dx in (-.29, -.10, .09, .27) for dy in (-.19, 0, .19)
                         for a in (.52, .65, .80, .97, 1.12) for c in (.51, .65, .81, .98)])
    center = (fraction[:, :2]*h + [cx, cy])*s
    radii = fraction[:, 2:]*h*s
    theta = np.linspace(0, 2*np.pi, 48, endpoint=False)
    basis = np.column_stack((np.cos(theta), np.sin(theta)))
    rays = radii[:, None, :]*basis
    sample = lambda scale: _samples(dark, center[:, None, :] + rays*scale)
    track = sample(.91) | sample(1.) | sample(1.09)
    edge = track.reshape(-1, 12, 4).mean(axis=2)
    outside = sample(1.31).mean(axis=1)
    score = (edge > .49).mean(axis=1) - .42*outside
    quarters = (edge > .49).reshape(-1, 4, 3).sum(axis=2)
    valid = ((edge > .49).sum(axis=1) >= 9) & (quarters.min(axis=1) >= 1) & (outside < .42) & (score >= .66)
    if not valid.any():
        return None
    index = int(np.argmax(np.where(valid, score, -1.)))
    lo = np.maximum(0, np.floor((center[index]-radii[index])/s+[left, top])).astype(int)
    hi = np.minimum([gray.shape[1], gray.shape[0]], np.ceil((center[index]+radii[index])/s+[left, top])).astype(int)
    return {"bbox": [*lo.tolist(), *hi.tolist()], "kind": "circle", "option_label": option["label"],
            "evidence": "experimental_local_ink_ring", "requires_review": True}


def page_predictions(image, questions, *, method="baseline", reference=None):
    evidence = ink_evidence(image, reference)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if method == "local_ink" else None
    records = []
    for question in questions:
        q = {**question, "layout_warnings": question.get("layout_warnings", [])}
        marks = assign_marks(evidence, q)
        if gray is not None and evidence.mode == "image_only":
            recovery = []
            for option in q["options"]:
                if any(mark["option_label"] == option["label"] and mark["kind"] in {"cross_out", "circle", "tick"}
                       for mark in marks):
                    continue
                proposal = ring_proposal(gray, option)
                if proposal is not None:
                    recovery.append(proposal)
            for candidate in recovery:
                if any(other is not candidate and iou(other["bbox"], candidate["bbox"]) > .4 for other in recovery):
                    continue
                marks.append(candidate)
        records.append((q, marks, evidence.mode == "registered_difference"))
    return records
