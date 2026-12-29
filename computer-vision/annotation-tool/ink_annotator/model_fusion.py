"""Offline, review-only fusion of pen detections and option classification."""
from collections import defaultdict
from dataclasses import asdict, dataclass
from math import hypot, isfinite

from .answer_state_resolver_v2 import CLASSES, ResolverPolicy, _distribution, _valid_box, resolve_answer
from .experimental_pen_marks import POSITIVE, area, center, intersection, radius_box


EVIDENCE_CLASSES = POSITIVE | {"cross_out_mark", "other_mark"}
METHODS = ("C-V2", "A-only", "D1", "D2", "D3")


@dataclass(frozen=True)
class FusionConfig:
    method: str
    spatial_threshold: float = .48
    detection_confidence: float = .40
    decision_confidence: float = .50
    weight: float = .65
    conflict_rule: str = "strong"
    spatial_mode: str = "full"

    def __post_init__(self):
        if self.method not in METHODS or self.spatial_mode not in {"full", "center"}:
            raise ValueError("Unknown fusion method or spatial mode")
        if self.conflict_rule not in {"strong", "sensitive", "off"}:
            raise ValueError("Unknown conflict rule")
        if not (0 <= self.spatial_threshold <= 1 and 0 <= self.detection_confidence <= 1 and
                .50 <= self.decision_confidence <= .70 and 0 <= self.weight <= 1):
            raise ValueError("Invalid fusion thresholds")


def spatial_features(box, option):
    region, label = option["bbox"], option["label_bbox"]
    height = max(5., label[3]-label[1])
    mx, my = center(box)
    ox, oy = center(region)
    lx, ly = center(label)
    mark_area = area(box)
    hit = intersection(box, region)
    label_overlap = intersection(box, radius_box(label, .66*height, .48*height))/mark_area
    expanded_overlap = intersection(box, radius_box(region, .25*height, .40*height))/mark_area
    diagonal = max(1., hypot(region[2]-region[0], region[3]-region[1]))
    return {"intersection_over_mark": hit/mark_area, "intersection_over_option": hit/area(region),
            "expanded_option_overlap": expanded_overlap, "label_overlap": label_overlap,
            "label_distance": hypot(mx-lx, (my-ly)*1.35)/height,
            "center_distance": hypot(mx-ox, my-oy)/diagonal}


def prepare_associations(questions, marks, width, height, *, mode="full"):
    """Compute spatial candidates once per page, with no labels from evaluation."""
    if not all(type(size) in {int, float} and isfinite(size) and size > 0 for size in (width, height)):
        return [{"mark_index": index, "detection": mark, "reason": "invalid_page_geometry", "candidates": []}
                for index, mark in enumerate(marks)]
    options = [(i, option) for i, q in enumerate(questions) for option in q["options"]
               if _valid_box(option.get("bbox"), width, height) and _valid_box(option.get("label_bbox"), width, height)]
    prompts = [q["question_bbox"] for q in questions if _valid_box(q.get("question_bbox"), width, height)]
    records = []
    for index, mark in enumerate(marks):
        box, confidence = mark.get("bbox"), mark.get("confidence")
        base = {"mark_index": index, "detection": mark}
        if (not _valid_box(box, width, height) or type(confidence) not in {float, int} or
                not isfinite(confidence) or not 0 <= confidence <= 1):
            records.append({**base, "reason": "invalid_detection", "candidates": []})
            continue
        if mark.get("class") not in EVIDENCE_CLASSES:
            records.append({**base, "reason": "non_answer_mark", "candidates": []})
            continue
        prompt = max((intersection(box, other)/area(box) for other in prompts), default=0.)
        choices = []
        for question_index, option in options:
            geom = spatial_features(box, option)
            proximity = max(0., 1-geom["label_distance"]/2.4)
            if mode == "center":
                if proximity <= 0:
                    continue
                score = proximity
            else:
                if geom["label_overlap"] < .12 and geom["expanded_option_overlap"] < .30:
                    continue
                if prompt >= .62 and geom["label_overlap"] < .50:
                    continue
                score = (.32*geom["label_overlap"] + .30*geom["expanded_option_overlap"] + .20*proximity +
                         .13*max(0., 1-geom["center_distance"]) +
                         .05*min(1., 8*geom["intersection_over_option"]))
            choices.append({"question_index": question_index, "label": option["label"], "score": score, **geom})
        choices.sort(key=lambda candidate: candidate["score"], reverse=True)
        reason = "candidate" if choices else "prompt_mark" if prompt >= .62 else "no_supported_option"
        records.append({**base, "candidates": choices, "prompt_overlap": prompt, "reason": reason})
    return records


def associate_evidence(records, config):
    buckets, conflicts, trace = defaultdict(lambda: defaultdict(list)), defaultdict(set), []
    for record in records:
        mark = record["detection"]
        row = {key: value for key, value in record.items() if key != "candidates"}
        if record["reason"] == "candidate":
            candidates = record["candidates"]
            if mark["confidence"] < config.detection_confidence:
                row["reason"] = "below_detection_confidence"
            elif candidates[0]["score"] < config.spatial_threshold:
                row["reason"] = "below_spatial_threshold"
                row["closest"] = candidates[0]
            else:
                best = candidates[0]
                near = [item for item in candidates if item["score"] >= config.spatial_threshold
                        and best["score"]-item["score"] <= .10]
                if len(near) > 1:
                    row.update(reason="conflicting_targets", candidates=near)
                    for item in near:
                        conflicts[item["question_index"]].add(item["label"])
                else:
                    row.update(reason="associated", match=best)
                    buckets[best["question_index"]][best["label"]].append(
                        {**mark, "mark_index": record["mark_index"], "geometry": best,
                         "strength": mark["confidence"]*best["score"]})
        trace.append(row)
    return buckets, conflicts, trace


