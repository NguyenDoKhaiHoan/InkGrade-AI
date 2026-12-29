"""In-process CV adapter and CLI for English exam submissions."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
from threading import Lock
from time import perf_counter

import cv2
import numpy as np
from PIL.Image import DecompressionBombError

from .benchmark import distance
from .answer_grouping import group_answers, question_prefix
from .exam_config import DEFAULT_CONFIG, inference_options
from .exam_matching import match_exam, quality_warnings, register, validate_definition
from .exam_templates import file_hash
from .free_form import (DOCUMENT_TYPES, FREE_FORM, UNKNOWN, fuse_lines,
                        prepare_crop, same_line, tiled_yolo)
from .imaging import write_image
from .ocr_pipeline import (
    EXCLUDED_LINE_WARNINGS, OcrPipeline, classify_lines, clip_box, coverage, load_image, map_to_original,
    normalized_ocr, reading_order, timed,
)
from .recognition import crop
from .printed_detection import hybrid_proposals, template_proposals, validate_printed_anchors
from .question_numbers import decide_number, inspect_number_crops
from .submission_contract import validate_submission
from .template_handwriting import answer_ink_crop, recover_answer_lines


@dataclass(frozen=True)
class PageInput:
    image: Path
    page_number: int = 1
    reference: Path | None = None
    definition: Path | None = None
    rotate: int = 0
    question_catalog: dict | None = None


def read_reference(page):
    if not page.reference or not page.definition:
        raise ValueError("Provide both the reference template image and its definition")
    definition = json.loads(page.definition.read_text(encoding="utf-8"))
    if not isinstance(definition, dict):
        raise ValueError("Expected a template definition object")
    validate_definition(definition)
    validate_printed_anchors(definition.get("printed_lines", []))
    if definition.get("printed_lines") and definition.get("printed_line_source") != "original_pdf_text_layer":
        raise ValueError("Printed anchors must declare original PDF provenance")
    if definition["page_number"] != page.page_number:
        raise ValueError("Page number differs from the selected template")
    question_text = {}
    for question in definition.get("questions", []):
        identifier, printed_text = question.get("question_id"), question.get("printed_text")
        if not isinstance(identifier, str) or not isinstance(printed_text, str) or identifier in question_text:
            raise ValueError("Invalid or duplicate question metadata")
        question_text[identifier] = printed_text
    for region in definition["regions"]:
        if region["region_role"] == "question_region":
            text = question_text.get(region["question_id"], region.get("question_text"))
            if text is not None and not isinstance(text, str):
                raise ValueError("Question text must be a string")
            region["question_text"] = text
    if definition.get("reference_sha256") != file_hash(page.reference):
        raise ValueError("Reference SHA-256 differs from the selected template version")
    reference, orientation = load_image(page.reference)
    if orientation != 1:
        raise ValueError("Reference template must be stored upright")
    height, width = reference.shape[:2]
    if (definition.get("reference_width", width), definition.get("reference_height", height)) != (width, height):
        raise ValueError("Reference image dimensions differ from the definition")
    return reference, definition


def template_regions(definition, image):
    height, width = image.shape[:2]
    return [{**region, "box": tuple(float(value) * scale for value, scale in
                                    zip(region["box"], (width, height, width, height), strict=True))}
            for region in definition["regions"]]


def question_candidates(line, regions):
    overlaps = [(region, coverage(line.box, region["box"])) for region in regions]
    answers = {region["question_id"] for region, fraction in overlaps
               if region["region_role"] == "answer_region" and fraction >= .25}
    if (len(answers) != 1 or not any(fraction >= .65 and region["region_role"] == "answer_region"
                       for region, fraction in overlaps)):
        return None
    return answers.pop()


def answer_questions(definition, layout, lines, warnings, reliable):
    ordered = {}
    for region in definition["regions"]:
        if region["region_role"] == "question_region":
            ordered.setdefault(region["question_id"], region.get("question_text"))
    questions = []
    for question_id, question_text in ordered.items():
        linked = [line for line in lines if line["question_id"] == question_id]
        handwriting = [line for line in linked if line["text_type"] == "handwritten_text"]
        answer_regions = [region for region in layout["regions"]
                          if region["question_id"] == question_id and region["region_role"] == "answer_region"]
        notes = []
        text = None
        status = "unknown"
        evidence = "unresolved"
        if not reliable:
            notes.append("template_match_uncertain")
            evidence = "mapping_uncertain"
        elif linked and len(handwriting) == len(linked) and all(
                line["recognized_text"] is not None and line["recognized_text"].strip() for line in linked):
            text = "\n".join(line["recognized_text"] for line in linked)
            status = "answered"
            evidence = "recognized"
        elif handwriting or linked:
            notes.append("answer_content_requires_review")
            states = {line.get("ocr_status") for line in handwriting}
            if states & {"inference_failed", "engine_unavailable"}:
                evidence = "ocr_failed"
            elif "empty_output" in states:
                evidence = "ocr_empty"
            elif not handwriting:
                evidence = "ink_without_handwriting_detection"
            else:
                evidence = "incomplete_or_conflicting_lines"
        elif (answer_regions and "yolo_failed" not in warnings and "unassigned_answer_line" not in warnings
              and all(region["answer_status"] == "no_added_content_detected" for region in answer_regions)):
            status = "blank"
            evidence = "blank_candidate"
            notes.append("blank_candidate_requires_review")
        else:
            notes.append("answer_not_resolved")
            if any(region["answer_status"] == "added_content_candidate" for region in answer_regions):
                evidence = "ink_without_handwriting_detection"
        scores = [item["detection_confidence"] for item in handwriting]
        raw_lines = [line["recognized_text"] for line in handwriting if line["recognized_text"]]
        questions.append({
            "question_id": question_id, "question_text": question_text,
            "recognized_answer": text, "answer_status": status,
            "answer_evidence": evidence, "raw_ocr": "\n".join(raw_lines) or None,
            "normalized_ocr": "\n".join(filter(None, map(normalized_ocr, raw_lines))) or None,
            "question_text_source": "original_exam" if question_text is not None else None,
            "text_source": "handwritten_ocr" if text is not None else None,
            "text_type": ("mixed_text" if any(line["text_type"] == "mixed_text" for line in linked)
                          else "handwritten_text" if handwriting else "unknown"),
            "bounding_boxes": [line["bounding_box"] for line in linked],
            "line_ids": [line["line_id"] for line in linked],
            "detection_confidence": min(scores) if scores and all(score is not None for score in scores) else None,
            "recognition_confidence": None, "matching_status": "matched" if reliable else "uncertain",
            "requires_review": True, "warnings": notes,
        })
    return questions


def text_alignment(lines, regions):
    """Flag substantial disagreement as uncertain and retain minor OCR differences for review."""
    warnings = set()
    for region in regions:
        expected = region.get("question_text")
        if region["region_role"] != "question_region" or not expected:
            continue
        observed = " ".join(line.text for line in lines if line.text and line.text_type == "printed_text"
                            and coverage(line.box, region["box"]) >= .8)
        expected_text = "".join(re.findall(r"\w", expected.casefold().replace("_", "")))
        observed_text = "".join(re.findall(r"\w", observed.casefold().replace("_", "")))
        if not expected_text or not observed_text or expected_text == observed_text:
            continue
        relative_length = len(observed_text) / len(expected_text)
        if (len(expected_text) >= 12 and .75 <= relative_length <= 1.25
                and distance(expected_text, observed_text) / len(expected_text) >= .35):
            warnings.add("printed_question_ocr_disagrees")
        else:
            warnings.add("printed_question_ocr_variation")
    return sorted(warnings)


def mark_protected_lines(lines, regions):
    roles = {"student_information": "student_information_excluded",
             "crossed_out_text": "crossed_out_text_requires_review"}
    for line in lines:
        for region in regions:
            warning = roles.get(region["region_role"])
            if warning and coverage(line.box, region["box"]) >= .15 and warning not in line.warnings:
                line.warnings.append(warning)


def visualize(image, lines, layout):
    output = image.copy()
    colors = {"handwritten_text": (48, 43, 223), "printed_text": (238, 98, 24),
              "mixed_text": (127, 53, 188), "unknown": (32, 170, 235)}
    for region in layout:
        x0, y0, x1, y1 = map(round, region["bounding_box"])
        color = (56, 148, 34) if region["region_role"] == "answer_region" else (175, 143, 28)
        cv2.rectangle(output, (x0, y0), (x1, y1), color, 2)
        label = region["region_role"]
        if region["question_id"] is not None:
            label += f" {region['question_id']}"
        cv2.putText(output, label, (x0, max(10, y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, .45, color, 1)
    for line in lines:
        x0, y0, x1, y1 = map(round, line["bounding_box"])
        cv2.rectangle(output, (x0, y0), (x1, y1), colors[line["text_type"]], 2)
    return output


class ExamService:
    def __init__(self, pipeline):
        self.pipeline = pipeline
        # Ultralytics and lazy model initialization are stateful across requests.
        self.inference_lock = Lock()

    @classmethod
    def from_config(cls, config=DEFAULT_CONFIG, **overrides):
        return cls(OcrPipeline.from_models(**inference_options(config, **overrides)))

    def process_page(self, page, submission_id, *, preview_dir=None, generic_ocr_limit=0,
                     document_mode=None, trace=None, crop_variant="raw"):
        page_start = perf_counter()
        latencies = {}
        warnings = []
        definition = None
        layout = {"matching_status": "not_requested", "regions": [], "warnings": []}
        region_models = []
        anchors = []
        additions = None
        to_original = np.eye(3)
        with timed(latencies, "preprocessing"):
            try:
                original, orientation = load_image(page.image)
                image, transform = self.pipeline.preprocess(original, orientation, page.rotate)
                to_original = np.linalg.inv(transform)
            except (OSError, ValueError, DecompressionBombError, cv2.error):
                latencies["total"] = (perf_counter() - page_start) * 1000
                return {
                    "page_number": page.page_number, "image_width": None, "image_height": None,
                    "matching_status": "unmatched", "requires_review": True, "status": "failed",
                    "questions": [], "lines": [], "layout_regions": [], "engine_devices": {},
                    "warnings": ["invalid_input_image"], "latency_ms": latencies,
                }, None
        height, width = original.shape[:2]
        warnings.extend(quality_warnings(image))
        layout_transform = to_original
        if page.reference or page.definition:
            with timed(latencies, "matching"):
                try:
                    reference, definition = read_reference(page)
                    registration = register(reference, image)
                    evidence = {}
                    layout = match_exam(
                        reference, image, definition, submission_id, registration=registration,
                        anchor_roles=("question_region", "question_number", "instruction_region"),
                        evidence=evidence,
                    )
                    if layout["matching_status"] == "matched":
                        matrix, _ = registration
                        aligned = evidence["aligned"]
                        anchors = template_proposals(reference, aligned, definition.get("printed_lines", []))
                        image, additions = aligned, evidence["additions"]
                        half = np.array([[1., 0., .5], [0., 1., .5], [0., 0., 1.]])
                        to_original = to_original @ half @ matrix @ np.linalg.inv(half)
                        region_models = template_regions(definition, image)
                except (ValueError, OSError, DecompressionBombError, TypeError, AttributeError,
                        cv2.error, np.linalg.LinAlgError):
                    layout = {"matching_status": "unmatched", "regions": [], "warnings": ["unsupported_template"]}
        warnings.extend(layout["warnings"])
        printed = [region["box"] for region in region_models if
                   region["region_role"] in {"question_region", "question_number", "instruction_region"}
                   or region.get("text_type") == "printed"]
        if definition and definition.get("printed_lines") and layout["matching_status"] == "matched":
            printed = [anchor.box for anchor in anchors]
        answers = [region["box"] for region in region_models if region["region_role"] == "answer_region"]
        document_type, captured = None, {}
        number_observations, number_crops = {}, {}
        recovered, region_evidence = [], []
        trace_path = preview_dir / f"page-{page.page_number}-ocr" if preview_dir is not None else None

        def keep_crop(line, array):
            if trace_path is not None:
                path = trace_path / f"crop-{len(captured)+1:04d}.png"
                write_image(path, array)
                captured[id(line)] = path.name

        capture = keep_crop if trace is not None and trace_path is not None else None
        with self.inference_lock:
            if trace is None:
                yolo, paddle = self.pipeline.detect(image, latencies, warnings)
            else:
                trace["raw"] = {}
                yolo, paddle = self.pipeline.detect(image, latencies, warnings, raw=trace["raw"])
            with timed(latencies, "classification_and_reading_order"):
                registered = layout["matching_status"] == "matched"
                if document_mode and not registered and document_mode != "template_based_exam":
                    covered = sum(any(same_line(item.box, hand.box) for hand in yolo) for item in paddle)
                    if (len(paddle) >= 4 and covered < .68 * len(paddle) and max(image.shape[:2]) > 1400):
                        with timed(latencies, "yolo_tiles"):
                            try:
                                extra = tiled_yolo(image, self.pipeline.detector)
                                yolo.extend(extra)
                                if trace is not None:
                                    trace["raw"]["yolo_tiled"] = [{"bbox": line.box, "confidence":
                                        line.detection_confidence, "warnings": line.warnings} for line in extra]
                            except (ValueError, RuntimeError, OSError, cv2.error):
                                warnings.append("tiled_yolo_failed")
                    evidence = {} if trace is not None else None
                    document_type, unified = fuse_lines(image, yolo, paddle, document_mode, trace=evidence)
                    yolo = [item for item in unified if item.text_type == "handwritten_text"]
                    paddle = [item for item in unified if item.text_type != "handwritten_text"]
                    if trace is not None:
                        trace["filtered_lines"] = evidence["filtered"]
                        trace["discarded_lines"] = evidence["discarded"]
                else:
                    paddle = hybrid_proposals(anchors, paddle)
                    classify_lines(yolo, paddle, printed, answers, additions)
                    mark_protected_lines(yolo + paddle, region_models)
                    if registered and additions is not None:
                        recovered, region_evidence = recover_answer_lines(additions, region_models, yolo, paddle)
                        yolo.extend(recovered)
                    if document_mode:
                        document_type = DOCUMENT_TYPES[0] if registered else UNKNOWN
                        if not registered:
                            warnings.append("template_mode_requires_matching_reference")
                yolo, paddle = reading_order(yolo), reading_order(paddle)
            recognize_options = {}
            if capture:
                recognize_options["capture"] = capture
            if document_type == FREE_FORM and crop_variant != "raw":
                recognize_options["cropper"] = lambda source, box: prepare_crop(source, box, crop_variant)
            elif recovered:
                recovered_boxes = {line.box for line in recovered}
                recognize_options["cropper"] = lambda source, box: (
                    answer_ink_crop(source, additions, box) if box in recovered_boxes else crop(source, box))
            self.pipeline.recognize(image, yolo, paddle, latencies, warnings, **recognize_options)
            if generic_ocr_limit:
                self.pipeline.recognize_unknown(image, paddle, latencies, warnings, generic_ocr_limit,
                                                **({"capture": capture} if capture else {}))
            if document_type == FREE_FORM:
                number_observations, number_crops = inspect_number_crops(
                    image, yolo, self.pipeline.recognizer, self.pipeline.paddle_recognizer, latencies, warnings)
            devices = self.pipeline.devices()
        if not any(line.text_type in {"handwritten_text", "mixed_text"} for line in yolo) and "yolo_failed" not in warnings:
            warnings.append("no_handwriting_detected")
        if self.pipeline.paddle_detector is None:
            warnings.append("paddle_detection_unavailable")
        if any(engine["cpu_fallback"] for engine in devices.values()):
            warnings.append("inference_cpu_fallback")
        with timed(latencies, "answer_extraction"):
            alignment_warnings = text_alignment(paddle, region_models)
            warnings.extend(alignment_warnings)
            matching_status = ("uncertain" if "printed_question_ocr_disagrees" in alignment_warnings
                               else layout["matching_status"])
            reliable = matching_status == "matched"
            lines = []
            trace_crops = {}
            number_rows, prefix_crops, answer_crops = {}, {}, {}
            for item in reading_order(yolo + paddle):
                box = map_to_original(item.box, to_original, original.shape)
                if box is None:
                    warnings.append("line_outside_original_image")
                    continue
                alternate = any(reason in item.warnings for reason in
                                ("paddle_overlaps_yolo", "alternate_answer_line_detection"))
                question = None
                protected = not EXCLUDED_LINE_WARNINGS.isdisjoint(item.warnings)
                if (reliable and item.source != "template" and item.text_type != "printed_text"
                        and not alternate and not protected):
                    question = question_candidates(item, region_models)
                    if question is None and any(coverage(item.box, area) >= .25 for area in answers):
                        warnings.append("unassigned_answer_line")
                overlaps = [(coverage(item.box, region["box"]), region["region_role"]) for region in region_models]
                fraction, role = max(overlaps, default=(0., "unknown"))
                if question is not None:
                    role = "answer_region"
                elif fraction < .5:
                    role = "unknown"
                if "student_information_excluded" in item.warnings:
                    role = "student_information"
                elif "crossed_out_text_requires_review" in item.warnings:
                    role = "crossed_out_text"
                text_source = {"paddleocr": "printed_ocr", "trocr": "handwritten_ocr"}.get(item.ocr_engine)
                lines.append({"line_id": len(lines) + 1, "question_id": question, "bounding_box": box,
                              "source": item.source, "text_type": item.text_type, "recognized_text": item.text,
                              "raw_ocr": item.text, "normalized_ocr": normalized_ocr(item.text),
                              "ocr_status": item.ocr_status, "ocr_token_score": item.ocr_token_score,
                              "text_source": text_source if item.text is not None and
                              "generic_ocr_type_unverified" not in item.warnings else None,
                              "region_role": role, "ocr_engine": item.ocr_engine,
                              "routing_reasons": [*item.routing_reasons, "unique_answer_region"] if question else
                              item.routing_reasons,
                              "requires_review": item.ocr_engine == "manual_review" or item.text is None or not reliable
                              or "generic_ocr_type_unverified" in item.warnings,
                              "detection_confidence": item.detection_confidence,
                              "recognition_confidence": None, "warnings": item.warnings})
                if protected:
                    warnings.extend(EXCLUDED_LINE_WARNINGS.intersection(item.warnings))
                if id(item) in captured:
                    trace_crops[str(len(lines))] = captured[id(item)]
                observation = number_observations.get(id(item))
                if document_type == FREE_FORM and item.text_type == "handwritten_text":
                    result = dict(observation or {})
                    result.update(decide_number(question_prefix(item.text), result, page.question_catalog))
                    for key in ("bbox", "answer_text_bbox"):
                        if result.get(key):
                            result[key] = map_to_original(result[key], to_original, original.shape)
                    number_rows[str(len(lines))] = result
                if observation and trace_path is not None and trace is not None:
                    filename = f"prefix-{len(lines):04d}.png"
                    write_image(trace_path/filename, number_crops[id(item)])
                    prefix_crops[str(len(lines))] = filename
                    if (answer_box := observation.get("answer_text_bbox")) is not None:
                        filename = f"answer-text-{len(lines):04d}.png"
                        write_image(trace_path/filename, crop(image, answer_box))
                        answer_crops[str(len(lines))] = filename
            questions = answer_questions(definition, layout, lines, warnings, reliable) if definition else []
            free_form = []
            ambiguous = []
            if document_type == FREE_FORM:
                free_form, ambiguous = group_answers(lines, width, number_observations={
                    int(key): row for key, row in number_rows.items()}, catalog=page.question_catalog)
                if ambiguous:
                    warnings.append("ambiguous_question_number_candidates")
                if not any(row["detected_question_number"] for row in free_form):
                    warnings.append("no_reliable_question_number_anchor")
            if trace is not None:
                for key, proposals in trace["raw"].items():
                    trace["raw"][key] = [{**item, "bbox": map_to_original(item["bbox"], to_original, original.shape)}
                                         for item in proposals if clip_box(item["bbox"], image.shape)]
                trace["filtered"] = [{"bbox": map_to_original(item.box, to_original, original.shape),
                                      "source": item.source, "confidence": item.detection_confidence,
                                      "text_type": item.text_type, "warnings": item.warnings,
                                      "ocr_engine": item.ocr_engine, "ocr_status": item.ocr_status,
                                      "routing_reasons": item.routing_reasons}
                                     for item in trace.pop("filtered_lines", yolo + paddle)]
                trace["discarded"] = [{"bbox": map_to_original(item.box, to_original, original.shape),
                                        "source": item.source, "confidence": item.detection_confidence, "reason": reason}
                                       for item, reason in trace.pop("discarded_lines", ())]
                trace["template_ink"] = [{**row, "bbox": map_to_original(row["bbox"], to_original, original.shape),
                    "candidates": [{**candidate, "bbox": map_to_original(candidate["bbox"], to_original, original.shape)}
                                   for candidate in row["candidates"]]} for row in region_evidence]
                trace["answer_mapping"] = [{"line_id": line["line_id"], "question_id": line["question_id"],
                    "bbox": line["bounding_box"], "region_role": line["region_role"], "status": line["ocr_status"],
                    "routing_reasons": line["routing_reasons"], "raw": line["raw_ocr"], "normalized": line["normalized_ocr"],
                    "token_score": line["ocr_token_score"]} for line in lines]
                trace["crop_files"] = trace_crops
                trace["prefixes"] = {int(key): row.get("trocr") for key, row in number_rows.items() if row.get("trocr")}
                trace["prefix_crop_files"] = prefix_crops
                trace["answer_text_crop_files"] = answer_crops
                trace["number_observations"] = number_rows
                trace["ambiguous_anchor_ids"] = ambiguous
        layout_regions = []
        for region in layout["regions"]:
            box = map_to_original(region["bounding_box"], layout_transform, original.shape)
            if box is not None:
                layout_regions.append({**region, "bounding_box": box})
        if preview_dir is not None:
            write_image(preview_dir / f"page-{page.page_number}-preprocessed.png", image)
            write_image(preview_dir / f"page-{page.page_number}-overlay.png", visualize(original, lines, layout_regions))
        status = ("partial" if any(warning.endswith("_failed") for warning in warnings)
                  or matching_status in {"uncertain", "unmatched"} else "completed")
        latencies["total"] = (perf_counter() - page_start) * 1000
        return {
            "page_number": page.page_number, "image_width": width, "image_height": height,
            "matching_status": matching_status, "requires_review": True, "status": status,
            "questions": questions, "lines": lines, "layout_regions": layout_regions,
            "warnings": list(dict.fromkeys(warnings)), "latency_ms": latencies, "engine_devices": devices,
            **({"question_number_evidence": number_rows,
                "unassigned_handwriting_line_ids": [line["line_id"] for line in lines if
                    line["text_type"] == "handwritten_text" and not any(line["line_id"] == row["line_id"]
                    for group in free_form for row in group["answer_lines"])]} if document_type == FREE_FORM else {}),
            **({"document_type": document_type, "free_form_answers": free_form} if document_mode else {}),
        }, definition

    def process_submission(self, pages, submission_id, *, preview_dir=None, generic_ocr_limit=0,
                           document_mode=None, traces=None, crop_variant="raw"):
        pages = tuple(pages)
        numbers = [item.page_number for item in pages]
        if (not isinstance(submission_id, str) or not submission_id.strip() or not numbers
                or any(type(number) is not int or number < 1 for number in numbers)
                or len(set(numbers)) != len(numbers)):
            raise ValueError("Submission ID and distinct positive page numbers are required")
        start = perf_counter()
        preview_options = {"preview_dir": preview_dir}
        if generic_ocr_limit:
            preview_options["generic_ocr_limit"] = generic_ocr_limit
        if document_mode is not None:
            if document_mode not in ("auto", *DOCUMENT_TYPES):
                raise ValueError("Unknown document type")
            preview_options.update(document_mode=document_mode, crop_variant=crop_variant)
        results = [self.process_page(page, submission_id, **preview_options)
                   if traces is None else self.process_page(
                       page, submission_id, trace=traces.setdefault(page.page_number, {}), **preview_options)
                   for page in sorted(pages, key=lambda item: item.page_number)]
        identities = {(definition["exam_id"], definition["template_version"])
                      for _, definition in results if definition}
        warnings = []
        if len(identities) > 1:
            warnings.append("conflicting_template_versions")
            for page, _ in results:
                page["questions"] = []
                page["matching_status"] = "uncertain"
                for line in page["lines"]:
                    line["question_id"] = None
        exam_id, version = next(iter(identities)) if len(identities) == 1 else (None, None)
        statuses = [page["status"] for page, _ in results]
        status = "completed"
        if all(item == "failed" for item in statuses):
            status = "failed"
        elif warnings or any(item != "completed" for item in statuses):
            status = "partial"
        return validate_submission({
            "schema_version": "1.0", "submission_id": submission_id, "exam_id": exam_id,
            "template_version": version, "status": status, "content_trust": "untrusted_text_data",
            "coordinate_frame": "original_pixels_xyxy", "processing_time_ms": (perf_counter() - start) * 1000,
            "warnings": warnings, "pages": [page for page, _ in results],
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("image", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    for option in ("weights", "model", "template", "definition", "paddle-det", "paddle-rec", "config"):
        parser.add_argument(f"--{option}", type=Path)
    parser.add_argument("--profile")
    parser.add_argument("--submission-id", required=True)
    parser.add_argument("--device")
    parser.add_argument("--page-number", type=int, default=1)
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0)
    parser.add_argument("--previews", action="store_true")
    args = parser.parse_args()
    if bool(args.template) != bool(args.definition):
        parser.error("Provide --template and --definition together")
    explicit_models = any((args.weights, args.model, args.paddle_det, args.paddle_rec))
    if explicit_models:
        if args.config or args.profile or not (args.weights and args.model):
            parser.error("Use either --config/--profile or explicit --weights and --model")
        service = ExamService(OcrPipeline.from_models(
            args.weights, args.model, device=args.device or "cpu",
            batch_size=4 if args.batch_size is None else args.batch_size,
            paddle_det=args.paddle_det, paddle_rec=args.paddle_rec,
        ))
    else:
        service = ExamService.from_config(args.config or DEFAULT_CONFIG, profile=args.profile,
                                          device=args.device, batch_size=args.batch_size)
    args.output.mkdir(parents=True, exist_ok=False)
    result = service.process_submission(
        [PageInput(args.image, args.page_number, args.template, args.definition, args.rotate)],
        args.submission_id, preview_dir=args.output if args.previews else None)
    with (args.output / "submission.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2)
    print(result["status"], args.output / "submission.json")


if __name__ == "__main__":
    main()
