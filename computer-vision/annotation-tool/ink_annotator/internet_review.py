"""Review, isolation and purpose-limited exports for the Internet pilot."""
from collections import Counter
from datetime import datetime, timezone
from html import escape
from itertools import combinations
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .dataset_isolation import ImageIndex, audit
from .exporters import yolo_row
from .imaging import fingerprints, read_image, write_image
from .internet_pipeline import local_path, pages
from .internet_sources import initialize, write_snapshot
from .recognition import crop
from .quality import BLOCKING, inspect
from .schema import Box, EXTENDED_CLASSES, Sample, inside, iou, issue
from .store import Project

CLASSES = {**EXTENDED_CLASSES, 10: "mixed_text", 11: "unknown_text", 12: "other_region"}
TYPES = ("printed_text", "handwritten_text", "mixed_text", "unknown_text")
ROLES = ("question_number", "question_region", "answer_region", "instruction_region",
         "student_information", "crossed_out_text", "other_region")
COLORS = {"handwritten_text": "#0847ab", "printed_text": "#179151",
          "mixed_text": "#844bc9", "unknown_text": "#da7424"}
SCOPES = ("external_development", "external_independent_test", "training_candidates",
          "auxiliary_ocr", "quarantine")


def records(root, stage, uid):
    path = root / "annotations" / stage / f"{uid}.json"
    record = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if stage == "imported":
        for supplement in sorted(path.parent.glob(f"{uid}-*.json")):
            record.setdefault("annotations", []).extend(
                json.loads(supplement.read_text(encoding="utf-8"))["annotations"])
    return record


def revision_path(root, stem, parent="reports"):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    return root / parent / f"{stem}-{stamp}"


def suggestions(root, row):
    uid = row["image_id"]
    official = records(root, "imported", uid).get("annotations", [])
    auto = records(root, "auto", uid).get("annotations", [])
    filtered = [box for box in auto if not any(iou(box["bbox"], label["bbox"]) >= .65 for label in official)]
    return official + filtered


