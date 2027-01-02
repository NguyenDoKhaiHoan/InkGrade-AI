"""Unified local CV release service. Inputs and review never trigger grading."""
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import logging
from math import isfinite
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import RLock
from time import perf_counter
from uuid import uuid4

import cv2
from jsonschema import Draft202012Validator
import numpy as np

from .answer_state_resolver_v2 import ResolverPolicy
from .boxed_answers import (ISOLATED_NUMBER, answer_frames, frame_crops, frame_prompt, notebook_rows, number_crop,
                            prompt_window, prompt_without_number)
from .demo_workflow import MAX_DOCUMENT_PAGES, MAX_INPUT_BYTES, PageLimitExceeded, stage_document
from .exam_service import ExamService, PageInput
from .imaging import deskew, orient, transform_box, write_image
from .layout_inference_v2 import classify_layout, layout_from_images, torch_classifier, verified_template
from .layout_parser_v2 import LayoutConfig, line_record
from .mcq_focused_ocr import retry_missing_labels
from .mcq_layout import TextLine
from .mixed_worksheet import read_marks, statement_run, statement_window, writing_rows
from .multiple_choice import pdf_lines
from .numbered_worksheet import inline_groups, number_labels, picture_marks, picture_numbers, read_numbers
from .ocr_pipeline import load_image
from .question_numbers import original_question_catalog
from .recognition import crop
from .ruled_writing import (clipped_writing_prompt, is_writing_instruction, recognize_ruled_lines, ruled_line_crops,
                            writing_heading, writing_prompt)
from .schema import Box, inside, iou
from .selected_writing import area_rows
from .unpaired_circle_marks import (REVISION as MCQ_CIRCLE_REVISION, circle_evidence,
                                    circle_evidence_with_crop_jitter, resolve_unpaired_circle,
                                    standalone_label_evidence)
from .worksheet_blanks import worksheet_answers


MCQ, WRITTEN, FREE_FORM, FREE_MCQ = ("template_based_multiple_choice", "template_based_written_answers",
                                     "free_form_handwritten_answers", "template_free_multiple_choice")
MODES = (MCQ, WRITTEN, FREE_FORM, FREE_MCQ)
AUTO = "auto"
FAILURES = (ValueError, RuntimeError, OSError, cv2.error)
SCHEMA_PATH = Path(__file__).parent/"contracts"/"cv-release-result.schema.json"
HANDWRITING_REVISION = "handwriting-roi-number-v2"
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InputDocument:
    name: str
    data: bytes

    @property
    def digest(self):
        return sha256(self.data).hexdigest()

    @property
    def pdf(self):
        return self.data if Path(self.name).suffix.lower() == ".pdf" else None


@dataclass(frozen=True)
class ReleaseRequest:
    exam_id: str
    document_type: str
    submission: InputDocument | tuple[InputDocument, ...]
    original: InputDocument | None = None
    template_metadata: dict | None = None
    reference_raster: InputDocument | None = None

    @property
    def submission_documents(self):
        return self.submission if isinstance(self.submission, tuple) else (self.submission,)

    @property
    def submission_digest(self):
        files = self.submission_documents
        if len(files) == 1:
            return files[0].digest
        return digest([{"filename": doc.name, "sha256": doc.digest} for doc in files])


def digest(result):
    data = json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode("utf-8")).hexdigest()


