"""Replay C with option geometry provided and evaluate two answer resolvers."""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import file_digest
from itertools import product
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
import torchvision

from ink_annotator.answer_state_resolver_v2 import ANSWER_STATES, ResolverPolicy, resolve_answer
from ink_annotator.imaging import read_image
from ink_annotator.mark_dataset import file_in, load, save, validate_v2
from scripts.training.train_option_states import STATES, crop_bounds, metrics, mobilenet_v3_small, option_state, pixels


GRID = ((.50, .55, .60, .65), (.70, .80, .85, .90, .95, .98), (.03, .08, .12))
BLANK_PRECISION_FLOOR = .95


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def open_classifier(path, device):
    payload = torch.load(path, map_location=device, weights_only=True)
    if tuple(payload["classes"]) != STATES or payload["resolution"] != 128:
        raise ValueError("Checkpoint class order or input resolution differs from Experiment C")
    model = mobilenet_v3_small(weights=None, num_classes=len(STATES)).to(device)
    model.load_state_dict(payload["weights"], strict=True)
    return model.eval(), payload["resolution"]


def predict(model, resolution, manifest, root, split, device):
    predictions = []
    started = perf_counter()
    with torch.inference_mode():
        for page in manifest["pages"]:
            if page["split"] != split:
                continue
            image = read_image(file_in(root, page["image"]))[0]
            width, height = page["width"], page["height"]
            if image.shape[:2] != (height, width):
                raise ValueError(f"Unexpected page dimensions for {page['id']}")
            layout = [tuple(question["options"]) for question in page["questions"]]
            batch = [pixels(image, crop_bounds(option, width, height), resolution)
                     for options in layout for option in options]
            if not batch:
                raise ValueError(f"Page has no option crops: {page['id']}")
            probs = iter(model(torch.stack(batch).to(device)).softmax(dim=1).cpu().tolist())
            for question, options in zip(page["questions"], layout, strict=True):
                rows = [{"label": option["label"], "bbox": option["bbox"], "usable": True,
                         "probabilities": dict(zip(STATES, next(probs), strict=True))} for option in options]
                predictions.append({"page_id": page["id"], "question_id": question["question_id"],
                                    "width": width, "height": height, "options": rows})
    return predictions, perf_counter()-started


def label_index(manifest, split):
    return {(p["id"], q["question_id"]): q for p in manifest["pages"] if p["split"] == split for q in p["questions"]}


def top_options(options):
    results = {}
    for option in options:
        probs = option["probabilities"]
        state = max(STATES, key=probs.get)
        results[option["label"]] = {"state": state, "confidence": probs[state]}
    return results


def legacy(top):
    selected = sorted(label for label, option in top.items()
                      if option["state"] == "selected" and option["confidence"] >= .55)
    if any(option["state"] == "ambiguous" and option["confidence"] >= .55 for option in top.values()):
        return {"status": "ambiguous", "selected_options": [], "requires_review": True, "grading_eligible": False}
    status = {0: "unknown", 1: "answered"}.get(len(selected), "multiple_selected")
    return {"status": status, "selected_options": selected, "requires_review": True, "grading_eligible": False}


def expected(question):
    return question["answer_state"], sorted(question["selected_options"])


def exact(prediction, reference):
    return (prediction["status"], prediction["selected_options"]) == reference


def score(predictions, references):
    true = Counter(state for state, _ in references)
    guessed = Counter(prediction["status"] for prediction in predictions)
    correct = Counter(ref[0] for prediction, ref in zip(predictions, references, strict=True) if exact(prediction, ref))
    confusion = {state: dict.fromkeys(ANSWER_STATES, 0) for state in ANSWER_STATES}
    for prediction, (state, _) in zip(predictions, references, strict=True):
        confusion[state][prediction["status"]] += 1
    total = len(predictions)
    return {"questions": total, "exact_correct": sum(correct.values()), "answer_exact_match": sum(correct.values())/total,
            "answer_state_accuracy": sum(confusion[k][k] for k in ANSWER_STATES)/total,
            "predicted_states": dict(guessed), "state_confusion_true_pred": confusion,
            "per_state": {state: {"support": true[state], "exact_correct": correct[state],
                                  "accuracy": correct[state]/true[state] if true[state] else None}
                          for state in ANSWER_STATES},
            "blank_recall": correct["blank"]/true["blank"] if true["blank"] else None,
            "blank_precision": correct["blank"]/guessed["blank"] if guessed["blank"] else None,
            "unknown_rate": guessed["unknown"]/total,
            "review_rate": sum(row["requires_review"] for row in predictions)/total,
            "automatic_acceptance_coverage": sum(row["grading_eligible"] for row in predictions)/total}


