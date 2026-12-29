"""Keep internet source pixels, publisher labels and model suggestions separate."""
from collections import defaultdict
import hashlib
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
from shutil import disk_usage
from time import perf_counter
from zipfile import BadZipFile, ZipFile

import cv2
import numpy as np
from PIL import Image

from .detectors import OpenCVLineDetector
from .exam_config import inference_options
from .exam_matching import quality_warnings
from .exam_service import ExamService, PageInput
from .imaging import document_corners, fingerprints, preprocess, read_image, write_image
from .internet_sources import RESERVE_BYTES, append_log, initialize, validate_file, write_snapshot
from .ocr_pipeline import OcrPipeline, candidates, classify_lines, map_to_original, reading_order
from .recognition import crop
from .schema import inside, iou

IMAGE_SUFFIX = {".png", ".jpg", ".jpeg"}


def local_path(root, relative):
    path = (root / relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root.resolve()):
        raise ValueError("Dataset paths must stay inside the dataset root")
    return path


def pages(root, sources=None):
    rows = (json.loads(path.read_text(encoding="utf-8")) for path in sorted((root / "manifests/pages").glob("*.json")))
    return [row for row in rows if not sources or row["source_id"] in sources]


def raw_files(root, artifacts):
    for artifact in artifacts:
        path = root / "raw" / artifact["source_id"] / artifact["filename"]
        if path.is_file():
            yield artifact, path, validate_file(path, artifact)


def page_iterator(artifact, path, dpi):
    if artifact["adapter"] in {"mendeley_pdf", "blank_pdf"}:
        import pymupdf

        with pymupdf.open(path) as document:
            for number, page in enumerate(document, 1):
                if page.rect.width * page.rect.height * (dpi / 72) ** 2 > 35_000_000:
                    raise ValueError("Rendered page exceeds the pixel budget")
                pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
                image = cv2.cvtColor(np.frombuffer(pixmap.samples, np.uint8).reshape(
                    pixmap.height, pixmap.width, 3), cv2.COLOR_RGB2BGR)
                scale = dpi / 72
                text_lines, invisible_text_lines = [], []
                for line in page.get_texttrace():
                    text = "".join(chr(item[0]) for item in line["chars"])
                    rotated = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
                    coords = [rotated.x0, rotated.y0, rotated.x1, rotated.y1]
                    box = (max(0., coords[0] * scale), max(0., coords[1] * scale),
                           min(float(pixmap.width), coords[2] * scale), min(float(pixmap.height), coords[3] * scale))
                    if text.strip() and inside(box, pixmap.width, pixmap.height):
                        target = invisible_text_lines if line["type"] == 3 else text_lines
                        target.append({"bbox": list(box), "text": text})
                embedded = []
                for item in page.get_image_info():
                    rect = pymupdf.Rect(item["bbox"])
                    if rect.is_empty:
                        continue
                    embedded.append({"width": item["width"], "height": item["height"],
                                     "effective_dpi_xy": [round(item["width"] * 72 / rect.width, 2),
                                                          round(item["height"] * 72 / rect.height, 2)]})
                yield number, path.name, image, 1, {"text_layer": text_lines, "dpi": dpi,
                                                  "invisible_text_layer": invisible_text_lines,
                                                  "embedded_rasters": embedded}
    elif artifact["adapter"] == "clozeform":
        with ZipFile(path) as archive:
            filenames = sorted(archive.infolist(), key=lambda entry: (
                "test" not in PurePosixPath(entry.filename).parts, entry.filename))
            for member in filenames:
                rel = PurePosixPath(member.filename)
                if rel.suffix.lower() != ".png" or rel.is_absolute() or ".." in rel.parts or "_" not in rel.stem:
                    continue
                if member.file_size > 10_000_000:
                    raise ValueError("Unexpected oversize ClozeForm image")
                _, transcript = rel.stem.split("_", 1)
                with Image.open(BytesIO(archive.read(member))) as photo:
                    if photo.width * photo.height > 3_000_000:
                        raise ValueError("Crop exceeds the source pixel budget")
                    exif = int(photo.getexif().get(274, 1))
                    image = cv2.cvtColor(np.asarray(photo.convert("RGB")), cv2.COLOR_RGB2BGR)
                split = next((part for part in rel.parts if part.lower() in {"train", "test"}), None)
                yield 1, member.filename, image, exif, {"publisher_transcript": transcript, "publisher_split": split}
    elif artifact["adapter"] == "image":
        image, exif = read_image(path)
        yield 1, path.name, image, exif, {}


