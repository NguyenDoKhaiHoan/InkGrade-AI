"""Find numbered handwriting guides and marks below numbered pictures."""

from dataclasses import dataclass
from itertools import combinations
import re

import cv2
import numpy as np

from .mixed_worksheet import mark_shape


@dataclass(frozen=True)
class NumberLabel:
    box: tuple
    crop: np.ndarray
    number: int | None = None


def number_labels(image):
    scale = min(1., 1368/image.shape[1])
    view = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    blue, green, red = view.astype(np.int16).transpose(2, 0, 1)
    ink = np.uint8((blue-red > 22) & (blue-green > 8))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    gray = cv2.cvtColor(view, cv2.COLOR_BGR2GRAY)
    found = []
    width = gray.shape[1]
    for label, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if not (.07*width < x < .92*width and .010*width <= h <= .024*width
                and .21*h <= w <= .80*h and .23*w*h <= area <= .90*w*h):
            continue
        local = np.where(labels[y:y+h, x:x+w] == label, 20, 255).astype(np.uint8)
        pad = max(3, round(.28*h))
        padded = cv2.copyMakeBorder(local, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
        found.append(NumberLabel((int(x), int(y), int(x+w), int(y+h)), cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR)))
    return gray, scale, found if len(found) <= 75 else []


def read_numbers(labels, readings):
    return [NumberLabel(label.box, label.crop, int(match[1]))
            for label, text in zip(labels, readings, strict=True)
            if (match := re.fullmatch(r"\s*([1-9])\s*[.．)]?\s*", text))]


def _guide_grid(tile, unit, center):
    height, width = tile.shape
    inner = slice(round(1.55*unit), round(7.65*unit))
    best = None
    for slope in np.arange(-.065, .067, .013):
        matrix = np.float32([[1, 0, 0], [-slope, 1, slope*width/2]])
        flat = cv2.warpAffine(tile, matrix, (width, height), borderValue=255)
        ink = cv2.GaussianBlur(flat.astype(np.float32), (1, 21), 0)-flat > 5
        profile = ink[:, inner].mean(axis=1)
        peaks = []
        for peak in np.argsort(profile)[::-1]:
            if profile[peak] < .34:
                break
            if all(abs(peak-other) > .39*unit for other in peaks):
                peaks.append(peak)
        for grid in combinations(sorted(peaks), 4):
            step = np.diff(grid)
            if min(step) < .59*unit or max(step) > 1.27*unit or max(step)-min(step) > .24*unit:
                continue
            if abs(grid[2]-center) > .72*unit or grid[0] < 4 or grid[-1] >= height-4:
                continue
            score = float(np.mean(profile[list(grid)])-.18*np.std(step)/unit)
            if best is None or score > best[0]:
                best = (score, matrix, grid, flat, ink)
    return best


def _answer_crop(gray, label):
    _, y, right, bottom = label.box
    unit = bottom-y
    center = (bottom+y)/2
    x0, x1 = round(right+.25*unit), min(gray.shape[1], round(right+11*unit))
    y0, y1 = max(0, round(center-2.65*unit)), min(gray.shape[0], round(center+2.65*unit))
    if x1-x0 < 8*unit or y1-y0 < 4*unit:
        return None
    result = _guide_grid(gray[y0:y1, x0:x1], unit, center-y0)
    if result is None:
        return None
    _, matrix, grid, flat, ink = result
    overlap = np.array([ink[line-2:line+3].any(axis=0) for line in grid]).sum(axis=0) >= 3
    connected = cv2.morphologyEx(overlap[np.newaxis, :].astype(np.uint8), cv2.MORPH_CLOSE,
                                 np.ones((1, 9), np.uint8))[0] > 0
    edges = np.flatnonzero(np.diff(np.r_[False, connected, False]))
    spans = [(left, right) for left, right in zip(edges[::2], edges[1::2])
             if left < flat.shape[1]//2 < right and right-left >= 4.8*unit]
    if not spans:
        return None
    left, right = spans[0]
    thickness = max(1, round(.08*unit))
    for row in grid:
        start, stop = row-thickness-1, row+thickness+1
        top_edge, bottom_edge = flat[start].astype(float), flat[stop].astype(float)
        for level in range(start+1, stop):
            ratio = (level-start)/(stop-start)
            flat[level] = (1-ratio)*top_edge + ratio*bottom_edge
    top, bottom = grid[0]-round(.20*unit), grid[-1]+round(.25*unit)
    chip = flat[max(0, top):min(flat.shape[0], bottom), left:right]
    shade = cv2.morphologyEx(chip, cv2.MORPH_CLOSE, np.ones((11, 17), np.uint8))
    clear = cv2.divide(chip, np.maximum(shade, 1), scale=255)
    padded = cv2.copyMakeBorder(clear, 5, 5, 5, 5, cv2.BORDER_CONSTANT, value=255)
    corners = cv2.transform(np.float32([[[left, top], [right, top], [right, bottom], [left, bottom]]]),
                            cv2.invertAffineTransform(matrix))[0]
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    box = (float(x0+lo[0]), max(0., float(y0+lo[1])), float(x0+hi[0]), min(gray.shape[0], float(y0+hi[1])))
    return box, cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR), np.count_nonzero(clear < 155) >= .06*unit**2


