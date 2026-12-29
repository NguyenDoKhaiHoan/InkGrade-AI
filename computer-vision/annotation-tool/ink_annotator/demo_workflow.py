"""Local demo input, CV contracts and review/export integration."""
from copy import deepcopy
import csv
from dataclasses import dataclass
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import cv2
import pymupdf
import numpy as np
from PIL.Image import DecompressionBombError

from .answer_grouping import group_answers
from .exam_config import inference_options
from .exam_service import PageInput, read_reference
from .exam_templates import file_hash
from .exporters import yolo_row
from .imaging import fingerprints, write_image
from .internet_pipeline import local_path, pages
from .internet_review import CLASSES, TYPES, reviewed_row
from .ocr_pipeline import EXCLUDED_LINE_WARNINGS, load_image
from .recognition import crop
from .schema import Box, Sample, inside, issue
from .store import Project
from .submission_contract import validate_submission

MAX_INPUT_BYTES = 24 * 1024**2
MAX_DOCUMENT_PAGES = 8
MAX_PAGE_PIXELS = 36_000_000
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
LABEL_IDS = {value: key for key, value in CLASSES.items()}


@dataclass(frozen=True)
class DemoPage:
    path: Path
    number: int = 1


class PageLimitExceeded(ValueError):
    """The document would exceed the number of pages available for this run."""


def read_json(path):
    return Path(path).read_text(encoding="utf-8-sig") if Path(path).is_file() else ""


def template_catalog(root):
    root = Path(root)
    rows = json.loads(read_json(root / "template-inventory.json") or "[]")
    catalog = {}
    for row in rows:
        info = {name: local_path(root, row[name]) for name in ("definition", "print_pdf", "reference_image")}
        if all(path.is_file() for path in info.values()):
            catalog[row["exam_id"]] = {**info, "status": row["collection_status"]}
    return catalog


def model_options(config, device):
    options = inference_options(config, device=device)
    trocr = options["model"]
    missing = [str(options["weights"])] if not options["weights"].is_file() else []
    if not (trocr.is_dir() and (trocr / "config.json").is_file()
            and (trocr / "preprocessor_config.json").is_file()
            and any((*trocr.glob("*.safetensors"), *trocr.glob("pytorch_model*.bin")))):
        missing.append(str(trocr))
    for key in ("paddle_det", "paddle_rec"):
        folder = options[key]
        if folder is None or not (folder / "inference.yml").is_file() or not (folder / "inference.pdiparams").is_file():
            missing.append(str(folder) if folder else key)
    if missing:
        raise ValueError("Thiếu checkpoint hoặc cấu hình model cục bộ. " + ", ".join(missing))
    return options


def available_devices():
    import torch

    return ["cpu", *(f"cuda:{index}" for index in range(torch.cuda.device_count())
                     if torch.cuda.is_available())]


def _validated_image(path):
    try:
        image, _ = load_image(path)
    except (OSError, ValueError, DecompressionBombError, cv2.error):
        raise ValueError("Ảnh lỗi hoặc có kích thước vượt giới hạn.") from None
    if not 0 < image.shape[0] * image.shape[1] <= MAX_PAGE_PIXELS:
        raise ValueError("Ảnh lỗi hoặc có kích thước vượt giới hạn.")
    return image


