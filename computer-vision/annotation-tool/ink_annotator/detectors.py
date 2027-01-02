import os
from pathlib import Path

import cv2
import numpy as np

from .imaging import read_image
from .importers import class_id, remap
from .runtime import Inference, paddle_device, torch_device
from .schema import Box, probability, read_yaml

METHODS = ("source", "opencv", "opencv-lines", "paddleocr", "craft", "yolo")


def suggestion(class_number, rect, origin, score=None, question_id=None):
    return Box(class_number, tuple(float(x) for x in rect), origin, score, question_id,
               review_status="pending")


class TemplateDetector:
    def __init__(self, options, classes):
        path = Path(options["template"])
        config = read_yaml(path)
        anchor, _ = read_image(path.parent / config["anchor"])
        self.anchor = cv2.cvtColor(anchor, cv2.COLOR_BGR2GRAY)
        if np.std(self.anchor) < 1:
            raise ValueError("The OpenCV anchor must contain visible structure")
        self.search = config.get("search", [0, 0, 1, 1])
        self.position = config.get("anchor_position", [0, 0])
        self.scales = [float(scale) for scale in config.get("scales", [1])]
        self.minimum = probability(config.get("minimum_score", .35))
        self.regions = [(class_id(region["class"], classes), region) for region in config["regions"]]

    def __call__(self, image):
        h, w = image.shape[:2]
        x0, y0, x1, y1 = [round(float(k) * size) for k, size in zip(self.search, (w, h, w, h))]
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            raise ValueError("OpenCV search must be a non-empty normalized rectangle")
        gray = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        best = (-1., 0, 0, 1.)
        for scale in self.scales:
            aw = round(self.anchor.shape[1] * scale)
            ah = round(self.anchor.shape[0] * scale)
            if not (2 <= aw <= gray.shape[1] and 2 <= ah <= gray.shape[0]):
                continue
            resized = cv2.resize(self.anchor, (aw, ah))
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, resized, cv2.TM_CCOEFF_NORMED))
            if score > best[0]:
                best = (score, x + x0, y + y0, scale)
        score, x, y, scale = best
        if score < self.minimum:
            return []
        px, py = self.position
        return [
            suggestion(number,
                       (x + scale*(a-px)*w, y + scale*(b-py)*h, x + scale*(c-px)*w, y + scale*(d-py)*h),
                       "opencv", min(1., score), str(region["question_id"]) if region.get("question_id") is not None else None)
            for number, region in self.regions
            for a, b, c, d in [region["box"]]
        ]


def polygon_box(points):
    points = np.asarray(points).reshape(-1, 2)
    return (*points.min(axis=0), *points.max(axis=0))


