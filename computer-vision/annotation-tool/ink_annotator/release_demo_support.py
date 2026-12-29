"""Release demo catalogs and image overlays shared across CLI and Streamlit."""
import json
from pathlib import Path
import re

import cv2

from .cv_release import (FREE_FORM, FREE_MCQ, HANDWRITING_REVISION, MCQ_CIRCLE_REVISION, WRITTEN, InputDocument, ReleaseRequest,
                         diagnostic_bundle, verify_result)
from .demo_workflow import image_from_bytes


ROOT = Path(__file__).resolve().parents[1]
HANDWRITING_AUDIT = "handwriting-audit-20261228"
EXAM_SUITE = "exam-system-tests-416"
FOCUSED_MCQ_CACHE = "mcq-layout-verified-results"


def load_catalog(root):
    records = json.loads((ROOT/"configs"/"cv-release-demo.json").read_text(encoding="utf-8"))
    suite = root/EXAM_SUITE/"demo-catalog.json"
    if suite.is_file():
        records.extend(json.loads(suite.read_text(encoding="utf-8")))
    result = {}
    for item in records:
        case = dict(item)
        fields = ("submission", "original", "metadata", "reference", "publisher_reference", "submission_provenance")
        for field in fields:
            if case.get(field):
                case[field] = root/case[field]
        if case["id"] not in result and all(case[k].resolve().is_relative_to(root.resolve()) and case[k].is_file()
                                            for k in fields if k in case):
            result[case["id"]] = case
    return result


def demo_request(case):
    def doc(key):
        path = case.get(key)
        return InputDocument(path.name, path.read_bytes()) if path else None
    path = case.get("metadata")
    original = doc("original")
    metadata = json.loads(path.read_text(encoding="utf-8-sig")) if path else None
    if case.get("publisher_reference"):
        reference = json.loads(case["publisher_reference"].read_text(encoding="utf-8-sig"))
        provenance_path = case["submission_provenance"]
        provenance = json.loads(provenance_path.read_text(encoding="utf-8-sig"))
        source_file = provenance_path.parents[2]/provenance["original_image"]
        if (provenance["source_id"] != reference["source_id"] or original.digest != reference["sha256"] or
                source_file.resolve() != case["submission"].resolve()):
            raise ValueError("Publisher question reference does not match its provenance")
        text = original.data.decode("utf-8-sig")
        sections = re.split(r"^Part [IVX]+:\s*([^\r\n]+)\r?\n", text, flags=re.MULTILINE | re.IGNORECASE)
        written_sections = [section for title, section in zip(sections[1::2], sections[2::2], strict=True)
                            if "short answer" in title.casefold()]
        if not written_sections:
            raise ValueError("Publisher reference does not specify a written section")
        rows = re.findall(r"^([0-9]{1,3})\.[ \t]+([^\r\n]+)", "\n".join(written_sections), re.MULTILINE)
        metadata = {"exam_id": case["exam_id"], "verified": True, "original_sha256": original.digest,
                    "questions": [{"number": n, "question_id": n, "question_text": text} for n, text in rows]}
    return ReleaseRequest(case["exam_id"], case["mode"], doc("submission"), original, metadata, doc("reference"))


def demo_result(cache, case, release_id):
    path = cache/case["id"]/"result.json"
    if not path.is_file():
        return None
    result = verify_result(json.loads(path.read_text(encoding="utf-8")))
    req = demo_request(case)
    if (result["release_id"] != release_id or result["submission_sha256"] != req.submission_digest or
            result["original_sha256"] != (req.original.digest if req.original else None)):
        return None
    if req.document_type in {WRITTEN, FREE_FORM} and any(
            item.get("handwriting_pipeline_revision") != HANDWRITING_REVISION for item in result["pages"]):
        return None
    if req.document_type == FREE_MCQ and any(
            item.get("mcq_pipeline_revision") != MCQ_CIRCLE_REVISION for item in result["pages"]):
        return None
    pages, traces = {}, {}
    for item in result["pages"]:
        number = item["page_number"]
        pages[number] = {}
        for name in ("submission", "original"):
            candidate = path.parent/f"page-{number}-{name}.png"
            pages[number][name] = candidate.read_bytes() if candidate.is_file() else None
        trace_path = path.parent/f"trace-{number}.json"
        if trace_path.is_file():
            traces[number] = diagnostic_bundle(json.loads(trace_path.read_text(encoding="utf-8")), path.parent, number)
    return {"result": result, "previews": pages, "traces": traces}


def overlay(data, page):
    image = image_from_bytes(data)
    paint = {"question_region": (162, 93, 10), "option_region": (45, 145, 40), "answer_region": (43, 153, 214),
             "selection_mark": (36, 92, 239)}
    boxes = [*page["layout"], *page["ocr_lines"]]
    boxes.extend(box for question in page["questions"] for box in question["bounding_boxes"])
    for item in boxes:
        x, y, right, bottom = map(round, item["bbox_xyxy"])
        color = paint.get(item["role"], (160, 80, 148))
        cv2.rectangle(image, (x, y), (max(x, right-1), max(y, bottom-1)), color, max(1, image.shape[1]//500))
        mark = item.get("option_label")
        if mark:
            cv2.putText(image, mark, (x, max(11, y-2)), cv2.FONT_HERSHEY_SIMPLEX, .38, color, 1, cv2.LINE_AA)
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def document_from_path(path):
    return InputDocument(path.name, path.read_bytes()) if path else None