def render(root, artifacts, registry, max_pages, dpi, enhance=None, dry_run=False):
    if max_pages < 1 or not 150 <= dpi <= 300:
        raise ValueError("Provide a positive page limit and DPI in [150, 300]")
    selected_sources = {row["source_id"] for row in artifacts}
    known = {row["image_id"]: row for row in pages(root)}
    by_hash = {row["pixel_sha256"]: row["image_id"] for row in known.values()}
    remaining = max_pages - sum(row["source_id"] in selected_sources for row in known.values())
    if dry_run:
        return {"dry_run": True, "remaining_selection_capacity": max(0, remaining), "dpi": dpi}
    initialize(root)
    records = 0
    for artifact, path, file_sha in raw_files(root, artifacts):
        if remaining <= 0:
            break
        record = registry[artifact["source_id"]]
        try:
            for number, member, original, exif, provenance in page_iterator(artifact, path, dpi):
                key = f"{artifact['source_id']}:{file_sha}:{member}:{number}"
                uid = "web-" + hashlib.sha256(key.encode()).hexdigest()[:18]
                if uid in known:
                    continue
                if disk_usage(root).free < RESERVE_BYTES + 2 * original.nbytes:
                    raise OSError("Disk reserve reached")
                image_hash, perceptual = fingerprints(original)
                if image_hash in by_hash:
                    append_log(root / "reports" / "processing.jsonl", {"event": "exact_duplicate",
                               "image_id": uid, "duplicate_of": by_hash[image_hash]})
                    continue
                source_group = f"{artifact['source_id']}:{path.stem}"
                writer = source_group if artifact.get("pseudonym_by_file") else None
                doc_id = source_group if artifact["adapter"] != "clozeform" else uid
                adjusted, transform = preprocess(original, exif, enhance or {}) if artifact["adapter"] != "clozeform" else (
                    original, np.eye(3))
                original_file = f"processed/original/{uid}.png"
                output_file = f"processed/normalized/{uid}.png"
                write_image(root / original_file, original)
                if np.array_equal(adjusted, original):
                    output_file = original_file
                else:
                    write_image(root / output_file, adjusted)
                height, width = original.shape[:2]
                quality = quality_warnings(original) if min(width, height) >= 32 else ["small_crop"]
                if artifact["adapter"] != "clozeform" and min(width, height) < 900:
                    quality.append("low_resolution_page")
                if artifact["adapter"] == "image" and document_corners(original) is None:
                    quality.append("page_boundary_unconfirmed")
                row = {
                    "image_id": uid, "source_id": artifact["source_id"], "document_id": doc_id,
                    "writer_id": writer, "source_group": doc_id, "page_number": number, "image_width": width,
                    "image_height": height, "document_type": artifact.get("document_type", "answer_word_crop"),
                    "group": record["group"], "scope": artifact.get("scope", "auxiliary_ocr"),
                    "language": record["language"], "license": record["license"], "source_url": record["source_url"],
                    "raw_file": path.relative_to(root).as_posix(), "raw_sha256": file_sha, "archive_member": member,
                    "original_image": original_file, "processed_image": output_file,
                    "coordinate_frame": "original_raster_xyxy", "original_to_processed": transform.tolist(),
                    "exif_orientation": exif, "pixel_sha256": image_hash, "dhash": perceptual,
                    "quality_warnings": quality, "provenance": provenance, "review_status": "imported_unverified",
                }
                (root / "manifests/pages").mkdir(exist_ok=True)
                write_snapshot(root / f"manifests/pages/{uid}.json", row)
                by_hash[image_hash] = uid
                records += 1
                remaining -= 1
                if remaining <= 0:
                    break
        except (OSError, ValueError, RuntimeError, cv2.error, BadZipFile) as error:
            append_log(root / "reports" / "processing.jsonl", {"event": "processing_error",
                       "source_id": artifact["source_id"], "file": path.name, "error": type(error).__name__})
            print(f"{path.name}: {type(error).__name__}: {error}")
    return {"new_pages_or_crops": records, "selection_limit": max_pages}


def annotation(page, index, box, *, text_type="unknown_text", role="other_region", text=None,
               source="model_generated", confidence=None, warnings=(), question_id=None, polygon=None):
    return {
        "annotation_id": f"{page['image_id']}:{source}:{index}", "bbox": list(box), "polygon": polygon,
        "text_type": "unknown_text" if text_type == "unknown" else text_type, "region_role": role,
        "question_id": question_id,
        "transcript": text, "answer_status": "unknown", "annotation_source": source,
        "detection_confidence": confidence, "recognition_confidence": None,
        "review_status": "pending_review" if source == "model_generated" else "imported_unverified",
        "requires_review": True, "warnings": list(warnings),
    }


