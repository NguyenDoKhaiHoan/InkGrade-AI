"""Record submission and original-template OCR separately in original pixel coordinates."""
import argparse
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from ink_annotator.imaging import read_image
from ink_annotator.mark_dataset import file_in, load, save
from ink_annotator.multiple_choice import paddle_lines, raster_layout
from ink_annotator.exam_service import ExamService
from scripts.import_pen_experiments import fingerprint


def printed_view(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    strength = image.max(axis=2).astype(np.int16)-image.min(axis=2)
    cleaned = np.where(strength >= 28, np.maximum(gray, image.max(axis=2)), gray).astype(np.uint8)
    scale = min(2.5, 1400/max(gray.shape))
    dimensions = (max(1, round(gray.shape[1]*scale)), max(1, round(gray.shape[0]*scale)))
    if scale < 1:
        cleaned = cv2.resize(cleaned, dimensions, interpolation=cv2.INTER_AREA)
    size = max(7, int(round(max(cleaned.shape)/65)) | 1)
    background = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    flat = cv2.divide(cleaned, np.maximum(background, 1), scale=255)
    resized = cv2.resize(flat, dimensions, interpolation=cv2.INTER_CUBIC) if scale > 1 else flat
    return cv2.cvtColor(resized, cv2.COLOR_GRAY2BGR), (resized.shape[1]/gray.shape[1], resized.shape[0]/gray.shape[0])


def ocr_view(service, image, *, straighten=False):
    view, (sx, sy) = printed_view(image)
    def back(box):
        return [value/(sx if index % 2 == 0 else sy) for index, value in enumerate(box)]
    records = []
    for line in paddle_lines(service, view, straighten=straighten):
        record = {"box": back(line.box), "text": line.text, "characters": [back(b) if b else None for b in line.characters]}
        if line.quadrilateral:
            record["quadrilateral"] = [back(point) for point in line.quadrilateral]
        records.append(record)
    return records


def run(args):
    from ink_annotator.layout_parser_v2 import OCR_PROFILE

    digest = fingerprint(args.manifest)
    manifest = load(args.manifest)
    if args.split == "test":
        lock = load(args.lock)
        if lock["selection_split"] != "val" or lock["manifest_sha256"] != digest or lock["ocr_profile"] != OCR_PROFILE:
            raise ValueError("Test OCR requires the matching validation-locked configuration")
    service = ExamService.from_config(device="cpu")
    sources = manifest["templates" if args.kind == "template" else "pages"]
    counts = Counter()
    records = args.output
    records.mkdir(parents=True, exist_ok=True)
    for index, source in enumerate((row for row in sources if row["split"] == args.split), 1):
        if args.limit and index > args.limit:
            break
        group = source.get("template_id", source["id"])
        if args.per_template and counts[group] >= args.per_template:
            continue
        counts[group] += 1
        target = records/(source["id"]+".json")
        if target.exists():
            continue
        path = file_in(args.manifest.parent, source["path" if args.kind == "template" else "image"])
        if fingerprint(path) != source["sha256"]:
            raise ValueError(f"Source raster differs from sealed manifest: {path}")
        image, _ = read_image(path)
        started = perf_counter()
        if args.kind == "audit-l0":
            native, origin = raster_layout(service, image)
            lines = [asdict(line) for line in native]
        else:
            lines, origin = ocr_view(service, image), OCR_PROFILE
        save(target, {"manifest_sha256": digest, "source_sha256": source["sha256"], "split": args.split,
                      "kind": args.kind, "source_id": source["id"], "origin": origin, "lines": lines,
                      "width": image.shape[1], "height": image.shape[0], "elapsed_ms": (perf_counter()-started)*1000})
        if index == 1 or index % 5 == 0 or args.kind != "submission":
            print(args.kind, args.split, index, source["id"], len(lines), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--split", required=True, choices=("val", "test"))
    parser.add_argument("--kind", required=True, choices=("submission", "template", "audit-l0"))
    parser.add_argument("--lock", type=Path)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--per-template", type=int, default=0)
    args = parser.parse_args()
    if args.split == "test" and not args.lock:
        parser.error("Use --lock from validation before collecting regression observations")
    run(args)
