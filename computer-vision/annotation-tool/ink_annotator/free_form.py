"""Conservative geometry and document evidence for pages without registration."""
from dataclasses import dataclass, replace
from math import floor
from statistics import median

import cv2
import numpy as np

from .ocr_pipeline import Line, clip_box, coverage, reading_order
from .recognition import crop
from .schema import iou

DOCUMENT_TYPES = ("template_based_exam", "free_form_handwritten_answer_sheet",
                  "mixed_printed_handwritten_document", "printed_document", "unknown_document")
FREE_FORM = DOCUMENT_TYPES[1]
MIXED = DOCUMENT_TYPES[2]
PRINTED = DOCUMENT_TYPES[3]
UNKNOWN = DOCUMENT_TYPES[4]


@dataclass
class Ink:
    tight: tuple | None
    bands: list
    blue: bool
    regular: bool


def inspect_ink(image, box):
    sample = crop(image, box)
    h, w = sample.shape[:2]
    if min(h, w) < 4:
        return Ink(None, [], False, False)
    ratio = min(1., 960 / w, 240 / h)
    if ratio < 1:
        sample = cv2.resize(sample, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
    if int(np.percentile(gray, 99)) - int(gray.min()) < 13:
        return Ink(None, [], False, False)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    b, g, r = sample.astype(np.int16).transpose(2, 0, 1)
    pen = (b-r >= 16) & (b-g >= 3) & (gray < 237)
    # Use color to exclude pale bleed-through only when the region has visible pen strokes.
    if pen.sum() >= max(18, .002 * pen.size) and pen.sum() >= .25 * mask.astype(bool).sum():
        mask = (pen * 255).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    selected = []
    height, width = mask.shape
    for component, (x, y, cw, ch, area) in enumerate(stats[1:], 1):
        if (area >= max(3, int(height * width * .000015))
                and not (cw > .55 * width and ch < max(4, .09 * height))
                and not (ch > .70 * height and ch > 7 * cw and cw < max(5, .014 * width))):
            selected.append(component)
    if not selected or n < 2:
        return Ink(None, [], False, False)
    keep = np.zeros(n, np.uint8)
    keep[selected] = 1
    mask = keep[labels].astype(bool)
    yy, xx = np.where(mask)
    if mask.mean() > .55 or len(yy) < 12:
        return Ink(None, [], False, False)
    x0, y0 = np.floor(box[:2])
    sx, sy = w / width, h / height
    tight = (x0 + xx.min() * sx, y0 + yy.min() * sy,
             x0 + (xx.max() + 1) * sx, y0 + (yy.max() + 1) * sy)
    blue = float(((b[mask] - r[mask] >= 16) & (b[mask] - g[mask] >= 3)).mean()) >= .16
    components = np.asarray([stats[i] for i in selected if stats[i, 3] >= max(4, height * .18)
                             and stats[i, 2] < .45 * width])
    regular = False
    if len(components) >= 5 and not blue:
        bottoms = components[:, 1] + components[:, 3]
        heights = components[:, 3]
        typical = np.median(heights)
        regular = bool(np.mean(abs(bottoms - np.median(bottoms)) <= max(2, .14 * typical)) >= .78
                       and np.mean(abs(heights - typical) <= max(2, .17 * typical)) >= .65)
    # Gaps must be wide enough to separate lines instead of descenders from x-height.
    occupied = mask.sum(axis=1) >= max(2, .009 * width)
    edges = np.flatnonzero(np.diff(np.r_[False, occupied, False]))
    ranges = [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)]
    merged = []
    for a, b in ranges:
        if merged and a - merged[-1][1] < max(3, .09 * height):
            merged[-1] = merged[-1][0], b
        else:
            merged.append((a, b))
    bands = [(y0 + a * sy, y0 + b * sy) for a, b in merged
             if b - a >= max(4, .14 * height) and mask[a:b].sum() >= .13 * len(yy)]
    return Ink(tuple(float(value) for value in tight), bands, bool(blue), regular)


def padded_box(box, shape, fraction=.14):
    x0, y0, x1, y1 = box
    pad = max(2., fraction * (y1 - y0))
    return clip_box((x0-pad, y0-pad, x1+pad, y1+pad), shape)


def prepare_crop(image, box, variant="padded"):
    """Keep the model processor unchanged. Pad from source pixels without stretching."""
    if variant == "raw":
        return crop(image, box)
    region = crop(image, padded_box(box, image.shape, .12) or box)
    if variant == "balanced":
        lab = cv2.cvtColor(region, cv2.COLOR_BGR2LAB)
        lab[:, :, 0] = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 4)).apply(lab[:, :, 0])
        region = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return region