def distribution(state, certainty):
    return {name: certainty if name == state else (1-certainty)/(len(CLASSES)-1) for name in CLASSES}


def strongest(evidence, classes):
    return max((mark for mark in evidence if mark["class"] in classes),
               key=lambda mark: mark["strength"], default=None)


def target_from_marks(evidence, probability=None):
    positive = strongest(evidence, POSITIVE)
    cross = strongest(evidence, {"cross_out_mark"})
    other = strongest(evidence, {"other_mark"})
    prob = probability or dict.fromkeys(CLASSES, 0.)
    if cross and positive:
        overlap = intersection(cross["bbox"], positive["bbox"])/min(area(cross["bbox"]), area(positive["bbox"]))
        if overlap >= .16 and prob["crossed_out"] >= .35:
            return "crossed_out", cross["strength"], "overlapping_marks_confirmed_by_classifier"
        return "ambiguous", max(cross["strength"], positive["strength"]), "competing_circle_and_cross_out"
    if other and (not positive or other["strength"] >= .85*positive["strength"]):
        return "ambiguous", other["strength"], "associated_unclassified_ink"
    if cross:
        state = "crossed_out" if prob["crossed_out"] >= .35 else "ambiguous"
        return state, cross["strength"], "cross_out_supported" if state == "crossed_out" else "unconfirmed_cross_out"
    if positive:
        anchor = positive["geometry"]["label_overlap"] >= .50
        if anchor and (probability is None or prob["selected"] >= .25 or positive["strength"] >= .58):
            return "selected", positive["strength"], "anchored_selection_candidate"
        return "ambiguous", positive["strength"], "selection_without_sufficient_support"
    return None, 0., "no_associated_mark"


def combine(option, evidence, geometry_conflict, config):
    prob = option.get("probabilities")
    if option.get("usable") is not True or _distribution(option) is None:
        return prob, "classifier_or_crop_unusable"
    state, strength, reason = target_from_marks(evidence, prob)
    if config.method == "D3" and config.conflict_rule != "off":
        strong = config.conflict_rule == "strong"
        if geometry_conflict:
            return distribution("ambiguous", .90), "competing_spatial_targets"
        top, confidence, _ = _distribution(option)
        opposing = state == "selected" and top in {"unselected", "crossed_out", "ambiguous"} or (
            state in {"crossed_out", "ambiguous"} and top == "selected")
        if opposing and confidence >= (.90 if strong else .75) and strength >= (.40 if strong else .27):
            return distribution("ambiguous", .90), "classifier_detector_conflict"
        if reason == "competing_circle_and_cross_out":
            return distribution("ambiguous", .90), reason
    if state is None:
        return prob, reason
    if config.method == "D1":
        if strength >= config.weight and (state != "selected" or prob["crossed_out"] < .60):
            return distribution(state, .90), reason
        return prob, "rule_keeps_classifier"
    weight = config.weight*strength
    support = distribution(state, .96)
    return {name: (1-weight)*prob[name]+weight*support[name] for name in CLASSES}, reason


def resolve_question(question, evidence, conflicts, width, height, config, *, baseline_policy=ResolverPolicy(.50, .70, .03),
                     resolver="v2"):
    method = config.method
    detector_only = method == "A-only"
    adjusted, option_trace = [], []
    for option in question["options"]:
        label = option["label"]
        marks = evidence.get(label, [])
        if detector_only:
            state, _, reason = target_from_marks(marks)
            if label in conflicts:
                state, reason = "ambiguous", "competing_spatial_targets"
            values = distribution(state or "unselected", .97)
            option_trace.append({"label": label, "reason": reason, "option_state": state or "unobserved"})
            adjusted.append({**option, "probabilities": values, "usable": True})
        else:
            values, reason = ((option.get("probabilities"), "classification_only") if method == "C-V2" else
                              combine(option, marks, label in conflicts, config))
            modified = {**option, "probabilities": values}
            top = _distribution(modified)
            option_trace.append({"label": label, "reason": reason, "option_state": top[0] if top else "unobserved"})
            adjusted.append(modified)
    policy = (baseline_policy if method == "C-V2" else
              ResolverPolicy(config.decision_confidence, baseline_policy.blank_confidence, baseline_policy.minimum_margin))
    result = resolve_answer(adjusted, width=width, height=height, policy=policy)
    resolved = result["resolved_prediction"]
    reason = result["audit"]["decision_reason"]
    if detector_only and resolved["status"] == "blank":
        resolved.update(status="unknown")
        reason = "detector_absence_cannot_verify_blank"
    if resolver == "top1" and not result["audit"]["layout_errors"]:
        selected = sorted(item["label"] for item in adjusted
                          if _distribution(item)[0] == "selected" and _distribution(item)[1] >= policy.decision_confidence)
        uncertain = any(_distribution(item)[0] == "ambiguous" and _distribution(item)[1] >= policy.decision_confidence
                        for item in adjusted)
        status = "ambiguous" if uncertain else "multiple_selected" if len(selected) > 1 else "answered" if selected else "unknown"
        resolved.update(status=status, selected_options=selected if status in {"answered", "multiple_selected"} else [],
                        candidate_selected_options=selected)
        reason = "top1_ablation"
    return {"prediction": resolved, "reason": reason, "option_trace": option_trace,
            "raw_classifier": question["options"], "raw_detections": evidence, "fused_options": result["raw_prediction"],
            "spatial_conflicts": sorted(conflicts), "config": asdict(config)}
