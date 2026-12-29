"""Fail-closed checks for training exports against an immutable benchmark."""
import json
from pathlib import Path

import numpy as np
import yaml

from .exporters import summarize, yolo_row
from .imaging import fingerprints, read_image
from .quality import BLOCKING
from .recognition import crop
from .schema import class_map
from .store import Project

GROUP_FIELDS = ("writer_id", "source_id", "group_id", "fingerprint", "original_fingerprint")


def load_training_context(source_project, benchmark_manifest):
    project = Project(Path(source_project))
    samples = project.samples()
    by_id = {sample.id: sample for sample in samples}
    manifest = json.loads(Path(benchmark_manifest).read_text(encoding="utf-8"))
    if not isinstance(manifest, list) or not manifest:
        raise ValueError("Benchmark manifest must be a non-empty list")
    held_out = set()
    for row in manifest:
        sample = by_id.get(row["sample_id"])
        if sample is None or sample.image_path != row["image_path"]:
            raise ValueError("Benchmark provenance does not match the source project")
        if not any(list(box.xyxy) == row["box"] and box.ground_truth_text == row["ground_truth_text"]
                   for box in sample.boxes):
            raise ValueError("Benchmark annotation does not match the source project")
        held_out.add(sample.id)
    # Transitive closure: another page by the same writer is also held out.
    changed = True
    while changed:
        changed = False
        keys = {(field, getattr(sample, field)) for sample in samples if sample.id in held_out
                for field in GROUP_FIELDS if getattr(sample, field)}
        for sample in samples:
            if sample.id not in held_out and any(
                    (field, getattr(sample, field)) in keys for field in GROUP_FIELDS):
                held_out.add(sample.id)
                changed = True
    qa = summarize(project, samples)
    if qa["by_issue"].get("export_split_leakage"):
        raise ValueError("Source project contains cross-split groups")
    blocking = {issue["sample_id"] for issue in qa["issues"] if issue["code"] in BLOCKING}
    return project, by_id, held_out, blocking


def export_context(source_project, benchmark_manifest, benchmark_project):
    if benchmark_project is None:
        return load_training_context(source_project, benchmark_manifest)

    from .dataset_isolation import FIXED_CVL_SHA256, audit

    result = audit(source_project, benchmark_project, benchmark_manifest, expected_sha256=FIXED_CVL_SHA256)
    if not result["candidate_images"] or result["status"] != "no_detected_overlap_audit_only":
        findings = result["findings"]
        first = next(iter(findings), None)
        codes = ", ".join(sorted(findings[first])) if first else "empty candidate project"
        raise ValueError(f"Independent benchmark audit blocked: {codes}" + (f" ({first})" if first else ""))
    project = Project(Path(source_project))
    return project, {sample.id: sample for sample in project.samples()}, set(), set()


def check_sample(sample, split, held_out, blocking):
    if sample.id in held_out:
        raise ValueError(f"Benchmark overlap: {sample.id} ({split}); source/writer/duplicate group is held out")
    if sample.split != split:
        raise ValueError(f"Export split differs from source project: {sample.id}")
    if sample.id in blocking:
        raise ValueError(f"Source annotation or training rights blocked by QA: {sample.id}")


def assert_same_image(path, expected):
    actual, _ = read_image(path)
    if actual.shape != expected.shape or not np.array_equal(actual, expected):
        raise ValueError(f"Export image does not match its source: {path}")
    return actual


