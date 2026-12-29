"""Crop planning and review-only evidence aggregation for frozen MCQ inference."""
from collections import Counter
from dataclasses import dataclass
from math import ceil, floor
from statistics import mean, median

from .answer_state_resolver_v2 import CLASSES, _valid_box, resolve_answer


@dataclass(frozen=True)
class Window:
    kind: str
    padding: float = 1.

    def __post_init__(self):
        if self.kind not in {"legacy", "quantized", "training", "adaptive", "label", "context"}:
            raise ValueError("Unknown crop window")
        if not 0 < self.padding <= 2:
            raise ValueError("Padding scale outside the supported range")


@dataclass(frozen=True)
class CropPolicy:
    windows: tuple
    aggregation: str = "mean"
    conflict_threshold: float | None = None

    def __post_init__(self):
        if not self.windows or self.aggregation not in {"mean", "median"}:
            raise ValueError("Invalid crop policy")
        if self.conflict_threshold is not None and not .5 <= self.conflict_threshold <= 1.:
            raise ValueError("Conflict threshold must be a probability")


def _inclusive_bounds(box, width, height):
    x, y, r, b = box
    return (max(0, floor(x)), max(0, floor(y)), min(width, ceil(r)), min(height, ceil(b)))


def legacy_bounds(item, width, height):
    from scripts.training.train_option_states import crop_bounds

    return _inclusive_bounds(crop_bounds(item, width, height), width, height)


def _quantize(box, width, height):
    return tuple(min(width if i % 2 == 0 else height, max(0, floor(value+.5))) for i, value in enumerate(box))


def _intersection_area(a, b):
    return max(0, min(a[2], b[2])-max(a[0], b[0]))*max(0, min(a[3], b[3])-max(a[1], b[1]))


def _intrusion(bounds, box):
    area = (box[2]-box[0])*(box[3]-box[1])
    return _intersection_area(bounds, box)/area


def protect_neighbors(bounds, item, neighbors, width, height):
    """Stay on the target side of the nearest separating edge without removing its label."""
    tight = item["bbox"]
    label = item["label_bbox"]
    proposed = list(bounds)
    for other in neighbors:
        body = other["bbox"]
        if not _intersection_area(proposed, body):
            continue
        separators = []
        for axis in (0, 1):
            if tight[axis+2] <= body[axis]:
                separators.append((body[axis]-tight[axis+2], axis+2, floor((tight[axis+2]+body[axis])/2)))
            if body[axis+2] <= tight[axis]:
                separators.append((tight[axis]-body[axis+2], axis, ceil((tight[axis]+body[axis+2])/2)))
        if not separators:
            for axis in (0, 1):
                if label[axis+2] <= body[axis]:
                    separators.append((body[axis]-label[axis+2], axis+2, floor(body[axis])))
                if body[axis+2] <= label[axis]:
                    separators.append((label[axis]-body[axis+2], axis, ceil(body[axis+2])))
        if separators:
            _, axis, edge = max(separators)
            proposed[axis] = (max if axis < 2 else min)(proposed[axis], edge)
    clipped = tuple(proposed)
    if (not _valid_box(clipped, width, height) or _intersection_area(clipped, label) < .90*(label[2]-label[0])*(label[3]-label[1])
            or any(_intrusion(clipped, row["bbox"]) > .18 or _intrusion(clipped, row["label_bbox"]) > .12
                   for row in neighbors)):
        return None
    return clipped


def propose_window(item, recipe, neighbors, width, height):
    from scripts.training.train_option_states import crop_bounds

    if not all(_valid_box(item.get(key), width, height) for key in ("bbox", "label_bbox")):
        return {"window": recipe.kind, "bounds": None, "reason": "invalid_option_geometry"}
    x, y, r, b = item["bbox"]
    lx, ly, lr, lb = item["label_bbox"]
    h = max(5., lb-ly)
    w = max(3., lr-lx)
    s = recipe.padding
    if recipe.kind in {"legacy", "quantized", "training"}:
        if recipe.kind == "legacy":
            bounds = legacy_bounds(item, width, height)
        else:
            rounded = {key: _quantize(item[key], width, height) for key in ("bbox", "label_bbox")}
            if not all(_valid_box(value, width, height) for value in rounded.values()):
                return {"window": recipe.kind, "bounds": None, "reason": "collapsed_after_quantization"}
            bounds = crop_bounds(rounded, width, height)
    elif recipe.kind == "adaptive":
        bounds = _inclusive_bounds((x-s*h, y-.45*s*h, r+.45*s*h, b+.45*s*h), width, height)
    elif recipe.kind == "label":
        bounds = _inclusive_bounds((lx-.8*s*h, ly-.55*s*h, lr+s*max(w, h), lb+.55*s*h), width, height)
    else:
        bounds = _inclusive_bounds((min(x, lx)-.8*s*h, min(y, ly)-.65*s*h,
                                    max(r, lr)+.65*s*h, max(b, lb)+.65*s*h), width, height)
    historical = recipe.kind in {"legacy", "quantized"}
    effective = bounds if historical else protect_neighbors(bounds, item, neighbors, width, height)
    intrusion = max((_intrusion(bounds, row["label_bbox"]) for row in neighbors), default=0.)
    return {"window": recipe.kind, "padding": s, "unclipped": bounds, "bounds": effective,
            "neighbor_label_intrusion_before_guard": intrusion,
            "reason": ("historical_overlap_audited" if historical and intrusion > .12 else "valid")
            if effective == bounds else "neighbor_clipped" if effective else "neighbor_unsafe"}