class OpenCVLineDetector:
    """Horizontal projection baseline for single-column pages."""

    def __init__(self, options, classes):
        self.target = class_id(options["target_class"], classes)

    def __call__(self, image):
        h, w = image.shape[:2]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        block = max(3, (min(h, w) // 30) | 1)
        ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                    cv2.THRESH_BINARY_INV, block, 15)
        rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(5, w//3)), np.uint8))
        ink = cv2.subtract(ink, rules)
        active = (np.count_nonzero(ink, axis=1) > max(4, w*.014)).astype(np.uint8)
        size = max(2, round(h*.004))
        active = cv2.morphologyEx(active[:, None], cv2.MORPH_CLOSE, np.ones((size, 1), np.uint8))[:, 0]
        edges = np.flatnonzero(np.diff(np.r_[0, active, 0]))
        boxes = []
        for lo, hi in edges.reshape(-1, 2):
            if not max(4, h*.005) <= hi-lo <= max(14, h*.08):
                continue
            y0, y1 = max(0, lo-2), min(h, hi+2)
            columns = np.flatnonzero(np.count_nonzero(ink[y0:y1], axis=0) >= 2)
            if columns.size and columns[-1]-columns[0] > max(12, w*.03):
                boxes.append(suggestion(self.target, (columns[0], y0, columns[-1]+1, y1), "opencv-lines"))
        return boxes


class PaddleDetector:
    def __init__(self, options, classes, device):
        self.target = class_id(options["target_class"], classes)
        model_dir = options.get("model_dir")
        if not model_dir and not options.get("allow_model_download", False):
            raise ValueError("Provide PaddleOCR model_dir or explicitly enable allow_model_download")
        if model_dir and not Path(model_dir).is_dir():
            raise ValueError(f"PaddleOCR model directory does not exist: {model_dir}")
        if model_dir:
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        from paddleocr import TextDetection

        effective_device = paddle_device(device)
        self.engine = Inference(lambda on: TextDetection(
            model_name=options.get("model_name", "PP-OCRv5_mobile_det"),
            model_dir=model_dir, device=on, enable_mkldnn=False,
            cpu_threads=int(options.get("cpu_threads", 4)),
        ), effective_device)
        self.floor = probability(options.get("candidate_threshold", .25))
        self.side_limit = int(options.get("limit_side_len", 1600))
        if self.side_limit < 32:
            raise ValueError("PaddleOCR limit_side_len must be at least 32")

    def _regions(self, image, *, include_polygons=False):
        results = self.engine.run(lambda model, _: list(model.predict(
            image, box_thresh=self.floor, limit_side_len=self.side_limit, limit_type="max",
        )))
        regions = []
        for result in results:
            for polygon, score in zip(result["dt_polys"], result["dt_scores"], strict=True):
                region = suggestion(self.target, polygon_box(polygon), "paddleocr", float(score))
                if include_polygons:
                    region.polygon = np.asarray(polygon).tolist()
                regions.append(region)
        return regions

    def __call__(self, image):
        return self._regions(image)

    def text_regions(self, image):
        return self._regions(image, include_polygons=True)


class CraftDetector:
    def __init__(self, options, classes, device):
        from easyocr import Reader

        self.target = class_id(options["target_class"], classes)
        if options.get("torch_threads"):
            import torch

            torch.set_num_threads(int(options["torch_threads"]))
        self.engine = Inference(lambda on: Reader(
            ["en"], gpu=False if on == "cpu" else on, recognizer=False, detect_network="craft",
            download_enabled=options.get("allow_model_download", False),
            model_storage_directory=options.get("model_dir"), verbose=False,
        ), torch_device(device))
        self.threshold = probability(options.get("candidate_threshold", .7))
        self.canvas_size = int(options.get("canvas_size", 2560))
        if self.canvas_size < 32:
            raise ValueError("CRAFT canvas_size must be at least 32")

    def __call__(self, image):
        horizontal, free = self.engine.run(lambda model, _: model.detect(
            image, text_threshold=self.threshold, canvas_size=self.canvas_size,
        ))
        boxes = [suggestion(self.target, (x0, y0, x1, y1), "craft") for x0, x1, y0, y1 in horizontal[0]]
        return boxes + [suggestion(self.target, polygon_box(points), "craft") for points in free[0]]


class YoloDetector:
    def __init__(self, options, classes, device):
        from ultralytics import YOLO

        weights = Path(options["weights"])
        if not weights.is_file():
            raise ValueError(f"YOLO requires local detection weights: {weights}")
        required_names = set(options.get("required_source_classes", ()))

        def load(_):
            model = YOLO(str(weights), task="detect")
            if required_names:
                names = model.names
                if not required_names.issubset(names.values() if isinstance(names, dict) else names):
                    raise ValueError("YOLO checkpoint lacks the required detection classes")
            return model

        self.engine = Inference(load, torch_device(device))
        self.classes = classes
        self.mapping = options.get("remap", {})
        self.floor = probability(options.get("candidate_threshold", .15))
        self.size = int(options.get("imgsz", 960))

    def __call__(self, image):
        result = self.engine.run(lambda model, on: model.predict(
            source=image, device=on, conf=self.floor, imgsz=self.size, verbose=False,
        ))[0]
        names = result.names if isinstance(result.names, dict) else dict(enumerate(result.names))
        boxes = []
        for row in result.boxes.data.cpu().tolist():
            *rect, score, source_id = row
            target = remap(int(source_id), names, self.mapping, self.classes)
            if target is not None:
                boxes.append(suggestion(target, rect, "yolo-detector", score))
        return boxes


def build_detector(method, options, classes, device):
    if method == "opencv":
        return TemplateDetector(options, classes)
    if method == "opencv-lines":
        return OpenCVLineDetector(options, classes)
    constructors = {"paddleocr": PaddleDetector, "craft": CraftDetector, "yolo": YoloDetector}
    return constructors[method](options, classes, device)
