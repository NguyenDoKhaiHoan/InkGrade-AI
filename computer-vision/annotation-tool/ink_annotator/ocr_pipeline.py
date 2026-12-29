"""Reusable local OCR engines and image geometry for the exam service."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from unicodedata import normalize
from math import isfinite
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2
import numpy as np
from PIL import Image

from .detectors import PaddleDetector, YoloDetector
from .imaging import preprocess, transform_box
from .recognition import TrOCR, crop
from .runtime import Inference, paddle_device
from .schema import Box, read_yaml, valid_geometry

EXCLUDED_LINE_WARNINGS = frozenset({"student_information_excluded", "crossed_out_text_requires_review"})


def load_image(path):
    path = Path(path)
    formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
    if path.suffix.lower() not in formats:
        raise ValueError("Use a PNG, JPG or JPEG file")
    with Image.open(path) as image:
        if (image.format != formats[path.suffix.lower()] or min(image.size) < 32
                or image.width * image.height > 36_000_000 or getattr(image, "n_frames", 1) != 1):
            raise ValueError("Unexpected format, animation or image dimensions")
        orientation = int(image.getexif().get(274, 1))
        bgr = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    return bgr, orientation


@contextmanager
def timed(latencies, stage):
    start = perf_counter()
    try:
        yield
    finally:
        latencies[stage] = (perf_counter() - start) * 1000


def clip_box(box, shape):
    if not valid_geometry(box):
        return None
    height, width = shape[:2]
    x0, y0, x1, y1 = box
    clipped = max(0., x0), max(0., y0), min(float(width), x1), min(float(height), y1)
    return clipped if valid_geometry(clipped) else None


def map_to_original(box, matrix, shape):
    item = Box(0, box)
    transform_box(item, matrix)
    clipped = clip_box(item.xyxy, shape)
    return list(clipped) if clipped is not None else None


def reading_order(lines):
    """Order horizontal text bands top-to-bottom, then left-to-right."""
    bands = []
    for line in sorted(lines, key=lambda line: (line.center_y, line.box[0])):
        if not bands or abs(line.center_y - median(item.center_y for item in bands[-1])) > (
                .35 * min(line.height, median(item.height for item in bands[-1]))):
            bands.append([line])
        else:
            bands[-1].append(line)
    return [line for band in bands for line in sorted(band, key=lambda line: line.box[0])]


def coverage(box, area):
    width = max(0., min(box[2], area[2]) - max(box[0], area[0]))
    height = max(0., min(box[3], area[3]) - max(box[1], area[1]))
    return width * height / ((box[2] - box[0]) * (box[3] - box[1]))


@dataclass
class Line:
    box: tuple
    source: str
    detection_confidence: float | None
    text_type: str = "unknown"
    text: str | None = None
    warnings: list[str] = field(default_factory=list)
    ocr_engine: str | None = None
    routing_reasons: list[str] = field(default_factory=list)
    ocr_status: str = "not_routed"
    ocr_token_score: float | None = None

    @property
    def center_y(self):
        return (self.box[1] + self.box[3]) / 2

    @property
    def height(self):
        return self.box[3] - self.box[1]


def candidates(boxes, source, shape):
    lines = []
    for item in boxes:
        box = clip_box(item.xyxy, shape)
        score = item.confidence
        if score is not None and (not isfinite(score) or not 0 <= score <= 1):
            continue
        if box is not None and min(box[2] - box[0], box[3] - box[1]) >= 2:
            lines.append(Line(box, source, score))
    return lines


def classify_lines(yolo, paddle, printed, answer_areas, additions=None):
    """Use mapped template roles as print evidence. A Paddle hit alone is ambiguous."""
    def known_print(line):
        return any(coverage(line.box, region) >= .8 for region in printed)

    def in_answer(line):
        return any(coverage(line.box, region) >= .5 for region in answer_areas)

    for line in yolo:
        if additions is not None and not np.any(crop(additions, line.box)):
            line.warnings.append("no_added_ink_in_yolo_region")
        elif any(coverage(line.box, region) >= .25 for region in printed):
            line.text_type = "mixed_text"
            line.warnings.append("yolo_overlaps_expected_print")
        else:
            line.text_type = "handwritten_text"
    for line in paddle:
        overlaps = any(coverage(line.box, item.box) >= .5 or coverage(item.box, line.box) >= .5
                       for item in yolo if "no_added_ink_in_yolo_region" not in item.warnings)
        has_added_ink = additions is not None and crop(additions, line.box).mean() > .01
        if known_print(line) and overlaps and has_added_ink:
            line.text_type = "mixed_text"
            line.warnings.append("paddle_overlaps_yolo")
        elif known_print(line) and not in_answer(line) and not overlaps and not has_added_ink:
            line.text_type = "printed_text"
        else:
            line.warnings.append("paddle_overlaps_yolo" if overlaps else "print_evidence_insufficient")


def route_line(line):
    if not EXCLUDED_LINE_WARNINGS.isdisjoint(line.warnings):
        engine, reason = "manual_review", "protected_region_role"
    elif "alternate_answer_line_detection" in line.warnings:
        engine, reason = "manual_review", "alternate_detection_of_recovered_ink"
    elif "possible_multiple_lines" in line.warnings:
        engine, reason = "manual_review", "multiple_ink_lines"
    elif line.detection_confidence is not None and line.detection_confidence < .25:
        engine, reason = "manual_review", "low_detector_confidence"
    elif line.text_type == "printed_text":
        engine = "paddleocr"
        reason = ("regular_glyph_geometry" if "regular_glyph_geometry_review" in line.warnings
                  else "verified_template_line" if line.source == "template" else "mapped_print_region")
    elif line.text_type == "handwritten_text":
        engine = "trocr"
        reason = "verified_answer_roi_added_ink" if line.source == "template_added_ink" else "handwritten_detection"
    elif line.text_type == "mixed_text":
        engine, reason = "manual_review", "printed_and_handwritten_evidence_overlap"
    else:
        engine, reason = "manual_review", "insufficient_text_type_evidence"
    line.ocr_engine = engine
    line.routing_reasons = [reason, *line.warnings]


def normalized_ocr(text):
    return " ".join(normalize("NFC", text).split()) or None if text is not None else None


class PaddleRecognition:
    def __init__(self, model_dir, device):
        from os import environ

        from paddleocr import TextRecognition

        directory = Path(model_dir)
        if not (directory / "inference.yml").is_file():
            raise ValueError("PaddleOCR recognition requires a local inference.yml")
        model_name = read_yaml(directory / "inference.yml").get("Global", {}).get("model_name")
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("PaddleOCR inference.yml must declare Global.model_name")
        self.model_name = model_name
        environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        self.engine = Inference(lambda on: TextRecognition(
            model_name=model_name, model_dir=str(directory), device=on,
            enable_mkldnn=False, cpu_threads=4), paddle_device(device))

    def recognize_scored_crops(self, images):
        if not images:
            return []
        return self.engine.run(lambda model, _: [
            (result["rec_text"], float(score) if (score := result.get("rec_score")) is not None else None)
            for result in model.predict(images, batch_size=4)])

    def recognize_crops(self, images):
        return [text for text, _ in self.recognize_scored_crops(images)]


class OcrPipeline:
    def __init__(self, detector, recognizer, paddle_detector=None, paddle_recognizer=None, *, requested_device="cpu"):
        self.detector = detector
        self.recognizer = recognizer
        self.paddle_detector = paddle_detector
        self.paddle_recognizer = paddle_recognizer
        self.requested_device = requested_device

    @classmethod
    def from_models(cls, weights, model, *, device="cpu", batch_size=4, imgsz=960,
                    paddle_det=None, paddle_rec=None):
        if not Path(model).is_dir():
            raise ValueError("TrOCR requires a local model directory with its processor")
        if paddle_rec and not paddle_det:
            raise ValueError("Paddle recognition requires a Paddle detector")
        detector = YoloDetector({"weights": weights, "candidate_threshold": .25, "imgsz": imgsz,
                                 "required_source_classes": ("handwritten_line",)},
                                {0: "handwritten_line"}, device)
        recognizer = TrOCR({"model_path": str(model), "batch_size": batch_size, "max_new_tokens": 64}, device)
        printed_detector = PaddleDetector(
            {"model_dir": str(paddle_det), "target_class": "printed_text"},
            {0: "printed_text"}, device) if paddle_det else None
        printed_recognizer = PaddleRecognition(paddle_rec, device) if paddle_rec else None
        return cls(detector, recognizer, printed_detector, printed_recognizer, requested_device=device)

    def preprocess(self, image, orientation, rotate=0):
        return preprocess(image, orientation, {"rotate": rotate})

    def detect(self, image, latencies, warnings, *, raw=None):
        outputs = []
        for stage, detector in (("yolo", self.detector), ("paddle_detection", self.paddle_detector)):
            lines = []
            if detector is not None:
                with timed(latencies, stage):
                    try:
                        detections = detector(image)
                        if raw is not None:
                            raw[stage] = [{"bbox": list(box.xyxy), "confidence": box.confidence}
                                          for box in detections]
                        lines = candidates(detections, stage, image.shape)
                    except (ValueError, RuntimeError, OSError, cv2.error):
                        warnings.append(f"{stage}_failed")
            outputs.append(lines)
        return outputs

    def recognize(self, image, yolo, paddle, latencies, warnings, *, cropper=None, capture=None):
        with timed(latencies, "crop"):
            candidates_to_route = yolo + paddle
            for line in candidates_to_route:
                route_line(line)
            hand_lines = [line for line in candidates_to_route if line.ocr_engine == "trocr"]
            print_lines = [line for line in candidates_to_route if line.ocr_engine == "paddleocr"]
            hand_crops = [(cropper or crop)(image, line.box) for line in hand_lines]
            print_crops = [crop(image, line.box) for line in print_lines]
        for stage, engine, lines, images in (
            ("trocr", self.recognizer, hand_lines, hand_crops),
            ("paddle_recognition", self.paddle_recognizer, print_lines, print_crops),
        ):
            if not images:
                continue
            if engine is None:
                warnings.append(f"{stage}_unavailable")
                for line in lines:
                    line.ocr_status = "engine_unavailable"
                    line.routing_reasons.append("ocr_engine_unavailable")
                continue
            with timed(latencies, stage):
                try:
                    if capture:
                        for line, item in zip(lines, images, strict=True):
                            capture(line, item)
                    results = engine.recognize_crops(images)
                    texts = [item[0] for item in results] if stage == "trocr" else results
                    if len(texts) != len(lines) or any(not isinstance(text, str) for text in texts):
                        raise ValueError("OCR returned invalid results")
                    scores = [row[1] for row in results] if stage == "trocr" else [None]*len(lines)
                    for line, text, score in zip(lines, texts, scores, strict=True):
                        line.text = text
                        line.ocr_status = "recognized" if text.strip() else "empty_output"
                        if score is not None and isfinite(score) and 0 <= score <= 1:
                            line.ocr_token_score = float(score)
                        if line.ocr_status == "empty_output":
                            line.routing_reasons.append("ocr_returned_empty_text")
                except (ValueError, RuntimeError, OSError, cv2.error):
                    warnings.append(f"{stage}_failed")
                    for line in lines:
                        line.ocr_status = "inference_failed"
                        line.routing_reasons.append("ocr_inference_failed")

    def devices(self):
        return {name: {"device": engine.device,
                       "cpu_fallback": engine.used_cpu_fallback or (
                           self.requested_device.startswith("cuda") and engine.device == "cpu")}
                for name, model in (("yolo", self.detector), ("trocr", self.recognizer),
                                    ("paddle_detection", self.paddle_detector),
                                    ("paddle_recognition", self.paddle_recognizer))
                if (engine := getattr(model, "engine", None)) is not None and engine.model is not None}

    def recognize_unknown(self, image, lines, latencies, warnings, limit, *, capture=None):
        """Get review-only OCR for untyped Paddle proposals with no conflicting YOLO line."""
        candidates_for_review = [line for line in lines if line.text_type == "unknown" and
                                 not line.text and "paddle_overlaps_yolo" not in line.warnings and
                                 "alternate_answer_line_detection" not in line.warnings and
                                 "possible_multiple_lines" not in line.warnings and
                                 EXCLUDED_LINE_WARNINGS.isdisjoint(line.warnings)]
        if len(candidates_for_review) > limit:
            warnings.append("generic_ocr_limit_reached")
        selected = candidates_for_review[:limit]
        if not selected or self.paddle_recognizer is None:
            return
        with timed(latencies, "paddle_generic_review"):
            try:
                images = [crop(image, line.box) for line in selected]
                if capture:
                    for line, item in zip(selected, images, strict=True):
                        capture(line, item)
                texts = self.paddle_recognizer.recognize_crops(images)
                if len(texts) != len(selected) or any(not isinstance(text, str) for text in texts):
                    raise ValueError("Invalid Paddle review OCR output")
                for line, text in zip(selected, texts, strict=True):
                    line.text = text
                    line.ocr_engine = "paddleocr"
                    line.ocr_status = "recognized" if text.strip() else "empty_output"
                    line.warnings.append("generic_ocr_type_unverified")
            except (ValueError, RuntimeError, OSError, cv2.error):
                warnings.append("paddle_generic_recognition_failed")
