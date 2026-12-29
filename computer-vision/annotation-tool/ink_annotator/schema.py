from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path
from typing import Literal

import yaml

DEFAULT_CLASSES = {
    0: "question_number", 1: "printed_question", 2: "answer_region",
    3: "handwritten_line", 4: "crossed_out_text",
}
EXTENDED_CLASSES = {**DEFAULT_CLASSES, 5: "printed_text", 6: "handwritten_text",
                    7: "question_region", 8: "student_information", 9: "instruction_region"}
TEXT_TYPES = ("unknown", "printed", "handwritten", "mixed")
REGION_ROLES = ("unknown", "question_number", "question_region", "answer_region",
                "student_information", "instruction_region", "crossed_out_text")
COLORS = {
    "question_number": "#FACC15", "printed_question": "#2563EB",
    "answer_region": "#16A34A", "handwritten_line": "#DC2626",
    "crossed_out_text": "#9333EA",
}
SPLITS = ("train", "valid", "test")
TASKS = {"text-line", "exam-layout", "exam-printed-question", "recognition",
         "text-detection", "text-classification", "exam-matching"}
XYXY = tuple[float, float, float, float]


@dataclass
class Box:
    class_id: int
    xyxy: XYXY
    origin: str = "source"
    confidence: float | None = None
    question_id: str | None = None
    ground_truth_text: str | None = None
    recognized_text: str | None = None
    text_confidence: float | None = None
    review_status: Literal["pending", "approved"] = "approved"
    ground_truth_origin: str | None = None
    text_type: str = "unknown"
    region_role: str = "unknown"
    annotation_id: str | None = None
    polygon: list | None = None
    answer_status: str = "unknown"
    source_provenance: dict | None = None


@dataclass
class Sample:
    id: str
    source_image: str
    image_path: str = ""
    original_path: str = ""
    writer_id: str | None = None
    source_id: str = ""
    source_split: str | None = None
    split: str | None = None
    width: int = 0
    height: int = 0
    fingerprint: str = ""
    original_fingerprint: str = ""
    dhash: int | None = None
    group_id: str = ""
    has_source_labels: bool = False
    reviewed_empty: bool = False
    boxes: list[Box] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    revision: int = 0
    dataset: str = ""
    language: str = "unknown"
    annotation_level: str = "unknown"
    complete_tasks: list[str] = field(default_factory=list)
    exam_id: str | None = None
    template_version: str | None = None
    submission_id: str | None = None
    page_number: int = 1
    template_image_path: str | None = None
    question_ids: list[str] = field(default_factory=list)
    template_definition_path: str | None = None
    template_fingerprint: str | None = None
    review_state: str | None = None
    rejected_annotations: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict):
        return cls(**{**data, "boxes": [Box(**{**b, "xyxy": tuple(b["xyxy"])}) for b in data["boxes"]]})


def issue(code: str, detail: str, box_index: int | None = None) -> dict:
    return {"code": code, "detail": detail, "box_index": box_index}


def read_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise TypeError(f"Expected a YAML mapping in {path}")
    return data


def class_map(data) -> dict[int, str]:
    if isinstance(data, list):
        data = dict(enumerate(data))
    if not isinstance(data, dict) or not data:
        raise ValueError("classes must be a non-empty list or ID-to-name mapping")
    classes = {int(key): value for key, value in data.items()}
    if (len(classes) != len(data) or sorted(classes) != list(range(len(classes)))
            or any(not isinstance(name, str) or not name.strip() for name in classes.values())
            or len(set(classes.values())) != len(classes)):
        raise ValueError("Class IDs must be contiguous from 0 and names must be non-empty and unique")
    return dict(sorted(classes.items()))


def probability(value) -> float:
    number = float(value)
    if not 0 <= number <= 1:
        raise ValueError("Confidence must be between 0 and 1")
    return number


def valid_geometry(xyxy: XYXY) -> bool:
    x0, y0, x1, y1 = xyxy
    return all(map(isfinite, xyxy)) and x0 < x1 and y0 < y1


def inside(xyxy: XYXY, width: int, height: int) -> bool:
    x0, y0, x1, y1 = xyxy
    return 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height


def iou(a: XYXY, b: XYXY) -> float:
    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    if not overlap:
        return 0.0
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return overlap / (area_a + area_b - overlap)


def finite_sample(sample: Sample) -> dict:
    # JSON has no NaN or infinity. A null coordinate stays invalid on reload.
    data = asdict(sample)
    for box in data["boxes"]:
        box["xyxy"] = [n if isfinite(n) else None for n in box["xyxy"]]
    return data
