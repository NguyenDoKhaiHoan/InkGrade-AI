"""Recover marked true/false rows and handwritten lines on the same worksheet."""

from dataclasses import dataclass
import re
from statistics import median

import cv2
import numpy as np


TICKS = "✓√✔vV"
CROSSES = "xX×χ✗✘"
MARKED_ROW = re.compile(
    rf"^\s*[（(]?\s*([{TICKS}{CROSSES}])?\s*[)）]?\s*"
    r"([1-9]\d?)\s*[.．、)]\s*(\S.*)$"
)


@dataclass(frozen=True)
class Statement:
    number: int
    text: str
    box: tuple
    mark: str | None

    @property
    def middle(self):
        return (self.box[1] + self.box[3]) / 2


def statement_run(lines, width, *, require_mark=True):
    runs = [[]]
    for line in sorted(lines, key=lambda item: item.box[1]):
        match = MARKED_ROW.match(line.text or "")
        if not match or len(match[3].split()) < 3:
            continue
        row = Statement(int(match[2]), match[3], tuple(line.box), match[1] or None)
        run = runs[-1]
        if run and (
            row.number != run[-1].number+1 or abs(row.box[0]-run[0].box[0]) > .07*width
            or row.middle-run[-1].middle > .12*width
        ):
            runs.append([])
        runs[-1].append(row)
    candidates = [run for run in runs if len(run) >= 3 and (not require_mark or sum(bool(row.mark) for row in run) >= 2)]
    return max(candidates, key=len, default=[])


def statement_window(rows, width, height):
    spacing = median(b.middle-a.middle for a, b in zip(rows, rows[1:]))
    left = median(row.box[0] for row in rows)
    return (max(0, round(left-.70*spacing)),
            max(0, round(rows[0].middle-(min(rows[0].number+1, 3)+.40)*spacing)),
            min(width, round(max(row.box[2] for row in rows)+.36*width)),
            min(height, round(rows[-1].middle+.95*spacing)))


def _ink_strength(image, radius):
    blue, _, red = image.transpose(2, 0, 1)
    chroma = blue.astype(np.float32) - red
    color = chroma - cv2.GaussianBlur(chroma, (0, 0), radius)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    dark = cv2.GaussianBlur(gray, (0, 0), radius) - gray
    return color, dark


def _mark_profile(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) < 16 or np.ptp(ys) < 9 or np.ptp(xs) < 5:
        return None
    mask = mask[ys.min():ys.max()+1, xs.min():xs.max()+1]
    height, width = mask.shape
    separations = np.array([np.ptp(x) if (x := np.flatnonzero(row)).size else 0 for row in mask])
    if (np.count_nonzero(separations[:height//3] > .30*width) >= .10*height
            and np.count_nonzero(separations[-height//3:] > .30*width) >= .10*height):
        return "false"
    _, upper = np.nonzero(mask[:height//3])
    _, lower = np.nonzero(mask[-height//3:])
    if upper.size and lower.size and np.median(upper)-np.median(lower) >= .30*width:
        return "true"
    return None


def read_marks(image, rows, left):
    spacing = median(b.middle-a.middle for a, b in zip(rows, rows[1:]))
    answers = []
    for row in rows:
        x0, x1 = max(0, round(left+.12*spacing)), min(image.shape[1], round(left+1.12*spacing))
        y0 = max(0, round(row.middle-.46*spacing))
        y1 = min(image.shape[0], round(row.middle+.68*spacing))
        color, dark = _ink_strength(image[y0:y1, x0:x1], max(4, .16*spacing))
        ink = np.uint8((color > 4) & (dark > 10))
        _, labels, stats, centers = cv2.connectedComponentsWithStats(ink, connectivity=8)
        keep = stats[:, 4] >= max(5, .003*spacing**2)
        keep &= np.abs(centers[:, 1] + y0 - row.middle) <= .41*spacing
        keep &= (stats[:, 1] > 0) | (stats[:, 3] >= .30*spacing)
        keep[0] = False
        pixels = keep[labels]
        shaped = _mark_profile(pixels)
        glyph = ("true" if row.mark in TICKS else "false") if row.mark else None
        answer = None if shaped and glyph and shaped != glyph else glyph or shaped
        ys, xs = np.nonzero(pixels)
        box = (x0+int(xs.min()), y0+int(ys.min()), x0+int(xs.max())+1, y0+int(ys.max())+1) if xs.size else None
        answers.append((row, answer, box))
    return answers


def _horizontal_rules(gray):
    height, width = gray.shape
    edges = cv2.Canny(gray, 45, 120)
    edges[:, :round(.03*width)] = 0
    edges[:, round(.96*width):] = 0
    segments = cv2.HoughLinesP(edges, 1, np.pi/720, max(50, round(.22*width)),
                               minLineLength=.48*width, maxLineGap=.045*width)
    if segments is None:
        return []
    centers = sorted(
        y0+(width/2-x0)*(y1-y0)/(x1-x0)
        for x0, y0, x1, y1 in segments[:, 0]
        if abs(x1-x0) >= .48*width and abs(y1-y0) <= .04*abs(x1-x0)
    )
    distinct = []
    for y in centers:
        if 0 < y < height and (not distinct or y-distinct[-1] > .018*width):
            distinct.append(y)
    if len(distinct) < 4:
        return []
    gaps = np.diff(distinct)
    plausible = gaps[(gaps > .025*width) & (gaps < .13*width)]
    if not plausible.size:
        return []
    spacing = np.median(plausible)
    runs = [[distinct[0]]]
    for y, gap in zip(distinct[1:], gaps):
        if not .75*spacing <= gap <= 1.25*spacing:
            runs.append([])
        runs[-1].append(y)
    best = max(runs, key=len)
    return best if len(best) >= 4 else []


def writing_rows(image, last_statement, left, right):
    """Find blue handwriting above solid rules below a confirmed question block."""
    top = max(0, round(last_statement.box[3]))
    if image.shape[0]-top < .12*image.shape[0] or right-left < .40*image.shape[1]:
        return []
    source = image[top:, left:right]
    scale = min(1., 1350/source.shape[1])
    working = cv2.resize(source, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
    baselines = _horizontal_rules(gray)
    if not baselines:
        return []
    spacing = median(np.diff(baselines))
    color, dark = _ink_strength(working, max(5, .16*spacing))
    colored_ink = np.minimum(dark, 4*np.maximum(color-2, 0)) > 22
    rules = cv2.morphologyEx(np.uint8(dark > 18), cv2.MORPH_OPEN,
                            np.ones((1, max(15, round(.055*gray.shape[1]))), np.uint8))
    dark[rules != 0] = 0
    pen = np.uint8(255-np.clip(3.5*dark, 0, 255))
    rows = []
    for baseline in baselines:
        y0, y1 = max(0, round(baseline-.86*spacing)), min(pen.shape[0], round(baseline+.23*spacing))
        if np.count_nonzero(colored_ink[y0:y1]) < .06*spacing**2:
            continue
        strip = pen[y0:y1]
        ys, xs = np.nonzero(strip < 178)
        if xs.size < .06*spacing**2 or np.ptp(xs) < .65*spacing:
            continue
        x0, x1 = max(0, xs.min()-5), min(strip.shape[1], xs.max()+6)
        chip = strip[:, x0:x1]
        box = (left+x0/scale, top+y0/scale, min(right, left+x1/scale), min(image.shape[0], top+y1/scale))
        rows.append((box, cv2.cvtColor(chip, cv2.COLOR_GRAY2BGR)))
    return rows
