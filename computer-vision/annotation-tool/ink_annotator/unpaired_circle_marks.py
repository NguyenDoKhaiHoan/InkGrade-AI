"""Local circle evidence for photographing a marked MCQ page without its clean original."""
from itertools import product

import cv2
import numpy as np

from .schema import iou


REVISION = "unpaired-circle-v4"
MIN_ARC_SCORE = .15
MIN_SCORE_GAP = .04
MULTIPLE_ARC_SCORE = .20


def _ellipse_grid():
    angles = np.linspace(0, 2*np.pi, 40, endpoint=False, dtype=np.float32)
    cos, sin = np.cos(angles), np.sin(angles)
    shapes = np.array([shape for shape in product(
        (-.5, -.3, -.1, .1, .3, .5), (-.36, -.18, 0, .18, .36),
        (.55, .72, .9, 1.1, 1.32), (.48, .63, .8, 1.), (-.85, -.42, 0, .42, .85))
        if shape[2] >= shape[3]], dtype=np.float32)
    cx, cy, rx, ry, rotation = shapes.T[:, :, None]
    cr, sr = np.cos(rotation), np.sin(rotation)
    x = rx*cos*cr-ry*sin*sr
    y = rx*cos*sr+ry*sin*cr
    nx = cos/rx*cr-sin/ry*sr
    ny = cos/rx*sr+sin/ry*cr
    length = np.hypot(nx, ny)
    sectors = np.array([axis > .22 for axis in (x, -x, y, -y)])
    return cx+x, cy+y, nx/length, ny/length, sectors


_X, _Y, _NX, _NY, _SECTORS = _ellipse_grid()
_LEFT, _TOP = _X.min(axis=1), _Y.min(axis=1)
_RIGHT, _BOTTOM = _X.max(axis=1), _Y.max(axis=1)


def circle_evidence(gray, box, *, pad_y, glyph_core=None):
    """Score thin dark ridges along arcs surrounding the observed option glyph."""
    x, top, _, bottom = box
    unit = (bottom-top)/(1+2*pad_y)
    center_x, center_y = x+.38*unit, (top+bottom)/2

    def sample(offset):
        return cv2.remap(gray, center_x+unit*(_X+offset*_NX), center_y+unit*(_Y+offset*_NY),
                         cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)

    # Contrast against both sides of the stroke survives gradual lighting changes.
    ridge = np.clip((np.minimum(sample(-.105), sample(.105))-sample(0))/23, 0, 1)
    arcs = np.minimum.reduce([ridge, np.roll(ridge, 1, axis=1), np.roll(ridge, -1, axis=1)])
    sectors = (arcs*_SECTORS).sum(axis=2)/_SECTORS.sum(axis=2).clip(min=1)
    scores = .56*arcs.mean(axis=1)+.44*np.sort(sectors, axis=0)[:2].mean(axis=0)
    if glyph_core is not None:
        gx, gy, margin = glyph_core
        # Wider searches also find curved strokes in neighboring printed letters.
        covers_label = ((center_x+unit*_LEFT <= gx-margin) & (center_x+unit*_RIGHT >= gx+margin) &
                        (center_y+unit*_TOP <= gy-margin) & (center_y+unit*_BOTTOM >= gy+margin))
        scores = np.where(covers_label, scores, 0)
    index = int(np.argmax(scores))
    height, width = gray.shape
    bounds = [max(0., float(center_x+unit*_LEFT[index])),
              max(0., float(center_y+unit*_TOP[index])),
              min(width, float(center_x+unit*_RIGHT[index])),
              min(height, float(center_y+unit*_BOTTOM[index]))]
    return {"score": float(scores[index]), "bbox_xyxy": bounds}


def circle_evidence_with_crop_jitter(gray, box, *, pad_y):
    """Try small geometry changes when the label is correctly read but the circle is weak."""
    x, top, right, bottom = box
    height = bottom-top
    unit = height/(1+2*pad_y)
    glyph_core = (x+.38*unit, (top+bottom)/2, .30*unit)
    scores = []
    for scale, dx, dy in product((.85, 1., 1.2), (-.15, 0., .15), (-.25, 0., .25)):
        cy = (top+bottom)/2+dy*height
        candidate = [x+dx*height, cy-scale*height/2, right+dx*height, cy+scale*height/2]
        scores.append(circle_evidence(gray, candidate, pad_y=pad_y, glyph_core=glyph_core))
    return max(scores, key=lambda item: item["score"])


def standalone_label_evidence(gray, box, unit):
    """Look for a loop outside a printed letter using the scale of nearby labels."""
    x, top, right, bottom = box
    gx, gy = (x+right)/2, (top+bottom)/2
    scores = []
    for scale, dx, dy in product((.9, 1.15, 1.45), (-.13, 0., .13), (-.16, 0., .16)):
        size = unit*scale
        left = gx+dx*unit-.38*size
        cy = gy+dy*unit
        candidate = (left, cy-.6*size, left+.8*size, cy+.6*size)
        scores.append(circle_evidence(gray, candidate, pad_y=.1, glyph_core=(gx, gy, .55*unit)))
    return max(scores, key=lambda item: item["score"])


def resolve_unpaired_circle(options, *, identified, classifier_rows, expanded_search=False):
    """Publish a review suggestion when the strongest arc has clear local support."""
    ranked = sorted(options, key=lambda label: options[label]["score"], reverse=True)
    if set(ranked) != set("ABCD") or not identified:
        return "unknown", [], "circle_option_mapping_unverified"
    best, runner = ranked[:2]
    lead, next_score = options[best]["score"], options[runner]["score"]
    minimum_score = MULTIPLE_ARC_SCORE if expanded_search else MIN_ARC_SCORE
    if lead < minimum_score:
        return "unknown", [], "insufficient_visible_circle_evidence"
    same_mark = (next_score >= MIN_ARC_SCORE and
                 iou(options[best]["bbox_xyxy"], options[runner]["bbox_xyxy"]) >= .45)
    if same_mark or next_score >= MULTIPLE_ARC_SCORE or lead-next_score < MIN_SCORE_GAP:
        return "ambiguous", [best, runner], "competing_visible_circle_evidence"
    classifier = next((row["probabilities"] for row in classifier_rows if row["label"] == best), None)
    if classifier and classifier["crossed_out"] >= .70:
        return "ambiguous", [best], "circle_possible_cross_out"
    return "answered", [best], "visible_circle_suggestion"
