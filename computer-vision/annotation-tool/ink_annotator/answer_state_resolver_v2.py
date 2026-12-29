"""Review-only answer aggregation for explicitly localized option predictions."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite

from .schema import iou


CLASSES = ("selected", "unselected", "crossed_out", "ambiguous")
OPTION_LABELS = "ABCD"
ANSWER_STATES = ("answered", "multiple_selected", "blank", "ambiguous", "unknown")


@dataclass(frozen=True)
class ResolverPolicy:
    decision_confidence: float = .55
    blank_confidence: float = .85
    minimum_margin: float = .10
    allow_cancellation_only_blank: bool = False
    cancellation_policy_reference: str | None = None

    def __post_init__(self):
        if not (.5 <= self.decision_confidence <= self.blank_confidence <= 1 and 0 <= self.minimum_margin <= 1):
            raise ValueError("Invalid resolver thresholds")
        if self.allow_cancellation_only_blank and not (self.cancellation_policy_reference or "").strip():
            raise ValueError("Cancellation-only blank requires a verified business rule reference")


def _valid_box(box, width, height):
    return (isinstance(box, (tuple, list)) and len(box) == 4 and
            all(type(x) in {int, float} and isfinite(x) for x in box) and
            0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height)


def _distribution(option):
    values = option.get("probabilities")
    if (not isinstance(values, dict) or set(values) != set(CLASSES) or
            any(type(score) not in {int, float} or not isfinite(score) or not 0 <= score <= 1
                for score in values.values()) or abs(sum(values.values())-1.) > 1e-5):
        return None
    ranked = sorted(values, key=values.get, reverse=True)
    top, runner = ranked[:2]
    return top, float(values[top]), float(values[top]-values[runner])


def resolve_answer(options, *, width, height, policy=ResolverPolicy()):
    """Resolve one question without reference labels or automatic grading eligibility.

    Options contain label, original bbox, four probabilities and an explicit
    usable flag from the crop/localization stage. Boxes identify disjoint options.
    """
    raw = deepcopy(list(options))
    layout_errors, trace = [], []
    width_ok = type(width) in {float, int} and isfinite(width) and width > 0
    height_ok = type(height) in {float, int} and isfinite(height) and height > 0
    if not width_ok or not height_ok:
        layout_errors.append("invalid_image_geometry")
    labels = Counter(option.get("label") for option in raw if isinstance(option.get("label"), str))
    if any(labels[label] != 1 for label in OPTION_LABELS) or set(labels) != set(OPTION_LABELS):
        layout_errors.append("missing_duplicate_or_invalid_option")
    boxes = []
    selected, canceled, ambiguous, weak = set(), set(), set(), set()
    for option in raw:
        label = option.get("label")
        box = option.get("bbox")
        item = {"label": label}
        if not isinstance(label, str) or label not in tuple(OPTION_LABELS):
            layout_errors.append("missing_duplicate_or_invalid_option")
            trace.append({**item, "decision": "invalid_option_label"})
            continue
        if not width_ok or not height_ok or not _valid_box(box, width, height):
            layout_errors.append("invalid_option_bbox")
            trace.append({**item, "decision": "invalid_option_bbox"})
            continue
        if any(iou(box, other) >= .80 for other in boxes):
            layout_errors.append("overlapping_option_boxes")
        boxes.append(box)
        scores = _distribution(option)
        if option.get("usable") is not True or scores is None:
            layout_errors.append("unusable_crop_or_invalid_distribution")
            trace.append({**item, "decision": "unusable_crop_or_invalid_distribution"})
            continue
        state, confidence, margin = scores
        item.update(top_state=state, confidence=confidence, margin=margin)
        if confidence < policy.decision_confidence or margin < policy.minimum_margin:
            weak.add(label)
            selected_gap = confidence-option["probabilities"]["selected"]
            if margin < policy.minimum_margin and (selected_gap <= policy.minimum_margin or state == "ambiguous"):
                ambiguous.add(label)
            trace.append({**item, "decision": "weak_or_conflicting_evidence"})
            continue
        if state == "selected":
            selected.add(label)
        elif state == "crossed_out":
            canceled.add(label)
        elif state == "ambiguous":
            ambiguous.add(label)
        trace.append({**item, "decision": state})

    absence_confirmed = len(trace) == 4 and all(
        item["decision"] in {"unselected", "crossed_out"} and item["confidence"] >= policy.blank_confidence
        for item in trace)
    if layout_errors:
        status, reason = "unknown", "invalid_or_incomplete_option_evidence"
    elif ambiguous:
        status, reason = "ambiguous", "conflicting_or_ambiguous_option"
    elif weak:
        status, reason = "unknown", "low_confidence_option"
    elif selected:
        status, reason = ("answered", "one_live_selection") if len(selected) == 1 else ("multiple_selected", "multiple_live_selections")
        if canceled:
            reason = "cancellation_and_renewed_selection"
    elif canceled:
        if absence_confirmed and policy.allow_cancellation_only_blank:
            status, reason = "blank", "verified_rule_all_observed_selections_canceled"
        else:
            status, reason = "ambiguous", "cancellation_without_verified_blank_rule"
    elif absence_confirmed:
        status, reason = "blank", "all_four_options_confidently_unselected"
    else:
        status, reason = "unknown", "insufficient_blank_evidence"

    return {"schema": "inkgrade.answer-resolver-v2.1", "raw_prediction": raw,
            "resolved_prediction": {"status": status,
                                    "selected_options": sorted(selected) if status in {"answered", "multiple_selected"} else [],
                                    "candidate_selected_options": sorted(selected),
                                    "canceled_options": sorted(canceled), "ambiguous_options": sorted(ambiguous),
                                    "requires_review": True, "grading_eligible": False},
            "audit": {"decision_reason": reason, "layout_errors": sorted(set(layout_errors)), "options": trace,
                      "cancellation_policy_reference": policy.cancellation_policy_reference}, "human_review_revisions": []}
