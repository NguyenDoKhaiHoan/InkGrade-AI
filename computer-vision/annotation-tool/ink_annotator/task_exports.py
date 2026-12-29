import tempfile
from collections import Counter
from dataclasses import replace
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .exam_templates import load_template
from .exporters import (
    summarize,
    validate_roboflow,
    write_crops,
    write_json,
    write_jsonl,
    write_yolo,
)
from .imaging import read_image, write_image
from .quality import BLOCKING
from .recognition import crop
from .schema import REGION_ROLES, class_map


def english(sample):
    return sample.language.lower().replace("_", "-").split("-")[0] == "en"


def task_classes(classes, task):
    if task in {"text-detection", "text-classification", "exam-layout", "exam-matching"}:
        return list(classes)
    name = "printed_question" if task == "exam-printed-question" else "handwritten_line"
    return [key for key, label in classes.items() if label == name]


def output_class(task, box, classes):
    if task == "text-detection":
        return "text_region"
    if task == "exam-layout":
        return box.region_role
    if task == "text-classification":
        return box.text_type
    return classes[box.class_id]


def matching_reference(sample):
    if not all((sample.exam_id, sample.template_version, sample.submission_id,
                sample.template_image_path, sample.question_ids, sample.template_definition_path,
                sample.template_fingerprint)):
        return False
    try:
        definition, image, fingerprint, questions = load_template(sample.template_definition_path, approved=True)
    except (ValueError, TypeError, OSError):
        return False
    return (str(image) == sample.template_image_path and fingerprint == sample.template_fingerprint
            and sorted(questions) == sorted(sample.question_ids)
            and all(getattr(sample, field) == definition[field]
                    for field in ("exam_id", "template_version", "page_number")))


def scoped_samples(samples, classes, task, blocking):
    allowed = set(task_classes(classes, task))
    outcomes = []
    skipped = {}
    labels = set()
    raw_hashes, processed_hashes = set(), set()
    for sample in samples:
        reason = None
        selected = [box for box in sample.boxes if box.class_id in allowed]
        if task in {"text-detection", "text-classification"}:
            selected = [box for box in selected if box.text_type in {"printed", "handwritten", "mixed"}]
        elif task in {"exam-layout", "exam-matching"}:
            selected = [box for box in selected if box.region_role != "unknown"]
        if not english(sample):
            reason = "language_unverified"
        elif task not in sample.complete_tasks:
            reason = "coverage_unverified"
        elif sample.id in blocking:
            reason = "annotation_qa"
        elif task == "text-detection" and any(
                classes.get(box.class_id) in {"printed_text", "handwritten_text", "handwritten_line"}
                and box.text_type == "unknown" for box in sample.boxes):
            reason = "text_type_coverage_unverified"
        elif task == "exam-layout" and any(
                classes.get(box.class_id) in {"question_number", "printed_question", "question_region",
                                              "answer_region", "student_information", "instruction_region",
                                              "crossed_out_text"}
                and box.region_role == "unknown" for box in sample.boxes):
            reason = "region_role_coverage_unverified"
        elif task == "exam-matching" and not matching_reference(sample):
            reason = "exam_link_unverified"
        elif task == "recognition":
            selected = [box for box in selected if box.review_status == "approved" and box.ground_truth_text]
            reason = None if selected else "no_verified_transcript"
        elif (not selected and not sample.reviewed_empty) or any(box.review_status != "approved" for box in selected):
            reason = "pending_or_incomplete_labels"
        if not reason and ((sample.original_fingerprint and sample.original_fingerprint in raw_hashes)
                           or (sample.fingerprint and sample.fingerprint in processed_hashes)):
            reason = "exact_duplicate"
        if reason:
            skipped[sample.id] = reason
            continue
        raw_hashes.add(sample.original_fingerprint)
        processed_hashes.add(sample.fingerprint)
        outcomes.append(replace(sample, boxes=selected))
        labels.update(box.class_id for box in selected)
    return outcomes, labels, skipped


