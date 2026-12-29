import random
from collections import Counter, defaultdict

from .schema import REGION_ROLES, SPLITS, TEXT_TYPES, inside, iou, issue, valid_geometry

BLOCKING = {"invalid_box", "outside_image", "invalid_class", "duplicate_box",
            "source_box_outside", "source_size_mismatch", "invalid_annotation", "missing_line_geometry",
            "training_rights_unverified", "invalid_text_type", "invalid_region_role",
            "missing_question_id", "unknown_question_id", "invalid_exam_link"}


def inspect(sample, classes, confidence, duplicate_iou):
    issues = list(sample.notes)
    linked = any((sample.exam_id, sample.template_version, sample.template_image_path))
    if (not isinstance(sample.page_number, int) or isinstance(sample.page_number, bool)
            or sample.page_number < 1 or (linked and not all((sample.exam_id, sample.template_version,
                                                            sample.template_image_path)))):
        issues.append(issue("invalid_exam_link", "Provide exam_id, template_version, template_image_path and a positive page_number"))
    if (not isinstance(sample.question_ids, list) or any(
            not isinstance(value, str) or not value.strip() for value in sample.question_ids)
            or len(sample.question_ids) != len(set(sample.question_ids))):
        issues.append(issue("invalid_exam_link", "question_ids must be unique non-empty strings"))
    if not sample.boxes and not sample.reviewed_empty:
        issues.append(issue("image_without_annotation", sample.id))
    checked = []
    for index, box in enumerate(sample.boxes):
        if box.text_type not in TEXT_TYPES:
            issues.append(issue("invalid_text_type", str(box.text_type), index))
        if box.region_role not in REGION_ROLES:
            issues.append(issue("invalid_region_role", str(box.region_role), index))
        if box.region_role in {"answer_region", "question_region", "question_number"} and (
                not isinstance(box.question_id, str) or not box.question_id.strip()):
            issues.append(issue("missing_question_id", "Explicit question or answer regions require question_id", index))
        if isinstance(sample.question_ids, list) and sample.question_ids and box.question_id and box.question_id not in sample.question_ids:
            issues.append(issue("unknown_question_id", str(box.question_id), index))
        if box.class_id not in classes:
            issues.append(issue("invalid_class", str(box.class_id), index))
        if not valid_geometry(box.xyxy):
            issues.append(issue("invalid_box", str(box.xyxy), index))
            continue
        if not inside(box.xyxy, sample.width, sample.height):
            issues.append(issue("outside_image", str(box.xyxy), index))
        if box.confidence is not None and box.confidence < confidence:
            issues.append(issue("low_confidence", f"{box.confidence:.3f}", index))
        if box.text_confidence is not None and box.text_confidence < confidence:
            issues.append(issue("low_text_confidence", f"{box.text_confidence:.3f}", index))
        # Parent/child overlaps across label classes are intentional.
        if any(other.class_id == box.class_id and iou(box.xyxy, other.xyxy) >= duplicate_iou for other in checked):
            issues.append(issue("duplicate_box", str(box.xyxy), index))
        checked.append(box)
    return issues


class HammingIndex:
    def __init__(self):
        self.root = None

    def neighbors(self, value, radius):
        stack = [self.root] if self.root is not None else []
        while stack:
            key, item, children = stack.pop()
            distance = (key ^ value).bit_count()
            if distance <= radius:
                yield item
            stack.extend(child for step, child in children.items() if abs(step-distance) <= radius)

    def add(self, value, item):
        if self.root is None:
            self.root = (value, item, {})
            return
        node = self.root
        while True:
            key, _, children = node
            distance = (key ^ value).bit_count()
            if distance == 0:
                return
            if distance not in children:
                children[distance] = (value, item, {})
                return
            node = children[distance]


def assign_splits(samples, ratios, seed, radius, preserve=False):
    parent = list(range(len(samples)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a, b):
        parent[find(b)] = find(a)

    keys = {}
    hashes = HammingIndex()
    problems = []
    exact_pairs = set()
    for index, sample in enumerate(samples):
        for key in (("writer", sample.writer_id), ("source", sample.source_id),
                    ("exact", sample.fingerprint), ("original", sample.original_fingerprint)):
            if not key[1]:
                continue
            if key in keys:
                other = keys[key]
                union(index, other)
                if key[0] in {"exact", "original"} and (index, other) not in exact_pairs:
                    problems.append((index, other, "duplicate_image"))
                    exact_pairs.add((index, other))
            else:
                keys[key] = index
        if sample.dhash is not None and radius is not None:
            for other in hashes.neighbors(sample.dhash, radius):
                union(index, other)
                if sample.fingerprint != samples[other].fingerprint and (index, other) not in exact_pairs:
                    problems.append((index, other, "near_duplicate_image"))
            hashes.add(sample.dhash, index)

    groups = defaultdict(list)
    for index, sample in enumerate(samples):
        groups[find(index)].append(sample)

    issues = [issue(code, f"{samples[a].id} ↔ {samples[b].id}") for a, b, code in problems]
    used = Counter()
    pending = []
    target = {split: len(samples)*ratios[split] for split in SPLITS if ratios[split]}
    for members in groups.values():
        declared = {sample.source_split for sample in members if sample.source_split}
        group_id = min(sample.id for sample in members)
        for sample in members:
            sample.group_id = group_id
        if len(declared) > 1:
            issues.append(issue("source_split_leakage", f"{group_id}: {', '.join(sorted(declared))}"))
        if preserve and len(declared) == 1 and (split := next(iter(declared))) in target:
            for sample in members:
                sample.split = split
            used[split] += len(members)
        else:
            pending.append(members)

    random.Random(seed).shuffle(pending)
    pending.sort(key=len, reverse=True)
    for members in pending:
        split = min(target, key=lambda key: (used[key] / target[key], -target[key]))
        used[split] += len(members)
        for sample in members:
            sample.split = split
    return issues


def report(samples, classes, global_issues, confidence, duplicate_iou):
    by_class = Counter()
    by_split = Counter()
    by_origin = Counter()
    by_review = Counter()
    notes = [dict(problem, sample_id=None) for problem in global_issues]
    actual_groups = defaultdict(set)
    for sample in samples:
        by_split[sample.split] += 1
        actual_groups[sample.group_id or sample.id].add(sample.split)
        by_class.update(classes.get(box.class_id, str(box.class_id)) for box in sample.boxes)
        by_origin.update(box.origin for box in sample.boxes)
        by_review.update(box.review_status for box in sample.boxes)
        notes.extend(dict(problem, sample_id=sample.id) for problem in inspect(sample, classes, confidence, duplicate_iou))
    for key, splits in actual_groups.items():
        if len(splits) > 1:
            notes.append(dict(issue("export_split_leakage", key), sample_id=None))
    return {
        "images": len(samples), "boxes": sum(by_class.values()),
        "writers": len({sample.writer_id for sample in samples if sample.writer_id}),
        "groups": len(actual_groups), "by_class": dict(by_class), "by_split": dict(by_split),
        "by_origin": dict(by_origin), "by_review": dict(by_review),
        "by_issue": dict(Counter(note["code"] for note in notes)), "issues": notes,
    }