def validate_recognition_export(root, splits, source_project, benchmark_manifest, *, benchmark_project=None):
    """Validate train/validation crop provenance, content, QA and benchmark exclusion."""
    root = Path(root)
    project, by_id, held_out, blocking = export_context(source_project, benchmark_manifest, benchmark_project)
    if benchmark_project is not None and set(splits) != {"train", "valid", "test"}:
        raise ValueError("Independent recognition export requires train, validation and test splits")
    export_root = root / "recognition" if (root / "recognition").is_dir() else root
    provenance_file = export_root / "recognition.jsonl"
    if not provenance_file.is_file():
        raise ValueError(f"Recognition provenance required: {provenance_file}")
    provenance_rows = [json.loads(line) for line in provenance_file.read_text(encoding="utf-8").splitlines()
                       if line.strip()]
    provenance = {row["image_path"]: row for row in provenance_rows}
    if len(provenance) != len(provenance_rows):
        raise ValueError("Duplicate recognition provenance paths")
    counts = {}
    seen = set()
    classes = class_map(project.metadata()["classes"])
    export_rows = set()
    last_image_path, image = None, None
    for split, (rows, directory) in splits.items():
        if not rows:
            raise ValueError(f"Empty recognition split: {split}")
        for row in rows:
            path = (directory / row["file_name"]).resolve()
            if not path.is_relative_to(directory.resolve()) or not path.is_file():
                raise ValueError(f"Invalid or missing crop: {path}")
            if not isinstance(row.get("text"), str) or not row["text"].strip():
                raise ValueError(f"Empty transcript: {path}")
            relative = path.relative_to(export_root.resolve()).as_posix()
            source = provenance.get(relative)
            if source is None or source.get("source_image") not in by_id:
                raise ValueError(f"Unknown crop provenance: {relative}")
            sample = by_id[source["source_image"]]
            check_sample(sample, split, held_out, blocking)
            if (source.get("split") != split or source.get("writer_id") != sample.writer_id
                    or source.get("review_status") != "approved"
                    or source.get("ground_truth_text") != row["text"]):
                raise ValueError(f"Crop metadata differs from approved source: {relative}")
            if benchmark_project is not None and source.get("source_id") != sample.source_id:
                raise ValueError(f"Crop page ID differs from its source: {relative}")
            boxes = [box for box in sample.boxes if list(box.xyxy) == source["bounding_box"]
                     and box.ground_truth_text == row["text"] and box.review_status == "approved"
                     and classes.get(box.class_id) == "handwritten_line"]
            if not boxes:
                raise ValueError(f"No approved source box for crop: {relative}")
            if sample.image_path != last_image_path:
                image, _ = read_image(project.root / sample.image_path)
                last_image_path = sample.image_path
            actual = assert_same_image(path, crop(image, boxes[0].xyxy))
            digest = fingerprints(actual)[0]
            if digest in seen:
                raise ValueError(f"Duplicate recognition crop: {relative}")
            seen.add(digest)
            export_rows.add(relative)
        counts[split] = len(rows)
    trainable_provenance = {path for path, row in provenance.items() if row.get("review_status") == "approved"}
    if benchmark_project is not None and export_rows != trainable_provenance:
        raise ValueError("Recognition provenance contains entries outside the declared splits")
    return counts


def validate_yolo_export(data, source_project, benchmark_manifest, *, benchmark_project=None):
    project, by_id, held_out, blocking = export_context(source_project, benchmark_manifest, benchmark_project)
    data = Path(data).resolve()
    config = yaml.safe_load(data.read_text(encoding="utf-8"))
    names = config.get("names")
    if names not in (["handwritten_line"], {0: "handwritten_line"}):
        raise ValueError("Text-line training requires only the handwritten_line class")
    root = Path(config.get("path", data.parent))
    if not root.is_absolute():
        root = data.parent / root
    by_name = {Path(sample.image_path).name: sample for sample in by_id.values()}
    if len(by_name) != len(by_id):
        raise ValueError("Ambiguous source image filenames")
    classes = class_map(project.metadata()["classes"])
    counts = {}
    splits = [("train", "train"), ("valid", "val")]
    if benchmark_project is not None:
        splits.append(("test", "test"))
    for split, key in splits:
        location = config.get(key)
        if not isinstance(location, str):
            raise TypeError("Gate requires directory-based split paths")
        directory = (root / location).resolve()
        images = sorted(path for path in directory.iterdir() if path.is_file())
        if not images:
            raise ValueError(f"Empty detection split: {split}")
        for path in images:
            sample = by_name.get(path.name)
            if sample is None:
                raise ValueError(f"Unknown detection image provenance: {path}")
            check_sample(sample, split, held_out, blocking)
            boxes = [box for box in sample.boxes if classes.get(box.class_id) == "handwritten_line"]
            if (not boxes and not sample.reviewed_empty) or any(box.review_status != "approved" for box in boxes):
                raise ValueError(f"Unapproved or incomplete detection annotations: {sample.id}")
            label = directory.parent / "labels" / path.with_suffix(".txt").name
            actual = [list(map(float, line.split())) for line in label.read_text(encoding="utf-8").splitlines()
                      if line.strip()]
            expected = [[0., *map(float, yolo_row(box, sample.width, sample.height).split()[1:])] for box in boxes]
            if len(actual) != len(expected) or any(
                    len(left) != 5 or not np.allclose(left, right, rtol=0, atol=1e-6)
                    for left, right in zip(actual, expected)):
                raise ValueError(f"Detection labels differ from source: {label}")
            image, _ = read_image(project.root / sample.image_path)
            assert_same_image(path, image)
        counts[split] = len(images)
    return counts
