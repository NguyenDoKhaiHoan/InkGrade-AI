"""Recover missing printed IDs and option labels from independently cropped image evidence."""
from collections import Counter
from dataclasses import dataclass
import re
from statistics import median

import cv2
import numpy as np

from .layout_parser_v2 import LABELS, QUESTION_WITHOUT_NUMBER, _box, _options
from .mcq_layout import TextLine


# A focused crop can lose the delimiter yet retain the number and the start of the question.
_NUMBER = re.compile(
    r"^\s*(?:questions?|questio|queston|qustion|câu|cau|q)\s*([1-9]\d{0,2})(?:\s*[:;.)-]|\s*$|\s+(?=[^\W\d_]))",
    re.I,
)
_OPTION = re.compile(r"^\s*\(?([A-D])(?:[.):]|\s*$)", re.I)
_MAX_JOBS = 16


@dataclass(frozen=True)
class RetryRegion:
    question_index: int
    kind: str
    line: TextLine
    missing_label: str | None = None


def _mid_y(box):
    return (box[1]+box[3])/2


def _number_line(question, lines, anchors, typical):
    if question.get("question_id") is not None:
        x, y, _, _ = question["number_bbox"]
        matches = [row for row in lines if abs(row.box[0]-x) <= .3*typical and
                   abs(row.box[1]-y) <= .4*typical and
                   (match := _NUMBER.match(row.text)) and match[1] == question["question_id"]]
        return matches[0] if len(matches) == 1 else None
    if not any(warning in question["warnings"] for warning in
               ("missing_question_number", "unidentified_following_option_group")):
        return None
    box = question["bbox"]
    if question["text"]:
        return next((row for row in lines if abs(row.box[0]-box[0]) < .3*typical and
                     abs(_mid_y(row.box)-_mid_y(box)) < .45*typical and QUESTION_WITHOUT_NUMBER.match(row.text)), None)
    option_y = min(_mid_y(item["label_bbox"]) for item in question["options"])
    left = median(anchor[0] for anchor in anchors)
    nearby = [row for row in lines if .45*typical <= option_y-_mid_y(row.box) <= 1.8*typical and
              abs(row.box[0]-left) <= .9*typical and row.box[2]-row.box[0] >= 3.4*typical and
              all(abs(_mid_y(row.box)-_mid_y(anchor)) > .55*typical for anchor in anchors)]
    return max(nearby, key=lambda row: _mid_y(row.box), default=None)


def _option_line(question, lines, questions, typical):
    options = question["options"]
    missing = set(LABELS)-{item["label"] for item in options}
    if len(options) != 3 or len(missing) != 1 or question.get("option_style"):
        return None
    label, = missing
    positions = sorted((LABELS.index(item["label"]), item["label_bbox"][0], _mid_y(item["label_bbox"]))
                       for item in options)
    first, last = positions[0], positions[-1]
    step_x = (last[1]-first[1])/(last[0]-first[0])
    step_y = (last[2]-first[2])/(last[0]-first[0])
    y = median(item[2] for item in positions)
    peers = [item["label_bbox"] for other in questions if other["column"] == question["column"]
             for item in other["options"] if item["label"] == label and
             abs(_mid_y(item["label_bbox"])-y) < 9*typical]
    offset = LABELS.index(label)-first[0]
    inline = step_x >= 2*typical and abs(step_y) <= .40*typical
    vertical = abs(step_x) <= .30*typical and .58*typical <= step_y <= 2.2*typical
    if (inline or vertical) and all(
            abs(x-first[1]-(i-first[0])*step_x) <= .55*typical and
            abs(cy-first[2]-(i-first[0])*step_y) <= .42*typical for i, x, cy in positions):
        x = first[1]+offset*step_x
        y = first[2]+offset*step_y
    elif max(p[2] for p in positions)-min(p[2] for p in positions) <= .8*typical and len(peers) >= 2:
        x = median(box[0] for box in peers)
    else:
        return None

    def candidate(row):
        text = row.text.strip()
        return (text and not _OPTION.match(text) and
                (text.startswith(label) or not text[0].isalnum()) and
                not any(abs(row.box[0]-p[1]) <= .7*typical and
                        abs(row.center_at(row.box[0])-p[2]) <= .55*typical for p in positions))

    matched = [row for row in lines if abs(row.box[0]-x) <= .75*typical and
               abs(row.center_at(row.box[0])-y) <= .60*typical and
               row.box[2]-row.box[0] > typical and candidate(row)]
    return (matched[0], label) if len(matched) == 1 else None


def _read_token(pattern, texts):
    readings = [match[1].upper() for text in texts if (match := pattern.match(text))]
    return readings[0] if len(readings) >= 2 and len(set(readings)) == 1 else None


