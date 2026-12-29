"""Experimental geometry-only association and answer resolution."""
from collections import Counter, defaultdict
from math import hypot

import numpy as np

from .mark_dataset import rasterize


PROFILE = "experimental_pen_marks"
POSITIVE = {"circle_mark", "tick_mark"}
CLASSES_BY_KIND = {"circle": "circle_mark", "tick": "tick_mark", "cross_out": "cross_out_mark",
                   "underline": "underline_mark", "unknown": "other_mark", "handwritten_note": "other_mark"}


def area(box):
    return max(0., box[2]-box[0]) * max(0., box[3]-box[1])


def intersection(a, b):
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def center(box):
    return (box[0]+box[2])/2, (box[1]+box[3])/2


def radius_box(box, x, y):
    return box[0]-x, box[1]-y, box[2]+x, box[3]+y


def features(mark, option, filled):
    box, label, text = mark["bbox"], option["label_bbox"], option["bbox"]
    height = max(5., label[3]-label[1])
    mx, my = center(box)
    lx, ly = center(label)
    label_window = radius_box(label, .66*height, .48*height)
    text_window = radius_box(text, .20*height, .34*height)
    label_hit = intersection(box, label_window) / max(1., area(box))
    text_hit = intersection(box, text_window) / max(1., area(box))
    if label_hit < .14 and text_hit < .37:
        return None
    text_distance = hypot(max(text[0]-mx, 0., mx-text[2]), max(text[1]-my, 0., my-text[3]))/height
    label_distance = hypot(mx-lx, (my-ly)*1.35)/height
    centered = max(0., 1.-label_distance/2.1)
    same_band = max(0., 1.-abs(my-ly)/(1.25*height))
    mask_hit = None
    if filled is not None:
        x, y, _, _ = box
        x0, y0 = max(0, int(np.floor(label_window[0]-x))), max(0, int(np.floor(label_window[1]-y)))
        x1, y1 = max(0, int(np.ceil(label_window[2]-x))), max(0, int(np.ceil(label_window[3]-y)))
        mask_hit = np.count_nonzero(filled[y0:y1, x0:x1]) / max(1, np.count_nonzero(filled))
    hit = label_hit if mask_hit is None else .55*label_hit+.45*mask_hit
    cancellation = mark["class"] == "cross_out_mark"
    score = (.35*hit + (.32 if cancellation else .13)*text_hit + .23*centered + .17*same_band +
             .08*max(0., 1.-text_distance))
    return score, {"label_bbox_overlap": label_hit, "option_bbox_overlap": text_hit, "mask_overlap": mask_hit,
                   "label_distance": label_distance, "text_distance": text_distance, "same_band": same_band}


def associate(mark, questions, width, height):
    filled = rasterize(mark, width, height) if "mask" in mark or mark.get("polygon") else None
    best, prompt_hit = [], 0.
    for index, question in enumerate(questions):
        if question.get("question_bbox"):
            prompt_hit = max(prompt_hit, intersection(mark["bbox"], question["question_bbox"]) / max(1., area(mark["bbox"])))
        for option in question["options"]:
            match = features(mark, option, filled)
            if match is not None:
                best.append((*match, index, option["label"]))
    best.sort(key=lambda item: item[0], reverse=True)
    if not best or best[0][0] < .41:
        return {"reason": "prompt_mark" if prompt_hit >= .5 else "no_supported_option"}
    score, trace, index, label = best[0]
    if prompt_hit >= .62 and trace["label_bbox_overlap"] < .5:
        return {"reason": "prompt_mark"}
    if len(best) > 1 and score-best[1][0] < .12:
        return {"reason": "conflicting_targets", "candidate_indices": sorted({index, best[1][2]})}
    return {"reason": "associated", "question_index": index, "option_label": label, "score": score, **trace}


def resolve(questions, marks, *, width, height, complete_evidence=False):
    """Map evidence by geometry only. Experimental decisions require review."""
    buckets, conflicts = defaultdict(list), set()
    trace = []
    for index, mark in enumerate(marks):
        link = associate(mark, questions, width, height)
        trace.append({"mark_index": index, **link})
        if "question_index" in link:
            buckets[link["question_index"]].append((mark, link))
        conflicts.update(link.get("candidate_indices", []))

    rows = []
    numbers = Counter(question["question_id"] for question in questions)
    for index, question in enumerate(questions):
        evidence = buckets[index]
        choices = {link["option_label"] for mark, link in evidence if mark["class"] in POSITIVE}
        cancellations = {link["option_label"] for mark, link in evidence if mark["class"] == "cross_out_mark"}
        uncertain = {link["option_label"] for mark, link in evidence if mark["class"] == "other_mark"}
        remaining = choices-cancellations
        labels = [option["label"] for option in question["options"]]
        option_states = {label: "ambiguous" if label in uncertain else "crossed_out" if label in cancellations else
                         "selected" if label in remaining else "unselected" for label in labels}
        warnings = []
        if set(labels) != set("ABCD") or len(labels) != 4 or numbers[question["question_id"]] > 1:
            status = "unknown"
            warnings.append("incomplete_or_duplicate_layout")
        elif index in conflicts or uncertain or ((choices & cancellations) and len(remaining) != 1):
            status = "ambiguous"
            warnings.append("conflicting_marks")
        elif len(remaining) > 1:
            status = "multiple_selected"
        elif remaining:
            status = "answered"
            if cancellations:
                warnings.append("possible_changed_answer")
        elif cancellations:
            status = "ambiguous"
            warnings.append("cancellation_without_replacement")
        else:
            status = "blank" if complete_evidence else "unknown"
        rows.append({"question_id": question["question_id"], "status": status,
                     "selected_options": sorted(remaining) if status in {"answered", "multiple_selected"} else [],
                     "option_states": option_states, "requires_review": True, "warnings": warnings})
    return {"profile": PROFILE, "answers": rows, "mark_links": trace}