def number_prefix_crop(image, box, *, geometry=False):
    """Isolate the leading token only when foreground geometry shows a following gap."""
    x0, y0, x1, y1 = box
    height = y1-y0
    if x1-x0 < 1.6 * height:
        return None
    region = crop(image, (x0, y0, min(x1, x0 + 2.2 * height), y1))
    if min(region.shape[:2]) < 8:
        return None
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    b, g, r = region.astype(np.int16).transpose(2, 0, 1)
    mask = (b-r >= 16) & (b-g >= 3) & (gray < 237)
    if mask.sum() < .003 * mask.size:
        _, raw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        mask = raw > 0
    mask_height = mask.shape[0]
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    for label, (x, _, width, component_height, _) in enumerate(stats[1:], 1):
        if x < .2 * mask.shape[1] and component_height > .60 * mask_height and component_height > 7 * width:
            mask[labels == label] = False
    # Nearby answer lines can bleed into a tall detector crop. Isolate the main occupied band first.
    occupied = mask.sum(axis=1) >= max(2, .018 * mask.shape[1])
    edges = np.flatnonzero(np.diff(np.r_[False, occupied, False]))
    segments = []
    for top, bottom in zip(edges[::2], edges[1::2], strict=True):
        if segments and top - segments[-1][1] < max(4, .085 * mask_height):
            segments[-1] = segments[-1][0], bottom
        else:
            segments.append((top, bottom))
    segments = [(top, bottom) for top, bottom in segments if bottom-top >= .15 * mask_height]
    if not segments:
        return None
    center = (mask_height - 1) / 2
    top, bottom = max(segments, key=lambda band: mask[band[0]:band[1]].sum() /
                      (1 + 3 * abs((band[0]+band[1])/2-center)/mask_height))
    ink_height = bottom-top
    padding = max(4, round(.14 * ink_height))
    top, bottom = max(0, top-padding), min(mask_height, bottom+padding)
    mask, region = mask[top:bottom], region[top:bottom]
    profile = mask.sum(axis=0) >= max(2, .035 * ink_height)
    hits = np.flatnonzero(profile)
    if len(hits) < 7:
        return None
    start = hits[0]
    gaps = [(a, b) for a, b in zip(hits[:-1], hits[1:], strict=True)
            if .30 * ink_height <= a-start <= 1.85 * ink_height and b-a >= max(5, .13 * ink_height)]
    if not gaps:
        return None
    edge = (gaps[0][0] + gaps[0][1]) / 2
    left = max(0, start - padding)
    patch = region[:, left:round(edge)]
    if not geometry:
        return patch
    return patch, (floor(x0)+left, floor(y0)+top, floor(x0)+round(edge), floor(y0)+bottom)


def _spans(size, n):
    step = size / n
    return [(max(0, round(i * step - .17 * step)), min(size, round((i+1.17) * step))) for i in range(n)]


def tiled_yolo(image, detector):
    """Recover small handwriting with the same checkpoint and bounded overlapping tiles."""
    h, w = image.shape[:2]
    rows, cols = (3, 2) if h > 2600 else (2, 2)
    lines = []
    for top, bottom in _spans(h, rows):
        for left, right in _spans(w, cols):
            for result in detector(image[top:bottom, left:right]):
                if result.confidence is None or result.confidence < .38:
                    continue
                x0, y0, x1, y1 = result.xyxy
                box = clip_box((x0+left, y0+top, x1+left, y1+top), image.shape)
                if box and min(box[2]-box[0], box[3]-box[1]) >= 3:
                    warnings = ["yolo_tiled_evidence"]
                    if ((top and y0 <= 3) or (bottom < h and y1 >= bottom-top-3)
                            or (left and x0 <= 3) or (right < w and x1 >= right-left-3)):
                        warnings.append("tile_edge_candidate")
                    lines.append(Line(box, "yolo", result.confidence, warnings=warnings))
    return lines


def same_line(a, b):
    height = min(a[3]-a[1], b[3]-b[1])
    vertical = min(a[3], b[3]) - max(a[1], b[1])
    horizontal = min(a[2], b[2]) - max(a[0], b[0])
    center_distance = abs((a[1]+a[3]-b[1]-b[3]) / 2)
    return (vertical >= .56 * height and center_distance <= .45 * height
            and horizontal >= .38 * min(a[2]-a[0], b[2]-b[0]))