def evaluate_predictions(predictions, policy):
    return [resolve_answer(row["options"], width=row["width"], height=row["height"], policy=policy)
            for row in predictions]


def choose_policy(predictions, references):
    trials = []
    for decision, blank, margin in product(*GRID):
        candidate = ResolverPolicy(decision, blank, margin)
        outcomes = [row["resolved_prediction"] for row in evaluate_predictions(predictions, candidate)]
        stats = score(outcomes, references)
        trials.append({"policy": asdict(candidate), "exact_correct": stats["exact_correct"],
                       "blank_precision": stats["blank_precision"], "blank_recall": stats["blank_recall"],
                       "unknown_rate": stats["unknown_rate"]})
    eligible = [row for row in trials if (row["blank_precision"] or 0) >= BLANK_PRECISION_FLOOR]
    if not eligible:
        raise ValueError("No validation policy satisfied the declared blank precision floor")
    best = max(eligible, key=lambda row: (row["exact_correct"], row["blank_precision"], row["blank_recall"],
                                         row["policy"]["blank_confidence"], row["policy"]["minimum_margin"],
                                         row["policy"]["decision_confidence"]))
    return ResolverPolicy(**best["policy"]), trials, len(eligible)


def inspect_split(predictions, labels, policy, archived):
    stored = {(row["page_id"], row["question_id"]): row for row in archived["answers"]}
    keys = [(row["page_id"], row["question_id"]) for row in predictions]
    if len(set(keys)) != len(keys) or set(keys) != set(stored) or set(keys) != set(labels):
        raise ValueError("Inferred, reference and archived question sets differ")
    references = [expected(labels[key]) for key in keys]
    summaries = [top_options(row["options"]) for row in predictions]
    baseline = [legacy(top) for top in summaries]
    results = evaluate_predictions(predictions, policy)
    upgraded = [row["resolved_prediction"] for row in results]
    matrix = np.zeros((len(STATES), len(STATES)), dtype=np.int64)
    transitions, causes, residuals = Counter(), Counter(), Counter()
    replay = Counter()
    max_confidence_delta = 0.
    for key, refs, top, before, result in zip(keys, references, summaries, baseline, results, strict=True):
        reference, original = labels[key], stored[key]
        if refs != (original["expected_state"], sorted(original["expected_options"])):
            raise ValueError("Archived ground truth differs from sealed release")
        replay["legacy_answer_differences"] += (before["status"], before["selected_options"]) != (
            original["status"], original["selected_options"])
        wrong_options = 0
        for label, option in top.items():
            target = option_state(reference, label)
            matrix[STATES.index(target), STATES.index(option["state"])] += 1
            wrong_options += target != option["state"]
            replay["top1_class_differences"] += option["state"] != original["options"][label]["state"]
            max_confidence_delta = max(max_confidence_delta, abs(option["confidence"]-original["options"][label]["confidence"]))
        if not exact(before, refs):
            if refs[0] == "blank" and before["status"] == "unknown":
                causes["blank_to_unknown"] += 1
                canceled_gt = bool(reference.get("canceled_options"))
                causes["blank_to_unknown_with_canceled_gt" if canceled_gt else "blank_to_unknown_without_canceled_gt"] += 1
            if wrong_options:
                causes["wrong_option_argmax_present"] += 1
            else:
                causes["all_options_correct_legacy_answer_wrong"] += 1
            if any(o["state"] in {"selected", "ambiguous"} and o["confidence"] < .55 for o in top.values()):
                causes["selected_or_ambiguous_argmax_below_legacy_threshold"] += 1
        after = result["resolved_prediction"]
        if not exact(after, refs):
            residuals[result["audit"]["decision_reason"]] += 1
        before_key, after_key = "hit" if exact(before, refs) else "miss", "hit" if exact(after, refs) else "miss"
        transitions[f"{before_key}_to_{after_key}"] += 1
    traces = [{"page_id": key[0], "question_id": key[1], "legacy_prediction": before, **result}
              for key, before, result in zip(keys, baseline, results, strict=True)]
    opts = metrics(matrix)
    opts["accuracy"] = opts["correct"]/opts["count"]
    return {"classification": opts, "baseline": score(baseline, references), "v2": score(upgraded, references),
            "paired_transitions": dict(transitions), "legacy_error_indicators": dict(causes),
            "v2_residuals_by_rule": dict(residuals),
            "archive_replay": {**replay, "archived_answer_correct": archived["answer_correct"],
                               "maximum_absolute_top1_confidence_difference": max_confidence_delta,
                               "confusion_matrix_matches": opts["confusion_true_pred"] == archived["confusion_true_pred"]}}, traces


