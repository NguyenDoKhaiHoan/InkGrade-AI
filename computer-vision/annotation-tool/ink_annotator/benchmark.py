import argparse
import csv
import os
import platform
import tempfile
import textwrap
from collections import Counter
from pathlib import Path
from statistics import fmean
from time import perf_counter

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .detectors import build_detector
from .exporters import annotate_image, summarize, write_json, write_jsonl
from .imaging import read_image, write_image
from .quality import BLOCKING
from .recognition import TrOCR, crop
from .schema import class_map, inside, iou, read_yaml
from .store import Project
from .task_exports import english


def matching_pairs(truth, predicted, threshold):
    pairs = []
    for left, actual in enumerate(truth):
        for right, found in enumerate(predicted):
            if actual.class_id == found.class_id and (score := iou(actual.xyxy, found.xyxy)) >= threshold:
                pairs.append((score, left, right))
    matched_truth, matched_pred, matches = set(), set(), []
    for score, left, right in sorted(pairs, key=lambda pair: (-pair[0], pair[1], pair[2])):
        if left in matched_truth or right in matched_pred:
            continue
        matches.append((score, left, right))
        matched_truth.add(left)
        matched_pred.add(right)
    return matches


def match_boxes(truth, predicted, threshold):
    matches = matching_pairs(truth, predicted, threshold)
    return {left for _, left, _ in matches}, {right for _, _, right in matches}, [score for score, _, _ in matches]


def detection_metrics(tp, fp, fn, overlaps, seconds):
    precision = tp / (tp+fp) if tp+fp else 0.
    recall = tp / (tp+fn) if tp+fn else 0.
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall,
            "f1": 2*precision*recall/(precision+recall) if precision+recall else 0.,
            "mean_matched_iou": fmean(overlaps) if overlaps else None,
            "inference_seconds": sum(seconds), "ms_per_image": 1000*fmean(seconds) if seconds else None}


def distance(expected, predicted):
    previous = list(range(len(predicted)+1))
    for index, target in enumerate(expected, 1):
        current = [index]
        for other, received in enumerate(predicted, 1):
            current.append(min(current[-1]+1, previous[other]+1, previous[other-1]+(target != received)))
        previous = current
    return previous[-1]


def recognition_metrics(rows):
    characters = sum(len(row["ground_truth_text"]) for row in rows)
    words = sum(len(row["ground_truth_text"].split()) for row in rows)
    return {"lines": len(rows), "characters": characters, "words": words,
            "char_edits": sum(row["char_edits"] for row in rows), "word_edits": sum(row["word_edits"] for row in rows),
            "cer": sum(row["char_edits"] for row in rows)/characters if characters else None,
            "wer": sum(row["word_edits"] for row in rows)/words if words else None,
            "ground_truth_origins": dict(Counter(row["ground_truth_origin"] for row in rows))}


def score_detector(project, rows, truth, method, detector, threshold, confidence, prediction_ids):
    warmup, _ = read_image(project.root / rows[0].image_path)
    start = perf_counter()
    detector(warmup)
    initialization = perf_counter()-start
    engine = getattr(detector, "engine", None)
    cases, durations, overlaps = {}, [], []
    tp = fp = fn = 0
    for count, sample in enumerate(rows, 1):
        image, _ = read_image(project.root / sample.image_path)
        start = perf_counter()
        detected = detector(image)
        elapsed = perf_counter()-start
        predicted = [box for box in detected if box.class_id in prediction_ids
                     and (box.confidence is None or box.confidence >= confidence)]
        actual = truth[sample.id]
        matched_truth, matched_pred, scores = match_boxes(actual, predicted, threshold)
        page_tp = len(scores)
        page_fp, page_fn = len(predicted)-page_tp, len(actual)-page_tp
        tp += page_tp
        fp += page_fp
        fn += page_fn
        overlaps.extend(scores)
        durations.append(elapsed)
        cases[sample.id] = (predicted, matched_truth, matched_pred,
                            detection_metrics(page_tp, page_fp, page_fn, scores, [elapsed]))
        if count % 20 == 0 or count == len(rows):
            print(f"{method} {count}/{len(rows)}", flush=True)
    metrics = detection_metrics(tp, fp, fn, overlaps, durations)
    metrics.update({"images": len(rows), "warmup_seconds": initialization, "device": engine.device if engine else "cpu",
                    "cpu_fallback": engine.used_cpu_fallback if engine else False})
    return metrics, cases