def observed_options(layout, width, height):
    """Copy the geometry allowlist used by inference and index neighboring options."""
    geometry = []
    for q in layout["questions"]:
        options = [{key: option.get(key) for key in ("label", "bbox", "label_bbox")} for option in q["options"]]
        geometry.append({"question_id": q["question_id"], "complete": q["complete"], "options": options})
    flat = [item for q in geometry for item in q["options"] if
            all(_valid_box(item.get(key), width, height) for key in ("bbox", "label_bbox"))]
    neighbors = {id(item): [other for other in flat if other is not item] for item in flat}
    return geometry, neighbors


def probability_pool(views, policy):
    """Equal-weight mean/median pooling, preserving real ambiguity and model conflicts."""
    if not views:
        return None, None, []
    combine = mean if policy.aggregation == "mean" else median
    amounts = {label: combine(view[label] for view in views) for label in CLASSES}
    total = sum(amounts.values())
    pooled = ({label: amount/total for label, amount in amounts.items()} if total > 0 else
              {label: mean(view[label] for view in views) for label in CLASSES})
    strongest = {max(CLASSES, key=view.get) for view in views
                 if max(view.values()) >= (policy.conflict_threshold or .65)}
    reasons = []
    if len({max(CLASSES, key=view.get) for view in views}) > 1:
        reasons.append("conflicting_crop_top1")
    preserve = len(views) > 1 and "ambiguous" in strongest and max(CLASSES, key=pooled.get) != "ambiguous"
    contradictions = ("selected" in strongest and bool(strongest & {"unselected", "crossed_out", "ambiguous"}))
    if preserve or policy.conflict_threshold is not None and contradictions:
        reasons.append("preserve_ambiguous_evidence" if preserve else "review_contradictory_crop_evidence")
        # Map conflicting evidence to the existing resolver's ambiguous input class.
        adjusted = {label: score*.20 for label, score in pooled.items()}
        adjusted["ambiguous"] += .80
    else:
        adjusted = pooled
    return adjusted, pooled, reasons


def collect_views(image, layout, windows, classifier):
    """Infer each distinct native crop once; no reference option or answer is an input."""
    height, width = image.shape[:2]
    geometry, neighbors = observed_options(layout, width, height)
    plans, bounds = {}, {}
    for q in geometry:
        for o in q["options"]:
            plans[id(o)] = {recipe: propose_window(o, recipe, neighbors.get(id(o), ()), width, height) for recipe in windows}
            for crop in plans[id(o)].values():
                if crop["bounds"] is not None:
                    bounds.setdefault(crop["bounds"], len(bounds))
    # Bound activation memory while preserving a stable order.
    inferred = []
    unique = list(bounds)
    for start in range(0, len(unique), 32):
        inferred.extend(classifier(image, unique[start:start+32]))
    values = dict(zip(unique, inferred, strict=True))
    return geometry, plans, values


def resolve_views(geometry, plans, values, *, width, height, crop_policy, resolver_policy, audit=True):
    duplicates = Counter(q["question_id"] for q in geometry)
    output = []
    for question in geometry:
        key = question["question_id"]
        complete = question["complete"] and key is not None and duplicates[key] == 1
        options, evidence = [], []
        for option in question["options"]:
            traces = [plans[id(option)][recipe] for recipe in crop_policy.windows]
            unique = list(dict.fromkeys(row["bounds"] for row in traces if row["bounds"] is not None))
            p, pooled, reasons = probability_pool([values[box] for box in unique], crop_policy)
            options.append({"label": option["label"], "bbox": option["bbox"], "usable": complete and p is not None,
                            "probabilities": p})
            if audit:
                evidence.append({**option, "mean_or_median_pool": pooled, "output_probabilities": p,
                                 "review_reasons": reasons, "distinct_window_count": len(unique),
                                 "views": [{**row, "probabilities": values.get(row["bounds"])} for row in traces]})
        result = resolve_answer(options, width=width, height=height, policy=resolver_policy)
        output.append({"question_id": key, "answer": result["resolved_prediction"], "raw_classifier": result["raw_prediction"],
                       **({"crop_evidence": evidence, "resolver_audit": result["audit"],
                           "human_review_revisions": []} if audit else {})})
    return output