def _filter(image, lines, typical_height, discarded=None):
    tight = []
    for line in lines:
        profile = inspect_ink(image, line.box)
        if profile.tight is None:
            if discarded is not None:
                discarded.append((line, "no_coherent_foreground"))
            continue
        bands = profile.bands
        if len(bands) >= 2 and line.height >= 1.34 * typical_height:
            for top, bottom in bands:
                candidate = (line.box[0], top, line.box[2], bottom)
                evidence = inspect_ink(image, candidate)
                piece = padded_box(evidence.tight, image.shape) if evidence.tight else None
                if piece:
                    tight.append(replace(line, box=piece, warnings=[*line.warnings, "split_at_ink_gap"]))
            if discarded is not None:
                discarded.append((line, "replaced_by_split_ink_bands"))
            continue
        piece = padded_box(profile.tight, image.shape)
        if piece:
            warnings = [*line.warnings]
            if len(bands) >= 2 and max(b for _, b in bands) - min(a for a, _ in bands) > 1.65 * typical_height:
                warnings.append("possible_multiple_lines")
            tight.append(replace(line, box=piece, warnings=warnings))
    return tight


def _suppress(lines, discarded=None):
    kept = []
    # A tile can clip a line. Prefer an uncut proposal when both describe the same ink.
    for line in sorted(lines, key=lambda item: ("tile_edge_candidate" in item.warnings,
                       -(item.detection_confidence or 0), -(item.box[2]-item.box[0]))):
        if not any(same_line(line.box, old.box) and (
                iou(line.box, old.box) >= .42 or max(coverage(line.box, old.box),
                                                       coverage(old.box, line.box)) >= .78) for old in kept):
            kept.append(line)
        elif discarded is not None:
            discarded.append((line, "duplicate_overlapping_line"))
    return kept


def _contexts(mode, hand, printed, total, colored):
    if mode != "auto":
        return mode
    if colored == 0 and printed >= 3 and printed >= .45 * total and hand <= max(1, .17 * total):
        return PRINTED
    if hand >= 2 and printed >= 2 and min(hand, printed) >= .16 * total:
        return MIXED
    if hand >= 2 and hand >= .37 * total:
        return FREE_FORM
    if printed >= 3 and hand == 0 and printed >= .55 * total:
        return PRINTED
    return UNKNOWN


def fuse_lines(image, yolo, paddle, mode, *, trace=None):
    pool = paddle or yolo
    typical = median(item.height for item in pool) if pool else 16.
    discarded = [] if trace is not None else None
    hand = _suppress(_filter(image, yolo, typical, discarded), discarded)
    text = _suppress(_filter(image, paddle, typical, discarded), discarded)
    if trace is not None:
        trace["filtered"] = hand + text
        trace["discarded"] = discarded
    candidates = []
    used = set()
    for line in text:
        overlaps = [(index, other) for index, other in enumerate(hand) if same_line(line.box, other.box)]
        if overlaps:
            used.update(index for index, _ in overlaps)
            # Paddle often spans the full line while YOLO on a tile sees only a fragment.
            best = max((other for _, other in overlaps), key=lambda other: other.detection_confidence or 0)
            evidence = ["yolo_paddle_same_line", *best.warnings]
            wider = best.box if (best.box[2]-best.box[0]) > 1.15 * (line.box[2]-line.box[0]) and (
                "tile_edge_candidate" not in best.warnings) else line.box
            line = replace(line, box=wider, source="yolo", detection_confidence=best.detection_confidence,
                           warnings=[*line.warnings, *evidence])
        candidates.append(line)
    candidates.extend(item for index, item in enumerate(hand) if index not in used)
    fused = _suppress(candidates, discarded)
    profiles = [(line, inspect_ink(image, line.box)) for line in fused]
    strong = [(line, ink) for line, ink in profiles if line.source == "yolo" and (ink.blue or not ink.regular)]
    color = sum(ink.blue for _, ink in profiles)
    print_pool = sum(ink.regular for _, ink in profiles)
    document = _contexts(mode, max(len(strong), color), print_pool, len(fused), color)
    for line, ink in profiles:
        marker = "possible_multiple_lines" in line.warnings
        if marker:
            continue
        if document == PRINTED and not ink.blue:
            if ink.regular:
                line.text_type = "printed_text"
                line.warnings.append("regular_glyph_geometry_review")
        elif line.source == "yolo" and (ink.blue or not ink.regular or document == FREE_FORM):
            line.text_type = "handwritten_text"
            line.warnings.append("local_yolo_handwriting_evidence")
        elif ink.blue and document in (FREE_FORM, MIXED) and len(strong) >= 2:
            line.text_type = "handwritten_text"
            line.warnings.append("colored_line_supported_by_page_handwriting")
        elif ink.regular and document == MIXED and line.source != "yolo":
            line.text_type = "printed_text"
            line.warnings.append("regular_glyph_geometry_review")
    return document, reading_order(fused)