def write_semantic_export(root, project, samples, task):
    """Keep explicit text labels and exam roles separate from transcripts."""
    root.mkdir()
    records = []
    provenance = project.metadata().get("provenance", {}) if task == "text-classification" else {}
    for sample in samples:
        image, _ = read_image(project.root / sample.image_path)
        if task == "text-classification":
            rights = provenance.get(sample.dataset, {})
            for index, box in enumerate(sample.boxes, 1):
                name = f"{Path(sample.image_path).stem}-{index:04d}.png"
                relative = Path(sample.split) / box.text_type / name
                write_image(root / relative, crop(image, box.xyxy))
                records.append({"image_path": relative.as_posix(), "source_image": sample.id,
                                "source_page": sample.image_path, "writer_id": sample.writer_id,
                                "source_id": sample.source_id, "dataset": sample.dataset,
                                "page_number": sample.page_number, "group_id": sample.group_id,
                                "source_fingerprint": sample.fingerprint, "synthetic": rights.get("synthetic"),
                                "license": rights.get("license"), "rights_reference": rights.get("rights_reference"),
                                "split": sample.split, "bounding_box": list(box.xyxy),
                                "text_type": box.text_type, "region_role": box.region_role,
                                "question_id": box.question_id, "ground_truth_text": box.ground_truth_text,
                                "exam_id": sample.exam_id, "template_version": sample.template_version})
        else:
            template = Path(sample.template_image_path)
            if not template.is_absolute():
                template = project.root / template
            if not template.is_file():
                raise ValueError(f"Linked exam template is missing: {template}")
            template_image, _ = read_image(template)
            template_path = Path("templates") / Path(sample.image_path).name
            page_path = Path(sample.split) / "images" / Path(sample.image_path).name
            write_image(root / template_path, template_image)
            write_image(root / page_path, image)
            records.append({"image_path": page_path.as_posix(), "source_image": sample.id,
                            "template_image_path": template_path.as_posix(), "writer_id": sample.writer_id,
                            "template_source_sha256": sample.template_fingerprint,
                            "split": sample.split, "exam_id": sample.exam_id,
                            "template_version": sample.template_version, "submission_id": sample.submission_id,
                            "page_number": sample.page_number, "question_ids": sample.question_ids,
                            "regions": [{"bounding_box": list(box.xyxy), "text_type": box.text_type,
                                         "region_role": box.region_role, "question_id": box.question_id,
                                         "ground_truth_text": box.ground_truth_text,
                                         "recognized_text": box.recognized_text} for box in sample.boxes]})
    write_jsonl(root / "metadata.jsonl", records)
    return len(records)


def export_tasks(project, destination, *, tasks=None, link_images=False, make_zip=True):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError(f"Choose a new destination: {destination}")
    samples = project.samples()
    metadata = project.metadata()
    classes = class_map(metadata["classes"])
    qa = summarize(project, samples)
    if qa["by_issue"].get("export_split_leakage"):
        raise ValueError("The project contains cross-split groups")
    blocking = {item["sample_id"] for item in qa["issues"] if item["code"] in BLOCKING}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ink-task-export-", dir=destination.parent) as temporary:
        root = Path(temporary) / "exports"
        root.mkdir()
        summary = {}
        exclusions = []
        for task, folder in (("text-line", "yolo-text-line"), ("exam-layout", "yolo-exam-layout"),
                             ("exam-printed-question", "yolo-exam-printed-question"),
                             ("recognition", "recognition"), ("text-detection", "yolo-text-detection"),
                             ("text-classification", "text-classification"), ("exam-matching", "exam-matching")):
            if tasks is not None and task not in tasks:
                continue
            retained, observed, skipped = scoped_samples(samples, classes, task, blocking)
            counts = {
                "images": len(retained), "boxes": sum(len(sample.boxes) for sample in retained),
                "by_split": dict(Counter(sample.split for sample in retained)),
                "by_class": dict(Counter(output_class(task, box, classes) for sample in retained for box in sample.boxes)),
                "excluded": dict(Counter(skipped.values())),
                "provenance": {name: info for name, info in metadata.get("provenance", {}).items()
                               if any(sample.dataset == name for sample in retained)},
            }
            summary[task] = counts
            exclusions.extend({"image_id": key, "task": task, "reason": value} for key, value in skipped.items())
            if not retained:
                counts["status"] = "no_eligible_images"
                continue
            if task in {"text-classification", "exam-matching"}:
                counts["records"] = write_semantic_export(root / folder, project, retained, task)
                continue
            if task == "recognition":
                (root / folder).mkdir()
                rows = write_crops(root / folder, project, retained, classes, set(), training=True)
                write_jsonl(root / folder / "recognition.jsonl", rows)
                counts["crops"] = len(rows)
                continue
            if not observed:
                counts["status"] = "no_positive_labels"
                continue
            if task == "text-detection":
                names = ["text_region"]
            elif task == "exam-layout":
                names = [role for role in REGION_ROLES if role != "unknown" and role in counts["by_class"]]
            else:
                names = [classes[key] for key in task_classes(classes, task)]
            ids = {name: index for index, name in enumerate(names)}
            mapped = [replace(sample, boxes=[replace(box, class_id=ids[output_class(task, box, classes)]) for box in sample.boxes])
                      for sample in retained]
            write_yolo(root / folder, project, mapped, dict(enumerate(names)), link_images=link_images)
            if not make_zip:
                continue
            zipped = root / f"roboflow-{task}.zip"
            with ZipFile(zipped, "w", ZIP_DEFLATED, compresslevel=1) as archive:
                for file in sorted((root / folder).rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(root / folder).as_posix())
            counts["zip"] = validate_roboflow(zipped)
        write_jsonl(root / "excluded.jsonl", exclusions)
        write_json(root / "task-report.json", summary)
        write_json(root / "qa-report.json", qa)
        if destination.exists():
            raise ValueError(f"Choose a new destination: {destination}")
        root.rename(destination)
    return summary