def import_annotations(root, sources=None, sidecar=None):
    by_page = defaultdict(list)
    indexed = {row["image_id"]: row for row in pages(root, sources)}
    if sidecar:
        raw_sidecar = Path(sidecar).read_bytes()
        sidecar_hash = hashlib.sha256(raw_sidecar).hexdigest()
        rows = json.loads(raw_sidecar)
        for row in rows:
            by_page[row["image_id"]].append(row)
        if by_page.keys() - indexed.keys():
            raise ValueError("Annotation sidecar contains unknown image IDs")
    count = 0
    for source_id in {page["source_id"] for page in indexed.values()}:
        question = root / "raw" / source_id / "Question.txt"
        reference = root / "templates" / f"{source_id}-question-text.json"
        if source_id == "mendeley-sf3kvjwknt-v1" and question.is_file() and not reference.exists():
            raw = question.read_bytes()
            page = next(page for page in indexed.values() if page["source_id"] == source_id)
            write_snapshot(reference, {"source_id": source_id, "license": page["license"],
                           "source_url": page["source_url"], "sha256": hashlib.sha256(raw).hexdigest(),
                           "format": "publisher_question_text", "spatial_template_available": False,
                           "text": raw.decode("utf-8-sig")})
    for page in indexed.values():
        uid = page["image_id"]
        if sidecar and uid not in by_page:
            continue
        suffix = f"-{sidecar_hash[:16]}" if sidecar else ""
        destination = root / f"annotations/imported/{uid}{suffix}.json"
        if destination.exists():
            continue
        result = []
        prov = {} if sidecar else page["provenance"]
        if "publisher_transcript" in prov:
            result.append(annotation(page, 1, [0, 0, page["image_width"], page["image_height"]],
                                     text_type="handwritten_text", text=prov["publisher_transcript"],
                                     source="publisher_transcript", warnings=["bbox_is_crop_extent"]))
        for line in prov.get("text_layer", []):
            result.append(annotation(page, len(result) + 1, line["bbox"], text=line["text"],
                                     text_type="printed_text" if page["document_type"] == "blank_exam_template"
                                     else "unknown_text", source="source_pdf_text_layer"))
        for row in by_page[uid]:
            if not inside(row["bbox"], page["image_width"], page["image_height"]):
                raise ValueError("Publisher sidecar bounding box is outside the original raster")
            record = annotation(page, len(result) + 1, row["bbox"], text=row.get("transcript"),
                                polygon=row.get("polygon"), text_type=row.get("text_type", "unknown_text"),
                                role=row.get("region_role", "other_region"), question_id=row.get("question_id"),
                                source="publisher_sidecar")
            record["source_reference"] = row.get("source_reference")
            record["annotation_id"] += f":{sidecar_hash[:16]}"
            record["sidecar_sha256"] = sidecar_hash
            record["source_annotation_id"] = row.get("annotation_id")
            record["source_links"] = row.get("links", [])
            record["answer_status"] = row.get("answer_status", "unknown")
            result.append(record)
        if result:
            write_snapshot(destination, {"image_id": uid, "annotations": result})
            count += len(result)
    return count


def question_roles(lines, shape):
    """Suggest spatial Q/answer links only for explicit, ordered numbered cues."""
    cues = []
    for index, line in enumerate(lines):
        if not line.text or line.box[1] < .1 * shape[0] or line.box[0] > .35 * shape[1]:
            continue
        match = re.match(r"^\s*(?:Q(?:uestion)?\s*)?(\d{1,2})\s*[.)]\s*", line.text, flags=re.I)
        if match:
            cues.append((index, int(match[1]), line.box[1], match.end()))
    if len(cues) < 2 or any(not (a[1] < b[1] and a[2] + 12 < b[2]) for a, b in zip(cues, cues[1:])):
        return {}
    roles = {}
    for (index, number, _, prefix), (next_index, *_) in zip(cues, cues[1:]):
        line = lines[index]
        roles[index] = ("question_number" if not line.text[prefix:].strip() else "other_region", str(number))
        for cursor in range(index + 1, next_index):
            item = lines[cursor]
            if item.text_type == "handwritten_text" and abs(item.box[0] - line.box[0]) < .2 * shape[1]:
                roles[cursor] = ("answer_region", str(number))
    return roles