def tile(image, title, width=420):
    height = round(image.shape[0] / image.shape[1] * width)
    preview = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
    header = np.full((34, width, 3), (37, 42, 36), dtype=np.uint8)
    cv2.putText(header, title, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, .51, (255, 255, 255), 1, cv2.LINE_AA)
    return np.vstack([header, preview])


def comparison(image, actual, predicted, matched_truth, matched_pred):
    result = image.copy()
    thickness = max(2, result.shape[1]//350)
    for index, box in enumerate(actual):
        if index not in matched_truth:
            x, y, right, bottom = map(round, box.xyxy)
            cv2.rectangle(result, (x, y), (right, bottom), (0, 165, 255), thickness)
    for index, box in enumerate(predicted):
        x, y, right, bottom = map(round, box.xyxy)
        color = (70, 165, 30) if index in matched_pred else (45, 45, 220)
        cv2.rectangle(result, (x, y), (right, bottom), color, thickness)
    return result


def make_previews(root, project, samples, truth, classes, results, limit):
    ranked = sorted(samples, key=lambda sample: (
        fmean(data[sample.id][3]["f1"] for data in results.values()), sample.id))
    for index, sample in enumerate(ranked[:limit], 1):
        image, _ = read_image(project.root / sample.image_path)
        actual = truth[sample.id]
        pairs = [np.hstack([tile(image, "Original"),
                            tile(annotate_image(image, actual, classes), f"Source GT: {len(actual)} boxes")])]
        for method, cases in results.items():
            prediction, mt, mp, stats = cases[sample.id]
            overlay = comparison(image, actual, prediction, mt, mp)
            pairs.append(np.hstack([
                tile(annotate_image(image, prediction, classes), f"{method}: {len(prediction)} predicted boxes"),
                tile(overlay, f"TP {stats['tp']}   FP {stats['fp']}   FN {stats['fn']}"),
            ]))
        write_image(root / "previews" / f"{index:03d}-{Path(sample.image_path).stem}.png", np.vstack(pairs))
    return min(len(samples), limit)


def alignment_counts(reference, hypothesis):
    """Return character-level substitution, deletion, insertion counts."""
    n, m = len(reference), len(hypothesis)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    op = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0], op[i][0] = i, "D"
    for j in range(1, m + 1):
        dp[0][j], op[0][j] = j, "I"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            choices = [(dp[i - 1][j - 1] + (reference[i - 1] != hypothesis[j - 1]), "S" if reference[i - 1] != hypothesis[j - 1] else "C"),
                       (dp[i - 1][j] + 1, "D"), (dp[i][j - 1] + 1, "I")]
            dp[i][j], op[i][j] = min(choices, key=lambda item: item[0])
    i, j = n, m
    counts = {"substitutions": 0, "deletions": 0, "insertions": 0}
    while i or j:
        step = op[i][j]
        if step == "S":
            counts["substitutions"] += 1
            i -= 1
            j -= 1
        elif step == "C":
            i -= 1
            j -= 1
        elif step == "D":
            counts["deletions"] += 1
            i -= 1
        else:
            counts["insertions"] += 1
            j -= 1
    return {"edits": dp[n][m], **counts}


