"""Recover handwritten rows on a sheet with a single printed writing prompt."""
from difflib import SequenceMatcher
import re

import cv2
import numpy as np


COMMANDS = ("write", "compose", "draft")
FORMS = ("paragraph", "essay", "letter", "email", "report", "article", "composition")
PROMPT = re.compile(
    rf"^\s*(?:writing task\s*[:.\-]?\s*)?(?:{'|'.join(COMMANDS)})\s+(?:(?:a|an|one)\s+)?"
    r"(?:(?:short|brief|descriptive|argumentative|opinion|formal|informal)\s+)*"
    rf"(?:{'|'.join(FORMS)})\b", re.IGNORECASE,
)


def is_writing_instruction(text):
    return bool(PROMPT.match(text or ""))


def writing_heading(lines, height):
    headings = [line for line in lines if line.box[3] < .48*height
                and re.sub(r"[^a-z]", "", (line.text or "").lower()) in {"writingtask", "paragraphwriting"}]
    return headings[0] if len(headings) == 1 else None


def writing_prompt(lines, height, width):
    upper = [line for line in lines if line.box[3] < .48 * height]
    matches = [line for line in upper if is_writing_instruction(line.text)]
    if matches:
        return matches[0] if len(matches) == 1 else None
    heading = writing_heading(upper, height)
    if heading is None:
        return None
    x, y, _, bottom = heading.box
    nearby = [line for line in upper if line.box[1] > y and 0 < line.box[3]-bottom < .11 * height
              and abs(line.box[0]-x) < .15 * width and line.box[2]-line.box[0] > .24 * width]
    return min(nearby, key=lambda line: line.box[1], default=None)


def clipped_writing_prompt(lines, height, width):
    """Propose a small printed line for a second OCR pass after a damaged read."""
    def resembles(word, options):
        return any(SequenceMatcher(None, word, option).ratio() >= .75 for option in options)

    candidates = []
    for line in lines:
        left, top, right, bottom = line.box
        if bottom > .32 * height or bottom-top > .038 * height or right-left < .32 * width:
            continue
        words = re.findall(r"[a-z]+", line.text.lower())
        if len(words) < 3 or not {"about", "words"}.intersection(words[2:]):
            continue
        if resembles(words[0], COMMANDS) and any(resembles(word, FORMS) for word in words[1:4]):
            candidates.append(line)
    return candidates[0] if len(candidates) == 1 else None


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


def _line_ink(strip, threshold, spacing):
    ink = (strip < threshold).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    _, ink_y, ink_width, ink_height, area = stats.T
    keep = (area >= max(8, .055*spacing)) & (ink_height >= .15*spacing)
    # Short strokes cut by the upper edge usually belong to the previous row.
    keep &= (ink_y > 0) | (ink_height >= .36*spacing)
    keep &= ink_y+ink_height >= .37*spacing
    keep &= ~((ink_height >= .88*spacing) & (ink_width <= .38*spacing))
    keep[0] = False
    return keep[labels]


def _guide_bounds(dots, row, spacing):
    band = max(2, round(.13 * spacing))
    _, xs = np.nonzero(dots[max(0, row-band):min(len(dots), row+band+1)])
    if xs.size == 0 or np.ptp(xs) < .48 * dots.shape[1]:
        return None
    start, end = np.quantile(xs, [.015, .985])
    return max(0, round(start-1.7*spacing)), min(dots.shape[1], round(end+.65*spacing)+1)


def _include_faint_ink(strip, spacing, x0, x1):
    """Extend a supported line into nearby faint words, excluding isolated marks."""
    faint = _line_ink(strip, 215, spacing)
    columns = np.flatnonzero(faint.any(axis=0))
    groups = np.split(columns, np.flatnonzero(np.diff(columns) > .85*spacing)+1)
    for group in groups:
        if group.size and group[0] <= x1 and group[-1] >= x0:
            x0, x1 = min(x0, group[0]), max(x1, group[-1])
    return x0, x1


