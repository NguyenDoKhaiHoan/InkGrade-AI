"""Locate outlined short-answer cells and the printed prompts above them."""

from dataclasses import dataclass
import re
from statistics import median

import cv2
import numpy as np

from .mcq_layout import QUESTION, TextLine, merge_boxes


JOINED_NUMBER = re.compile(r"^\s*([1-9][0-9]{0,2})\s*([.):]?)\s*(?=[^\W\d_])")
ISOLATED_NUMBER = re.compile(r"\s*([1-9][0-9]{0,2})\s*[.):]?\s*")


@dataclass(frozen=True)
class AnswerFrame:
    left: int
    right: int
    rules: tuple[int, ...]
    rule_margin: int = 0

    @property
    def box(self):
        return self.left, self.rules[0], self.right, self.rules[-1]


def _ruling_evidence(image, tolerate_slant):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    source_h, source_w = gray.shape
    scale = min(1., 1280/source_w, 1840/source_h)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    height, width = gray.shape
    if min(width, height) < 120:
        return None
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (19, 19))
    dark = cv2.subtract(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel), gray)
    mask = np.uint8(dark >= 13)
    length = round(.40*width) | 1
    widening = (max(5, round(.005*height)) | 1) if tolerate_slant else 1
    widened = cv2.dilate(mask, np.ones((widening, 1), np.uint8)) if tolerate_slant else mask
    horizontal = cv2.morphologyEx(widened, cv2.MORPH_OPEN, np.ones((1, length), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(horizontal)
    rules = sorted((int(y+h//2), int(x), int(x+w-1)) for x, y, w, h, _ in stats[1:]
                   if w >= length and h <= max(4, .008*height)+widening-1)
    return mask, scale, rules, widening


def answer_frames(image, *, tolerate_slant=False):
    evidence = _ruling_evidence(image, tolerate_slant)
    if evidence is None:
        return []
    mask, scale, rules, widening = evidence
    height, width = mask.shape
    groups = []
    side_band = max(3, round(.006*width)) if tolerate_slant else 2
    for row, left, right in rules:
        if groups:
            end, x0, x1 = groups[-1][-1]
            distance = row-end
            margin = max(3, round(.006*width))
            if (.008*height <= distance <= .068*height and abs(left-x0) <= margin and abs(right-x1) <= margin
                    and all(mask[end:row, max(0, x-side_band):x+side_band+1].any(axis=1).mean() >= .73
                            for x in (left, right))):
                groups[-1].append((row, left, right))
                continue
        groups.append([(row, left, right)])
    return [AnswerFrame(round(median(left for _, left, _ in group)/scale),
                        min(image.shape[1], round((median(right for _, _, right in group)+1)/scale)),
                        tuple(round(row/scale) for row, _, _ in group), round((widening//2)/scale))
            for group in groups if 2 <= len(group) <= 41]


def notebook_rows(image, lines):
    """Recover line crops where the text detector sees writing on solid notebook rules."""
    text_lines = [line for line in lines if line.get("text")]
    if len(text_lines) < 6 or sum(bool(QUESTION.match(line["text"])) for line in text_lines) > 1:
        return []
    evidence = _ruling_evidence(image, True)
    if evidence is None:
        return []
    mask, scale, rules, _ = evidence
    height, width = mask.shape
    runs = []
    for rule in rules:
        if runs:
            row, left, right = runs[-1][-1]
            gap = rule[0]-row
            if (.010*height <= gap <= .045*height and abs(rule[1]-left) < .04*width
                    and abs(rule[2]-right) < .04*width):
                runs[-1].append(rule)
                continue
        runs.append([rule])
    for run in sorted(runs, key=len, reverse=True):
        if not 10 <= len(run) <= 41:
            continue
        spacing = median(b[0]-a[0] for a, b in zip(run, run[1:]))
        consistent = sum(.78*spacing <= b[0]-a[0] <= 1.22*spacing for a, b in zip(run, run[1:]))
        if consistent < .85*(len(run)-1):
            continue
        y0, y1 = run[0][0]/scale, run[-1][0]/scale
        x0, x1 = median(item[1] for item in run)/scale, median(item[2] for item in run)/scale
        w = image.shape[1]
        boxes = [line["bbox_xyxy"] for line in text_lines]
        aligned = [box for box in boxes if y0-1.25*spacing/scale <= (box[1]+box[3])/2 <= y1
                   and x0 <= box[0] < box[2] <= x1+.03*w and box[3]-box[1] >= .30*spacing/scale]
        wide = [box for box in aligned if box[2]-box[0] >= .23*w]
        if len(wide) < 6:
            continue
        indent = median(box[0] for box in wide)
        short = [box for box in aligned if .035*w <= box[2]-box[0] < .23*w and abs(box[0]-indent) <= .025*w]
        rows = []
        for left, top, right, bottom in sorted([*wide, *short], key=lambda box: (box[1]+box[3])/2):
            pad = max(3, round(.12*(bottom-top)))
            x_start, x_end = max(0, round(left)-pad), min(w, round(right)+pad)
            y_start, y_end = max(0, round(top)-pad), min(image.shape[0], round(bottom)+pad)
            rows.append(((x_start, y_start, x_end, y_end), image[y_start:y_end, x_start:x_end]))
        return rows
    return []


def prompt_window(frame, previous_bottom, height, width):
    left, top, right, _ = frame.box
    depth = .085 if len(frame.rules) > 7 else .064
    return max(0, left-round(.045*width)), max(previous_bottom, top-round(depth*height)), right, top


def frame_prompt(frame, window, lines):
    x0, y0, x1, y1 = window
    candidates = [line for line in lines if y0 <= (line.box[1]+line.box[3])/2 < y1
                  and x0 <= line.box[0] < x1 and line.text.strip()]
    numbered = []
    for line in candidates:
        if abs(line.box[0]-frame.left) > max(12, .045*(frame.right-frame.left)):
            continue
        match = QUESTION.match(line.text) or JOINED_NUMBER.match(line.text)
        if match:
            numbered.append((line, match))
    if len(numbered) != 1:
        return None
    anchor, match = numbered[0]
    text = anchor.text[match.end():].strip()
    # The number or a phrase can be a separate OCR box on the same printed row.
    parts = [line for line in candidates if line.box[0] >= anchor.box[2]-2
             and abs((line.box[1]+line.box[3])-(anchor.box[1]+anchor.box[3])) <= anchor.height]
    parts.sort(key=lambda line: line.box[0])
    pieces = [text, *(line.text.strip() for line in parts)]
    if not any(char.isalnum() for piece in pieces for char in piece):
        return None
    boxes = [anchor.box, *(line.box for line in parts)]
    bottom = max(box[3] for box in boxes)
    center = max((box[1]+box[3])/2 for box in boxes)
    # Wrapped lines keep the same indentation and interline gap as the question.
    for line in sorted(candidates, key=lambda row: row.box[1]):
        next_center = (line.box[1]+line.box[3])/2
        if (line.box[1] <= bottom+.85*max(anchor.height, line.height)
                and next_center-center >= .33*min(anchor.height, line.height) and not QUESTION.match(line.text)
                and anchor.box[0]-3 <= line.box[0] <= anchor.box[0]+.16*(frame.right-frame.left)):
            pieces.append(line.text.strip())
            boxes.append(line.box)
            bottom = line.box[3]
            center = next_center
    return int(match[1] or match[2]), TextLine(merge_boxes(boxes), " ".join(filter(None, pieces)))


def prompt_without_number(frame, window, lines):
    x0, y0, x1, y1 = window
    candidates = [line for line in lines if y0 <= (line.box[1]+line.box[3])/2 < y1
                  and x0 <= line.box[0] <= frame.left+.065*(x1-x0) and len(line.text.split()) >= 3
                  and line.box[2]-line.box[0] >= .19*(x1-x0)]
    return max(candidates, key=lambda line: line.box[3], default=None)


def number_crop(image, frame, prompt):
    height, width = image.shape[:2]
    left = max(0, frame.left-round(.012*width))
    right = min(width, frame.left+round(.033*width))
    top = max(0, round(prompt.box[1])-3)
    bottom = min(height, round(prompt.box[3])+3)
    return image[top:bottom, left:right]


def frame_crops(image, frame):
    """Crop the ink inside each cell, omitting the printed borders."""
    side = max(4, round(.008*(frame.right-frame.left)))
    left, right = frame.left+side, frame.right-side
    rows = []
    touches_rule = False
    for start, end in zip(frame.rules, frame.rules[1:]):
        top, bottom = start+2+frame.rule_margin, end-1-frame.rule_margin
        strip = image[top:bottom, left:right]
        if min(strip.shape[:2]) < 6:
            touches_rule = False
            continue
        gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
        local_paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        ink = np.uint8(cv2.subtract(local_paper, gray) >= 21)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
        _, _, widths, heights, areas = stats.T
        keep = (heights >= 3) & (areas >= max(5, .002*strip.shape[0]**2)) & (widths < .80*strip.shape[1])
        keep &= (widths <= 15*heights) | (heights >= .24*strip.shape[0])
        keep[0] = False
        ys, xs = np.nonzero(keep[labels])
        edge_fragment = touches_rule and ys.size and ys.max() < .27*strip.shape[0]
        touches_rule = bool(ys.size and ys.max() >= .92*strip.shape[0])
        if xs.size < max(8, .28*strip.shape[0]) or edge_fragment:
            continue
        pad = max(3, round(.10*strip.shape[0]))
        x0, x1 = max(0, int(xs.min())-pad), min(strip.shape[1], int(xs.max())+pad+1)
        y0, y1 = max(0, int(ys.min())-pad), min(strip.shape[0], int(ys.max())+pad+1)
        pixels = cv2.copyMakeBorder(strip[y0:y1, x0:x1], 5, 5, 5, 5, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        rows.append(((left+x0, top+y0, left+x1, top+y1), pixels))
    return rows