def recognition_previews(project, outcomes, output, limit=10):
    errors = sorted((row for row in outcomes if row["char_edits"]),
                    key=lambda row: (-row["char_edits"]/max(1, len(row["ground_truth_text"])), row["sample_id"]))
    samples = {sample.id: sample for sample in project.samples()}
    for index, row in enumerate(errors[:limit], 1):
        sample = samples[row["sample_id"]]
        image, _ = read_image(project.root / sample.image_path)
        line_image = Image.fromarray(cv2.cvtColor(crop(image, row["box"]), cv2.COLOR_BGR2RGB))
        line_image.thumbnail((860, 180))
        font = ImageFont.load_default(size=17)
        lines = [f"{sample.id}   |   {row['char_edits']} character edits",
                 *textwrap.wrap("GT   " + row["ground_truth_text"], 83),
                 *textwrap.wrap("OCR  " + row["recognized_text"], 83)]
        board = Image.new("RGB", (900, line_image.height+44+len(lines)*23), "#f4f6f5")
        board.paste(line_image, (20, 20))
        draw = ImageDraw.Draw(board)
        for number, text in enumerate(lines):
            draw.text((20, line_image.height+30+23*number), text, font=font, fill="#17342c")
        folder = output / "recognition-errors"
        folder.mkdir(exist_ok=True)
        board.save(folder / f"{index:03d}-{Path(sample.image_path).stem}.png")
    return min(len(errors), limit)


def score_recognition(project, rows, truth, options, device, output):
    limit = int(options.get("limit", 100))
    if limit < 1:
        raise ValueError("Recognition benchmark limit must be positive")
    eligible = {}
    for sample in rows:
        references = [box for box in truth[sample.id] if box.ground_truth_text]
        if references:
            eligible[sample.id] = (sample, references)
    if not eligible:
        return {"status": "no_verified_transcripts", "lines": 0}
    model = TrOCR(options, device)
    if options.get("torch_threads"):
        model.torch.set_num_threads(int(options["torch_threads"]))
    batch, texts = [], []
    # Sample one line per page first, then take a second pass if the requested
    # number exceeds the number of pages with transcripts.
    for line_index in range(max(len(refs) for _, refs in eligible.values())):
        for sample, refs in eligible.values():
            if line_index >= len(refs):
                continue
            box = refs[line_index]
            image, _ = read_image(project.root / sample.image_path)
            batch.append(crop(image, box.xyxy).copy())
            texts.append((sample, box))
            if len(texts) >= limit:
                break
        if len(texts) >= limit:
            break
    start = perf_counter()
    model.recognize_crops(batch[:1])
    warmup = perf_counter()-start
    start = perf_counter()
    predictions = model.recognize_crops(batch)
    elapsed = perf_counter()-start
    outcomes = []
    for (sample, box), (text, confidence) in zip(texts, predictions, strict=True):
        gold = box.ground_truth_text
        outcomes.append({"sample_id": sample.id, "box": list(box.xyxy), "ground_truth_text": gold,
                         "ground_truth_origin": box.ground_truth_origin or box.origin,
                         "recognized_text": text, "confidence": confidence,
                         "char_edits": distance(gold, text), "word_edits": distance(gold.split(), text.split())})
    write_jsonl(output / "recognition-predictions.jsonl", outcomes)
    stats = recognition_metrics(outcomes)
    stats.update({"status": "completed", "device": model.engine.device, "model": str(model.model_path),
                  "inference_seconds": elapsed, "warmup_seconds": warmup,
                  "ms_per_crop": 1000*elapsed/len(outcomes), "cpu_fallback": model.engine.used_cpu_fallback,
                  "error_previews": recognition_previews(project, outcomes, output)})
    return stats


