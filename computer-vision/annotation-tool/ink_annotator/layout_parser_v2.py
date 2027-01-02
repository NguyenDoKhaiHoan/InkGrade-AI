"""Extract MCQ question and option geometry from observed OCR or PDF text."""
from collections import Counter
from dataclasses import dataclass
import re
from statistics import median
import unicodedata

import cv2
import numpy as np

from .answer_state_resolver_v2 import _valid_box
from .exam_matching import map_box, register
from .mcq_layout import LABELS, TextLine, merge_boxes


NUMBER = re.compile(r"^\s*(?:(?:questions?|q|câu|cau)\s*)?(?P<num>[0-9]{1,3})\s*[.):-]\s*(?=[^\W\d_])", re.I)
QUOTED_NUMBER = re.compile(r"""^\s*(?:questions?|q|câu|cau)\s*(?P<num>[0-9]{1,3})\s*[.):-]\s*(?=["'“‘«]\s*[^\W\d_])""", re.I)
NUMBER_UNPUNCTUATED = re.compile(r"^\s*(?:(?:questions?|q|câu|cau)\s*)?(?P<num>[0-9]{1,3})\s+(?=[^\W\d_])", re.I)
NUMBER_HEADING = re.compile(r"^\s*(?:question|câu|cau)\s+(?P<num>[1-9]\d{0,2})\s*[.):-]\s*$", re.I)
NUMBER_BEFORE_OPTION = re.compile(r"^\s*(?:question|câu|cau)\s+(?P<num>[1-9]\d{0,2})\s+(?=[A-D][.):]?\s+\w)", re.I)
QUESTION_WITHOUT_NUMBER = re.compile(r"^\s*(?:question|câu|cau)(?:\s*[:.)-]\s*|\s+(?=[^\W\d_]))", re.I)
NUMBER_GLYPH = re.compile(r"^\s*(?P<num>[lI|])\s*[.)]\s*(?=[^\W\d_])")
OPTION = re.compile(r"(?<!\w)(?:\((?P<wrapped>[A-D])\)|(?P<label>[A-D])\s*[.)：:])(?=\s|\w|$)")
LEADING = re.compile(r"^\s*\(?([A-Da-d])(?:[.)：:_,]+\s*|\s+|$)")
LETTERS = re.compile(r"[^\W\d_]+", re.UNICODE)
STANDALONE_OPTION = re.compile(r"^\s*\(?([A-D])[.)]?\s*$")
INSTRUCTION = re.compile(r"^\s*(?:mark the letter|read the following|choose|select|identify|find|chọn|xác định|tìm|đọc)\b", re.I)
UNDERLINED = re.compile(r"\bund[a-z]{0,3}lin[a-z]*\b|\bgạch\s+chân\b", re.I)
CORRECTION = re.compile(r"\b(?:correction|corrected|incorrect[a-z]*|errors?|mistakes?)\b|\b(?:sai|sửa)\b", re.I)


@dataclass(frozen=True)
class LayoutConfig:
    pad_y: float = .10
    loose_labels: bool = True
    recover_numbers: bool = True
    ink_split: bool = True
    join_lines: bool = True
    columns: bool = True


def line_record(row):
    return TextLine(tuple(row["box"]), row["text"], tuple(tuple(b) if b else None for b in row.get("characters", ())),
                    tuple(map(tuple, row.get("quadrilateral", ()))))


def _number(line, cfg, *, unpaired_review=False):
    text = line.text
    match = NUMBER.match(text)
    if match is None and unpaired_review:
        match = QUOTED_NUMBER.match(text)
    if match is not None:
        return str(int(match["num"])), match.end(), "printed_number"
    if unpaired_review and (match := NUMBER_HEADING.fullmatch(text)):
        return match["num"], match.end(), "printed_number_heading"
    if not cfg.recover_numbers:
        return None
    if unpaired_review and (match := NUMBER_BEFORE_OPTION.match(text)):
        return match["num"], match.end(), "ocr_prefix_recovery"
    match = NUMBER_UNPUNCTUATED.match(text) or NUMBER_GLYPH.match(text)
    if not match or len(LETTERS.findall(text[match.end():])) < 3:
        return None
    token = match["num"]
    return str(int(token)) if token.isdecimal() else "1", match.end(), "ocr_prefix_recovery"


