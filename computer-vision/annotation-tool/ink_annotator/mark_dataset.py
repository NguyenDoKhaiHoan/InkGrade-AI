"""Pen-mark manifest, review gates and interchange exports."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile

import cv2
import numpy as np
import yaml

from .dataset_isolation import ImageIndex
from .imaging import fingerprints, read_image


CLASSES = ("circle_mark", "tick_mark", "cross_out_mark", "underline_mark", "other_mark")
SCHEMA = "inkgrade.pen-marks.1"
SPLITS = {"train", "val", "test"}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)


def file_in(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Invalid dataset file: {relative}")
    return path


def rle(mask):
    bits = (mask.ravel(order="F") != 0).astype(np.uint8)
    edges = np.flatnonzero(np.diff(bits)) + 1
    runs = np.diff(np.r_[0, edges, bits.size]).tolist()
    return {"size": list(mask.shape), "counts": ([0] if bits[0] else []) + runs}


def from_rle(value, shape):
    counts = value["counts"]
    if (tuple(value["size"]) != shape or not counts or any(type(n) is not int or n < 0 for n in counts)
            or sum(counts) != shape[0] * shape[1]):
        raise ValueError("Mask RLE does not match its geometry")
    values = np.repeat(np.arange(len(counts), dtype=np.uint8) % 2, counts)
    return np.ascontiguousarray(values.reshape(shape, order="F"))


def mask_instance(mask, name, **metadata):
    x, y, width, height = cv2.boundingRect(mask.astype(np.uint8))
    if not width or not height:
        raise ValueError("Empty pen mask")
    return {**metadata, "class": name, "bbox": [x, y, x+width, y+height],
            "mask": rle(mask[y:y+height, x:x+width])}


def rasterize(item, width, height):
    x0, y0, x1, y1 = item["bbox"]
    if any(type(x) is not int for x in (x0, y0, x1, y1)) or not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("Invalid pen-mark bounding box")
    if "mask" in item:
        mask = from_rle(item["mask"], (y1-y0, x1-x0))
        if cv2.boundingRect(mask) != (0, 0, x1-x0, y1-y0):
            raise ValueError("Pen mask is empty or lacks a tight bounding box")
        return mask
    polygon = item.get("polygon")
    if polygon is None:
        return None
    points = np.asarray(polygon, dtype=float)
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 3 or not np.isfinite(points).all()
            or np.any(points < [x0, y0]) or np.any(points >= [x1, y1])):
        raise ValueError("Polygon must contain at least three points inside its box")
    points = np.rint(points - [x0, y0]).astype(np.int32)
    if np.any(points < 0) or np.any(points >= [x1-x0, y1-y0]) or cv2.contourArea(points) < .5:
        raise ValueError("Degenerate pen polygon")
    if len(np.unique(points, axis=0)) != len(points) or _crossed_polygon(points):
        raise ValueError("Pen polygon must be a simple boundary with no crossing edges")
    mask = np.zeros((y1-y0, x1-x0), dtype=np.uint8)
    cv2.fillPoly(mask, [points], 1)
    return mask


def _crossed_polygon(points):
    def direction(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])

    points = points.astype(np.int64)
    edges = list(zip(points, np.roll(points, -1, axis=0), strict=True))
    for i, (a, b) in enumerate(edges):
        for j in range(i+2, len(edges)):
            if i == 0 and j == len(edges)-1:
                continue
            c, d = edges[j]
            if np.any(np.maximum(np.minimum(a, b), np.minimum(c, d)) > np.minimum(np.maximum(a, b), np.maximum(c, d))):
                continue
            if (direction(a, b, c)*direction(a, b, d) <= 0 and direction(c, d, a)*direction(c, d, b) <= 0):
                return True
    return False


def _validate_page(page, root, purpose, segmentation):
    if page["split"] not in SPLITS or page["kind"] != "direct_mcq" or page["domain"] not in {"synthetic", "real"}:
        raise ValueError("Unknown split, domain or non-MCQ paper")
    if page["domain"] == "synthetic" and (page["status"] != "authored" or purpose == "independent"):
        raise ValueError("Synthetic pages are authored development material")
    if page["domain"] == "real" and (page["status"] != "approved" or not page.get("reviewer")):
        raise ValueError("Real pen annotations require completed human review")
    if purpose == "independent" and page["split"] != "test":
        raise ValueError("Independent evaluation expects a frozen test partition")
    if not all(page.get(key) is True for key in ("rights_verified", "privacy_reviewed", "coverage_complete")):
        raise ValueError("Rights, privacy and full annotation coverage must be confirmed")
    if not all(page.get(key) for key in ("source_id", "template_id", "licence", "permission", "provenance")):
        raise ValueError("Missing licence, permission or source grouping")
    file = file_in(root, page["image"])
    if sha256(file.read_bytes()).hexdigest() != page["sha256"]:
        raise ValueError("Image fingerprint mismatch")
    image, orientation = read_image(file)
    if orientation != 1 or image.shape[:2] != (page["height"], page["width"]):
        raise ValueError("Declared dimensions differ or orientation was not normalized")
    ids = set()
    for item in page["instances"]:
        if item["class"] not in CLASSES or not item.get("id") or item["id"] in ids:
            raise ValueError("Invalid class or duplicate mark ID")
        ids.add(item["id"])
        if rasterize(item, page["width"], page["height"]) is None and segmentation:
            raise ValueError("Segmentation requires a mask or reviewed polygon for each mark")
    return fingerprints(image)


def check_manifest(manifest, root, *, purpose="development", segmentation=False):
    if manifest.get("schema") != SCHEMA or purpose not in {"development", "training", "independent"}:
        raise ValueError("Unsupported pen-mark protocol")
    errors, warnings = [], []
    images, groups, seen = defaultdict(ImageIndex), {}, set()
    counts, splits, domains = Counter(), Counter(), Counter()
    for page in manifest["pages"]:
        name = page.get("id", "unnamed")
        try:
            if name in seen or not name:
                raise ValueError("Duplicate page ID")
            seen.add(name)
            fingerprint = _validate_page(page, root, purpose, segmentation)
            split = page["split"]
            for part, index in images.items():
                exact, near = index.compare(fingerprint, 3)
                if exact or (near and part != split):
                    errors.append(f"{name}: duplicate or cross-split near duplicate: {sorted(exact | near)}")
                elif near:
                    warnings.append(f"{name}: within-split near duplicate: {sorted(near)}")
            images[split].add(fingerprint, name)
            for axis in ("source_id", "template_id", "writer_id"):
                if page.get(axis) and groups.setdefault((axis, page[axis]), split) != split:
                    errors.append(f"{name}: cross-split {axis} {page[axis]}")
            splits[split] += 1
            domains[page["domain"]] += 1
            counts.update(item["class"] for item in page["instances"])
        except (TypeError, ValueError, KeyError, OSError) as error:
            errors.append(f"{name}: {error}")
    if not splits:
        errors.append("No eligible pages")
    if purpose == "training" and not {"train", "val"} <= splits.keys():
        errors.append("Training requires disjoint train and validation pages")
    if purpose == "independent" and manifest.get("isolation_verified") is not True:
        errors.append("Independent test inventory must be compared against training and development")
    for name in CLASSES:
        if not counts[name]:
            warnings.append(f"Class absent: {name}")
    if counts and max(counts.values()) > 5 * min(counts.values()):
        warnings.append("Class imbalance exceeds 5 to 1 among present classes")
    return {"status": "blocked" if errors else "passed", "purpose": purpose, "pages_by_split": dict(splits),
            "pages_by_domain": dict(domains), "classes": {name: counts[name] for name in CLASSES},
            "real_test_pages": sum(page.get("domain") == "real" and page.get("split") == "test" for page in
                                   manifest["pages"]) if not errors else 0,
            "errors": errors, "warnings": warnings}


def validate_v2(manifest, root, *, purpose="training"):
    """Check the base-template registry and authored mark-to-answer consistency."""
    report = check_manifest(manifest, root, purpose=purpose, segmentation=True)
    if manifest.get("revision") != "v2":
        report["errors"].append("Expected a V2 synthetic manifest")
    bases = {}
    for item in manifest.get("templates", []):
        try:
            if (item["id"] in bases or item["split"] not in SPLITS or not item.get("layout") or
                    sha256(file_in(root, item["path"]).read_bytes()).hexdigest() != item["sha256"]):
                raise ValueError("Invalid or duplicate base template")
            if any(base["sha256"] == item["sha256"] and base["split"] != item["split"] for base in bases.values()):
                raise ValueError("Identical base template across splits")
            bases[item["id"]] = item
        except (OSError, ValueError, KeyError, TypeError) as error:
            report["errors"].append(f"Template: {error}")
    states, mark_sizes = Counter(), Counter()
    for page in manifest["pages"]:
        try:
            base = bases[page["template_id"]]
            if base["split"] != page["split"] or base["sha256"] != page["base_template_sha256"]:
                raise ValueError("Augmented page must belong to its original template split")
            if sha256(file_in(root, page["reference"]).read_bytes()).hexdigest() != page["reference_sha256"]:
                raise ValueError("Paired blank fingerprint mismatch")
            w, h = page["width"], page["height"]
            questions = page["questions"]
            ids = {question["question_id"] for question in questions}
            if not questions or len(ids) != len(questions):
                raise ValueError("Missing or duplicated question IDs")
            marks = defaultdict(list)
            for item in page["instances"]:
                if item["question_id"] not in ids or item.get("option_label") not in {None, *"ABCD"}:
                    raise ValueError("A pen mark refers to a missing question or option")
                marks[item["question_id"]].append(item)
                a, b, c, d = item["bbox"]
                mark_sizes["native_bbox_area_below_1024" if (c-a)*(d-b) < 1024 else "native_bbox_area_at_least_1024"] += 1
            for q in questions:
                layout = q["options"]
                if len(layout) != 4 or {option["label"] for option in layout} != set("ABCD"):
                    raise ValueError("Each authored question requires one of each option")
                for box in [q["question_bbox"], *(o[key] for o in layout for key in ("bbox", "label_bbox"))]:
                    x, y, r, b = box
                    if not (0 <= x < r <= w and 0 <= y < b <= h):
                        raise ValueError("Invalid authored option or prompt box")
                question_marks = marks[q["question_id"]]
                positive = {m["option_label"] for m in question_marks if m["class"] in {"circle_mark", "tick_mark"}}
                canceled = {m["option_label"] for m in question_marks if m["class"] == "cross_out_mark"}
                unclear = {m["option_label"] for m in question_marks if m["class"] == "other_mark"} - {None}
                survivors = (positive-canceled)-{None}
                state = "ambiguous" if unclear else "blank" if not survivors else (
                    "answered" if len(survivors) == 1 else "multiple_selected")
                if (q["answer_state"] != state or q["selected_options"] != ([] if unclear else sorted(survivors)) or
                        set(q["canceled_options"]) != canceled or set(q["ambiguous_options"]) != unclear):
                    raise ValueError(f"Question {q['question_id']} has inconsistent mark and answer labels")
                states[state] += 1
        except (OSError, ValueError, KeyError, TypeError) as error:
            report["errors"].append(f"{page.get('id')}: {error}")
    report.update(status="blocked" if report["errors"] else "passed", templates=len(bases),
                  answer_states=dict(states), mark_sizes=dict(mark_sizes))
    return report


def finalize_review(page, instances, reviewer, *, coverage_complete):
    if page["domain"] != "real" or not reviewer.strip() or not coverage_complete:
        raise ValueError("Approve a real page only after reviewing complete coverage")
    if page.get("rights_verified") is not True or page.get("privacy_reviewed") is not True or not page.get("permission"):
        raise ValueError("Record data rights and privacy review before approving training or evaluation labels")
    if len({item.get("id") for item in instances}) != len(instances) or any(not item.get("id") for item in instances):
        raise ValueError("Reviewed marks must have unique stable IDs")
    for item in instances:
        if item["class"] not in CLASSES:
            raise ValueError("Unknown pen class")
        rasterize(item, page["width"], page["height"])
    return {**page, "instances": instances, "status": "approved", "reviewer": reviewer.strip(),
            "coverage_complete": True}


def _join_polygon(first, second):
    delta = first[:, None, :] - second[None, :, :]
    i, j = np.unravel_index(np.argmin(np.sum(delta**2, axis=2)), delta.shape[:2])
    other = np.vstack((second[j:], second[:j+1]))
    return np.vstack((first[:i+1], other, first[i:]))


def yolo_polygon(mask):
    """Connect contour paths for YOLO; COCO keeps the original mask pixels."""
    scale = 3
    grid = np.repeat(np.repeat(mask, scale, axis=0), scale, axis=1)
    contours, hierarchy = cv2.findContours(grid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    paths = []
    for index, contour in enumerate(contours):
        if hierarchy[0][index][3] >= 0:
            continue
        path = contour[:, 0, :]
        for child, links in zip(contours, hierarchy[0], strict=True):
            if links[3] == index:
                path = _join_polygon(path, child[:, 0, :])
        paths.append(path)
    if not paths:
        raise ValueError("Empty YOLO segmentation path")
    path = paths[0]
    for part in paths[1:]:
        path = _join_polygon(path, part)
    return (path.astype(np.float32)+.5)/scale


def polygon_mask_approximation(mask, path):
    scale = 3
    grid = np.zeros((mask.shape[0]*scale, mask.shape[1]*scale), dtype=np.uint8)
    coords = np.rint(path*scale-.5).astype(np.int32)
    cv2.fillPoly(grid, [coords], 1)
    return grid[1::scale, 1::scale]


def export(manifest, root, output, fmt, *, purpose="development"):
    gate = check_manifest(manifest, root, purpose=purpose, segmentation=fmt == "yolo-seg")
    if gate["status"] != "passed":
        raise ValueError("Quality gate blocked export: " + "; ".join(gate["errors"]))
    output.mkdir(parents=True, exist_ok=False)
    coco = {"images": [], "annotations": [], "categories": [
        {"id": i+1, "name": name} for i, name in enumerate(CLASSES)]}
    approximation = []
    for index, page in enumerate(manifest["pages"], 1):
        width, height = page["width"], page["height"]
        source = file_in(root, page["image"])
        dest = Path("images") / page["split"] / f"{index:06d}{source.suffix.lower()}"
        (output / dest).parent.mkdir(parents=True, exist_ok=True)
        copyfile(source, output / dest)
        coco["images"].append({"id": index, "file_name": dest.as_posix(), "width": width, "height": height,
                               "split": page["split"]})
        lines = []
        for item in page["instances"]:
            category = CLASSES.index(item["class"])
            x, y, x1, y1 = item["bbox"]
            w, h = x1-x, y1-y
            if fmt == "yolo-det":
                coords = [(x+x1)/2/width, (y+y1)/2/height, w/width, h/height]
            elif fmt == "yolo-seg":
                mask = rasterize(item, width, height)
                poly = yolo_polygon(mask)
                patch = polygon_mask_approximation(mask, poly)
                overlap = np.count_nonzero(patch & mask) / np.count_nonzero(patch | mask)
                approximation.append({"page": page["id"], "mark": item["id"], "mask_iou": float(overlap)})
                coords = ((poly + [x, y]) / [width, height]).ravel()
            else:
                mask = rasterize(item, width, height)
                segment = []
                area = w*h
                if mask is not None:
                    full = np.zeros((height, width), dtype=np.uint8)
                    full[y:y1, x:x1] = mask
                    segment, area = rle(full), int(mask.sum())
                coco["annotations"].append({"id": len(coco["annotations"])+1, "image_id": index,
                    "category_id": category+1, "bbox": [x, y, w, h], "segmentation": segment,
                    "area": area, "iscrowd": 0})
                continue
            lines.append(f"{category} " + " ".join(f"{n:.8f}" for n in coords))
        if fmt != "coco":
            label = output / "labels" / page["split"] / f"{index:06d}.txt"
            label.parent.mkdir(parents=True, exist_ok=True)
            label.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if fmt == "coco":
        save(output / "annotations.json", coco)
    else:
        names = {split: f"images/{split}" for split in sorted(gate["pages_by_split"])}
        (output / "data.yaml").write_text(yaml.safe_dump({**names, "names": list(CLASSES)}), encoding="utf-8")
    if approximation:
        save(output / "polygon-approximation.json", approximation)
    save(output / "quality-gate.json", gate)
    return gate


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("--purpose", choices=("development", "training", "independent"), default="development")
    cli.add_argument("--export", choices=("yolo-det", "yolo-seg", "coco"))
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    manifest = load(args.manifest)
    if args.export:
        if not args.output:
            cli.error("--export needs --output")
        result = export(manifest, args.manifest.parent, args.output, args.export, purpose=args.purpose)
    else:
        result = (validate_v2 if manifest.get("revision") == "v2" else check_manifest)(
            manifest, args.manifest.parent, purpose=args.purpose)
        if args.output:
            save(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["status"] == "blocked":
        cli.exit(2)


if __name__ == "__main__":
    main()
