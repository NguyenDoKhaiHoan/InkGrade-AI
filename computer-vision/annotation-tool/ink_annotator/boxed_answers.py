"""Locate outlined short-answer cells and the printed prompts above them."""

from dataclasses import dataclass, replace
from statistics import median

import cv2
import numpy as np

from .mcq_layout import QUESTION, TextLine, merge_boxes


@dataclass(frozen=True)
class AnswerFrame:
    left: int
    right: int
    rules: tuple[int, ...]

    @property
    def box(self):
        return self.left, self.rules[0], self.right, self.rules[-1]


def answer_frames(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    source_h, source_w = gray.shape
    scale = min(1., 1280/source_w, 1840/source_h)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    height, width = gray.shape
    if min(width, height) < 120:
        return []
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (19, 19))
    dark = cv2.subtract(cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel), gray)
    mask = np.uint8(dark >= 13)
    length = round(.40*width) | 1
    horizontal = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, length), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(horizontal)
    rules = sorted((int(y+h//2), int(x), int(x+w-1)) for x, y, w, h, _ in stats[1:]
                   if w >= length and h <= max(4, .008*height))
    groups = []
    for row, left, right in rules:
        if groups:
            end, x0, x1 = groups[-1][-1]
            distance = row-end
            margin = max(3, round(.006*width))
            if (.008*height <= distance <= .068*height and abs(left-x0) <= margin and abs(right-x1) <= margin
                    and all(mask[end:row, max(0, x-2):x+3].any(axis=1).mean() >= .73 for x in (left, right))):
                groups[-1].append((row, left, right))
                continue
        groups.append([(row, left, right)])
    return [AnswerFrame(round(median(left for _, left, _ in group)/scale),
                        min(source_w, round((median(right for _, _, right in group)+1)/scale)),
                        tuple(round(row/scale) for row, _, _ in group))
            for group in groups if 2 <= len(group) <= 7]


def prompt_window(frame, previous_bottom, height, width):
    left, top, right, _ = frame.box
    return max(0, left-round(.045*width)), max(previous_bottom, top-round(.064*height)), right, top


def frame_prompt(frame, window, lines):
    x0, y0, x1, y1 = window
    candidates = [line for line in lines if y0 <= line.box[1] < line.box[3] <= y1
                  and x0 <= line.box[0] < x1 and line.text.strip()]
    numbered = []
    for line in candidates:
        if abs(line.box[0]-frame.left) > max(12, .045*(frame.right-frame.left)):
            continue
        match = QUESTION.match(line.text)
        if match:
            numbered.append((line, match))
    if len(numbered) != 1:
        return None
    anchor, match = numbered[0]
    text = anchor.text[match.end():].strip()
    if text:
        return int(match[1] or match[2]), replace(anchor, text=text)
    # A distinct question number is often an OCR box to the left of the prompt.
    parts = [line for line in candidates if line.box[0] >= anchor.box[2]-2
             and abs((line.box[1]+line.box[3])-(anchor.box[1]+anchor.box[3])) <= anchor.height]
    parts.sort(key=lambda line: line.box[0])
    if not parts or not any(char.isalpha() for line in parts for char in line.text):
        return None
    return int(match[1] or match[2]), TextLine(merge_boxes([anchor.box, *(line.box for line in parts)]),
                                            " ".join(line.text.strip() for line in parts))


def frame_crops(image, frame):
    """Crop the ink inside each cell, omitting the printed borders."""
    side = max(4, round(.008*(frame.right-frame.left)))
    left, right = frame.left+side, frame.right-side
    rows = []
    for start, end in zip(frame.rules, frame.rules[1:]):
        top, bottom = start+2, end-1
        strip = image[top:bottom, left:right]
        if min(strip.shape[:2]) < 6:
            continue
        gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
        local_paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        ink = np.uint8(cv2.subtract(local_paper, gray) >= 21)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
        _, _, widths, heights, areas = stats.T
        keep = (heights >= 3) & (areas >= max(5, .002*strip.shape[0]**2)) & (widths < .80*strip.shape[1])
        keep[0] = False
        ys, xs = np.nonzero(keep[labels])
        if xs.size < max(8, .28*strip.shape[0]):
            continue
        pad = max(3, round(.10*strip.shape[0]))
        x0, x1 = max(0, int(xs.min())-pad), min(strip.shape[1], int(xs.max())+pad+1)
        y0, y1 = max(0, int(ys.min())-pad), min(strip.shape[0], int(ys.max())+pad+1)
        pixels = cv2.copyMakeBorder(strip[y0:y1, x0:x1], 5, 5, 5, 5, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        rows.append(((left+x0, top+y0, left+x1, top+y1), pixels))
    return rows