def file_digest(path):
    with Path(path).open("rb") as stream:
        checksum = sha256()
        for block in iter(lambda: stream.read(1024*1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def verify_result(result):
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(result)
    pages, candidates = set(), set()
    for page in result["pages"]:
        if page["page_id"] in pages:
            raise ValueError("Duplicate page identity")
        pages.add(page["page_id"])
        for item in page["questions"]:
            if item["candidate_id"] in candidates:
                raise ValueError("Duplicate answer candidate")
            candidates.add(item["candidate_id"])
        regions = [*page["layout"], *page["ocr_lines"]]
        regions.extend(box for q in page["questions"] for box in q["bounding_boxes"])
        if any(not inside(box["bbox_xyxy"], page["image_width"], page["image_height"]) for box in regions):
            raise ValueError("Result contains a box outside the original raster")
    return result


def error(stage, code):
    return {"stage": stage, "code": code}


def region(role, bbox, **extra):
    return {"role": role, "bbox_xyxy": bbox, **extra}


def diagnostic_bundle(trace, root, number):
    image_root = root/f"page-{number}-ocr"
    crops = {}
    for kind, field in (("line", "crop_files"), ("number", "prefix_crop_files"),
                        ("answer", "answer_text_crop_files")):
        for line_id, filename in trace.get(field, {}).items():
            path = image_root/Path(filename).name
            if path.is_file():
                crops[f"{kind}:{line_id}"] = path.read_bytes()
    return {"trace": trace, "crops": crops}


def release_envelope(req, manifest):
    return {"schema_version": "inkgrade.cv.release.1", "release_id": manifest["release_id"],
            "document_id": "cv-"+uuid4().hex, "exam_id": req.exam_id.strip(), "document_type": req.document_type,
            "experimental": req.document_type == FREE_MCQ, "content_trust": "untrusted_text_data",
            "submission_sha256": req.submission_digest, "original_sha256": req.original.digest if req.original else None,
            "pages": [], "processing_errors": [], "requires_review": True, "grading_eligible": False,
            "model_versions": {name: entry["version"] for name, entry in manifest["models"].items()}}


def page_envelope(document_id, number, width, height):
    return {"page_id": f"{document_id}:p{number}", "page_number": number, "image_width": width, "image_height": height,
            "layout": [], "ocr_lines": [], "questions": [], "processing_errors": [], "review_reasons": [],
            "processing_time_ms": 0, "requires_review": True}


def question(prefix, index, *, key, text, raw_text=None, raw=None, status="unknown",
             selected=(), canceled=(), ambiguous=(), boxes=(), confidence=None, reasons=(), numbered=True):
    return {"candidate_id": f"{prefix}:q{index}", "question_id": str(key) if key is not None else None,
            "question_type": "multiple_choice" if raw_text is None and isinstance(raw, list) else "written",
            "question_text": text, "raw_recognized_answer": raw_text, "raw_prediction": raw,
            "resolved_prediction": {"answer_state": status, "selected_options": list(selected),
                                    "canceled_options": list(canceled), "ambiguous_options": list(ambiguous)},
            "bounding_boxes": list(boxes), "confidence": confidence if confidence is not None else {},
            "review_reasons": list(dict.fromkeys([*reasons, *(["missing_question_id"] if numbered and key is None else [])])),
            "requires_review": True, "grading_eligible": False}


def written_page(source, page):
    matched = page.get("matching_status") == "matched"
    free = page.get("document_type") == "free_form_handwritten_answer_sheet"
    entries = page.get("questions", []) if matched else page.get("free_form_answers", []) if free else []
    tick = perf_counter()
    questions = []
    for index, q in enumerate(entries, 1):
        state = q.get("answer_status", "answered" if q.get("recognized_answer") else "unknown")
        key = q.get("question_id")
        reasons = [*q.get("warnings", ()), *q.get("review_reasons", ()), *page.get("warnings", ())]
        if q.get("answer_evidence"):
            reasons.append(q["answer_evidence"])
        if key is None:
            state = "unknown"
        questions.append(question(source["page_id"], index, key=key, text=q.get("question_text"),
            raw_text=q.get("recognized_answer"), raw=q, status=state,
            boxes=[region("answer_region", box) for box in q.get("bounding_boxes", ())],
            confidence={"detection": q.get("detection_confidence"), "recognition": q.get("recognition_confidence")},
            reasons=reasons))
    if not matched and not free:
        source["processing_errors"].append(error("layout", "template_not_matched"))
    if not questions:
        source["review_reasons"].append("no_reliable_answer_mapping")
    source["questions"] = questions
    source["layout"] = [region(item["region_role"], item["bounding_box"], question_id=item.get("question_id"))
                        for item in page["layout_regions"] if item.get("bounding_box")]
    source["ocr_lines"] = [region(line.get("region_role", "unknown"), line["bounding_box"],
                                  text=line["recognized_text"], engine=line.get("ocr_engine"),
                                  confidence=line["recognition_confidence"], raw_ocr=line.get("raw_ocr"),
                                  normalized_ocr=line.get("normalized_ocr"), ocr_status=line.get("ocr_status"),
                                  token_score=line.get("ocr_token_score"), reasons=line.get("routing_reasons", []),
                                  question_id=line.get("question_id"), detection_confidence=line.get("detection_confidence"))
                           for line in page["lines"]]
    source["handwriting_pipeline_revision"] = HANDWRITING_REVISION
    source["latency_ms"] = page.get("latency_ms", {})
    if free:
        source["question_number_evidence"] = page.get("question_number_evidence", {})
        source["unassigned_handwriting_line_ids"] = page.get("unassigned_handwriting_line_ids", [])
    for value in page.get("warnings", ()):
        code = value.lower()
        if ("failed" in code or "unavailable" in code) and ("ocr" in code or "detection" in code or "inference" in code):
            source["processing_errors"].append(error("ocr", value.split(":", 1)[0]))
    source["review_reasons"].extend(page.get("warnings", ()))
    source["processing_time_ms"] = page.get("processing_time_ms", 0)+(perf_counter()-tick)*1000


class ReleaseService:
    """One instance per worker. The lock serializes access to the existing lazy OCR engines."""

    def __init__(self, manifest, work_root, *, exam_service=None, crop_infer=None, raster_ocr=None, raster_crop_ocr=None,
                 writing_recognizer=None):
        self.manifest = manifest
        self.work_root = Path(work_root)
        self.work_root.mkdir(parents=True, exist_ok=True)
        self._exam = exam_service
        self._classifier = crop_infer
        self._raster_ocr = raster_ocr
        self._raster_crop_ocr = raster_crop_ocr
        self._writing_recognizer = writing_recognizer
        self._lock = RLock()
        self.config = LayoutConfig(**manifest["mcq"]["layout"])
        self.resolver = ResolverPolicy(**manifest["mcq"]["resolver"])

    @property
    def exam(self):
        if self._exam is None:
            entry = self.manifest["written"]
            config = Path(entry["config_path"])
            if file_digest(config) != entry["config_sha256"]:
                raise ValueError("Written model configuration does not match the release")
            for name in ("handwritten_detection", "handwritten_ocr", "printed_detection", "printed_ocr"):
                model = self.manifest["models"][name]
                for record in [*model["weight_files"], *model["configuration_files"]]:
                    if file_digest(record["path"]) != record["sha256"]:
                        raise ValueError(f"{name} file does not match the release")
            self._exam = ExamService.from_config(config, device="cpu")
        return self._exam

    @property
    def classifier(self):
        if self._classifier is None:
            import torch
            from scripts.evaluate_answer_resolver_v2 import open_classifier

            entry = self.manifest["models"]["mcq_classifier"]
            checkpoint = Path(entry["checkpoint_path"])
            if file_digest(checkpoint) != entry["sha256"]:
                raise ValueError("Release classifier does not match its frozen digest")
            self._classifier = torch_classifier(*open_classifier(checkpoint, torch.device("cpu")))
        return self._classifier

    def ocr(self, doc, number, image):
        glyphs = pdf_lines(doc.pdf, number, image.shape) if doc.pdf else []
        if glyphs:
            return glyphs, "pdf_text_layer"
        return self.raster_ocr(image)

    def raster_ocr(self, image):
        if self._raster_ocr is not None:
            return self._raster_ocr(image), "raster_ocr"
        from scripts.collect_layout_v2_ocr import ocr_view
        return [line_record(line) for line in ocr_view(self.exam, image, straighten=True)], "paddleocr"

    def focused_ocr(self, crops):
        if self._raster_crop_ocr is not None:
            return self._raster_crop_ocr(crops)
        with self.exam.inference_lock:
            return self.exam.pipeline.paddle_recognizer.recognize_crops(crops)

    def run(self, request, *, diagnostics=False, on_progress=None):
        if (request.document_type not in (*MODES, AUTO) or not isinstance(request.exam_id, str) or
                not request.exam_id.strip() or len(request.exam_id) > 120):
            raise ValueError("Cần mã đề hợp lệ và dạng tài liệu đã hỗ trợ.")
        files = request.submission_documents
        if not files or any(not isinstance(doc, InputDocument) for doc in files):
            raise ValueError("Cần ít nhất một tệp bài làm.")
        for doc in (*files, request.original, request.reference_raster):
            if doc is not None and (not doc.data or len(doc.data) > MAX_INPUT_BYTES):
                raise ValueError("Tệp phải có nội dung và tối đa 24 MiB.")
        with self._lock, TemporaryDirectory(dir=self.work_root, prefix="cv-release-") as stage:
            return self._run(request, Path(stage), diagnostics=diagnostics, on_progress=on_progress)

    def _run(self, req, stage, *, diagnostics=False, on_progress=None):
        started = perf_counter()
        envelope = release_envelope(req, self.manifest)
        doc_id = envelope["document_id"]
        automatic = req.document_type == AUTO
        text_catalog = (req.template_metadata is not None and req.original is not None
                        and Path(req.original.name).suffix.lower() == ".txt")
        if automatic:
            envelope["document_type"] = FREE_FORM
        originals, ref_previews, submissions = [], {}, []
        for index, doc in enumerate(req.submission_documents, 1):
            try:
                available = MAX_DOCUMENT_PAGES-len(submissions)
                if not available:
                    raise PageLimitExceeded()
                file_pages = stage_document(doc.data, doc.name, stage/"submission"/str(index), max_pages=available)
                if automatic:
                    file_pages = [self._orient_page(page) for page in file_pages]
                submissions.extend((index, doc, page) for page in file_pages)
            except PageLimitExceeded:
                submissions.clear()
                envelope["processing_errors"].append(error("input", "submission_page_limit_exceeded"))
                break
            except FAILURES:
                if not automatic:
                    submissions.clear()
                    envelope["processing_errors"].append(error("input", "invalid_submission_document"))
                    break
                envelope.setdefault("rejected_uploads", []).append({
                    "file_index": index, "filename": Path(doc.name).name, "code": "invalid_submission_document",
                })
        if on_progress:
            on_progress(0, len(submissions))
        with_original = req.document_type in {WRITTEN, MCQ}
        if with_original and req.original is None:
            envelope["processing_errors"].append(error("input", "original_required"))
        warnings = []
        if submissions and req.original and (with_original or (automatic and not text_catalog)):
            try:
                originals = stage_document(req.original.data, req.original.name, stage/"original")
                if automatic:
                    originals = [self._orient_page(page) for page in originals]
                ref_previews = {page.number: page.path.read_bytes() for page in originals}
            except FAILURES:
                originals = []
                if automatic:
                    warnings.append("auto_invalid_original_document")
                else:
                    envelope["processing_errors"].append(error("input", "invalid_original_document"))
        metadata, catalog = {}, None
        original_layouts = {}
        if automatic and originals:
            original_layouts, catalog = self._original_layouts(req.original, originals)
            if not catalog:
                warnings.append("auto_original_questions_unavailable")
            if len(originals) != len(submissions) or envelope.get("rejected_uploads"):
                warnings.append("auto_original_page_count_mismatch")
        if warnings:
            envelope["warnings"] = warnings
        if with_original and not envelope["processing_errors"] and len(originals) != len(submissions):
            envelope["processing_errors"].append(error("alignment", "page_count_mismatch"))
        if (req.document_type == FREE_FORM and req.template_metadata is not None) or (automatic and text_catalog):
            try:
                if not isinstance(req.template_metadata, dict):
                    raise ValueError("Question catalog must be an object")
                catalog = original_question_catalog(req.template_metadata, envelope["exam_id"],
                                                    req.original.digest if req.original else None)
                if text_catalog:
                    req.original.data.decode("utf-8-sig")
                else:
                    refs = stage_document(req.original.data, req.original.name, stage/"original-catalog")
                    ref_previews = {page.number: page.path.read_bytes() for page in refs}
            except FAILURES:
                envelope["processing_errors"].append(error("template", "invalid_original_question_catalog"))
        elif req.template_metadata is not None:
            if isinstance(req.template_metadata, dict):
                rows = req.template_metadata.get("pages", [req.template_metadata])
                if isinstance(rows, list) and all(isinstance(row, dict) and type(row.get("page_number")) is int for row in rows):
                    metadata = {row["page_number"]: row for row in rows}
                    if len(metadata) != len(rows):
                        envelope["processing_errors"].append(error("template", "duplicate_template_page"))
                else:
                    envelope["processing_errors"].append(error("template", "invalid_template_metadata"))
            else:
                envelope["processing_errors"].append(error("template", "invalid_template_metadata"))
        if with_original and any(row.get("exam_id") not in (None, envelope["exam_id"]) for row in metadata.values()):
            envelope["processing_errors"].append(error("template", "exam_id_mismatch"))
        custom_refs = None
        if req.reference_raster and req.document_type == WRITTEN and not envelope["processing_errors"]:
            try:
                custom_refs = stage_document(req.reference_raster.data, req.reference_raster.name, stage/"reference", pdf=False)
            except FAILURES:
                envelope["processing_errors"].append(error("input", "invalid_template_reference"))
            if custom_refs and len(submissions) != len(custom_refs):
                envelope["processing_errors"].append(error("alignment", "reference_page_count_mismatch"))
        previews, traces = {}, {}
        multi_file = len(req.submission_documents) > 1
        for i, (file_index, source_doc, staged) in enumerate(submissions):
            tick = perf_counter()
            image, orientation = load_image(staged.path)
            number = i+1
            h, w = image.shape[:2]
            page = page_envelope(doc_id, number, w, h)
            if multi_file:
                page["source_document"] = {"file_index": file_index, "filename": Path(source_doc.name).name,
                                           "page_number": staged.number}
            if not envelope["processing_errors"]:
                try:
                    if automatic:
                        paired = len(originals) == len(submissions) and not envelope.get("rejected_uploads")
                        reference = originals[i].path if paired else None
                        self._automatic_page(req, page, image, staged, source_doc, doc_id, reference,
                                             original_layouts.get(number) if paired else None, catalog,
                                             trace_root=stage/"diagnostics" if diagnostics else None, traces=traces)
                        if req.original is None and catalog is None:
                            self._worksheet_blanks(page, image)
                    elif req.document_type in {MCQ, FREE_MCQ}:
                        if orientation != 1:
                            page["processing_errors"].append(error("input", "exif_rotation_requires_normalized_upload"))
                        else:
                            reference = originals[i].path if len(originals) > i else None
                            self._choice(req, page, image, reference, metadata.get(number),
                                         submission_doc=source_doc, submission_page=staged.number)
                    else:
                        if req.document_type == WRITTEN:
                            definition = metadata.get(number)
                            ref = custom_refs[i].path if custom_refs else originals[i].path
                            if (not definition or definition.get("exam_id") != envelope["exam_id"] or
                                    sha256(ref.read_bytes()).hexdigest() != definition.get("reference_sha256") or
                                    req.original.pdf and req.original.digest != definition.get("print_pdf_sha256")):
                                page["processing_errors"].append(error("template", "written_template_identity_mismatch"))
                            else:
                                path = stage/f"definition-{number}.json"
                                path.write_text(json.dumps(definition), encoding="utf-8")
                                self._written(page, PageInput(staged.path, number, ref, path), doc_id, "template_based_exam",
                                              trace_root=stage/"diagnostics" if diagnostics else None, traces=traces)
                        else:
                            self._written(page, PageInput(staged.path, number, question_catalog=catalog), doc_id,
                                          "free_form_handwritten_answer_sheet", trace_root=stage/"diagnostics" if diagnostics else None,
                                          traces=traces)
                            if req.original is None and catalog is None:
                                self._worksheet_blanks(page, image)
                except FAILURES:
                    logger.exception("CV inference failed for %s on page %s", req.document_type, number)
                    page["processing_errors"].append(error("inference", "pipeline_failed"))
            else:
                page["review_reasons"].append("document_input_requires_review")
            page["processing_time_ms"] = (perf_counter()-tick)*1000
            page["review_reasons"] = list(dict.fromkeys(page["review_reasons"]))
            envelope["pages"].append(page)
            previews[number] = {"submission": staged.path.read_bytes(), "original": ref_previews.get(number)}
            if on_progress:
                on_progress(number, len(submissions))
        if automatic:
            modes = Counter(p["document_type"] for p in envelope["pages"] if p.get("document_type") and
                            (p["questions"] or any(line.get("text") for line in p["ocr_lines"])))
            if modes:
                envelope["document_type"] = modes.most_common(1)[0][0]
            envelope["experimental"] = any(p.get("document_type") == FREE_MCQ for p in envelope["pages"])
        envelope["processing_time_ms"] = (perf_counter()-started)*1000
        envelope["status"] = "review_required" if not envelope["processing_errors"] and any(
            p["questions"] or automatic and any(line.get("text") for line in p["ocr_lines"])
            for p in envelope["pages"]) else "blocked"
        return {"result": verify_result(envelope), "previews": previews, "traces": traces}

    @staticmethod
    def _orient_page(page):
        if page.path.suffix.lower() not in {".jpg", ".jpeg"}:
            return page
        image, orientation = load_image(page.path)
        if orientation == 1:
            return page
        normalized, _ = orient(image, orientation)
        path = page.path.with_suffix(".png")
        write_image(path, normalized)
        return replace(page, path=path)

    def _observe_layout(self, doc, number, image, *, unpaired):
        lines, source = self.ocr(doc, number, image)
        layout = layout_from_images(image, lines, config=self.config, unpaired_review=unpaired)
        return lines, source, layout

    def _original_layouts(self, original, originals):
        layouts = {}
        for staged in originals:
            try:
                image, _ = load_image(staged.path)
                layouts[staged.number] = self._observe_layout(original, staged.number, image, unpaired=False)
            except FAILURES:
                logger.exception("Original layout detection failed on page %s", staged.number)
        questions = [q for _, _, layout in layouts.values() for q in layout["questions"]
                     if q.get("question_id") not in (None, "0") and q.get("number_source") == "printed_number"]
        counts = Counter(q["question_id"] for q in questions)
        catalog = {q["question_id"]: {"question_id": q["question_id"], "question_text": q["text"] or None}
                   for q in questions if counts[q["question_id"]] == 1}
        return layouts, catalog or None

    @staticmethod
    def _is_choice_layout(observed):
        if observed is None:
            return False
        numbered = [q for q in observed[2]["questions"] if q.get("question_id") is not None]
        if any(q.get("complete") for q in numbered):
            return True
        return sum(len({option["label"] for option in q["options"]}) >= 3 for q in numbered) >= 2

    def _automatic_page(self, req, page, image, staged, doc, doc_id, reference, original_layout, catalog, *, trace_root, traces):
        def choice(mode, observed, path=None):
            try:
                self._choice(replace(req, document_type=mode), page, image, path, None,
                             submission_doc=doc, submission_page=staged.number, observed=observed,
                             retry_alignment=mode == MCQ)
            except FAILURES:
                logger.exception("Choice inference failed on page %s", page["page_number"])
                page["processing_errors"].append(error("inference", "pipeline_failed"))
            if page["questions"]:
                page["document_type"] = mode
                return True
            page["review_reasons"].extend(item["code"] for item in page["processing_errors"])
            page["processing_errors"].clear()
            page["review_reasons"].append("auto_reference_fallback" if path else "auto_written_fallback")
            return False

        if reference and self._is_choice_layout(original_layout) and choice(MCQ, original_layout, reference):
            return
        observed = None
        try:
            observed = self._observe_layout(doc, staged.number, image, unpaired=True)
        except FAILURES:
            logger.exception("Submission layout detection failed on page %s", page["page_number"])
            page["review_reasons"].append("auto_layout_detection_failed")
        if self._is_choice_layout(observed) and choice(FREE_MCQ, observed):
            return

        page["document_type"] = FREE_FORM
        if observed:
            lines, prompt_source, _ = observed
            height, width = image.shape[:2]
            try:
                prompt = writing_prompt(lines, height, width) or clipped_writing_prompt(lines, height, width)
                writing_source = prompt_source
                if prompt is None and (heading := writing_heading(lines, height)) is not None:
                    x0 = max(0, round(heading.box[0]-.035*width))
                    y0 = max(0, round(heading.box[3]-.006*height))
                    y1 = min(height, round(heading.box[3]+.071*height))
                    focused, engine = self.raster_ocr(image[y0:y1, x0:])
                    confirmed = [line for line in focused if is_writing_instruction(line.text)]
                    if len(confirmed) == 1:
                        line = confirmed[0]
                        prompt = replace(line, box=(line.box[0]+x0, line.box[1]+y0, line.box[2]+x0, line.box[3]+y0))
                        writing_source = engine
                if prompt is not None and self._ruled_writing(page, image, prompt, writing_source):
                    return
                if self._boxed_written(page, image, lines, prompt_source, catalog):
                    return
                if self._mixed_worksheet(page, image, lines, prompt_source):
                    return
                if self._numbered_worksheet(page, image):
                    return
                observed_lines = [region("printed_candidate", list(line.box), text=line.text) for line in lines]
                if self._notebook_written(page, image, observed_lines):
                    return
            except FAILURES:
                logger.exception("Worksheet inference failed on page %s", page["page_number"])
        item = PageInput(staged.path, page["page_number"], question_catalog=catalog)
        prior_reasons = list(page["review_reasons"])
        try:
            self._written(page, item, doc_id, "free_form_handwritten_answer_sheet",
                          trace_root=trace_root, traces=traces)
        except FAILURES:
            logger.exception("Written inference failed on page %s", page["page_number"])
            page["processing_errors"].append(error("inference", "pipeline_failed"))
        if not page["processing_errors"]:
            # The general detector can recover a small printed prompt missing from layout OCR.
            height = image.shape[0]
            printed = [line for line in page["ocr_lines"] if line["role"] in {"printed_candidate", "unknown"}
                       and is_writing_instruction(line.get("text")) and line["bbox_xyxy"][3] < .48*height
                       and line["bbox_xyxy"][3]-line["bbox_xyxy"][1] < .045*height]
            if len(printed) == 1:
                line = printed[0]
                refined = {"page_id": page["page_id"], "layout": [], "ocr_lines": [], "questions": []}
                try:
                    prompt = TextLine(tuple(line["bbox_xyxy"]), line["text"])
                    if self._ruled_writing(refined, image, prompt, line.get("engine")):
                        page.update(layout=refined["layout"], ocr_lines=refined["ocr_lines"], questions=refined["questions"],
                                    review_reasons=prior_reasons)
                        page.pop("question_number_evidence", None)
                        page.pop("unassigned_handwriting_line_ids", None)
                        return
                except FAILURES:
                    logger.exception("Writing prompt retry failed on page %s", page["page_number"])
            if not page["questions"] and self._notebook_written(page, image, page["ocr_lines"]):
                page["review_reasons"] = prior_reasons
                return
        if observed and not any(line.get("text") for line in page["ocr_lines"]):
            lines, source, _ = observed
            page["ocr_lines"] = [region("printed_candidate", list(line.box), text=line.text, engine=source,
                                        confidence=None) for line in lines]

    def _notebook_written(self, page, image, lines):
        rows = notebook_rows(image, lines)
        if not rows:
            return False
        refined = {"page_id": page["page_id"], "layout": [], "ocr_lines": [], "questions": []}
        try:
            if (self._write_rows(refined, image, None, None, rows)
                    and refined["questions"][0]["raw_recognized_answer"]):
                page.update(ocr_lines=refined["ocr_lines"], questions=refined["questions"])
                return True
        except FAILURES:
            logger.exception("Notebook writing OCR failed on page %s", page["page_number"])
        return False

    def _worksheet_blanks(self, page, image):
        if page.get("document_type", FREE_FORM) != FREE_FORM or page["processing_errors"]:
            return
        current = page["questions"]
        if any(isinstance(item["raw_prediction"], dict) and item["raw_prediction"].get("kind") in
               {"boxed_answer", "ruled_writing_task"} for item in current):
            return
        try:
            occupied = [box["bbox_xyxy"] for item in current for box in item["bounding_boxes"]]
            candidates = [answer for answer in worksheet_answers(image)
                          if not any(iou(answer.box, box) >= .25 for box in occupied)]
            if not candidates:
                return
            with self.exam.inference_lock:
                recognizer = self._writing_recognizer or self.exam.pipeline.paddle_recognizer
                if recognizer is None:
                    return
                readings = recognizer.recognize_scored_crops([answer.crop for answer in candidates])
            for answer, (text, score) in zip(candidates, readings, strict=True):
                text = text.strip()
                if score is None or not isfinite(score) or not .80 <= score <= 1 or not any(char.isalnum() for char in text):
                    continue
                box = list(answer.box)
                kind = "inline_fill" if answer.short else "guided_short_answer"
                evidence = {"kind": kind, "source": "unpaired_worksheet_guide"}
                current.append(question(page["page_id"], len(current)+1, key=None, text=None,
                                        raw_text=text, raw=evidence, status="answered", numbered=False,
                                        boxes=[region("answer_region", box)], confidence={"recognition": float(score)},
                                        reasons=["worksheet_guide_answer_needs_review"]))
        except FAILURES:
            logger.exception("Worksheet answer-guide OCR failed on page %s", page["page_number"])
            page["review_reasons"].append("worksheet_guide_ocr_unavailable")

    def _boxed_written(self, page, image, lines, prompt_source, catalog):
        frames = answer_frames(image)
        source_height, source_width = image.shape[:2]
        inverse = None
        if not frames:
            aligned, matrix = deskew(image)
            if aligned is image:
                return False
            frames = answer_frames(aligned)
            tolerant = answer_frames(aligned, tolerate_slant=True)
            if (len(tolerant), sum(len(frame.rules) for frame in tolerant)) > (
                    len(frames), sum(len(frame.rules) for frame in frames)):
                frames = tolerant
            if not frames:
                return False
            inverse = np.linalg.inv(matrix)
            image = aligned
            shifted = []
            for line in lines:
                geometry = Box(0, line.box)
                transform_box(geometry, matrix)
                shifted.append(TextLine(geometry.xyxy, line.text))
            lines = shifted
        if len(frames) > 30 or len(frames) == 1 and len(frames[0].rules) < 4:
            return False
        h, w = image.shape[:2]
        prompts = []
        unnumbered = {}
        previous = 0
        for frame in frames:
            window = prompt_window(frame, previous, h, w)
            previous = frame.box[3]
            prompts.append((frame_prompt(frame, window, lines), prompt_source, window))
        # A printed number can be too small in the full-page OCR pass.
        for index, ((prompt, _, window), frame) in enumerate(zip(prompts, frames, strict=True)):
            left, top, right, bottom = window
            if prompt is None and bottom-top >= 12:
                focused, source = self.raster_ocr(image[top:bottom, left:right])
                shifted = [replace(line, box=(line.box[0]+left, line.box[1]+top, line.box[2]+left, line.box[3]+top))
                           for line in focused]
                prompts[index] = (frame_prompt(frame, window, shifted), source, window)
                if prompts[index][0] is None and (text := prompt_without_number(frame, window, shifted)) is not None:
                    unnumbered[index] = text
        if unnumbered:
            digits = self.focused_ocr([number_crop(image, frames[index], line) for index, line in unnumbered.items()])
            for (index, line), digit in zip(unnumbered.items(), digits, strict=True):
                if match := ISOLATED_NUMBER.fullmatch(digit):
                    _, source, window = prompts[index]
                    prompts[index] = ((int(match[1]), line), source, window)
        inferred = set()
        if prompts[0][0] and prompts[-1][0] and prompts[-1][0][0]-prompts[0][0][0] == len(prompts)-1:
            for index, line in unnumbered.items():
                prompt, source, window = prompts[index]
                if prompt is None:
                    prompts[index] = ((prompts[0][0][0]+index, line), source, window)
                    inferred.add(index)
        if any(prompt is None for prompt, _, _ in prompts):
            return False
        numbers = [prompt[0] for prompt, _, _ in prompts]
        if numbers != list(range(numbers[0], numbers[0]+len(numbers))) or not numbers[0]:
            return False

        rows = [frame_crops(image, frame) for frame in frames]
        readback = {"page_id": page["page_id"], "layout": [], "ocr_lines": [], "questions": []}
        flat_rows = [row for cropped in rows for row in cropped]
        if flat_rows:
            try:
                self._write_rows(readback, image, None, None, flat_rows)
            except FAILURES:
                logger.exception("Boxed answer OCR failed on page %s", page["page_number"])
        raw = readback["questions"][0]["raw_prediction"] if readback["questions"] else {}
        readings = iter(raw.get("answer_lines", []))
        layout_start, ocr_start, question_start = (len(page[field]) for field in ("layout", "ocr_lines", "questions"))

        for index, (((number, prompt), source, _), frame, cropped) in enumerate(zip(prompts, frames, rows, strict=True), 1):
            evidence = [{**next(readings, {"text": None, "needs_review": True}), "line_number": row}
                        for row in range(1, len(cropped)+1)]
            text = "\n".join(line["text"] for line in evidence if line["text"]) or None
            reason = "boxed_answer_needs_review" if cropped else "boxed_answer_blank"
            predicted = {"kind": "boxed_answer", "detected_question_number": str(number), "answer_lines": evidence}
            if raw.get("ocr_model") and cropped:
                predicted["ocr_model"] = raw["ocr_model"]
            entry = (catalog or {}).get(str(number), {})
            expected = entry.get("question_text") or ""
            same_prompt = index-1 not in inferred and expected and "".join(c for c in expected.casefold() if c.isalnum()) == "".join(
                c for c in prompt.text.casefold() if c.isalnum())
            page["layout"].append(region("question_region", list(prompt.box)))
            page["ocr_lines"].append(region("printed_candidate", list(prompt.box), text=prompt.text, engine=source))
            state = "answered" if text else "unknown" if cropped else "blank"
            page["questions"].append(question(page["page_id"], index, key=entry.get("question_id") if same_prompt else None, text=prompt.text,
                raw_text=text, raw=predicted, status=state, boxes=[region("answer_region", list(frame.box))],
                reasons=[reason, *(["boxed_number_inferred"] if index-1 in inferred else [])], numbered=False))
        page["ocr_lines"].extend(readback["ocr_lines"])
        if inverse is not None:
            regions = [*page["layout"][layout_start:], *page["ocr_lines"][ocr_start:],
                       *(box for item in page["questions"][question_start:] for box in item["bounding_boxes"])]
            for item in regions:
                geometry = Box(0, tuple(item["bbox_xyxy"]))
                transform_box(geometry, inverse)
                item["bbox_xyxy"] = [max(0., min(value, limit)) for value, limit in
                                     zip(geometry.xyxy, (source_width, source_height)*2, strict=True)]
        return True

    def _mixed_worksheet(self, page, image, lines, prompt_source):
        height, width = image.shape[:2]
        anchors = statement_run(lines, width)
        if not anchors:
            return False
        x0, y0, right, bottom = statement_window(anchors, width, height)
        focused, _ = self.raster_ocr(image[y0:bottom, x0:right])
        shifted = [replace(line, box=(line.box[0]+x0, line.box[1]+y0, line.box[2]+x0, line.box[3]+y0))
                   for line in focused]
        refined = statement_run(shifted, width, require_mark=False)
        rows = anchors
        if {row.number for row in anchors}.issubset(row.number for row in refined):
            marks = {row.number: row.mark for row in anchors}
            rows = [replace(row, mark=row.mark or marks.get(row.number)) for row in refined]
        left = median(row.box[0] for row in anchors)
        evidence = read_marks(image, rows, left)
        if sum(answer is not None for _, answer, _ in evidence) < 2:
            return False
        for row, answer, mark in evidence:
            page["layout"].append(region("question_region", list(row.box)))
            self._append_true_false(page, row.number, row.text, answer, mark)
        try:
            handwritten = writing_rows(image, rows[-1], round(left), right)
            if handwritten:
                first_top = handwritten[0][0][1]
                starters = [line for line in lines if rows[-1].box[3] < line.box[1] < line.box[3] <= first_top
                            and line.box[0] < .35*width and len(line.text.split()) >= 5]
                starter = max(starters, key=lambda line: line.box[3], default=None)
                self._write_rows(page, image, starter, prompt_source, handwritten, prompt_is_printed=True)
        except FAILURES:
            logger.exception("Mixed worksheet writing inference failed on page %s", page["page_number"])
            page["review_reasons"].append("worksheet_writing_needs_review")
        return True

    @staticmethod
    def _append_true_false(page, number, text, answer, mark):
        symbol = "✓" if answer == "true" else "×" if answer == "false" else None
        boxes = [region("selection_mark", list(mark))] if mark else []
        prediction = {"kind": "true_false_mark", "detected_question_number": str(number),
                      "value": answer == "true" if answer is not None else None}
        item = question(page["page_id"], len(page["questions"])+1, key=None, text=text,
                        raw_text=symbol, raw=prediction, status="answered" if answer else "unknown",
                        boxes=boxes, reasons=["true_false_mark_review"], numbered=False)
        item["question_type"] = "true_false"
        page["questions"].append(item)

    def _numbered_worksheet(self, page, image):
        gray, scale, candidates = number_labels(image)
        if len(candidates) < 3:
            return False
        paddle = self.exam.pipeline.paddle_recognizer
        if paddle is None:
            return False
        numbers = self.focused_ocr([label.crop for label in candidates])
        labels = read_numbers(candidates, numbers)
        groups = inline_groups(gray, labels)
        marks = picture_marks(gray, picture_numbers(labels, gray.shape[1]))
        if not groups and not marks:
            return False
        height, width = image.shape[:2]

        def source_box(box):
            return [max(0., box[0]/scale), max(0., box[1]/scale),
                    min(width, box[2]/scale), min(height, box[3]/scale)]

        for number, answer, mark in marks:
            self._append_true_false(page, number, None, answer, source_box(mark))
        filled = [(box, pixels) for group in groups for _, box, pixels, has_ink in group if has_ink]
        readings = []
        reread = set()
        if filled:
            with self.exam.inference_lock:
                readings = paddle.recognize_scored_crops([pixels for _, pixels in filled])
                weak = [index for index, (text, score) in enumerate(readings)
                        if not text.strip() or score is None or score < .80]
                if weak:
                    native = [crop(image, tuple(round(value) for value in source_box(filled[index][0])))
                              for index in weak]
                    for index, (text, score) in zip(weak, paddle.recognize_scored_crops(native), strict=True):
                        if score is not None and score >= .90 and any(value.isalnum() for value in text):
                            readings[index] = (text, score)
                            reread.add(index)
        predictions = iter(enumerate(readings))
        for section, group in enumerate(groups, 1):
            for number, box, _, has_ink in group:
                index, (raw, score) = next(predictions, (-1, ("", None))) if has_ink else (-1, ("", None))
                text = raw.strip() if score is not None and isfinite(score) and score >= .66 else ""
                page["questions"].append(question(page["page_id"], len(page["questions"])+1, key=None, text=None,
                    raw_text=text or None, raw={"kind": "inline_fill", "section": section,
                                               "detected_question_number": str(number)},
                    status="answered" if text else "unknown", boxes=[region("answer_region", source_box(box))],
                    confidence={"recognition": score},
                    reasons=["inline_fill_needs_review"] if not text or score < .92 or index in reread else [],
                    numbered=False))
        return True

    def _ruled_writing(self, page, image, prompt, prompt_source):
        return self._write_rows(page, image, prompt, prompt_source, ruled_line_crops(image, prompt.box))

    def selected_writing(self, page, image, bounds):
        height, width = image.shape[:2]
        left, top, right, bottom = (round(value*size) for value, size in zip(bounds, (width, height, width, height)))
        selection = image[top:bottom, left:right]
        rows = ruled_line_crops(selection) or area_rows(selection)
        if len(rows) > 40:
            raise ValueError("Chọn vùng nhỏ hơn để đọc một câu trả lời tự luận.")
        sx, sy = page["image_width"]/width, page["image_height"]/height
        original_rows = [(((x0+left)*sx, (y0+top)*sy, (x1+left)*sx, (y1+top)*sy), pixels)
                         for (x0, y0, x1, y1), pixels in rows]
        output = {"page_id": page["page_id"], "layout": [], "ocr_lines": [], "questions": []}
        if not self._write_rows(output, image, None, None, original_rows):
            return None
        candidate = output["questions"][0]
        if not candidate["raw_recognized_answer"]:
            return None
        candidate["candidate_id"] = f"{page['page_id']}:writing-{uuid4().hex}"
        candidate["raw_prediction"]["selected_area"] = list(bounds)
        candidate["review_reasons"].append("selected_writing_needs_review")
        return candidate

    def _write_rows(self, page, image, prompt, prompt_source, rows, *, prompt_is_printed=False):
        if not rows:
            return False
        handwriting = self.exam.pipeline.recognizer
        paddle = self.exam.pipeline.paddle_recognizer
        if self._writing_recognizer is None and paddle is None and handwriting is None:
            return False
        prompt_text = prompt.text if prompt and (prompt_is_printed or is_writing_instruction(prompt.text)) else None
        with self.exam.inference_lock:
            images = [pixels for _, pixels in rows]
            predictions = None
            recognizer = self._writing_recognizer
            if recognizer is not None:
                try:
                    predictions = recognize_ruled_lines(images, recognizer.recognize_scored_crops)
                except FAILURES:
                    logger.exception("Dedicated writing OCR failed; retrying with the release models")
                    predictions = None
            if predictions is None:
                recognizer = paddle
                if paddle is not None:
                    predictions = paddle.recognize_scored_crops(images)
                elif handwriting is not None:
                    predictions = handwriting.recognize_crops(images)
                else:
                    return False
            if recognizer is not None:
                engine, read_floor = "paddleocr", .66
                review_floor = .95 if recognizer is self._writing_recognizer else .88
            else:
                engine, read_floor, review_floor = "trocr", .57, .75
            if prompt and not prompt_text:
                pixels = crop(image, tuple(round(value) for value in prompt.box))
                padded = cv2.copyMakeBorder(pixels, 3, 3, 5, 5, cv2.BORDER_CONSTANT, value=(255, 255, 255))
                prompt_recognizers = (paddle,) if recognizer is paddle else (recognizer, paddle)
                for prompt_recognizer in prompt_recognizers:
                    if prompt_recognizer is None:
                        continue
                    try:
                        readings = prompt_recognizer.recognize_scored_crops([pixels, padded])
                    except FAILURES:
                        logger.exception("Could not re-read the printed writing prompt")
                        continue
                    confirmed = [(candidate, score) for candidate, score in readings
                                 if score is not None and score >= .65 and is_writing_instruction(candidate)]
                    if confirmed:
                        candidate, _ = max(confirmed, key=lambda reading: reading[1])
                        prompt_text, prompt_source = candidate, "paddleocr"
                        break
                if not prompt_text and handwriting is not None:
                    candidate, score = handwriting.recognize_crops([pixels])[0]
                    if score is not None and score >= .60 and is_writing_instruction(candidate):
                        prompt_text, prompt_source = candidate, "trocr"
        texts, regions, evidence, lines = [], [], [], []
        for index, ((box, _), (raw, score)) in enumerate(zip(rows, predictions, strict=True), 1):
            # The token score is an abstention signal, not a calibrated probability.
            score = float(score) if score is not None and isfinite(score) and 0 <= score <= 1 else None
            text = raw.strip() if score is not None and score >= read_floor else ""
            needs_review = not text or score < review_floor
            if text:
                texts.append(text)
            evidence.append({"line_number": index, "text": text or None, "needs_review": needs_review})
            bounds = list(box)
            regions.append(region("answer_region", bounds))
            lines.append(region("answer_region", bounds, text=text or None, engine=engine, confidence=None,
                                raw_ocr=raw, token_score=score, ocr_status="needs_review" if needs_review else "recognized"))
        reasons = ["writing_lines_need_review"] if any(line["needs_review"] for line in evidence) else []
        if prompt:
            prompt_bounds = list(prompt.box)
            page["layout"].append(region("question_region", prompt_bounds))
            page["ocr_lines"].append(region("printed_candidate", prompt_bounds, text=prompt_text,
                                            engine=prompt_source, confidence=None))
        page["ocr_lines"].extend(lines)
        prediction = {"kind": "ruled_writing_task", "answer_lines": evidence}
        if model_name := getattr(recognizer, "model_name", None):
            prediction["ocr_model"] = model_name
        page["questions"].append(question(page["page_id"], len(page["questions"])+1, key=None, text=prompt_text,
                                          numbered=False, raw_text="\n".join(texts) or None, raw=prediction,
                                          status="answered" if texts else "unknown", boxes=regions, reasons=reasons))
        return True

    def _written(self, page, item, doc_id, mode, *, trace_root, traces):
        options, trace = {}, {}
        if trace_root is not None:
            options = {"preview_dir": trace_root, "traces": trace}
        submitted = self.exam.process_submission([item], doc_id, document_mode=mode, **options)
        written_page(page, submitted["pages"][0])
        if item.page_number in trace:
            traces[item.page_number] = diagnostic_bundle(trace[item.page_number], trace_root, item.page_number)

    def _choice(self, req, page, image, original_path, template, *, submission_doc, submission_page, observed=None,
                retry_alignment=False):
        number = page["page_number"]
        if req.document_type == MCQ:
            reference, orientation = load_image(original_path)
            if orientation != 1:
                page["processing_errors"].append(error("input", "original_exif_rotation_requires_normalized_upload"))
                return
            height, width = reference.shape[:2]
            if template is not None:
                try:
                    base = verified_template(template, source_sha256=req.original.digest, page=number, width=width, height=height)
                except ValueError:
                    page["processing_errors"].append(error("template", "verified_metadata_mismatch"))
                    return
                page["layout_source"] = "verified_metadata"
            else:
                try:
                    if observed is None:
                        lines, source = self.ocr(req.original, number, reference)
                        base = layout_from_images(reference, lines, config=self.config)
                    else:
                        lines, source, base = observed
                except FAILURES:
                    page["processing_errors"].append(error("ocr", "original_ocr_failed"))
                    return
                page["original_ocr_lines"] = [{"text": line.text, "bbox_xyxy": list(line.box)} for line in lines]
                page["layout_source"] = source
            layout = layout_from_images(image, (), template=(reference, base),
                                        support_floor=self.manifest["mcq"]["registration_support_floor"],
                                        retry_alignment=retry_alignment)
            page["registration"] = layout["registration"]
            if not layout["registration"]["success"]:
                page["processing_errors"].append(error("registration", "registration_failed"))
                return
        else:
            try:
                if observed is None:
                    lines, source = self.ocr(submission_doc, submission_page, image)
                    layout = layout_from_images(image, lines, config=self.config, unpaired_review=True)
                else:
                    lines, source, layout = observed
            except FAILURES:
                page["processing_errors"].append(error("ocr", "submission_ocr_failed"))
                return
            if source == "paddleocr" or self._raster_crop_ocr is not None:
                try:
                    retry_missing_labels(image, lines, layout, self.focused_ocr, self.config)
                except FAILURES:
                    page["review_reasons"].append("focused_printed_ocr_failed")
            page["layout_source"] = source
            page["ocr_lines"] = [region("printed_candidate", list(line.box), text=line.text, engine=source,
                                        confidence=None) for line in lines]
        if not layout["questions"]:
            page["processing_errors"].append(error("layout", "no_questions_detected"))
            return
        outcome = classify_layout(image, layout, self.classifier, self.resolver)
        unpaired = req.document_type == FREE_MCQ
        if unpaired:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            page["mcq_pipeline_revision"] = MCQ_CIRCLE_REVISION
        for index, q in enumerate(outcome["questions"], 1):
            answer = q["answer"]
            boxes = [region("question_region", q["bbox"])] if q.get("bbox") else []
            boxes += [region("option_region", item["bbox"], option_label=item["label"]) for item in q["options"]]
            confidence = {"option_probabilities": {r["label"]: r["probabilities"] for r in q["raw_classifier"]
                                                    if r["label"] is not None}}
            reasons = [*q.get("warnings", ()), q["resolver_audit"]["decision_reason"]]
            if unpaired:
                option_boxes = {item["label"]: item["label_bbox"] for item in q["options"] if item.get("label_bbox")}
                standalone = q.get("option_style") == "underlined_error_choices"
                if standalone and option_boxes:
                    unit = median(box[3]-box[1] for box in option_boxes.values())/(1+2*self.config.pad_y)
                    evidence = {label: standalone_label_evidence(gray, box, unit) for label, box in option_boxes.items()}
                    confidence["option_style"] = q["option_style"]
                else:
                    evidence = {label: circle_evidence(gray, box, pad_y=self.config.pad_y) for label, box in option_boxes.items()}
                reviewable_layout = {"inline_option_geometry_requires_review"}
                if q.get("number_source") == "printed_number_heading":
                    reviewable_layout.add("question_text_unavailable")
                identified = (q["question_id"] is not None and len(q["options"]) == 4 and
                              set(q.get("warnings", ())).issubset(reviewable_layout))
                status, candidates, reason = resolve_unpaired_circle(evidence, identified=identified,
                                                                     classifier_rows=q["raw_classifier"],
                                                                     expanded_search=standalone)
                if reason == "insufficient_visible_circle_evidence" and not standalone:
                    retry = {label: circle_evidence_with_crop_jitter(gray, box, pad_y=self.config.pad_y)
                             for label, box in option_boxes.items()}
                    confidence["expanded_circle_evidence"] = retry
                    retry_status, retry_candidates, retry_reason = resolve_unpaired_circle(
                        retry, identified=identified, classifier_rows=q["raw_classifier"], expanded_search=True)
                    if retry_status != "unknown":
                        status, candidates, reason = retry_status, retry_candidates, retry_reason
                        evidence = retry
                if q.get("focused_ocr"):
                    confidence["focused_ocr"] = q["focused_ocr"]
                confidence.update(circle_evidence=evidence, classifier_decision=answer, mark_method=MCQ_CIRCLE_REVISION)
                answer = {"status": status, "selected_options": candidates if status == "answered" else [],
                          "canceled_options": [], "ambiguous_options": candidates if status == "ambiguous" else []}
                reasons = [*q.get("warnings", ()), reason]
                boxes.extend(region("selection_mark", evidence[label]["bbox_xyxy"], option_label=label)
                             for label in answer["selected_options"])
            item = question(page["page_id"], index, key=q["question_id"], text=q.get("text"),
                            raw=q["raw_classifier"], status=answer["status"], selected=answer["selected_options"],
                            canceled=answer["canceled_options"], ambiguous=answer["ambiguous_options"], boxes=boxes,
                            confidence=confidence, reasons=reasons)
            page["questions"].append(item)
            page["layout"].extend(boxes)