def run(args):
    torch.set_num_threads(3)
    device = torch.device(args.device)
    manifest = load(args.manifest)
    gate = validate_v2(manifest, args.manifest.parent)
    if gate["status"] != "passed":
        raise ValueError(f"Sealed dataset failed validation: {gate['errors'][:5]}")
    args.output.mkdir(parents=True, exist_ok=False)
    model, resolution = open_classifier(args.checkpoint, device)
    print("Loaded MobileNetV3-Small", device, "strict state_dict", flush=True)
    summary = {"schema": "inkgrade.c-v2-benchmark.1", "dataset_scope": "synthetic_sealed_pen_mark_release",
               "geometry": "provided_option_boxes_not_OCR_end_to_end", "independent_test": False,
               "checkpoint_sha256": sha256(args.checkpoint), "dataset_manifest_sha256": sha256(args.manifest),
               "architecture": "MobileNetV3-Small", "resolution": resolution,
               "classes": STATES, "device": str(device), "torch": torch.__version__, "torchvision": torchvision.__version__,
               "training_started": False, "splits": {}}
    for split, archive in (("val", args.archive_val), ("test", args.archive_test)):
        predictions, elapsed = predict(model, resolution, manifest, args.manifest.parent, split, device)
        keys = [(row["page_id"], row["question_id"]) for row in predictions]
        labels = label_index(manifest, split)
        if split == "val":
            policy, trials, feasible = choose_policy(predictions, [expected(labels[key]) for key in keys])
            summary["policy_selection"] = {"split": "val", "minimum_blank_precision": BLANK_PRECISION_FLOOR,
                                           "trials": len(trials), "eligible": feasible, "locked_policy": asdict(policy),
                                           "primary_objective": "maximize_answer_exact_count",
                                           "tie_break": ["blank_precision", "blank_recall", "blank_confidence",
                                                         "minimum_margin", "decision_confidence"]}
            save(args.output/"validation-grid.json", trials)
            save(args.output/"locked-policy.json", summary["policy_selection"])
            print("Locked validation policy", asdict(policy), flush=True)
        stats, traces = inspect_split(predictions, labels, policy, load(archive))
        summary["splits"][split] = {**stats, "classifier_with_crop_wall_seconds": elapsed,
                                    "role": "policy_selection" if split == "val" else "regression_previously_examined"}
        save(args.output/f"{split}-predictions.json", traces)
        print(split, stats["classification"]["correct"], stats["baseline"]["exact_correct"],
              "->", stats["v2"]["exact_correct"], stats["archive_replay"], flush=True)
    save(args.output/"C_V2_BENCHMARK.json", summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkpoint", "manifest", "archive_val", "archive_test", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--device", default="cpu")
    run(parser.parse_args())