def _word_gap_crops(image):
    height, width = image.shape[:2]
    if width < 9 * height:
        return [image]
    gray = cv2.medianBlur(image[:, :, 0], 3)
    ink = gray[round(.15*height):round(.9*height)] < 211
    quiet = ink.sum(axis=0) <= max(1, round(.025*height))
    quiet[:round(.32*width)] = False
    quiet[round(.68*width):] = False
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    gaps = [(left, right) for left, right in zip(edges[::2], edges[1::2]) if right-left >= max(4, round(.085*height))]
    if not gaps:
        return [image]
    left, right = max(gaps, key=lambda gap: (gap[1]-gap[0]) * (1-.5*abs(sum(gap)/width-1)))
    middle = (left+right)//2
    return [cv2.copyMakeBorder(part, 0, 0, 5, 5, cv2.BORDER_CONSTANT, value=(255, 255, 255))
            for part in (image[:, :middle].copy(), image[:, middle:].copy())]


def recognize_ruled_lines(images, recognize):
    """Read long rows at a word gap and retry the complete row if a piece is uncertain."""
    groups = [_word_gap_crops(image) for image in images]
    crops = [part for group in groups for part in group]
    predictions = recognize(crops)
    if len(predictions) != len(crops):
        raise ValueError("Writing OCR returned a different number of crops")
    pieces = iter(predictions)
    output, retry = [], []
    for index, group in enumerate(groups):
        if len(group) == 1:
            output.append(next(pieces))
            continue
        readings = [next(pieces) for _ in group]
        if all(text.strip() and score is not None and .82 <= score <= 1 for text, score in readings):
            output.append((" ".join(text.strip() for text, _ in readings), min(score for _, score in readings)))
        else:
            retry.append(index)
            output.append(("", None))
    if retry:
        for index, reading in zip(retry, recognize([images[index] for index in retry]), strict=True):
            output[index] = reading
    return output


def ruled_line_crops(image, prompt_box=None):
    """Return normalized model crops with boxes in the untouched preview raster."""
    height, width = image.shape[:2]
    left, right, top = 0, width, 0
    if prompt_box is not None:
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
    limits = {row: _guide_bounds(dots, row, spacing) for row in baselines}
    usable = [box for box in limits.values() if box is not None]
    typical_limits = tuple(round(value) for value in np.median(usable, axis=0)) if usable else (0, w)
    for row in baselines:
        low, high = max(0, row-round(.13 * spacing)), min(h, row+round(.13 * spacing)+1)
        strip = flat[low:high]
        # Rotation interpolates dot outlines beyond the component mask.
        dot_mask = cv2.dilate(dots[low:high], np.ones((3, 3), np.uint8))
        strip[dot_mask != 0] = 255
    background = cv2.morphologyEx(flat, cv2.MORPH_CLOSE,
                                  cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 15)))
    flat = cv2.divide(flat, np.maximum(background, 1), scale=255)
    inverse = cv2.invertAffineTransform(matrix)
    output = []
    for index, row in enumerate(baselines):
        previous = baselines[index-1] if index else row-spacing
        y0, y1 = max(0, round(previous+.11*spacing)), min(h, round(row+.11*spacing))
        guide_left, guide_right = limits[row] or typical_limits
        strip = flat[y0:y1, guide_left:guide_right]
        ys, xs = np.nonzero(_line_ink(strip, 170, spacing))
        if xs.size < .6 * spacing:
            continue
        span = np.ptp(xs)
        short_continuation = (output and span >= .30*spacing and xs.size >= .04*spacing**2
                              and ys.max() >= .65*spacing)
        if span < .65 * spacing and not short_continuation:
            continue
        pad = max(3, round(.09 * spacing))
        ink_left, ink_right = _include_faint_ink(strip, spacing, xs.min(), xs.max())
        x0, x1 = max(0, ink_left-pad), min(strip.shape[1], ink_right+pad+1)
        ink_top, ink_bottom = max(0, ys.min()-pad), min(y1-y0, ys.max()+pad+1)
        crop = cv2.copyMakeBorder(strip[ink_top:ink_bottom, x0:x1], pad, pad, pad, pad,
                                  cv2.BORDER_CONSTANT, value=255)
        x0, x1 = x0+guide_left, x1+guide_left
        corners = cv2.transform(np.float32([[[x0, y0+ink_top], [x1, y0+ink_top],
                                             [x1, y0+ink_bottom], [x0, y0+ink_bottom]]]), inverse)[0]
        x, y = corners.min(axis=0)
        r, b = corners.max(axis=0)
        box = (max(0., float(left+x*source_w/w)), max(0., float(top+y*source_h/h)),
               min(width, float(left+r*source_w/w)), min(height, float(top+b*source_h/h)))
        output.append((box, cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)))
    return output