def inline_groups(gray, labels):
    groups = [[]]
    for label in sorted(labels, key=lambda item: item.box[1]):
        answer = _answer_crop(gray, label)
        if answer is None:
            continue
        if groups[-1] and label.number != groups[-1][-1][0]+1:
            groups.append([])
        groups[-1].append((label.number, *answer))
    return [group for group in groups if len(group) >= 3]


def picture_numbers(labels, width):
    runs = []
    for lead in labels:
        band = sorted((label for label in labels if abs(label.box[1]-lead.box[1]) < .021*width),
                      key=lambda label: label.box[0])
        run = []
        for label in band:
            if run and (label.number != run[-1].number+1 or
                        not .085*width < label.box[0]-run[-1].box[0] < .31*width):
                if len(run) >= 3:
                    runs.append(run)
                run = []
            run.append(label)
        if len(run) >= 3:
            runs.append(run)
    return max(runs, key=len, default=[])


def picture_marks(gray, labels):
    """Read a horizontal row of marks only when the parentheses align across columns."""
    if not labels:
        return []
    unit = float(np.median([label.box[3]-label.box[1] for label in labels]))
    gaps = np.diff([label.box[0] for label in labels])
    top = round(max(label.box[3] for label in labels)+4.1*unit)
    bottom = min(gray.shape[0], round(max(label.box[3] for label in labels)+8.5*unit))
    if bottom <= top:
        return []
    candidates = []
    for index, label in enumerate(labels):
        left = label.box[0]
        right = labels[index+1].box[0] if index+1 < len(labels) else min(gray.shape[1], round(left+np.median(gaps)))
        tile = gray[top:bottom, left:right]
        ink = np.uint8((cv2.GaussianBlur(tile.astype(np.float32), (25, 25), 0)-tile > 16) & (tile < 178))
        _, components, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        parens = [(x,y,w,h) for x,y,w,h,area in stats[1:]
                  if .48*unit <= h <= 1.38*unit and .12*unit <= w <= .63*unit and area >= .06*unit**2]
        candidates.append([])
        for a, b in combinations(sorted(parens), 2):
            ax, ay, aw, ah = a
            bx, by, bw, bh = b
            if not 1.15*unit <= bx-ax <= 4.9*unit or abs((ay+ah/2)-(by+bh/2)) > .42*unit:
                continue
            y0, y1 = max(0, min(ay, by)-round(.50*unit)), min(tile.shape[0], max(ay+ah, by+bh)+round(.48*unit))
            x0, x1 = ax+aw, bx
            answer = mark_shape(components[y0:y1, x0:x1] > 0)
            if answer:
                candidates[-1].append((label.number, answer, (int(left+x0), int(top+y0), int(left+x1), int(top+y1)),
                                       (ay+by+(ah+bh)/2)/2))
    best = []
    for options in candidates:
        for _, _, _, center in options:
            aligned = [min((item for item in column if abs(item[3]-center) <= .85*unit),
                           key=lambda item: abs(item[3]-center), default=None) for column in candidates]
            found = [item for item in aligned if item is not None]
            if len(found) > len(best):
                best = found
    return [item[:3] for item in best] if len(best) >= 3 else []
