"""Prepare handwriting crops inside a teacher-selected answer area."""

import cv2
import numpy as np


def _groups(active, gap):
    values = np.flatnonzero(active)
    if not values.size:
        return []
    return [(int(run[0]), int(run[-1])+1) for run in np.split(values, np.flatnonzero(np.diff(values) > gap+1)+1)]


def _deskew(image, gray):
    height, width = gray.shape
    edges = cv2.Canny(gray, 45, 120)
    segments = cv2.HoughLinesP(edges, 1, np.pi/720, max(24, round(.23*width)),
                               minLineLength=.50*width, maxLineGap=.045*width)
    slopes = [] if segments is None else [(y1-y0)/(x1-x0) for x0, y0, x1, y1 in segments[:, 0]
                                          if abs(x1-x0) >= .50*width and abs(y1-y0) <= .10*abs(x1-x0)]
    angle = float(np.degrees(np.arctan(np.median(slopes)))) if len(slopes) >= 2 else 0.
    matrix = cv2.getRotationMatrix2D((width/2, height/2), angle, 1.)
    if abs(angle) < .20:
        return image, gray, cv2.getRotationMatrix2D((width/2, height/2), 0, 1.)
    flat = cv2.warpAffine(image, matrix, (width, height), borderValue=(255, 255, 255))
    return flat, cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY), cv2.invertAffineTransform(matrix)


def _prepare(image, gray):
    radius = min(37, max(9, round(gray.shape[1]/21) | 1))
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius, radius)))
    flat = cv2.divide(gray, np.maximum(paper, 1), scale=255)
    dark = 255-flat
    rules = cv2.morphologyEx(np.uint8(dark > 26), cv2.MORPH_OPEN,
                            np.ones((1, max(14, round(.53*gray.shape[1]))), np.uint8))
    if np.any(rules):
        rules = cv2.dilate(rules, np.ones((3, 1), np.uint8))
        flat = cv2.inpaint(flat, rules, 2, cv2.INPAINT_TELEA)
        dark = 255-flat
    blue, _, red = image.astype(np.float32).transpose(2, 0, 1)
    chroma = blue-red
    color = chroma-cv2.GaussianBlur(chroma, (0, 0), 9)
    colored = (color > 4.5) & (dark > 18)
    if np.count_nonzero(colored) >= max(22, .14*np.count_nonzero(dark > 30)):
        near = cv2.dilate(np.uint8(colored), np.ones((5, 5), np.uint8)) != 0
        flat = np.uint8(255-np.clip(1.35*np.where(near, dark, 0), 0, 255))
    return flat


def area_rows(image):
    """Return row crops and their bounding boxes in the selected image."""
    original = image
    source_height, source_width = image.shape[:2]
    if min(source_height, source_width) < 14:
        return []
    scale = min(1., 1400/max(source_height, source_width))
    image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    image, gray, inverse = _deskew(image, gray)
    flat = _prepare(image, gray)
    height, width = flat.shape
    full_area = (0., 0., float(source_width), float(source_height))
    single_line = (width >= height or max(source_height, source_width) < 90)
    visible_ink = np.count_nonzero(flat < 160) >= max(12, .002*height*width)
    _, components, stats, _ = cv2.connectedComponentsWithStats(np.uint8(flat < 188), connectivity=8)
    _, _, component_width, component_height, area = stats.T
    keep = (area >= max(4, .000024*height*width)) & (component_height >= 3)
    keep &= (component_width <= .80*width) | (component_height >= .11*height)
    keep[0] = False
    if not np.any(keep):
        return [(full_area, original)] if single_line and visible_ink else []
    mask = keep[components]
    unit = max(5., float(np.median(component_height[keep])))
    coverage = mask.sum(axis=1)
    spans = _groups(coverage >= max(2, round(.005*width)), max(2, round(.21*unit)))
    rows = []
    for top, bottom in spans:
        if bottom-top < .41*unit:
            continue
        ys, xs = np.nonzero(mask[top:bottom])
        if xs.size < max(10, .25*unit**2):
            continue
        pad = max(4, round(.22*unit))
        x0, x1 = max(0, int(xs.min())-pad), min(width, int(xs.max())+pad+1)
        y0, y1 = max(0, top-pad), min(height, bottom+pad)
        pixels = cv2.copyMakeBorder(flat[y0:y1, x0:x1], 5, 5, 5, 5, cv2.BORDER_CONSTANT, value=255)
        corners = cv2.transform(np.float32([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]), inverse)[0]
        left, upper = corners.min(axis=0)
        right, lower = corners.max(axis=0)
        bbox = (max(0., float(left)*source_width/width), max(0., float(upper)*source_height/height),
                min(source_width, float(right)*source_width/width), min(source_height, float(lower)*source_height/height))
        rows.append((bbox, cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGR)))
    if len(rows) == 1 or (not rows and single_line and visible_ink):
        # Keep the original strokes in a short answer; there is no adjacent row to separate.
        return [(full_area, original)]
    return rows
