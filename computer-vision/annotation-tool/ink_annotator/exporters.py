import json
import math
import shutil
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

import cv2
import pandas as pd
import yaml
from PIL import Image

from .imaging import read_image, write_image
from .quality import BLOCKING, report
from .recognition import crop
from .schema import COLORS, SPLITS, class_map, inside, issue

EXPORTS = ("yolo", "coco", "roboflow", "trocr", "csv", "jsonl")
TEXT_FIELDS = ("image_path", "source_image", "writer_id", "question_id", "bounding_box",
               "recognized_text", "ground_truth_text", "ground_truth_origin", "confidence", "review_status", "split",
               "text_type", "region_role", "exam_id", "template_version", "submission_id", "page_number")


def annotate_image(image, boxes, classes):
    output = image.copy()
    thickness = max(2, min(8, round(image.shape[1] / 550)))
    font_scale = max(.48, thickness * .27)
    for index, box in enumerate(boxes, 1):
        if not all(math.isfinite(value) for value in box.xyxy):
            continue
        name = classes.get(box.class_id, f"ID {box.class_id}")
        color = COLORS.get(name, "#0891B2")
        bgr = tuple(int(color[i:i+2], 16) for i in (5, 3, 1))
        x0, y0, x1, y1 = map(round, box.xyxy)
        w, h = output.shape[1], output.shape[0]
        x0, y0, x1, y1 = [max(0, min(cap-1, value)) for value, cap in zip((x0, y0, x1, y1), (w, h, w, h))]
        if x1 <= x0 or y1 <= y0:
            continue
        cv2.rectangle(output, (x0, y0), (x1, y1), bgr, thickness)
        label = str(index)
        weight = max(1, thickness // 3)
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, weight)
        pad = 2 * thickness
        left = max(0, x0-tw-2*pad)
        top = min(y0, max(0, h-th-baseline-2*pad))
        cv2.rectangle(output, (left, top), (left+tw+2*pad, top+th+baseline+2*pad), bgr, -1)
        foreground = (20, 20, 20) if color == "#FACC15" else (255, 255, 255)
        cv2.putText(output, label, (left+pad, top+th+pad), cv2.FONT_HERSHEY_SIMPLEX, font_scale,
                    foreground, weight, cv2.LINE_AA)
    return output


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def summarize(project, samples=None):
    if samples is None:
        samples = project.samples()
    metadata = project.metadata()
    result = report(samples, class_map(metadata["classes"]), metadata.get("issues", []),
                    metadata["confidence_threshold"], metadata["duplicate_iou"])
    blocked = {dataset for dataset, rights in metadata.get("provenance", {}).items()
               if rights.get("training_status") == "rights_review"}
    withheld = [dict(issue("training_rights_unverified", sample.dataset), sample_id=sample.id)
                for sample in samples if sample.dataset in blocked]
    if withheld:
        result["by_issue"]["training_rights_unverified"] = len(withheld)
        result["issues"].extend(withheld)
    return result


def yolo_row(box, width, height):
    x0, y0, x1, y1 = box.xyxy
    coords = ((x0+x1)/(2*width), (y0+y1)/(2*height), (x1-x0)/width, (y1-y0)/height)
    return f"{box.class_id} " + " ".join(f"{value:.14g}" for value in coords) + "\n"