def _columns(anchors, width, typical):
    runs = []
    for index in sorted(range(len(anchors)), key=lambda i: anchors[i][0].box[0]):
        x = anchors[index][0].box[0]
        if not runs or x-anchors[runs[-1][-1]][0].box[0] > max(5*typical, .18*width):
            runs.append([])
        runs[-1].append(index)
    stable = [run for run in runs if len(run) >= 2]
    if len(stable) < 2:
        return []
    bounds = []
    for left, right in zip(stable, stable[1:]):
        ly = [anchors[i][0].box[1] for i in left]
        ry = [anchors[i][0].box[1] for i in right]
        if max(min(ly), min(ry)) > min(max(ly), max(ry))+2*typical:
            continue
        start = median(anchors[i][0].box[0] for i in right)
        bounds.append(start-max(1.5*typical, .04*width))
    return bounds


def _column(x, borders):
    return sum(x >= line for line in borders)


def _ink_spans(gray, box, n):
    x, y, r, b = [int(round(value)) for value in box]
    patch = gray[y:b, x:r]
    if not patch.size or n < 2:
        return []
    threshold, _ = cv2.threshold(patch, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    present = np.any(patch < min(178, threshold+8), axis=0)
    columns = np.flatnonzero(present)
    if columns.size < n:
        return []
    minimum = max(3, .85*(b-y))
    gaps = [(int(prior), int(after)) for prior, after in zip(columns, columns[1:]) if after-prior >= minimum]
    if len(gaps) != n-1:
        return []
    return [(x+left, y, x+right+1, b)
            for left, right in zip([int(columns[0]), *(f[1] for f in gaps)],
                                   [*(f[0] for f in gaps), int(columns[-1])], strict=True)]


def _box(box, width, height, *, pad=0):
    x, y, r, b = box
    delta = max(0., pad)*(b-y)
    return [max(0., x), max(0., y-delta), min(width, r), min(height, b+delta)]


def _options(line, start, gray, cfg):
    text = line.text
    matches = [(m["label"] or m["wrapped"], m.start(), m.end(), "explicit_label")
               for m in OPTION.finditer(text, start)]
    leading = LEADING.match(text[start:])
    if leading and (not matches or matches[0][1] > start+len(text[start:])-len(text[start:].lstrip())):
        label = leading[1].upper()
        punctuated = bool(re.search(r"[.)：:_,]", leading[0]))
        if punctuated or cfg.loose_labels and len(LETTERS.findall(text[start+leading.end():])) <= 8:
            lo, hi = start+leading.start(1), start+leading.end()
            matches.insert(0, (label, lo, hi, "explicit_label" if punctuated else "observed_label_without_punctuation"))
    spans = _ink_spans(gray, line.box, len(matches)) if gray is not None and cfg.ink_split and not line.characters and start == 0 else []
    result = []
    for index, (label, lo, hi, origin) in enumerate(matches):
        end = matches[index+1][1] if index+1 < len(matches) else len(text)
        whole = spans[index] if spans else line.part(lo, len(text.rstrip()) if index+1 == len(matches) else end)
        if line.characters:
            label_box = line.part(lo, hi)
        else:
            x, y, r, b = whole
            lx = min(r, x+min(1.38*(b-y), (r-x)*max(.23, min(.72, (hi-lo)/max(1, end-lo)))))
            local = line.horizontal_slice(x, lx)
            # The line envelope can overlap the next option on a slanted, long line.
            label_box = local if b-y > 1.25*(local[3]-local[1]) else (x, y, lx, b)
        result.append({"label": label, "text": text[hi:end].strip(), "bbox": whole, "label_bbox": label_box,
                       "label_geometry": "glyph" if line.characters else "ink_gap" if spans else "estimated_prefix",
                       "label_origin": origin})
    return result


def _attach_underlined_labels(rows, questions, borders, typical):
    """Link isolated printed labels in a section that asks for an error correction."""
    sections = []
    for index, row in enumerate(rows):
        if not INSTRUCTION.match(row.text):
            continue
        following = [other.text for other in rows[index+1:index+3]
                     if row.box[1] < other.box[1] <= row.box[3]+1.1*typical and
                     abs(row.box[0]-other.box[0]) <= 1.1*typical and
                     not (INSTRUCTION.match(other.text) or NUMBER.match(other.text) or QUOTED_NUMBER.match(other.text))]
        instruction = " ".join((row.text, *following))
        sections.append((row.box[1], bool(UNDERLINED.search(instruction) and CORRECTION.search(instruction))))
    if not sections:
        return

    labels = [(row, match[1]) for row in rows if (match := STANDALONE_OPTION.fullmatch(row.text))]
    for question in questions:
        title = question["_line"]
        if question["options"] or question["question_id"] is None:
            continue
        earlier = [eligible for top, eligible in sections if top < title.box[1]]
        if not earlier or not earlier[-1]:
            continue
        boundaries = [other["_line"].box[1] for other in questions if other["column"] == question["column"]
                      and other["_line"].box[1] > title.box[1]]
        boundaries.extend(top for top, _ in sections if top > title.box[1])
        stop = min([title.box[3]+3*typical, *boundaries])
        nearby = [(row, label) for row, label in labels if title.box[3]-.1*typical <= row.box[1] < stop
                  and row.box[3] <= stop+.25*typical and _column(row.box[0], borders) == question["column"]
                  and title.box[0] <= row.box[0] <= title.box[2]+typical]
        labels_seen = Counter(label for _, label in nearby)
        if len(nearby) < 3 or any(count != 1 for count in labels_seen.values()):
            continue
        question["options"] = [{"label": label, "text": "", "bbox": row.box, "label_bbox": row.box,
                                "label_geometry": "glyph_box", "label_origin": "underlined_standalone_label"}
                               for row, label in nearby]
        question["option_style"] = "underlined_error_choices"


def _local_slopes(rows, typical):
    slopes = []
    for row in rows:
        x, _, r, _ = row.box
        if row.quadrilateral and r-x >= 7*typical:
            y = row.center_at(x)
            slope = (row.center_at(r)-y)/(r-x)
            if abs(slope) <= .16:
                slopes.append((y, slope))
    return slopes


def _angled_option_target(row, item, questions, slopes, typical):
    x = item["label_bbox"][0]
    y = row.center_at(x)
    local = sorted((abs(y-height), slope) for height, slope in slopes if abs(y-height) <= 6*typical)[:5]
    slope = median(value for _, value in local) if local else 0.
    eligible = []
    for question in questions:
        title = question["_line"]
        left = title.box[0]
        distance = y-title.center_at(left)-slope*(x-left)
        if distance >= .18*typical:
            eligible.append(question)
    return eligible[-1] if eligible else None


def parse_layout(lines, width, height, *, gray=None, config=LayoutConfig(), unpaired_review=False):
    """Use only observed lines. Missing question numbers and option labels stay missing."""
    rows = sorted((TextLine(row.box, row.text if row.characters else unicodedata.normalize("NFC", row.text),
                            row.characters, row.quadrilateral) for row in lines
                   if row.text.strip() and _valid_box(row.box, width, height) and row.height >= 2),
                  key=lambda row: (row.box[1], row.box[0]))
    if not rows:
        return {"questions": [], "orphan_options": [], "warnings": ["no_ocr_lines"], "column_borders": []}
    typical = median(row.height for row in rows)
    anchors = [(row, hit) for row in rows if (hit := _number(row, config, unpaired_review=unpaired_review))]
    borders = _columns(anchors, width, typical) if config.columns else []
    grouped = {}
    by_line = {}
    for row, (number, start, origin) in anchors:
        column = _column(row.box[0], borders)
        trailing = OPTION.search(row.text, start)
        stop = trailing.start() if trailing else len(row.text)
        question = {"question_id": number, "number_bbox": list(row.part(0, start)), "number_source": origin,
                    "text": row.text[start:stop].strip(), "bbox": row.part(0, stop), "options": [],
                    "column": column, "warnings": [], "_line": row, "_start": start}
        by_line[id(row)] = question
        grouped.setdefault(column, []).append(question)
    if config.recover_numbers:
        for row in rows:
            column = _column(row.box[0], borders)
            known = grouped.get(column, [])
            earlier = [q for q in known if q["question_id"] is not None and q["bbox"][1] < row.box[1]-2.4*typical]
            if unpaired_review and not QUESTION_WITHOUT_NUMBER.match(row.text):
                continue
            if (id(row) in by_line or not earlier or row.box[2]-row.box[0] < 5*typical or
                    len(LETTERS.findall(row.text)) < 5 or _options(row, 0, None, config)):
                continue
            anchor_x = min(abs(row.box[0]-q["bbox"][0]) for q in earlier)
            if anchor_x > 1.25*typical or any(abs(row.box[1]-q["bbox"][1]) < 1.5*typical for q in known):
                continue
            candidate = {"question_id": None, "number_bbox": None, "number_source": "missing_observed_number",
                         "text": row.text.strip(), "bbox": row.box, "options": [], "column": column,
                         "warnings": ["missing_question_number"], "_line": row, "_start": 0}
            by_line[id(row)] = candidate
            known.append(candidate)
        for questions in grouped.values():
            questions.sort(key=lambda question: (question["bbox"][1], question["bbox"][0]))
    orphans = []
    previous_options = []
    unresolved_fragments = []
    slopes = _local_slopes(rows, typical) if unpaired_review else []
    for row in rows:
        anchor = by_line.get(id(row))
        start = anchor["_start"] if anchor else 0
        if unpaired_review and re.match(r"^\s*(?:mark the letter|read the following|the underlined word|following questions)\b",
                                        row.text, re.I):
            continue
        parsed = _options(row, start, gray, config)
        for item in parsed:
            if unpaired_review and item["label_origin"] == "observed_label_without_punctuation" and not item["text"]:
                continue
            col = _column(item["bbox"][0], borders)
            top = item["bbox"][1]
            same_band = []
            if unpaired_review and anchor is None:
                for candidate in grouped.get(col, []):
                    source = candidate["_line"]
                    distance = abs((source.box[1]+source.box[3]-row.box[1]-row.box[3])/2)
                    if source.box[2] + .1*typical <= item["bbox"][0] and distance <= .65*typical:
                        if _options(source, candidate["_start"], None, config):
                            same_band.append(candidate)
            inline = same_band[0] if len(same_band) == 1 else None
            column_questions = grouped.get(col, [])
            if anchor and anchor["column"] == col:
                target = anchor
            elif inline:
                target = inline
            elif row.quadrilateral and slopes:
                target = _angled_option_target(row, item, column_questions, slopes, typical)
            else:
                hits = [q for q in column_questions if q["_line"].box[1] <= top+.65*typical]
                target = hits[-1] if hits and top >= hits[-1]["_line"].box[1]+.40*typical else None
            if target is None:
                orphans.append(item)
            else:
                target["options"].append(item)
                if target is inline and "inline_option_geometry_requires_review" not in target["warnings"]:
                    target["warnings"].append("inline_option_geometry_requires_review")
                previous_options.append((col, target, item))
        if parsed or anchor or not config.join_lines:
            continue
        # Attach only observed text contiguous with an existing label or question.
        col = _column(row.box[0], borders)
        unresolved_fragments.append((col, row))
    for col, row in unresolved_fragments:
        nearby = [q for q in grouped.get(col, []) if q["_line"].box[1]+.48*typical < row.box[1]]
        if not nearby:
            continue
        target = nearby[-1]
        continuations = []
        for owner, question, option in previous_options:
            if owner != col or question is not target:
                continue
            x, y, r, b = option["bbox"]
            if row.box[0] < x+.25*typical or row.box[0] > option["label_bbox"][2]+.95*typical:
                continue
            vertical = abs((row.box[1]+row.box[3]-y-b)/2)
            if not option["text"] and vertical <= .68*typical:
                continuations.append((vertical+.35*abs(row.box[0]-r), option))
            elif -.40*typical <= row.box[1]-b <= .65*typical and row.box[1] > y+.55*typical:
                continuations.append((typical+abs(row.box[0]-option["label_bbox"][2]), option))
        if continuations:
            _, option = min(continuations, key=lambda item: item[0])
            option["bbox"] = merge_boxes([option["bbox"], row.box])
            option["text"] = " ".join((option["text"], row.text.strip())).strip()
        else:
            start_of_options = min((item["bbox"][1] for item in target["options"]), default=float("inf"))
            before_options = row.box[3] <= start_of_options+.12*typical
            after_heading = (target["number_source"] == "printed_number_heading" and before_options
                             and not INSTRUCTION.match(row.text)
                             and abs(row.box[0]-target["_line"].box[0]) <= .75*typical)
            after_number = (not target["options"]
                            and abs(row.box[0]-(target["number_bbox"] or target["bbox"])[2]) <= 1.5*typical)
            if row.box[1]-target["bbox"][3] <= .65*typical and (after_heading or after_number):
                target["bbox"] = merge_boxes([target["bbox"], row.box])
                target["text"] = " ".join((target["text"], row.text.strip())).strip()
    questions = [q for col in sorted(grouped) for q in grouped[col]]
    if unpaired_review:
        _attach_underlined_labels(rows, questions, borders, typical)
        ordered = []
        for question in questions:
            ordered.append(question)
            options = question["options"]
            starts = sorted(item["label_bbox"][1] for item in options if item["label"] == "A")
            if len(starts) != 2 or starts[1]-starts[0] < 1.4*typical:
                continue
            # A second spatially separate A–D group may belong to an unread question.
            restart = starts[1]-.65*typical
            first = [item for item in options if item["label_bbox"][1] < restart]
            second = [item for item in options if item["label_bbox"][1] >= restart]
            if (len({item["label"] for item in first}) < 3 or len(second) != 4 or
                    {item["label"] for item in second} != set(LABELS)):
                continue
            question["options"] = first
            bounds = merge_boxes([item["bbox"] for item in second])
            ordered.append({**question, "question_id": None, "number_bbox": None, "text": "",
                            "number_source": "missing_observed_number", "bbox": bounds, "options": second,
                            "warnings": ["unidentified_following_option_group"]})
        questions = ordered
    counts = Counter(q["question_id"] for q in questions)
    for question in questions:
        source = question.pop("_line")
        question.pop("_start")
        question["bbox"] = _box(question["bbox"], width, height)
        labels = Counter(item["label"] for item in question["options"])
        if set(labels) != set(LABELS) or any(not item["text"] and item["label_origin"] != "underlined_standalone_label"
                                             for item in question["options"]):
            question["warnings"].append("missing_option_label_or_text")
        if any(value > 1 for value in labels.values()):
            question["warnings"].append("duplicate_option_label")
        if question["question_id"] is not None and counts[question["question_id"]] > 1:
            question["warnings"].append("duplicate_question_number")
        inline_options_only = (unpaired_review and not question["text"] and labels.keys() == set(LABELS) and
                               all(abs((item["bbox"][1]+item["bbox"][3]-source.box[1]-source.box[3])/2) <= .65*typical
                                   for item in question["options"]))
        if not question["text"] and not inline_options_only:
            question["warnings"].append("question_text_unavailable")
        for option in question["options"]:
            option["bbox"] = _box(option["bbox"], width, height, pad=config.pad_y)
            option["label_bbox"] = _box(option["label_bbox"], width, height, pad=config.pad_y)
        question["complete"] = not question["warnings"]
    return {"questions": questions, "orphan_options": orphans, "column_borders": borders,
            "warnings": ["unassigned_option_observations"] if orphans else []}


def registration_quality(template, submission, matrix):
    """Measure whether projected printed structure is supported across the submission."""
    source = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
    target = cv2.cvtColor(submission, cv2.COLOR_BGR2GRAY)
    h, w = target.shape
    warped = cv2.warpPerspective((source < 145).astype("uint8"), matrix, (w, h), flags=cv2.INTER_NEAREST) > 0
    if not np.any(warped):
        return 0.
    distance = cv2.distanceTransform((target >= 168).astype("uint8"), cv2.DIST_L2, 3)
    if not np.any(target < 168):
        return 0.
    return float(np.mean(distance[warped] <= max(2., .004*max(h, w))))


def project_layout(template, submission, layout, *, support_floor=.65, retry_alignment=False):
    """Project a parsed original or independently approved metadata to a submission."""
    matrix, warnings = register(template, submission)
    support = registration_quality(template, submission, matrix) if matrix is not None else None
    method = "orb"
    if retry_alignment and (support is None or support < support_floor):
        alternate, alternate_warnings = register(template, submission, method="sift")
        alternate_support = registration_quality(template, submission, alternate) if alternate is not None else None
        if alternate_support is not None and (support is None or alternate_support > support):
            matrix, support, warnings, method = alternate, alternate_support, alternate_warnings, "sift"
    audit = {"success": matrix is not None and support >= support_floor, "print_support": support, "method": method,
             "homography": matrix.tolist() if matrix is not None else None, "warnings": list(warnings)}
    if not audit["success"]:
        if matrix is not None:
            audit["warnings"].append("insufficient_projected_print_support")
        return {"questions": [], "registration": audit, "warnings": ["registration_failed"]}
    height, width = template.shape[:2]
    sh, sw = submission.shape[:2]

    def projected(box):
        if not _valid_box(box, width, height):
            return None
        scaled = [v/(width if i % 2 == 0 else height) for i, v in enumerate(box)]
        result = map_box(scaled, matrix, template.shape, submission.shape)
        return result if _valid_box(result, sw, sh) else None

    questions = []
    for question in layout["questions"]:
        box, number = projected(question["bbox"]), projected(question.get("number_bbox"))
        prior = list(question.get("warnings", ()))
        options = []
        for item in question["options"]:
            whole, label = projected(item["bbox"]), projected(item["label_bbox"])
            if whole is None or label is None:
                prior.append("invalid_transformed_option_bbox")
                continue
            options.append({**item, "bbox": whole, "label_bbox": label})
        if box is None:
            audit["warnings"].append("invalid_transformed_question_bbox")
            continue
        if question.get("number_bbox") is not None and number is None:
            prior.append("invalid_transformed_number_bbox")
        questions.append({**question, "bbox": box, "number_bbox": number, "options": options,
                          "warnings": sorted(set(prior)), "complete": not prior and question.get("complete", False)})
    return {"questions": questions, "registration": audit, "warnings": []}
OCR_PROFILE = "paddle-v2-print-normalized-v1"