def evaluate(project, destination, config):
    destination = destination.resolve()
    if destination.exists():
        raise ValueError(f"Choose a new output path: {destination}")
    classes = class_map(project.metadata()["classes"])
    line = next(key for key, name in classes.items() if name == "handwritten_line")
    task = config.get("task", "text-line")
    if task not in {"text-line", "exam-layout", "recognition"}:
        raise ValueError("Unknown benchmark task")
    included = {line} if task != "exam-layout" else set(classes)
    min_iou = float(config.get("iou", .5))
    confidence = float(config.get("confidence", .25))
    if not 0 < min_iou <= 1 or not 0 <= confidence <= 1:
        raise ValueError("Invalid detection benchmark thresholds")
    all_samples = project.samples()
    qa = summarize(project, all_samples)
    blocking = {issue["sample_id"] for issue in qa["issues"] if issue["code"] in BLOCKING}
    rows, truth = [], {}
    seen = set()
    for sample in all_samples:
        if (sample.id in blocking or not english(sample) or task not in sample.complete_tasks
                or sample.fingerprint and sample.fingerprint in seen
                or config.get("split") and sample.split != config["split"]):
            continue
        boxes = [box for box in sample.boxes if box.class_id in included]
        if ((not boxes and not sample.reviewed_empty)
                or any(box.review_status != "approved" or not inside(box.xyxy, sample.width, sample.height) for box in boxes)):
            continue
        rows.append(sample)
        truth[sample.id] = boxes
        if sample.fingerprint:
            seen.add(sample.fingerprint)
        if config.get("limit") and len(rows) == int(config["limit"]):
            break
    if not rows:
        raise ValueError("No eligible verified English samples for this benchmark")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ink-benchmark-", dir=destination.parent) as temporary:
        output = Path(temporary) / "report"
        output.mkdir()
        device = config.get("device", "auto")
        methods = config.get("methods", {})
        table, predictions = {}, {}
        for method, options in methods.items():
            if method == "yolo" and not options.get("weights"):
                table[method] = {"status": "no_compatible_checkpoint"}
                continue
            detector = build_detector(method, options, classes, device)
            result, cases = score_detector(project, rows, truth, method, detector, min_iou, confidence, included)
            table[method] = result
            predictions[method] = cases
        preview_count = make_previews(output, project, rows, truth, classes, predictions,
                                      int(config.get("previews", 30))) if predictions else 0
        write_jsonl(output / "detection-predictions.jsonl", (
            {"sample_id": sample.id, "ground_truth": [box.xyxy for box in truth[sample.id]], "methods": {
                method: {"boxes": [{"xyxy": box.xyxy, "class_id": box.class_id, "confidence": box.confidence}
                                   for box in cases[sample.id][0]], **cases[sample.id][3]}
                for method, cases in predictions.items()}}
            for sample in rows
        ))
        report = {"images": len(rows), "ground_truth_boxes": sum(map(len, truth.values())), "task": task,
                  "by_split": dict(Counter(sample.split for sample in rows)), "iou_threshold": min_iou,
                  "score_threshold": confidence, "methods": table, "previews": preview_count,
                  "platform": platform.platform(), "requested_device": device,
                  "dataset": dict(Counter(sample.dataset for sample in rows)), "cpu_count": os.cpu_count()}
        if config.get("recognition", {}).get("enabled"):
            report["recognition"] = score_recognition(project, rows, truth, config["recognition"], device, output)
        write_json(output / "benchmark.json", report)
        if destination.exists():
            raise ValueError(f"Choose a new output path: {destination}")
        output.rename(destination)
    return report


def main():
    parser = argparse.ArgumentParser(description="Evaluate existing Ink Annotator detectors and TrOCR")
    parser.add_argument("project", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    config = read_yaml(args.config)
    base = args.config.resolve().parent
    for options in [*config.get("methods", {}).values(), config.get("recognition", {})]:
        for key in ("template", "weights", "model_dir", "model_path"):
            if options.get(key):
                options[key] = str((base / options[key]).resolve())
    result = evaluate(Project(args.project), args.output, config)
    print(f"Evaluated {result['images']} images; report: {args.output / 'benchmark.json'}")


if __name__ == "__main__":
    main()
