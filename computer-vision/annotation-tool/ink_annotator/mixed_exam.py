"""Question-level routing pilot for a numbered single-column mixed exam."""
import argparse
import json
from pathlib import Path
import re
from time import perf_counter

import cv2

from .demo_workflow import DemoPage, model_options, stage_document
from .exam_service import ExamService
from .imaging import write_image
from .multiple_choice import analyze_document, overlay
from .ocr_pipeline import OcrPipeline, load_image
from .recognition import crop


def question_route(question):
    if {option["label"] for option in question["options"]} == set("ABCD"):
        return "multiple_choice"
    if question["options"]:
        return "unresolved"
    prompt = question["question_text"] or ""
    if re.search(r"\b(?:rewrite|rephrase|transform)\b|viết lại", prompt, re.I):
        return "rewrite"
    if re.search(r"_{2,}|\b(?:fill|blank|gap)\b|điền", prompt, re.I):
        return "fill_blank"
    if re.search(r"\b(?:essay|paragraph|explain|describe)\b|tự luận|đoạn văn", prompt, re.I):
        return "free_response"
    return "unresolved"


def route_page(image, page, pipeline):
    questions = sorted(page["questions"], key=lambda question: (question["bbox"][1], question["bbox"][0]))
    width, height = page["image_width"], page["image_height"]
    if len({question["question_number"] for question in questions}) != len(questions):
        raise ValueError("Mixed pilot requires unique visible question numbers on each page.")
    if questions and max(q["bbox"][0] for q in questions) - min(q["bbox"][0] for q in questions) > .3 * width:
        raise ValueError("Mixed pilot currently requires an unambiguous single question column.")
    started = perf_counter()
    rows = []
    for index, question in enumerate(questions):
        kind = question_route(question)
        bottom = questions[index+1]["bbox"][1] if index+1 < len(questions) else height
        area = [max(0, round(question["bbox"][0] - .02 * width)), round(question["bbox"][3]),
                width, round(bottom)]
        row = {"question_number": question["question_number"], "question_type": kind,
               "printed_prompt": question["question_text"], "prompt_bbox": question["bbox"],
               "response_bbox": area if area[3] > area[1] else None,
               "engine": {"multiple_choice": "opencv", "unresolved": "manual_review"}.get(kind, "trocr"),
               "requires_review": True, "response": None, "evidence_boxes": []}
        if kind == "multiple_choice":
            row["response"] = question["answer"]
        rows.append(row)
    planned = perf_counter()
    text_rows = [row for row in rows if row["engine"] == "trocr" and row["response_bbox"]]
    detections = pipeline.detector(image) if text_rows else []
    detected = perf_counter()
    jobs = []
    for row in text_rows:
        x, y, right, bottom = row["response_bbox"]
        for line in sorted(detections, key=lambda item: (item.xyxy[1], item.xyxy[0])):
            l, t, r, b = line.xyxy
            overlap = max(0, min(r, right) - max(x, l)) * max(0, min(b, bottom) - max(y, t))
            if overlap < .85 * (r-l) * (b-t) or b <= t or r <= l:
                continue
            part = crop(image, line.xyxy)
            if part is not None and part.size:
                row["evidence_boxes"].append(line.xyxy)
                jobs.append((row, part))
    if jobs:
        readings = pipeline.recognizer.recognize_crops([part for _, part in jobs])
        for (row, _), (text, _) in zip(jobs, readings, strict=True):
            if text:
                row["response"] = "\n".join(filter(None, (row["response"], text)))
    return {"question_routes": rows, "latency_ms": {"routing": (planned-started)*1000,
            "handwriting_detection": (detected-planned)*1000, "handwriting_ocr": (perf_counter()-detected)*1000}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    if args.device == "cpu":
        import torch
        torch.set_num_threads(3)
    args.output.mkdir(parents=True, exist_ok=False)
    raw = args.reference.read_bytes() if args.reference else None
    refs = stage_document(raw, args.reference.name, args.output / "reference") if args.reference else []
    pipeline = OcrPipeline.from_models(**model_options(Path("configs/exam-inference.yaml"), args.device))
    result = analyze_document(ExamService(pipeline), [DemoPage(args.image, 1)], references=refs, reference_pdf=raw)["result"]
    image, _ = load_image(args.image)
    routes = route_page(image, result["pages"][0], pipeline)
    visual = overlay(image, result["pages"][0])
    for row in routes["question_routes"]:
        x0, y0, _, y1 = map(round, row["prompt_bbox"])
        cv2.putText(visual, row["question_type"], (x0, max(y1+20, y0)), cv2.FONT_HERSHEY_SIMPLEX,
                    .55, (84, 75, 35), 2, cv2.LINE_AA)
        for box in row["evidence_boxes"]:
            x0, y0, x1, y1 = map(round, box)
            cv2.rectangle(visual, (x0, y0), (x1, y1), (219, 71, 27), 2)
    write_image(args.output / "question-routing.png", visual)
    payload = {"schema_version": "inkgrade.mixed.pilot.1", "requires_review": True,
               "source_prediction": result, "engine_devices": pipeline.devices(), **routes}
    (args.output / "mixed-prediction.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