def auto_label(root, sources, config, device, max_pages, ocr_pages, ocr_lines, dry_run=False):
    if min(max_pages, ocr_lines) < 1 or ocr_pages < 0:
        raise ValueError("Invalid page or OCR budget")
    selected = [row for row in pages(root, sources) if row["scope"] != "auxiliary_ocr"
                and not (root / f"annotations/auto/{row['image_id']}.json").exists()][:max_pages]
    if dry_run or not selected:
        return {"selected_pages": len(selected), "ocr_pages": min(ocr_pages, len(selected)), "dry_run": dry_run}
    cv2.setNumThreads(2)
    service = ExamService(OcrPipeline.from_models(**inference_options(config, device=device)))
    pipeline = service.pipeline
    baseline = OpenCVLineDetector({"target_class": "handwritten_line"}, {0: "handwritten_line"})
    total = texts = 0
    for index, page in enumerate(selected):
        uid = page["image_id"]
        warnings, timings = [], {}
        agreement = None
        try:
            image, _ = read_image(local_path(root, page["processed_image"]))
            inverse = np.linalg.inv(page["original_to_processed"])
            if page.get("template"):
                template = page["template"]
                reference, definition = (local_path(root, template[field]) for field in ("image", "definition"))
                result = service.process_submission([PageInput(local_path(root, page["original_image"]),
                                                               page["page_number"], reference, definition)], uid)
                output = result["pages"][0]
                rows = [annotation(page, number, line["bounding_box"], text_type=line["text_type"],
                                   role=line.get("region_role", "other_region"), text=line["recognized_text"],
                                   confidence=line["detection_confidence"], warnings=line["routing_reasons"],
                                   question_id=line["question_id"]) for number, line in enumerate(output["lines"], 1)]
                warnings.extend(output["warnings"])
                timings.update(output["latency_ms"])
            else:
                yolo, paddle = pipeline.detect(image, timings, warnings)
                classify_lines(yolo, paddle, [], [])
                start = perf_counter()
                alternative = candidates(baseline(image), "opencv", image.shape)
                timings["opencv_detection"] = (perf_counter() - start) * 1000
                agreement = {"yolo_proposals": len(yolo), "paddle_proposals": len(paddle),
                             "opencv_proposals": len(alternative), "yolo_iou_gte_035_opencv": 0,
                             "yolo_iou_gte_035_paddle": 0}
                for line in yolo:
                    if any(iou(line.box, proposal.box) >= .35 for proposal in alternative):
                        agreement["yolo_iou_gte_035_opencv"] += 1
                    else:
                        line.warnings.append("detector_disagreement")
                    if any(iou(line.box, proposal.box) >= .35 for proposal in paddle):
                        agreement["yolo_iou_gte_035_paddle"] += 1
                    else:
                        line.warnings.append("paddle_detector_disagreement")
                ordered = reading_order(yolo + paddle)
                if index < ocr_pages:
                    hand = [line for line in ordered if line.source == "yolo"][:ocr_lines]
                    pipeline.recognize(image, hand, [], timings, warnings)
                    if pipeline.paddle_recognizer:
                        generic = [line for line in ordered if line.source == "paddle_detection"
                                   and "paddle_overlaps_yolo" not in line.warnings][:ocr_lines]
                        try:
                            recognized = pipeline.paddle_recognizer.recognize_crops(
                                [crop(image, line.box) for line in generic])
                            if len(recognized) != len(generic):
                                raise ValueError("Paddle recognition returned an unexpected row count")
                            for line, text in zip(generic, recognized, strict=True):
                                line.text = text
                                line.ocr_engine = "paddleocr"
                                line.warnings.append("generic_ocr_type_unverified")
                        except (ValueError, RuntimeError, OSError, cv2.error):
                            warnings.append("paddle_generic_recognition_failed")
                roles = question_roles(ordered, image.shape)
                rows = []
                for position, line in enumerate(ordered):
                    box = map_to_original(line.box, inverse, (page["image_height"], page["image_width"]))
                    if box is None:
                        continue
                    role, qid = roles.get(position, ("other_region", None))
                    text = line.text
                    if text and re.match(r"^\s*(?:student name|name|roll (?:no|number))\b", text, re.I):
                        role, qid, text = "student_information", None, None
                    record = annotation(page, position + 1, box, text_type=line.text_type,
                                        role=role, text=text, confidence=line.detection_confidence,
                                        warnings=line.warnings, question_id=qid)
                    record["model_provenance"] = {"detector": line.source, "recognizer": line.ocr_engine}
                    rows.append(record)
                timings["opencv_proposal_count"] = len(alternative)
            write_snapshot(root / f"annotations/auto/{uid}.json",
                           {"image_id": uid, "annotations": rows, "warnings": warnings, "stage_info": timings,
                            "detector_agreement": agreement,
                            "devices": pipeline.devices()})
            total += len(rows)
            texts += sum(bool(row["transcript"]) for row in rows)
            print(f"{index + 1}/{len(selected)} {uid}: {len(rows)} proposals", flush=True)
        except (ValueError, RuntimeError, OSError, cv2.error) as error:
            append_log(root / "reports" / "auto-label-errors.jsonl", {"image_id": uid, "error": type(error).__name__})
            print(f"{uid}: {type(error).__name__}: {error}", flush=True)
    return {"pages_attempted": len(selected), "proposal_boxes": total, "model_transcripts": texts}