def write_yolo(root, project, samples, classes, *, link_images=False):
    root.mkdir()
    for split in SPLITS:
        for kind in ("images", "labels"):
            (root / split / kind).mkdir(parents=True)
    yaml_data = {"train": "train/images", "val": "valid/images", "test": "test/images",
                 "nc": len(classes), "names": list(classes.values())}
    (root / "data.yaml").write_text(yaml.safe_dump(yaml_data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    for sample in samples:
        name = Path(sample.image_path).name
        source = project.root / sample.image_path
        destination = root / sample.split / "images" / name
        if link_images:
            destination.hardlink_to(source)
        else:
            shutil.copyfile(source, destination)
        label = root / sample.split / "labels" / Path(name).with_suffix(".txt")
        label.write_text("".join(yolo_row(box, sample.width, sample.height) for box in sample.boxes), encoding="utf-8")


def write_coco(root, project, samples, classes):
    records = {"images": [], "annotations": [],
               "categories": [{"id": number+1, "name": name} for number, name in classes.items()]}
    for split in SPLITS:
        (root / split / "images").mkdir(parents=True)
    for index, sample in enumerate(samples, 1):
        relative = Path(sample.split) / sample.image_path
        shutil.copyfile(project.root / sample.image_path, root / relative)
        records["images"].append({"id": index, "file_name": relative.as_posix(), "width": sample.width,
                                  "height": sample.height, "writer_id": sample.writer_id,
                                  "source_id": sample.source_id, "split": sample.split,
                                  "exam_id": sample.exam_id, "template_version": sample.template_version,
                                  "submission_id": sample.submission_id, "page_number": sample.page_number,
                                  "template_image_path": sample.template_image_path,
                                  "question_ids": sample.question_ids})
        for box in sample.boxes:
            x0, y0, x1, y1 = box.xyxy
            records["annotations"].append({
                "id": len(records["annotations"])+1, "image_id": index, "category_id": box.class_id+1,
                "bbox": [x0, y0, x1-x0, y1-y0], "area": (x1-x0)*(y1-y0), "iscrowd": 0,
                "question_id": box.question_id, "ground_truth_text": box.ground_truth_text,
                "text_type": box.text_type, "region_role": box.region_role,
            })
    write_json(root / "annotations.json", records)


def validate_roboflow(path):
    with ZipFile(path) as archive:
        infos = archive.infolist()
        names = {entry.filename for entry in infos if not entry.is_dir()}
        if (len(infos) > 100_000 or sum(entry.file_size for entry in infos) > 8_000_000_000
                or path.stat().st_size > 8_000_000_000):
            raise ValueError("ZIP exceeds documented Roboflow limits")
        if any(entry.flag_bits & 1 for entry in infos):
            raise ValueError("Encrypted ZIP entries are unsupported")
        if (len({entry.filename for entry in infos}) != len(infos)
                or any(PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts
                       or "\\" in name or ":" in name for name in names)):
            raise ValueError("Unexpected ZIP member paths")
        if bad := archive.testzip():
            raise ValueError(f"ZIP CRC failure: {bad}")
        if "data.yaml" not in names:
            raise ValueError("ZIP requires a root data.yaml")
        config = yaml.safe_load(archive.read("data.yaml"))
        classes = class_map(config["names"])
        if (config.get("nc", len(classes)) != len(classes)
                or any(config.get(key) != f"{split}/images" for key, split in
                       (("train", "train"), ("val", "valid"), ("test", "test")))):
            raise ValueError("data.yaml class count or split paths are inconsistent")
        images = Counter()
        boxes = 0
        used = {"data.yaml"}
        for name in sorted(names):
            parts = PurePosixPath(name).parts
            if len(parts) != 3 or parts[0] not in SPLITS or parts[1] != "images":
                continue
            if archive.getinfo(name).file_size > 30_000_000:
                raise ValueError(f"Roboflow image size limit exceeded: {name}")
            with archive.open(name) as stream, Image.open(stream) as photo:
                if (photo.format not in {"PNG", "JPEG", "WEBP", "BMP"} or max(photo.size) > 16_384
                        or math.prod(photo.size) > 178_956_970):
                    raise ValueError(f"Unsupported image format or dimensions: {name}")
                photo.verify()
            label = str(PurePosixPath(parts[0], "labels", parts[2]).with_suffix(".txt"))
            if label not in names:
                raise ValueError(f"Missing label: {label}")
            for row in archive.read(label).decode("utf-8").splitlines():
                category, cx, cy, width, height = row.split()
                cx, cy, width, height = map(float, (cx, cy, width, height))
                epsilon = 1e-9
                if (int(category) not in classes or not all(map(math.isfinite, (cx, cy, width, height)))
                        or not (0 < width <= 1 and 0 < height <= 1
                                and -epsilon <= cx-width/2 <= cx+width/2 <= 1+epsilon
                                and -epsilon <= cy-height/2 <= cy+height/2 <= 1+epsilon)):
                    raise ValueError(f"Invalid normalized label in {label}: {row}")
                boxes += 1
            used.update((name, label))
            images[parts[0]] += 1
        if not images or used != names:
            raise ValueError("ZIP must contain images and matching labels only")
        return {"images": sum(images.values()), "by_split": dict(images), "boxes": boxes,
                "classes": list(classes.values()), "verified": "local"}


def export_project(project, destination, formats=EXPORTS, include_pending=False, preview_limit=20):
    formats = set(formats)
    if not formats <= set(EXPORTS):
        raise ValueError(f"Unknown export formats: {formats-set(EXPORTS)}")
    if preview_limit < 0:
        raise ValueError("preview_limit must be non-negative")
    destination = destination.resolve()
    if destination.exists():
        raise ValueError(f"Choose a new export path: {destination}")
    samples = project.samples()
    summary = summarize(project, samples)
    if summary["by_issue"].get("export_split_leakage"):
        raise ValueError("The project contains cross-split groups")
    classes = class_map(project.metadata()["classes"])
    blocking = {entry["sample_id"] for entry in summary["issues"] if entry["code"] in BLOCKING}
    rights_withheld = {entry["sample_id"] for entry in summary["issues"]
                       if entry["code"] == "training_rights_unverified"}
    detection = [
        sample for sample in samples if sample.id not in blocking and
        (sample.reviewed_empty or (sample.boxes and (include_pending or all(
            box.review_status == "approved" for box in sample.boxes
        ))))
    ]
    summary["export_eligible_images"] = len(detection)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ink-export-", dir=destination.parent) as tmp:
        root = Path(tmp) / "output"
        root.mkdir()
        if {"yolo", "roboflow"} & formats:
            yolo = root / "yolo" if "yolo" in formats else Path(tmp) / "yolo"
            write_yolo(yolo, project, detection, classes)
            if "roboflow" in formats and detection:
                zipped = root / "roboflow.zip"
                with ZipFile(zipped, "w", ZIP_DEFLATED, compresslevel=1) as archive:
                    for path in sorted(yolo.rglob("*")):
                        if path.is_file():
                            archive.write(path, path.relative_to(yolo).as_posix())
                summary["roboflow"] = validate_roboflow(zipped)
            elif "roboflow" in formats:
                summary["roboflow"] = {"verified": "no_eligible_images"}
        if "coco" in formats:
            write_coco(root / "coco", project, detection, classes)
        if {"trocr", "csv", "jsonl"} & formats:
            text_rows = write_crops(root, project, [sample for sample in samples if sample.id not in rights_withheld],
                                    classes, blocking, "trocr" in formats)
            summary["recognition_crops"] = len(text_rows)
            if "csv" in formats:
                rows = [dict(row, bounding_box=json.dumps(row["bounding_box"])) for row in text_rows]
                pd.DataFrame(rows, columns=TEXT_FIELDS).to_csv(root / "recognition.csv", index=False, encoding="utf-8")
            if "jsonl" in formats:
                write_jsonl(root / "recognition.jsonl", text_rows)
        for sample in [sample for sample in samples if sample.id not in rights_withheld][:preview_limit]:
            image, _ = read_image(project.root / sample.image_path)
            write_image(root / "previews" / Path(sample.image_path).name, annotate_image(image, sample.boxes, classes))
        write_json(root / "report.json", summary)
        pd.DataFrame(summary["issues"], columns=["sample_id", "code", "detail", "box_index"]).to_csv(
            root / "qa_issues.csv", index=False, encoding="utf-8")
        if destination.exists():
            raise ValueError(f"Another process created the export path: {destination}")
        root.rename(destination)
    return summary


def write_crops(root, project, samples, classes, blocking, training):
    line_id = next((key for key, name in classes.items() if name == "handwritten_line"), None)
    records = []
    metadata = {split: [] for split in SPLITS}
    for sample in samples:
        image = None
        for index, box in enumerate(sample.boxes):
            if box.class_id != line_id or not inside(box.xyxy, sample.width, sample.height):
                continue
            if image is None:
                image, _ = read_image(project.root / sample.image_path)
            name = f"{Path(sample.image_path).stem}-{index+1:04d}.png"
            # Source text remains separate even if the model produced a suggestion.
            eligible = (box.review_status == "approved" and bool(box.ground_truth_text)
                        and sample.id not in blocking)
            split = "validation" if sample.split == "valid" else sample.split
            path = Path("trocr") / split / name if eligible and training else Path("crops") / sample.split / name
            write_image(root / path, crop(image, box.xyxy))
            if eligible and training:
                metadata[sample.split].append({"file_name": name, "text": box.ground_truth_text})
            records.append({
                "image_path": path.as_posix(), "source_image": sample.id, "source_id": sample.source_id,
                "writer_id": sample.writer_id, "question_id": box.question_id,
                "bounding_box": list(box.xyxy), "recognized_text": box.recognized_text,
                "ground_truth_text": box.ground_truth_text, "confidence": box.text_confidence,
                "ground_truth_origin": (box.ground_truth_origin or box.origin) if box.ground_truth_text else None,
                "review_status": "approved" if eligible else "pending", "split": sample.split,
                "text_type": box.text_type, "region_role": box.region_role,
                "exam_id": sample.exam_id, "template_version": sample.template_version,
                "submission_id": sample.submission_id, "page_number": sample.page_number,
            })
    for split, rows in metadata.items():
        if rows:
            name = "validation" if split == "valid" else split
            write_jsonl(root / "trocr" / name / "metadata.jsonl", rows)
    return records