def qa_page(row, annotations, image=None):
    issues = []
    width, height = row["image_width"], row["image_height"]
    seen_text, checked, used_ids = set(), [], set()
    questions, answers = set(), set()
    prior_y = None
    for index, box in enumerate(annotations):
        rect, text = box["bbox"], box.get("transcript")
        role, kind, qid = box["region_role"], box["text_type"], box.get("question_id")
        codes = set(box["warnings"])
        if not inside(rect, width, height):
            issues.append(issue("outside_image", str(rect), index))
            continue
        rw, rh = rect[2] - rect[0], rect[3] - rect[1]
        if min(rw, rh) < 6:
            codes.add("tiny_box")
        if box["annotation_id"] in used_ids or any(
                iou(rect, other["bbox"]) >= .86 and kind == other["text_type"] for other in checked):
            codes.add("duplicate_annotation")
        if any(iou(rect, other["bbox"]) >= .50 and kind != other["text_type"] for other in checked):
            codes.add("overlapping_text_types")
        if not text or not text.strip():
            codes.add("transcript_missing")
        elif (key := text.strip().casefold()) in seen_text:
            codes.add("repeated_transcript")
        if text and text.strip():
            seen_text.add(text.strip().casefold())
        if kind not in TYPES or role not in ROLES:
            codes.add("inconsistent_type_or_role")
        if role in {"question_number", "question_region", "answer_region"} and (
                not isinstance(qid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.()_-]{0,31}", qid)):
            codes.add("invalid_question_id")
        if role in {"question_number", "question_region"} and qid:
            questions.add(qid)
        if role == "answer_region" and qid:
            answers.add(qid)
            if kind == "printed_text":
                codes.add("inconsistent_text_type_for_answer")
        if role == "student_information":
            codes.add("privacy_review_required")
        if box["annotation_source"] == "model_generated":
            if prior_y is not None and prior_y - rect[1] > .12 * height:
                codes.add("reading_order_check")
            prior_y = rect[1]
        confidence = box.get("detection_confidence")
        if confidence is not None and confidence < .5:
            codes.add("low_detector_confidence")
        if image is not None and role != "student_information":
            region = crop(image, rect)
            gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
            low, high = int(gray.min()), int(gray.max())
            if high - low < 25:
                codes.add("low_crop_contrast")
        issues.extend(issue(code, box["annotation_id"], index) for code in sorted(codes))
        used_ids.add(box["annotation_id"])
        checked.append(box)
    issues.extend(issue("answer_region_unconfirmed", qid) for qid in sorted(questions - answers))
    if row["scope"] == "external_development" and not annotations:
        issues.append(issue("page_without_proposals", row["image_id"]))
    return issues + [issue(code, row["image_id"]) for code in row["quality_warnings"]]


def make_sample(root, row):
    items = suggestions(root, row)
    source = records(root, "imported", row["image_id"])
    model = records(root, "auto", row["image_id"])
    names = {name: index for index, name in CLASSES.items()}
    boxes = []
    for item in items:
        if not inside(item["bbox"], row["image_width"], row["image_height"]):
            continue
        role, kind = item["region_role"], item["text_type"]
        from_model = item["annotation_source"] == "model_generated"
        restricted = role == "student_information"
        boxes.append(Box(
            class_id=names.get(role, names.get(kind, names["unknown_text"])) if role != "other_region"
            else names.get(kind, names["unknown_text"]), xyxy=tuple(item["bbox"]),
            origin=item["annotation_source"], confidence=item.get("detection_confidence"),
            question_id=item.get("question_id"), review_status="pending",
            ground_truth_text=None if from_model or restricted else item.get("transcript"),
            recognized_text=item.get("transcript") if from_model and not restricted else None,
            text_confidence=item.get("recognition_confidence"), text_type=kind.removesuffix("_text"),
            region_role=role if role != "other_region" else "unknown",
            ground_truth_origin=None if from_model or restricted else item["annotation_source"],
            polygon=item.get("polygon"), annotation_id=item["annotation_id"],
            answer_status=item["answer_status"], source_provenance={key: item[key] for key in
                ("annotation_source", "source_reference", "source_annotation_id", "source_links") if key in item},
        ))
    return Sample(
        id=row["image_id"], source_image=row["archive_member"], image_path=row["original_image"],
        original_path=row["original_image"], dataset=row["source_id"], source_id=row["document_id"],
        writer_id=row["writer_id"], group_id=row["source_group"], page_number=row["page_number"],
        width=row["image_width"], height=row["image_height"], fingerprint=row["pixel_sha256"],
        original_fingerprint=row["pixel_sha256"], dhash=row["dhash"], boxes=boxes, has_source_labels=bool(source),
        notes=qa_page(row, items), language="en" if row["language"].lower().startswith("english") else "unknown",
        annotation_level="word" if row["scope"] == "auxiliary_ocr" else (
            "exam" if row["document_type"] in {"completed_exam", "completed_worksheet"} else "line"),
        review_state="auto_labeled" if model else "imported_unverified",
        submission_id=row["document_id"] if row["scope"] == "external_development" else None,
    )


def thumbnail(path, boxes, output, max_side=(370, 490)):
    with Image.open(path) as original:
        preview = original.convert("RGB")
        size = preview.size
        preview.thumbnail(max_side)
    sx, sy = preview.width / size[0], preview.height / size[1]
    painter = ImageDraw.Draw(preview)
    for box in boxes:
        x0, y0, x1, y1 = box["bbox"]
        if x0 >= x1 or y0 >= y1:
            continue
        painter.rectangle((x0 * sx, y0 * sy, x1 * sx, y1 * sy),
                          outline=COLORS.get(box["text_type"], "#da7424"), width=1)
    preview.save(output, quality=88)
    return preview


def make_review(root, registry, sources=None, output=None):
    initialize(root)
    selected = pages(root, sources)
    if not selected:
        raise ValueError("No processed pages or crops to review")
    rows = [make_sample(root, row) for row in selected]
    metadata = {
        "classes": CLASSES, "confidence_threshold": .5, "duplicate_iou": .86, "internet_review": True, "issues": [],
        "provenance": {key: {"source": row["source_url"], "synthetic": False,
                             "training_status": "rights_review", "license": row["license"]}
                       for key, row in registry.items() if row["decision"] == "approved"},
    }
    if (root / "project.sqlite3").is_file():
        project = Project(root)
        if not project.metadata().get("internet_review"):
            raise ValueError("Existing project root is not an Internet review project")
        existing = {sample.id: sample for sample in project.samples()}
        project.add_samples(rows)
        for candidate in rows:
            current = existing.get(candidate.id)
            if current and current.review_state == "imported_unverified" and current.revision == 0 and (
                    candidate.review_state == "auto_labeled"):
                project.update(candidate)
    else:
        project = Project.create(root, metadata, rows)
    values = {sample.id: sample for sample in project.samples()}
    directory = output or revision_path(root, "review", "previews")
    directory.mkdir(parents=True)
    sections, thumbs = [], []
    for row in sorted(selected, key=lambda page: (page["scope"] == "auxiliary_ocr",
                      -len(values[page["image_id"]].notes), page["document_id"], page["page_number"])):
        uid = row["image_id"]
        sample = values[uid]
        original = local_path(root, row["original_image"])
        thumbs.append((uid[-9:], thumbnail(original, [], directory / f"{uid}-original.jpg")))
        rendered = [{"bbox": box.xyxy, "text_type": box.text_type + "_text"} for box in sample.boxes]
        thumbnail(original, rendered, directory / f"{uid}-review.jpg")
        codes = Counter(note["code"] for note in sample.notes)
        summary = ", ".join(f"{code} ({count})" for code, count in codes.most_common())
        sections.append(
            f'<section><h2>{escape(uid)} · {escape(row["archive_member"].split("/")[-1])} · p{row["page_number"]}</h2>'
            f'<p>{escape(str(sample.review_state))} · {len(rendered)} boxes · {escape(summary)}</p>'
            f'<a href="{uid}-original.jpg"><img src="{uid}-original.jpg" alt="Original"></a>'
            f'<a href="{uid}-review.jpg"><img src="{uid}-review.jpg" alt="Annotations"></a></section>')
    columns, cell_w, cell_h = 6, 160, 218
    sheet = Image.new("RGB", (columns * cell_w, ((len(thumbs)+columns-1)//columns) * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (key, preview) in enumerate(thumbs):
        x, y = index % columns * cell_w, index // columns * cell_h
        preview.thumbnail((cell_w-10, cell_h-24))
        sheet.paste(preview, (x+5, y+18))
        draw.text((x+5, y+3), key, fill="#1d2636")
    sheet.save(directory / "contact-sheet.jpg", quality=86)
    (directory / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>InkGrade review queue</title>'
        '<style>body{margin:24px auto;max-width:900px;font:16px system-ui} section{margin:26px 0}'
        'img{max-width:46%;margin-right:12px} h2{font-size:17px} p{color:#344358}</style>'
        '<h1>InkGrade review queue</h1><p>Original and current annotation side by side. '
        'Blue is handwritten, orange is unknown, green is printed, purple is mixed.</p>'
        '<p><a href="contact-sheet.jpg">Contact sheet</a></p>' + "".join(sections) + "</html>", encoding="utf-8")
    return {"project": str(root), "html": str(directory / "index.html"),
            "contact_sheet": str(directory / "contact-sheet.jpg"), "views": len(rows) * 2}


def iam_overlap(root, selected, backup):
    page_index, crop_index = ImageIndex(), ImageIndex()
    with ZipFile(backup) as archive, TemporaryDirectory(dir=root / "reports") as workspace:
        db = Path(workspace) / "project.sqlite3"
        with archive.open("source-project/project.sqlite3") as stream, db.open("xb") as target:
            shutil.copyfileobj(stream, target)
        samples = [row for row in Project(Path(workspace)).samples() if row.split == "train"]
        for sample in samples:
            page_index.add((sample.fingerprint, sample.dhash), sample.id)
            if sample.original_fingerprint != sample.fingerprint:
                page_index.add((sample.original_fingerprint, None), sample.id)
        members = [name for name in archive.namelist()
                   if name.startswith("export/recognition/trocr/train/") and name.endswith(".png")]
        for member in members:
            image = cv2.imdecode(np.frombuffer(archive.read(member), np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("Unable to decode an IAM training crop from the local backup")
            crop_index.add(fingerprints(image), Path(member).stem)
    findings = {}
    for row in selected:
        uid = row["image_id"]
        signature = (row["pixel_sha256"], row["dhash"])
        page_exact, page_near = page_index.compare(signature, 3)
        crop_exact, crop_near = set(), set()
        if row["scope"] == "auxiliary_ocr":
            crop_exact, crop_near = crop_index.compare(signature, 3)
        else:
            image, _ = read_image(local_path(root, row["original_image"]))
            for box in suggestions(root, row):
                if inside(box["bbox"], row["image_width"], row["image_height"]):
                    exact, near = crop_index.compare(fingerprints(crop(image, box["bbox"])), 3)
                    crop_exact.update(exact)
                    crop_near.update(near)
        matches = {"page_exact": sorted(page_exact), "page_near": sorted(page_near),
                   "crop_exact": sorted(crop_exact), "crop_near": sorted(crop_near)}
        if any(matches.values()):
            findings[uid] = matches
    return {"pages_indexed": len(samples), "crops_indexed": len(members),
            "dhash_radius": 3, "findings": findings}


def validate(root, sources, cvl=None, iam_backup=None, output=None):
    initialize(root)
    selected = pages(root, sources)
    index = ImageIndex()
    qa, near, exact = {}, {}, {}
    counts = Counter()
    splits = {scope: [] for scope in SCOPES}
    for row in selected:
        uid = row["image_id"]
        signature = (row["pixel_sha256"], row["dhash"])
        duplicate, similar = index.compare(signature, 3)
        index.add(signature, uid)
        if duplicate:
            exact[uid] = sorted(duplicate)
        if similar:
            near[uid] = sorted(similar)
        image, _ = read_image(local_path(root, row["original_image"]))
        qa[uid] = qa_page(row, suggestions(root, row), image=image)
        if fingerprints(image) != signature:
            qa[uid].append(issue("fingerprint_mismatch", uid))
        counts.update(item["code"] for item in qa[uid])
        scope = row["scope"] if uid not in exact else "quarantine"
        splits[scope].append({key: row[key] for key in ("image_id", "document_id", "writer_id", "source_id")})
    cvl_report = (audit(root, cvl, cvl / "benchmark-v2-trocr/manifest.json")
                  if cvl else {"status": "not_run"})
    iam_report = iam_overlap(root, selected, iam_backup) if iam_backup else {"status": "not_run"}
    result = {"sources": sorted({row["source_id"] for row in selected}),
              "qa_counts": dict(counts), "by_page": qa, "exact_within_pilot": exact,
              "near_within_pilot": near, "cvl": cvl_report, "iam": iam_report,
              "writer_independent_test": False, "automatic_training_approval": False,
              "template_duplication": "no_matched_template_in_current_pilot",
              "near_matches_automatically_confirmed": False}
    out_path = output or revision_path(root, "validation").with_suffix(".json")
    write_snapshot(out_path, result)
    split_file = revision_path(root, "assignment", "splits").with_suffix(".json")
    write_snapshot(split_file, {"scopes": splits, "writer_independent": False,
                                "group_by": ["source_id", "document_id", "writer_id"]})
    return {"validation_report": str(out_path), "split_manifest": str(split_file),
            "splits": {key: len(value) for key, value in splits.items()},
            "exact_duplicates": len(exact), "near_candidates": len(near), "qa_counts": dict(counts)}


def reviewed_row(sample, box, index):
    return {
        "annotation_id": box.annotation_id or f"{sample.id}:human:{index}", "bbox": box.xyxy,
        "polygon": box.polygon, "text_type": box.text_type + "_text",
        "region_role": box.region_role if box.region_role != "unknown" else "other_region",
        "question_id": box.question_id, "transcript": box.ground_truth_text,
        "annotation_source": "human_review", "source_provenance": box.source_provenance,
        "answer_status": box.answer_status, "review_status": "human_verified", "requires_review": False,
        "detection_confidence": box.confidence, "recognition_confidence": box.text_confidence, "warnings": [],
    }


def write_jsonl(path, rows):
    with path.open("x", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def export(root, scope, sources=None, output=None):
    selected = pages(root, sources)
    project = Project(root) if (root / "project.sqlite3").is_file() else None
    reviewed = {sample.id: sample for sample in project.samples()} if project else {}
    destination = output or revision_path(root, scope, "exports")
    destination.mkdir(parents=True)
    for name in ("yolo", "coco", "ocr", "classification", "exam_json", "images"):
        (destination / name).mkdir()
    subsets = {"printed": ("printed_text",), "handwritten": ("handwritten_text",), "layout": ROLES}
    coco = {name: {"images": [], "annotations": [],
                  "categories": [{"id": i + 1, "name": label} for i, label in enumerate(categories)]}
            for name, categories in subsets.items()}
    stats = Counter()
    for row in selected:
        uid = row["image_id"]
        sample = reviewed.get(uid)
        if sample and sample.review_state == "rejected":
            stats["rejected_pages"] += 1
            output_record = {"image_id": uid, "rejected_annotations": sample.rejected_annotations}
            rejected = root / "annotations/rejected" / f"{uid}-r{sample.revision}.json"
            if not rejected.exists():
                write_snapshot(rejected, output_record)
            continue
        if scope == "verified":
            if (not sample or sample.review_state != "human_verified"
                    or any(item["code"] in BLOCKING for item in inspect(sample, CLASSES, .5, .86))):
                stats["excluded_pending_or_qa"] += 1
                continue
            boxes = [reviewed_row(sample, box, index) for index, box in enumerate(sample.boxes, 1)
                     if box.review_status == "approved"]
        elif scope == "auxiliary" and row["scope"] == "auxiliary_ocr":
            boxes = [box for box in suggestions(root, row) if box["annotation_source"] == "publisher_transcript"]
        elif scope == "pseudo" and row["scope"] == "external_development":
            boxes = [box for box in suggestions(root, row) if box["annotation_source"] == "model_generated"]
        else:
            continue
        boxes = [box for box in boxes if box["region_role"] != "student_information"
                 and "privacy_review_required" not in box["warnings"]
                 and inside(box["bbox"], row["image_width"], row["image_height"])]
        if not boxes:
            continue
        original = local_path(root, row["original_image"])
        width, height = row["image_width"], row["image_height"]
        image, _ = read_image(original)
        stats["items"] += 1
        stats["regions"] += len(boxes)
        header = {key: row[key] for key in ("image_id", "source_id", "document_id", "writer_id", "page_number",
                  "image_width", "image_height", "document_type", "coordinate_frame", "license", "source_url")}
        if scope == "verified":
            coverage = set(sample.complete_tasks)
            reviewed_path = root / "annotations/reviewed" / f"{uid}-r{sample.revision}.json"
            if not reviewed_path.exists():
                write_snapshot(reviewed_path, {**header, "annotations": boxes, "complete_tasks": sorted(coverage),
                                               "rejected_annotations": sample.rejected_annotations})
        else:
            coverage = set()
        if scope != "auxiliary":
            relations = []
            for qid in sorted({box["question_id"] for box in boxes if box["question_id"]}, key=str):
                if scope == "verified" and "exam-matching" not in coverage:
                    continue
                questions = [box["annotation_id"] for box in boxes if box["question_id"] == qid
                             and box["region_role"] in {"question_region", "question_number"}]
                answers = [box["annotation_id"] for box in boxes if box["question_id"] == qid
                           and box["region_role"] == "answer_region"]
                if questions and answers:
                    relations.append({"question_id": qid, "question": questions, "answer": answers})
            write_snapshot(destination / "exam_json" / f"{uid}.json",
                           {**header, "annotations": boxes, "question_answer_relations": relations,
                            "page_coverage": sorted(coverage), "purpose": scope})
        for name, categories in subsets.items():
            if scope == "auxiliary" or scope == "verified" and (
                    ("exam-layout" if name == "layout" else "text-detection") not in coverage or
                    name != "layout" and any(box["text_type"] == "unknown_text" for box in boxes)):
                continue
            key = "region_role" if name == "layout" else "text_type"
            entries = [box for box in boxes if box[key] in categories and (
                name != "layout" or box["region_role"] != "other_region")]
            if not entries:
                continue
            image_path = destination / "images" / f"{uid}.png"
            if not image_path.exists():
                shutil.copyfile(original, image_path)
            labels = destination / "yolo" / name / "labels"
            labels.mkdir(parents=True, exist_ok=True)
            yolo_images = labels.parent / "images"
            yolo_images.mkdir(exist_ok=True)
            yolo_image = yolo_images / image_path.name
            try:
                yolo_image.hardlink_to(image_path)
            except OSError:
                shutil.copyfile(image_path, yolo_image)
            rows = [yolo_row(Box(categories.index(box[key]), tuple(box["bbox"])), width, height)
                    for box in entries]
            (labels / f"{uid}.txt").write_text("".join(rows), encoding="utf-8")
            stats[f"{name}_detection_images"] += 1
            data = coco[name]
            image_id = len(data["images"]) + 1
            data["images"].append({"id": image_id, "file_name": f"../images/{uid}.png",
                                   "width": width, "height": height, **header})
            for box in entries:
                x, y, x1, y1 = box["bbox"]
                data["annotations"].append({"id": len(data["annotations"]) + 1, "image_id": image_id,
                    "category_id": categories.index(box[key]) + 1, "bbox": [x, y, x1-x, y1-y],
                    "area": (x1-x)*(y1-y), "iscrowd": 0, "review_status": box["review_status"]})
        crop_rows = []
        for index, box in enumerate(boxes, 1):
            label = box["text_type"]
            recognition_ok = bool(box["transcript"]) and (scope != "verified" or "recognition" in coverage)
            classification_ok = scope != "verified" or "text-classification" in coverage
            if label not in TYPES or not (recognition_ok or classification_ok):
                continue
            region = crop(image, box["bbox"])
            path = destination / "classification" / label / f"{uid}-{index:04d}.png"
            if not classification_ok:
                path = destination / "ocr" / "crops" / path.name
            write_image(path, region)
            stats[f"{label}_crops"] += 1
            if recognition_ok:
                crop_rows.append({"image": path.relative_to(destination).as_posix(), "transcript": box["transcript"],
                                  "annotation_id": box["annotation_id"], "source": row["source_id"],
                                  "review_status": box["review_status"], "split": row["scope"],
                                  "publisher_split": row["provenance"].get("publisher_split"),
                                  "annotation_source": box["annotation_source"]})
        if crop_rows:
            write_jsonl(destination / "ocr" / f"{uid}.jsonl", crop_rows)
            stats["ocr_records"] += len(crop_rows)
    for name, data in coco.items():
        write_snapshot(destination / "coco" / f"{name}.json", data)
        (destination / "yolo" / f"{name}.names").write_text("\n".join(subsets[name]) + "\n", encoding="utf-8")
    result = {"scope": scope, "directory": str(destination), "counts": dict(stats),
              "ground_truth": scope == "verified", "training_approved": False,
              "independent_benchmark_approved": False, "partial_page_annotations": scope == "pseudo"}
    write_snapshot(destination / "export-manifest.json", result)
    return result


def report(root, registry, sources, output=None):
    selected = pages(root, sources)
    count = Counter(row["scope"] for row in selected)
    project = Project(root) if (root / "project.sqlite3").is_file() else None
    selected_ids = {row["image_id"] for row in selected}
    states = Counter(sample.review_state for sample in project.samples() if sample.id in selected_ids) if project else {}
    labels = Counter()
    for row in selected:
        uid = row["image_id"]
        for stage in ("auto", "imported"):
            data = records(root, stage, uid)
            if data:
                labels[f"{stage}_items"] += 1
            for box in data.get("annotations", []):
                labels[f"{stage}_boxes"] += 1
                labels[f"{stage}_{box['text_type']}"] += 1
                if box["transcript"]:
                    labels[f"{stage}_transcript"] += 1
    raw = [path for path in (root / "raw").rglob("*") if path.is_file() and path.suffix != ".part"
           and (not sources or path.parent.name in sources)]
    approved = [source for key, source in registry.items() if not sources or key in sources]
    result = {"registry": dict(Counter(row["decision"] for row in approved)), "scopes": dict(count),
              "documents": len({row["document_id"] for row in selected if row["scope"] == "external_development"}),
              "downloaded": dict(Counter(path.suffix.lower() for path in raw)),
              "raw_bytes": sum(path.stat().st_size for path in raw), "labels": dict(labels),
              "review_states": dict(states), "training_started": False, "independent_test_metrics": None}
    initialize(root)
    out_path = output or revision_path(root, "statistics").with_suffix(".json")
    write_snapshot(out_path, result)
    return {**result, "statistics": str(out_path)}


def evaluate_auxiliary(root, sources, config, device, max_pages, output=None):
    from .benchmark import distance
    from .exam_config import inference_options
    from .recognition import TrOCR

    candidates = [(row, label) for row in pages(root, sources) if row["scope"] == "auxiliary_ocr"
                  and row["provenance"].get("publisher_split") == "test"
                  for label in records(root, "imported", row["image_id"]).get("annotations", [])
                  if label["annotation_source"] == "publisher_transcript"][:max_pages]
    if max_pages < 1 or not candidates:
        raise ValueError("No eligible publisher test crops")
    options = inference_options(config, device=device)
    recognizer = TrOCR({"model_path": str(options["model"]), "batch_size": options["batch_size"],
                        "max_new_tokens": 32}, device)
    images = [read_image(local_path(root, row["original_image"]))[0] for row, _ in candidates]
    start = perf_counter()
    predictions = recognizer.recognize_crops(images)
    elapsed = perf_counter() - start
    results = []
    for (row, label), (predicted, confidence) in zip(candidates, predictions, strict=True):
        truth = label["transcript"]
        results.append({"image_id": row["image_id"], "source_id": row["source_id"],
                        "publisher_reference": truth, "prediction": predicted, "confidence": confidence,
                        "char_edits": distance(truth, predicted),
                        "word_edits": distance(truth.split(), predicted.split())})
    chars = sum(len(row["publisher_reference"]) for row in results)
    words = sum(len(row["publisher_reference"].split()) for row in results)
    result = {"samples": len(results), "cer": sum(row["char_edits"] for row in results) / chars,
              "wer": sum(row["word_edits"] for row in results) / words,
              "exact_match": sum(row["char_edits"] == 0 for row in results) / len(results),
              "elapsed_seconds_includes_model_load": elapsed, "scope": "publisher_test_word_crop_subset",
              "writer_independent": False, "case_sensitive": True, "training_started": False,
              "requested_device": device, "checkpoint": str(options["model"])}
    path = output or revision_path(root, "auxiliary-evaluation").with_suffix(".json")
    write_snapshot(path, {**result, "rows": results})
    errors = sorted(((i, row) for i, row in enumerate(results) if row["char_edits"]),
                    key=lambda pair: -pair[1]["char_edits"])[:18]
    if errors:
        sheet = Image.new("RGB", (800, len(errors) * 82), "#f6f8fa")
        draw = ImageDraw.Draw(sheet)
        for pos, (index, row) in enumerate(errors):
            picture = Image.fromarray(cv2.cvtColor(images[index], cv2.COLOR_BGR2RGB))
            picture.thumbnail((210, 60))
            sheet.paste(picture, (12, pos * 82 + 8))
            draw.text((235, pos * 82 + 17), "Reference " + row["publisher_reference"], fill="#162b48")
            draw.text((235, pos * 82 + 40), "TrOCR " + row["prediction"], fill="#891d19")
        image_file = root / "previews" / f"{path.stem}-errors.jpg"
        sheet.save(image_file, quality=90)
        result["error_preview"] = str(image_file)
    return {**result, "evaluation": str(path)}
