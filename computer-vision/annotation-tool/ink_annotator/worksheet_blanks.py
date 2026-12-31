"""Locate isolated handwritten answers on solid worksheet guides without a template."""

from dataclasses import dataclass

import cv2
import numpy as np

from .schema import iou


@dataclass(frozen=True)
class GuideAnswer:
    box: tuple[float, float, float, float]
    crop: np.ndarray
    short: bool


def _extend_guide(gray, line):
    x0, y0, x1, y1 = line
    height, width = gray.shape
    slope = (y1 - y0) / (x1 - x0)
    columns = np.arange(width)
    centers = np.rint(y0 + slope * (columns - x0)).astype(int)
    neighborhood = np.clip(centers[:, None] + np.arange(-3, 4), 0, height-1)
    track = gray[neighborhood, columns[:, None]].min(axis=1)
    background = gray[np.clip(centers - 8, 0, height-1), columns]
    ink = (track < 220) & (background.astype(np.int16) - track >= 10)
    expanded = cv2.morphologyEx(ink[np.newaxis, :].astype(np.uint8), cv2.MORPH_CLOSE,
                                np.ones((1, max(3, round(.008 * width))), np.uint8))[0] > 0
    middle = (x0 + x1) // 2
    if not expanded[middle]:
        return line
    clear = np.flatnonzero(~expanded)
    left = max(0, clear[clear < middle].max(initial=-1) + 1)
    right = min(width-1, clear[clear > middle].min(initial=width) - 1)
    if right-left > .68 * width:
        return line
    return min(x0, left), int(centers[min(x0, left)]), max(x1, right), int(centers[max(x1, right)])


def _guide_segments(gray):
    height, width = gray.shape
    segments = cv2.createLineSegmentDetector().detect(gray)[0]
    if segments is None:
        return []
    accepted = []
    for x0, y0, x1, y1 in np.rint(segments[:, 0]).astype(int):
        if x1 < x0:
            x0, y0, x1, y1 = x1, y1, x0, y0
        length = x1 - x0
        if (not .045 * width <= length <= .68 * width or abs(y1 - y0) > .065 * length
                or min(y0, y1) < .045 * height or max(y0, y1) > .94 * height):
            continue
        accepted.append((int(x0), int(y0), int(x1), int(y1)))
    guides = []
    for line in sorted(accepted, key=lambda item: item[2] - item[0], reverse=True):
        x0, y0, x1, y1 = line
        if any(min(x1, b) - max(x0, a) >= .60 * (x1 - x0)
               and abs((y0 + y1) - (top + bottom)) < .015 * width for a, top, b, bottom in guides):
            continue
        guides.append(line)
    return guides[:80]


def _ink_bounds(foreground, baseline, colored):
    height, width = foreground.shape
    _, _, stats, _ = cv2.connectedComponentsWithStats(foreground, 8)
    glyphs = [(x, y, w, h) for x, y, w, h, area in stats[1:]
              if .18 * baseline <= h <= 1.24 * baseline and 2 <= w <= min(.64 * width, 2.1 * h)
              and .075 * w * h <= area <= .75 * w * h and y + h >= .53 * baseline
              and y < .92 * baseline and y + h <= height]
    if not glyphs:
        return None
    if not colored and len(glyphs) >= 3:
        bottoms = np.array([y + h for _, y, _, h in glyphs])
        heights = np.array([h for _, _, _, h in glyphs])
        typical = np.median(heights)
        if (np.median(abs(bottoms - np.median(bottoms))) < .033 * typical
                and np.median(abs(heights - typical)) < .105 * typical):
            return None
    left, top = min(x for x, _, _, _ in glyphs), min(y for _, y, _, _ in glyphs)
    right = max(x + w for x, _, w, _ in glyphs)
    bottom = max(y + h for _, y, _, h in glyphs)
    if not .14 * width <= right - left or bottom < .68 * baseline or top < 2:
        return None
    if min(left, width - right) < .015 * width and max(left, width - right) < .09 * width:
        return None
    return left, top, right, bottom


def _extract(image, guide):
    height, width = image.shape[:2]
    x0, y0, x1, y1 = guide
    above, below = round(.039 * width), round(.011 * width)
    left, top = x0, min(y0, y1) - above - 2
    right, bottom = x1 + 1, max(y0, y1) + below + 2
    if top < 0 or bottom > height:
        return None
    slope = (y1 - y0) / (x1 - x0)
    matrix = np.float32([[1, 0, 0], [-slope, 1, above - (y0 - top)]])
    strip = cv2.warpAffine(image[top:bottom, left:right], matrix, (right - left, above + below),
                           borderMode=cv2.BORDER_REPLICATE)
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    shade = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((13, 19), np.uint8))
    ink = (shade.astype(np.int16) - gray >= 18) & (gray < 214)
    guide_band = gray[above-3:above+4]
    rail = ink[above-3:above+4]
    if rail.any(axis=0).mean() < .74:
        return None
    if (guide_band < 170).all(axis=0).mean() > .12:
        return None
    blue, green, red = strip.astype(np.int16).transpose(2, 0, 1)
    blue_pen = ink & (blue - red >= 13) & (blue - green >= 3)
    in_guide = abs(np.arange(gray.shape[0]) - above) <= max(2, round(.002 * width))
    colored = np.count_nonzero(blue_pen[~in_guide]) >= max(20, .0018 * ink.size)
    if colored:
        ink = blue_pen
    else:
        # Suppress the ruled line and nearby parallel rulings while preserving vertical strokes.
        horizontal = (ink.mean(axis=1) > .54) & (np.arange(gray.shape[0]) > .29 * above)
        rows = np.flatnonzero(horizontal | in_guide)
        for row in rows:
            a, b = max(0, row - 4), min(len(ink) - 1, row + 4)
            ink[row] &= ink[a] | ink[b]
    bounds = _ink_bounds(ink.astype(np.uint8), above, colored)
    if bounds is None:
        return None
    l, t, r, b = bounds
    pad = max(3, round(.09 * (b - t)))
    l, t, r, b = max(0, l-pad), max(0, t-pad), min(ink.shape[1], r+pad), min(ink.shape[0], b+pad)
    inverse = cv2.invertAffineTransform(matrix)
    corners = cv2.transform(np.float32([[[l, t], [l, b], [r, t], [r, b]]]), inverse)[0]
    low, high = corners.min(axis=0), corners.max(axis=0)
    box = (float(left + low[0]), float(top + low[1]), float(left + high[0]), float(top + high[1]))
    pixels = np.where(ink[t:b, l:r], 0, 255).astype(np.uint8)
    pixels = cv2.copyMakeBorder(pixels, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    return GuideAnswer(box, cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGR), x1 - x0 < .29 * width)


def worksheet_answers(image):
    width = image.shape[1]
    scale = min(1., 1400 / width)
    view = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
    gray = cv2.cvtColor(view, cv2.COLOR_BGR2GRAY)
    results = []
    for guide in _guide_segments(gray):
        refined = _extend_guide(gray, guide)
        answer = _extract(view, refined)
        if answer is None and refined != guide:
            answer = _extract(view, guide)
        if answer is None:
            continue
        box = tuple(value / scale for value in answer.box)
        if not any(iou(box, previous.box) > .27 for previous in results):
            results.append(GuideAnswer(box, answer.crop, answer.short))
    if len(results) < 2 or len(results) > 24:
        return []
    line_height = .014 * image.shape[1]
    return sorted(results, key=lambda item: (round(item.box[3] / line_height), item.box[0]))