def stage_document(data, name, directory, *, max_pages=MAX_DOCUMENT_PAGES, pdf=True):
    if max_pages < 1 or not data or len(data) > MAX_INPUT_BYTES:
        raise ValueError("Mỗi tệp cần hợp lệ và tối đa 24 MiB.")
    suffix = Path(name).suffix.lower()
    directory.mkdir(parents=True, exist_ok=True)
    if suffix in IMAGE_SUFFIXES:
        signature = b"\x89PNG\r\n\x1a\n" if suffix == ".png" else b"\xff\xd8\xff"
        if not data.startswith(signature):
            raise ValueError("Nội dung ảnh không khớp định dạng tệp.")
        path = directory / ("page-1" + suffix)
        path.write_bytes(data)
        _validated_image(path)
        return [DemoPage(path)]
    if suffix != ".pdf" or not pdf or not data.startswith(b"%PDF-"):
        raise ValueError("Định dạng tệp không được hỗ trợ.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or not len(document):
                raise ValueError(f"PDF phải mở được và có tối đa {max_pages} trang.")
            if len(document) > max_pages:
                raise PageLimitExceeded(f"PDF phải có tối đa {max_pages} trang.")
            result = []
            for number, page in enumerate(document, 1):
                scale = min(150 / 72, 3000 / max(page.rect.width, page.rect.height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False,
                                         colorspace=pymupdf.csRGB)
                path = directory / f"page-{number}.png"
                pixmap.save(path)
                result.append(DemoPage(path, number))
            return result
    except (RuntimeError, ZeroDivisionError) as error:
        raise ValueError("Không thể đọc nội dung PDF.") from error


def resolve_template(catalog, selected, pdf_digest=None):
    if selected:
        template = catalog[selected]
        if pdf_digest and file_hash(template["print_pdf"]) != pdf_digest:
            raise ValueError("PDF đề gốc khác với phiên bản của template đã chọn.")
        return template
    if pdf_digest:
        return next((row for row in catalog.values() if file_hash(row["print_pdf"]) == pdf_digest), None)
    return None


def run_analysis(service, submitted, work_dir, *, template=None, rotate=0, number=1,
                 document_mode=None, diagnostics=False, crop_variant="raw"):
    inputs = [PageInput(item.path, number if len(submitted) == 1 else item.number, rotate=rotate)
              for item in submitted]
    if template:
        definition = json.loads(read_json(template["definition"]))
        target = definition.get("page_number")
        if target not in {page.page_number for page in inputs}:
            raise ValueError("Số trang bài làm không khớp với định nghĩa template.")
        inputs = [PageInput(page.image, page.page_number, template["reference_image"], template["definition"],
                            rotate) if page.page_number == target else page for page in inputs]
        read_reference(next(page for page in inputs if page.reference))
    traces = {} if diagnostics else None
    result = service.process_submission(inputs, f"demo-{uuid4().hex[:12]}", preview_dir=work_dir,
                                        generic_ocr_limit=32, document_mode=document_mode, traces=traces,
                                        crop_variant=crop_variant)
    images = {}
    for page in inputs:
        previews = {key: work_dir / f"page-{page.page_number}-{key}.png" for key in ("preprocessed", "overlay")}
        images[page.page_number] = {"original": page.image.read_bytes(),
                                    **{key: path.read_bytes() for key, path in previews.items() if path.is_file()}}
    crops = {number: {line_id: (work_dir / f"page-{number}-ocr" / filename).read_bytes()
                      for line_id, filename in trace.get("crop_files", {}).items()}
             for number, trace in (traces or {}).items()}
    for number, trace in (traces or {}).items():
        crops[number].update({f"prefix:{line_id}": (work_dir / f"page-{number}-ocr" / filename).read_bytes()
                              for line_id, filename in trace.get("prefix_crop_files", {}).items()})
    return {"result": result, "images": images, "traces": traces or {}, "crops": crops}


def edit_page_text(result, page_number, edits, *, number_overrides=None, prefixes=None):
    """Apply draft OCR corrections, preserving geometry and keeping the Backend contract."""
    edited = deepcopy(result)
    page = next(page for page in edited["pages"] if page["page_number"] == page_number)
    lines = {line["line_id"]: line for line in page["lines"]}
    if set(edits) - lines.keys():
        raise ValueError("ID dòng OCR không tồn tại trong trang.")
    changed = set()
    for key, value in edits.items():
        line = lines[key]
        value = value if isinstance(value, str) and value.strip() else None
        if value == line["recognized_text"]:
            continue
        if not EXCLUDED_LINE_WARNINGS.isdisjoint(line["warnings"]):
            raise ValueError("Vùng được bảo vệ cần xử lý trong hàng đợi duyệt.")
        line.update(recognized_text=value, text_source=None, recognition_confidence=None, requires_review=True)
        if "demo_draft_edited" not in line["warnings"]:
            line["warnings"].append("demo_draft_edited")
        changed.add(key)
    for question in page["questions"]:
        if changed.isdisjoint(question["line_ids"]):
            continue
        matching = question["matching_status"] == "matched" and page["matching_status"] == "matched"
        texts = [lines[key]["recognized_text"] for key in question["line_ids"]]
        supported = matching and texts and all(texts) and all(
            lines[key]["text_type"] == "handwritten_text" for key in question["line_ids"])
        question.update(recognized_answer="\n".join(texts) if supported else None,
                        answer_status="answered" if supported else "unknown",
                        text_source=None, recognition_confidence=None, requires_review=True)
        if "demo_draft_edited" not in question["warnings"]:
            question["warnings"].append("demo_draft_edited")
    if page.get("document_type") == "free_form_handwritten_answer_sheet" and (
            changed or number_overrides is not None):
        observations = page.get("question_number_evidence")
        groups, _ = group_answers(page["lines"], page["image_width"], overrides=number_overrides, prefixes=prefixes,
                                 number_observations={int(key): row for key, row in observations.items()}
                                 if observations is not None else None)
        page["free_form_answers"] = groups
        if observations is not None:
            used = {fragment["line_id"] for group in groups for fragment in group["answer_lines"]}
            page["unassigned_handwriting_line_ids"] = [line["line_id"] for line in page["lines"]
                                                      if line["text_type"] == "handwritten_text" and line["line_id"] not in used]
    return validate_submission(edited)


def image_from_bytes(value):
    image = cv2.imdecode(np.frombuffer(value, dtype=np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        raise ValueError("Không thể giải mã ảnh cho preview hoặc export.")
    return image


def display_image(value, max_side=1050):
    image = image_from_bytes(value)
    size = max(image.shape[:2])
    if size > max_side:
        image = cv2.resize(image, None, fx=max_side / size, fy=max_side / size, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _encode_png(image):
    ok, value = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Không thể ghi PNG.")
    return value.tobytes()


def prediction_boxes(page, *, for_review=False):
    boxes = []
    for line in page["lines"]:
        role = line.get("region_role", "unknown")
        protected = role in {"student_information", "crossed_out_text"} or not (
            EXCLUDED_LINE_WARNINGS.isdisjoint(line["warnings"]))
        if protected and not for_review:
            continue
        warning_codes = line["warnings"]
        boxes.append(Box(LABEL_IDS.get(role, LABEL_IDS.get(line["text_type"], LABEL_IDS["unknown_text"])),
            tuple(line["bounding_box"]), origin="model_generated", confidence=line["detection_confidence"],
            question_id=line["question_id"], recognized_text=None if protected else line["recognized_text"],
            review_status="pending", text_type=line["text_type"].removesuffix("_text"), region_role=role,
            annotation_id=f"line-{line['line_id']}", source_provenance={"detector": line["source"],
            "ocr_engine": line["ocr_engine"], "warnings": warning_codes}))
    return boxes


def pseudo_archive(runs):
    buffer, stream = BytesIO(), StringIO(newline="")
    fields = ["file_name", "transcript", "image_id", "text_type", "review_status", "annotation_source"]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    data = {"images": [], "annotations": [], "categories": [{"id": i+1, "name": name} for i, name in enumerate(TYPES)]}
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for run_index, run in enumerate(runs, 1):
            for page in run["result"]["pages"]:
                boxes = prediction_boxes(page)
                if not boxes:
                    continue
                number = page["page_number"]
                image = image_from_bytes(run["images"][number]["original"])
                name = f"demo-{run_index}-{number}"
                width, height = page["image_width"], page["image_height"]
                image_id = len(data["images"]) + 1
                filename = f"yolo/images/{name}.png"
                archive.writestr(filename, _encode_png(image))
                data["images"].append(dict(id=image_id, file_name=filename, width=width, height=height))
                labels = []
                for index, box in enumerate(boxes, 1):
                    if not inside(box.xyxy, width, height):
                        continue
                    kind = box.text_type + "_text"
                    category = TYPES.index(kind) if kind in TYPES else TYPES.index("unknown_text")
                    x0, y0, x1, y1 = box.xyxy
                    labels.append(yolo_row(Box(category, box.xyxy), width, height))
                    data["annotations"].append(dict(id=len(data["annotations"]) + 1, image_id=image_id,
                        category_id=category+1, bbox=[x0, y0, x1-x0, y1-y0], area=(x1-x0)*(y1-y0),
                        iscrowd=0, review_status="pending", annotation_source="model_generated"))
                    if box.recognized_text:
                        crop_name = f"ocr/crops/{name}-{index}.png"
                        archive.writestr(crop_name, _encode_png(crop(image, box.xyxy)))
                        writer.writerow(dict(file_name=crop_name, transcript=box.recognized_text,
                            image_id=name, text_type=TYPES[category], review_status="pending",
                            annotation_source="model_generated"))
                archive.writestr(f"yolo/labels/{name}.txt", "".join(labels))
        archive.writestr("yolo/classes.txt", "\n".join(TYPES) + "\n")
        archive.writestr("annotations.coco.json", json.dumps(data, ensure_ascii=False, allow_nan=False))
        archive.writestr("ocr/metadata.csv", stream.getvalue().encode("utf-8-sig"))
        archive.writestr("manifest.json", json.dumps({"scope": "pseudo_review_only", "ground_truth": False,
            "training_approved": False, "coverage": "partial", "images_with_predictions": len(data["images"])}))
    return buffer.getvalue()


def queue_runs(root, runs):
    root.mkdir(parents=True, exist_ok=True)
    records = []
    for run in runs:
        result = run["result"]
        for page in result["pages"]:
            if page["status"] == "failed":
                continue
            number = page["page_number"]
            image = image_from_bytes(run["images"][number]["original"])
            pixel_sha, dhash = fingerprints(image)
            uid = f"demo-{pixel_sha[:20]}"
            path = f"images/{uid}.png"
            # Keep uploaded EXIF orientation separately by retaining the input file bytes when available.
            original = run["images"][number]["original"]
            suffix = ".png" if original.startswith(b"\x89PNG\r\n\x1a\n") else ".jpg"
            original_path = f"originals/{uid}{suffix}"
            (root / "originals").mkdir(exist_ok=True)
            if not (root / original_path).exists():
                (root / original_path).write_bytes(original)
            if not (root / path).exists():
                write_image(root / path, image)
            notes = [issue(code, "CV page") for code in page["warnings"]]
            notes.extend(issue(code, f"line {line['line_id']}") for line in page["lines"] for code in line["warnings"])
            if not page["lines"]:
                notes.append(issue("missing_detection_candidate", "No confident region was proposed"))
            boxes = prediction_boxes(page, for_review=True)
            records.append(Sample(uid, original_path, image_path=path, original_path=original_path,
                source_id=result["submission_id"], page_number=number, dataset="demo-uploads", language="unknown",
                annotation_level="line", width=page["image_width"], height=page["image_height"], boxes=boxes,
                fingerprint=pixel_sha, original_fingerprint=pixel_sha, dhash=dhash,
                group_id=result["submission_id"], notes=notes, review_state="auto_labeled",
                question_ids=[item["question_id"] for item in page["questions"]]
                if page["matching_status"] == "matched" else []))
    metadata = {"classes": CLASSES, "issues": [], "confidence_threshold": .5, "duplicate_iou": .86,
                "internet_review": True, "provenance": {"demo-uploads": {
                    "source": "local demo intake", "training_status": "rights_review"}}}
    project = Project(root) if (root / "project.sqlite3").is_file() else Project.create(root, metadata, [])
    before = len(project.samples())
    project.add_samples(records)
    return len(project.samples()) - before


def reviewed_payload(project):
    from .quality import BLOCKING, inspect
    from .schema import class_map

    metadata = project.metadata()
    classes = class_map(metadata["classes"])
    pages_out = []
    for sample in project.samples():
        if sample.review_state != "human_verified" or any(
                finding["code"] in BLOCKING for finding in inspect(sample, classes, .5, .86)):
            continue
        boxes = [reviewed_row(sample, box, number) for number, box in enumerate(sample.boxes, 1)
                 if box.review_status == "approved" and box.region_role != "student_information"]
        pages_out.append({"image_id": sample.id, "width": sample.width, "height": sample.height,
                          "image_path": sample.image_path, "complete_tasks": sample.complete_tasks,
                          "annotations": boxes, "rejected_annotations": sample.rejected_annotations})
    return {"scope": "local_review", "training_approved": False, "pages": pages_out}


def demo_case_catalog(config, dataset, template_root):
    config = json.loads(read_json(config) or "[]")
    indexed = {row["image_id"]: row for row in pages(dataset)}
    templates = template_catalog(template_root)
    catalog = []
    for row in config:
        case = dict(row)
        if row.get("image_id") in indexed:
            item = indexed[row["image_id"]]
            case["path"] = local_path(dataset, item["original_image"])
            case["page"] = item
        elif row.get("template") in templates:
            case["path"] = templates[row["template"]]["reference_image"]
        if case.get("path") and case["path"].is_file():
            catalog.append(case)
    return catalog
