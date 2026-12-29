"""Recover handwritten rows on a sheet with a single printed writing prompt."""
import re

import cv2
import numpy as np


PROMPT = re.compile(
    r"^\s*(?:writing task\s*[:.\-]?\s*)?(?:write|compose|draft)\s+(?:(?:a|an|one)\s+)?"
    r"(?:(?:short|brief|descriptive|argumentative|opinion|formal|informal)\s+)*"
    r"(?:paragraph|essay|letter|email|report|article|composition)\b", re.IGNORECASE,
)


def is_writing_instruction(text):
    return bool(PROMPT.match(text or ""))


def writing_prompt(lines, height, width):
    upper = [line for line in lines if line.box[3] < .48 * height]
    matches = [line for line in upper if is_writing_instruction(line.text)]
    if matches:
        return matches[0] if len(matches) == 1 else None
    headings = [line for line in upper
                if re.sub(r"[^a-z]", "", line.text.lower()) in {"writingtask", "paragraphwriting"}]
    if len(headings) != 1:
        return None
    x, y, _, bottom = headings[0].box
    nearby = [line for line in upper if line.box[1] > y and 0 < line.box[3]-bottom < .11 * height
              and abs(line.box[0]-x) < .15 * width and line.box[2]-line.box[0] > .24 * width]
    return min(nearby, key=lambda line: line.box[1], default=None)


def _dots_and_angle(gray):
    _, width = gray.shape
    mask = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 13)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    _, _, w, h, area = stats.T
    dot = (w >= 2) & (h >= 2) & (w <= max(4, .011 * width)) & (h <= max(4, .009 * width))
    dot &= (area >= 3) & (area <= max(12, (.0065 * width)**2)) & (abs(w-h) <= max(3, .004 * width))
    dot[0] = False
    dots = dot[labels].astype(np.uint8) * 255
    joined = cv2.morphologyEx(dots, cv2.MORPH_CLOSE, np.ones((3, max(9, round(.018 * width))), np.uint8))
    segments = cv2.HoughLinesP(joined, 1, np.pi/720, threshold=max(24, round(.12 * width)),
                               minLineLength=.38 * width, maxLineGap=.045 * width)
    if segments is None:
        return dots, None
    slopes = [(y1-y0)/(x1-x0) for x0, y0, x1, y1 in segments[:, 0]
              if abs(x1-x0) >= .38 * width and abs(y1-y0) <= .12 * abs(x1-x0)]
    return dots, float(np.degrees(np.arctan(np.median(slopes)))) if len(slopes) >= 3 else None


def _baselines(dots):
    height, width = dots.shape
    band = max(2, round(.003 * width))
    profile = np.convolve((dots != 0).sum(axis=1), np.ones(2 * band + 1), mode="same")
    peaks = np.flatnonzero((profile[1:-1] >= profile[:-2]) & (profile[1:-1] >= profile[2:]) &
                           (profile[1:-1] >= max(24, .10 * width))) + 1
    selected = []
    for peak in sorted(peaks, key=lambda row: profile[row], reverse=True):
        if any(abs(peak-row) < max(12, .016 * height) for row in selected):
            continue
        y, x = np.nonzero(dots[max(0, peak-band):min(height, peak+band+1)])
        if x.size and np.ptp(x) >= .48 * width:
            selected.append(int(round(float(np.median(y)) + max(0, peak-band))))
    selected.sort()
    if len(selected) < 5:
        return []
    interval = float(np.median(np.diff(selected)))
    runs = [[selected[0]]]
    for row, previous in zip(selected[1:], selected):
        if not .78 * interval <= row-previous <= 1.22 * interval:
            runs.append([])
        runs[-1].append(row)
    return max(runs, key=len) if max(map(len, runs)) >= 5 else []


def ruled_line_crops(image, prompt_box):
    """Return normalized model crops with boxes in the untouched preview raster."""
    height, width = image.shape[:2]
    left = max(0, int(prompt_box[0]-.055 * width))
    right = min(width, int(max(prompt_box[2]+.08 * width, .987 * width)))
    top = min(height, int(prompt_box[3]+.008 * height))
    gray = cv2.cvtColor(image[top:, left:right], cv2.COLOR_BGR2GRAY) if top < height and right > left else None
    if gray is None or min(gray.shape) < 80:
        return []

    # Limit the working raster while keeping the exported boxes in the source raster.
    source_h, source_w = gray.shape
    scale = min(1., 1350/source_w, 2200/source_h)
    if scale < 1:
        gray = cv2.resize(gray, (round(source_w*scale), round(source_h*scale)), interpolation=cv2.INTER_AREA)
    h, w = gray.shape
    dots, angle = _dots_and_angle(gray)
    if angle is None:
        return []
    matrix = cv2.getRotationMatrix2D((w/2, h/2), angle, 1.)
    flat = cv2.warpAffine(gray, matrix, (w, h), borderValue=255)
    dots = cv2.warpAffine(dots, matrix, (w, h), flags=cv2.INTER_NEAREST)
    baselines = _baselines(dots)
    if not baselines:
        return []

    spacing = float(np.median(np.diff(baselines)))
    for row in baselines:
        low, high = max(0, row-round(.13 * spacing)), min(h, row+round(.13 * spacing)+1)
        strip = flat[low:high]
        strip[dots[low:high] != 0] = 255
    background = cv2.morphologyEx(flat, cv2.MORPH_CLOSE,
                                  cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 15)))
    flat = cv2.divide(flat, np.maximum(background, 1), scale=255)
    inverse = cv2.invertAffineTransform(matrix)
    output = []
    for index, row in enumerate(baselines):
        previous = baselines[index-1] if index else row-spacing
        y0, y1 = max(0, round(previous+.11*spacing)), min(h, round(row+.11*spacing))
        strip = flat[y0:y1]
        ink = (strip < 170).astype(np.uint8)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        keep = (stats[:, 4] >= max(8, .055*spacing)) & (stats[:, 3] >= .15*spacing)
        keep[0] = False
        ys, xs = np.nonzero(keep[labels])
        if xs.size < .6 * spacing or np.ptp(xs) < .65 * spacing:
            continue
        pad = max(3, round(.09 * spacing))
        x0, x1 = max(0, xs.min()-pad), min(w, xs.max()+pad+1)
        ink_top, ink_bottom = max(0, ys.min()-pad), min(y1-y0, ys.max()+pad+1)
        crop = cv2.copyMakeBorder(strip[ink_top:ink_bottom, x0:x1], pad, pad, pad, pad,
                                  cv2.BORDER_CONSTANT, value=255)
        corners = cv2.transform(np.float32([[[x0, y0+ink_top], [x1, y0+ink_top],
                                             [x1, y0+ink_bottom], [x0, y0+ink_bottom]]]), inverse)[0]
        x, y = corners.min(axis=0)
        r, b = corners.max(axis=0)
        box = (max(0., float(left+x*source_w/w)), max(0., float(top+y*source_h/h)),
               min(width, float(left+r*source_w/w)), min(height, float(top+b*source_h/h)))
        output.append((box, cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)))
    return output
