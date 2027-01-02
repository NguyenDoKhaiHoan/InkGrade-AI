"""Recognize printed MCQ structure from spatial OCR lines without an answer key."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from statistics import median
import unicodedata


LABELS = "ABCD"
QUESTION = re.compile(
    r"^\s*(?:(?:question|q|câu|cau)\s*([0-9]{1,3})(?:\s*[.):-])?|([0-9]{1,3})\s*[.)])(?=\s|$)",
    re.IGNORECASE,
)
OPTION = re.compile(r"(?<!\S)(?P<label>\([A-D]\)|[A-D]\s*[.)：:])(?=\s|[A-Za-z]|$)")
SINGLE = re.compile(r"^\s*(?P<label>\(?[A-D]\)?[.)：:]?)\s*$")
OCR_QUESTION = re.compile(r"^\s*(q[a-z]{7})\s*([0-9]{1,3})\s*[.):-](?=\s|$)", re.I)
OCR_OPTION = re.compile(r"^\s*(?P<label>[A-D])(?:\s+(?=\S)|(?=[A-Z][a-z]))")


def _question_match(text):
    match = QUESTION.match(text)
    if match:
        return int(match[1] or match[2]), match.end()
    match = OCR_QUESTION.match(text)
    if match and SequenceMatcher(None, "question", match[1].lower()).ratio() >= .75:
        return int(match[2]), match.end()
    return None


@dataclass(frozen=True)
class TextLine:
    box: tuple
    text: str
    characters: tuple = ()
    quadrilateral: tuple = ()

    @property
    def height(self):
        return self.box[3] - self.box[1]

    def center_at(self, x):
        if not self.quadrilateral:
            return (self.box[1]+self.box[3])/2
        _, top, _, bottom = self.horizontal_slice(x, x)
        return (top+bottom)/2

    def horizontal_slice(self, left, right):
        if not self.quadrilateral:
            return left, self.box[1], right, self.box[3]
        tl, tr, br, bl = self.quadrilateral

        def interpolate(start, end, x):
            fraction = min(1., max(0., (x-start[0])/max(1., end[0]-start[0])))
            return start[1]+fraction*(end[1]-start[1])

        top = min(interpolate(tl, tr, left), interpolate(tl, tr, right))
        bottom = max(interpolate(bl, br, left), interpolate(bl, br, right))
        return left, top, right, bottom

    def part(self, start, stop):
        keys = [self.characters[i] for i in range(start, stop)
                if self.characters and i < len(self.characters) and self.characters[i]]
        if keys:
            return merge_boxes(keys)
        # Geometry of a leading label comes from the line height. Interior labels
        # in an OCR span use text position and are explicitly marked estimated.
        x, y, x1, y1 = self.box
        ratio = (x1 - x) / max(1, len(self.text))
        if start <= 2 and stop - start <= 4:
            return x + ratio * start, y, min(x1, x + max(.65 * self.height, ratio) * stop), y1
        return x + start * ratio, y, min(x1, x + stop * ratio), y1


def merge_boxes(boxes):
    boxes = list(boxes)
    return tuple((min if axis < 2 else max)(box[axis] for box in boxes) for axis in range(4))


def _fold(value):
    return "".join(letter for letter in unicodedata.normalize("NFKD", value)
                   if not unicodedata.combining(letter)).strip().casefold()


def metadata(lines, width, height):
    codes, pages, declared = set(), set(), set()
    for line in lines:
        if line.box[1] > .22 * height and line.box[1] < .83 * height:
            continue
        text = _fold(line.text)
        if match := re.search(r"\b(?:ma\s*de(?:\s*thi)?|exam\s*(?:code|form)|test\s*code)\s*[:#-]?\s*([a-z0-9-]{2,12})(?=\s|$)", text):
            codes.add(match[1].upper())
        if match := re.search(r"\b(?:trang|page)\s*(?:[:#]\s*)?(\d{1,3})\b", text):
            pages.add(int(match[1]))
        if match := re.search(r"\b(?:so\s*cau(?:\s*hoi)?|questions|items)\s*[:=]\s*(\d{1,4})\b", text):
            declared.add(int(match[1]))
    return {"exam_code": next(iter(codes)) if len(codes) == 1 else None,
            "printed_page_number": next(iter(pages)) if len(pages) == 1 else None,
            "declared_question_count": next(iter(declared)) if len(declared) == 1 else None,
            "metadata_warnings": ["conflicting_" + kind for kind, values in
                                  (("exam_code", codes), ("page_number", pages), ("question_count", declared))
                                  if len(values) > 1]}


def _column_boundaries(anchors, width, height):
    """Use simultaneous, widely separated question starts to identify a gutter."""
    split_candidates = []
    for index, first in enumerate(anchors):
        for second in anchors[index + 1:]:
            left, right = sorted((first.box[0], second.box[0]))
            if abs(first.box[1] - second.box[1]) < 2.3 * height and right - left > .30 * width:
                split_candidates.append(right - .07 * width)
    return [median(split_candidates)] if split_candidates else []


def _col(x, boundaries):
    return sum(x >= border for border in boundaries)


def _column_fragment(line, start, stop, bounds, column):
    box = line.part(start, stop)
    lo = bounds[column - 1] if column else 0.
    hi = bounds[column] if column < len(bounds) else float("inf")
    return (max(lo, box[0]), box[1], min(hi, box[2]), box[3])


def build_layout(lines, width, height):
    """Link options by visual order and column, keeping incomplete groups reviewable."""
    lines = [line for line in lines if line.text.strip() and line.height > 1]
    meta = metadata(lines, width, height)
    if not lines:
        return {"questions": [], "strong_layout": False, **meta}
    typical = median(line.height for line in lines)
    anchors = [(line, match) for line in lines if (match := _question_match(line.text))]
    bounds = _column_boundaries([line for line, _ in anchors], width, typical)
    partitions = {}
    for line, match in anchors:
        partitions.setdefault(_col(line.box[0], bounds), []).append((line, match))
    for rows in partitions.values():
        rows.sort(key=lambda item: (item[0].box[1], item[0].box[0]))
    anchor_ids = {id(line) for line, _ in anchors}
    spans, tentative = {}, {}
    for line in lines:
        option_matches = list(OPTION.finditer(line.text))
        loose = False
        if not option_matches and (single := SINGLE.fullmatch(line.text)):
            option_matches = [single]
        elif not option_matches and (candidate := OCR_OPTION.match(line.text)):
            option_matches = [candidate]
            loose = True
        for index, match in enumerate(option_matches):
            token = match.group("label")
            label = next(letter for letter in token if letter in LABELS)
            lo, hi = match.span("label")
            end = option_matches[index + 1].start() if index + 1 < len(option_matches) else len(line.text)
            label_box = line.part(lo, hi)
            if label_box[2] <= label_box[0]:
                continue
            col = _col(label_box[0], bounds)
            rows = partitions.get(col, [])
            eligible = [row for row, _ in rows if row is line or row.box[1] <= label_box[1] + .14 * typical]
            if not eligible:
                continue
            parent = eligible[-1]
            span = _column_fragment(line, lo, end, bounds, col)
            if span[2] <= span[0]:
                continue
            item = {"label": label, "text": line.text[hi:end].strip(), "label_bbox": list(label_box),
                    "bbox": list(span), "label_geometry": "glyph" if line.characters else
                    "line_start" if lo <= 2 else "estimated_inline"}
            if loose:
                item["label_geometry"] = "ocr_missing_punctuation"
            (tentative if loose or not item["text"] else spans).setdefault(id(parent), []).append(item)
    for key, extra in tentative.items():
        known = spans.get(key, [])
        for item in extra:
            left, top = item["label_bbox"][:2]
            matching = [option for option in known if abs(option["label_bbox"][1] - top) < .65 * typical]
            if item["label"] in {option["label"] for option in known} or len(matching) < 2:
                continue
            if all((left - option["label_bbox"][0]) * (ord(item["label"]) - ord(option["label"])) > 0
                   for option in matching):
                known.append(item)
    questions = []
    for col, rows in sorted(partitions.items()):
        for index, (line, (qnum, prefix_end)) in enumerate(rows):
            options = sorted(spans.get(id(line), []), key=lambda item: (item["label"], item["bbox"][1]))
            end_y = min((item["bbox"][1] for item in options),
                        default=rows[index + 1][0].box[1] if index + 1 < len(rows) else height)
            stop = min((m.start() for m in OPTION.finditer(line.text)), default=len(line.text))
            body = line.text[prefix_end:stop].strip()
            fragments = sorted((row for row in lines if id(row) != id(line) and
                                _col(row.box[0], bounds) == col and
                                line.box[1] + .65 * typical < row.box[1] < end_y - .2 * typical
                                and id(row) not in anchor_ids),
                               key=lambda item: item.box[1])
            if options:
                body = " ".join([body, *(row.text.strip() for row in fragments)]).strip()
            question_boxes = [_column_fragment(line, 0, max(prefix_end, stop), bounds, col)]
            question_boxes.extend(fragment.box for fragment in fragments if options)
            keys = {item["label"] for item in options}
            warnings = []
            if keys != set(LABELS):
                warnings.append("incomplete_option_layout")
            if len(keys) != len(options):
                warnings.append("duplicate_option_label")
            if not body:
                warnings.append("question_text_unavailable")
            questions.append({"question_number": qnum, "question_text": body or None,
                              "number_bbox": list(line.part(0, prefix_end)),
                              "bbox": list(merge_boxes(question_boxes)), "options": options,
                              "layout_warnings": warnings})
    numbered = {question["question_number"] for question in questions}
    if len(numbered) < len(questions):
        for question in questions:
            if sum(item["question_number"] == question["question_number"] for item in questions) > 1:
                question["layout_warnings"].append("duplicate_question_number")
    recognizable = [q for q in questions if q["question_text"] and
                    len({o["label"] for o in q["options"] if o["text"]}) >= 3 and
                    "duplicate_question_number" not in q["layout_warnings"]]
    strong = len(recognizable) >= 2 and any(not q["layout_warnings"] for q in recognizable)
    return {"questions": questions, "strong_layout": strong, **meta}