def _crop(image, box, *, threshold=None):
    x, y, r, b = map(round, box)
    height, width = image.shape[:2]
    patch = image[max(0, y):min(b, height), max(0, x):min(r, width)]
    if not patch.size:
        return None
    if threshold is not None:
        _, patch = cv2.threshold(patch, threshold, 255, cv2.THRESH_BINARY)
    patch = cv2.resize(patch, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    patch = cv2.copyMakeBorder(patch, 8, 8, 12, 12, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(patch, cv2.COLOR_GRAY2BGR)


def _variants(region, gray, flat, number_width):
    x, y, r, b = region.line.box
    h = b-y
    if region.kind == "number":
        end = min(r, x+number_width+.22*h)
        short = (x-2, y-2, end, b+2)
        long = (x-2, y-2, min(r, end+.66*h), b+2)
        return [("raw_prefix", _crop(gray, short)), ("raw_wide_prefix", _crop(gray, long)),
                ("contrast_prefix", _crop(flat, long, threshold=135))]
    return [("contrast_option", _crop(flat, (x, y, r, b), threshold=100)),
            ("raw_glyph", _crop(gray, (x, y+.08*h, min(r, x+1.25*h), b))),
            ("tight_glyph", _crop(flat, (x, y+.18*h, x+.97*h, b))),
            ("tight_glyph_lower", _crop(flat, (x, y+.33*h, x+.97*h, b)))]


def retry_missing_labels(image, lines, layout, read_crops, config):
    """Retry only structurally supported gaps. Leave conflicts and duplicate IDs unresolved."""
    questions = layout["questions"]
    anchors = [q["number_bbox"] for q in questions if q.get("number_bbox")]
    if not lines or len(anchors) < 2:
        return
    typical = median(row.height for row in lines)
    number_width = median(box[2]-box[0] for box in anchors)
    lengths = Counter(len(q["question_id"]) for q in questions if q.get("question_id") is not None)
    dominant_length, support = lengths.most_common(1)[0] if lengths else (0, 0)
    if support < 3 or 4*support < 3*sum(lengths.values()):
        dominant_length = 0
    jobs = []
    for index, question in enumerate(questions):
        number = question.get("question_id")
        # A short prefix on a page of longer printed IDs is a reason to inspect the pixels.
        short_number = number is not None and question.get("number_bbox") and len(number) < dominant_length
        if ((number is None or short_number) and len(question["options"]) >= 3 and
                (line := _number_line(question, lines, anchors, typical))):
            jobs.append(RetryRegion(index, "number", line))
        missing = _option_line(question, lines, questions, typical)
        if missing:
            jobs.append(RetryRegion(index, "option", *missing))
    if not jobs:
        return

    from scripts.collect_layout_v2_ocr import printed_view

    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    flat, _ = printed_view(image)
    flat = cv2.resize(cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY), (width, height))
    probes = [(job, name, patch) for job in jobs[:_MAX_JOBS]
              for name, patch in _variants(job, gray, flat, number_width) if patch is not None]
    recognized = read_crops([patch for _, _, patch in probes])
    readings = {}
    for (job, name, _), text in zip(probes, recognized, strict=True):
        readings.setdefault(job, {})[name] = text or ""
    identities = [(job, _read_token(_NUMBER, texts.values())) for job, texts in readings.items() if job.kind == "number"]
    counts = Counter(q["question_id"] for q in questions)
    counts.update(token for job, token in identities if token and token != questions[job.question_index]["question_id"])
    recovered = dict(identities)
    for job, texts in readings.items():
        question = questions[job.question_index]
        x, y, r, b = job.line.box
        audit = {"kind": job.kind, "bbox_xyxy": [x, y, r, b], "readings": texts, "accepted": None}
        question.setdefault("focused_ocr", []).append(audit)
        if job.kind == "number":
            result = recovered[job]
            prior = question["question_id"]
            if prior is not None:
                audit["original_id"] = prior
            if not result or counts[result] != 1:
                continue
            audit["accepted"] = result
            if result == prior:
                continue
            number_box = [x, y, min(r, x+number_width+.22*(b-y)), b]
            audit["bbox_xyxy"] = number_box
            if prior is None:
                question.update(bbox=list(job.line.box), text=QUESTION_WITHOUT_NUMBER.sub("", question.get("text") or ""))
            question.update(question_id=result, number_bbox=number_box, number_source="focused_printed_ocr")
            resolved = {"missing_question_number", "unidentified_following_option_group", "question_text_unavailable"}
        else:
            result = _read_token(_OPTION, texts.values())
            if result != job.missing_label:
                continue
            body = re.sub(rf"^\s*(?:{result}|[^\w\s]+)\s*", "", job.line.text)
            if not re.search(r"\w", body):
                continue
            option = _options(TextLine(job.line.box, f"{result}. {body}", quadrilateral=job.line.quadrilateral),
                              0, None, config)[0]
            option["bbox"] = _box(option["bbox"], width, height, pad=config.pad_y)
            box = _box(option["label_bbox"], width, height, pad=config.pad_y)
            same_row = [item["label_bbox"] for item in question["options"]
                        if abs(_mid_y(item["label_bbox"])-_mid_y(box)) <= .60*typical]
            if same_row:
                box[1] = max(box[1], median(b[1] for b in same_row)-.14*typical)
                box[3] = min(box[3], median(b[3] for b in same_row)+.14*typical)
            if box[3] <= box[1]:
                continue
            option.update(label_bbox=box, label_origin="focused_printed_ocr")
            question["options"].append(option)
            audit["accepted"] = result
            resolved = {"missing_option_label_or_text"}
        question["warnings"] = [warning for warning in question["warnings"] if warning not in resolved]
        question["complete"] = not question["warnings"]
