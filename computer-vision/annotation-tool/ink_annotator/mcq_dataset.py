"""Local intake, pseudo-annotation queue and evaluation for direct MCQ pages."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory

from .benchmark import matching_pairs
from .demo_workflow import DemoPage, stage_document
from .exam_service import ExamService
from .imaging import read_image, write_image
from .mcq_marks import MARK_KIND, POSITIVE_MARKS, STATES
from .multiple_choice import analyze_document, overlay, validate_mcq
from .schema import Box, inside

DIRECT = "direct_mcq"
OMR = "omr_bubble_sheet"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def _safe_child(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("A dataset file must be inside its project.")
    return path


def collect(root, data, name, *, source_kind, source, license_name, permission, split, privacy_reviewed,
            group_id=None, synthetic=False):
    if source_kind not in {DIRECT, OMR} or split not in {"development", "independent"}:
        raise ValueError("Select a source category and split.")
    if not privacy_reviewed or any(not isinstance(value, str) or not value.strip() for value in
                                  (source, license_name, permission)):
        raise ValueError("A provenance, licence, permission record and privacy review are required.")
    if split == "independent" and not group_id:
        raise ValueError("Independent data require a pseudonymous document/writer group.")
    if split == "independent" and synthetic:
        raise ValueError("Scripted samples are development controls.")
    root.mkdir(parents=True, exist_ok=True)
    digest = sha256(data).hexdigest()
    folder = root / (source_kind + "-" + digest[:16])
    if folder.exists():
        raise FileExistsError("Identical material is already in the collection.")
    if any(load(path).get("sha256") == digest for path in root.glob("*/source.json")):
        raise ValueError("Identical material already exists in another source category.")
    if group_id and any(old.get("group_id") == group_id and old["split"] != split
                        for old in (load(path) for path in root.glob("*/source.json"))):
        raise ValueError("The same document/writer group cannot cross splits.")
    with TemporaryDirectory(dir=root) as temporary:
        staging = Path(temporary) / "record"
        inputs = stage_document(data, name, staging / "pages")
        original = staging / f"original{Path(name).suffix.lower()}"
        original.write_bytes(data)
        manifest = {"source_kind": source_kind, "source": source, "licence": license_name,
                    "permission_reference": permission, "privacy_reviewed": True, "split": split,
                    "group_id": group_id, "sha256": digest, "original": original.name, "status": "collected",
                    "synthetic": synthetic,
                    "pages": [item.path.relative_to(staging).as_posix() for item in inputs]}
        save(staging / "source.json", manifest)
        staging.rename(folder)
    return folder


def enqueue(record, prediction):
    validate_mcq(prediction)
    provenance = load(Path(record) / "source.json")
    if provenance["source_kind"] != DIRECT:
        raise ValueError("OMR material stays separate from the direct MCQ queue.")
    staged = {sha256(_safe_child(Path(record), item).read_bytes()).hexdigest() for item in provenance["pages"]}
    if any(page.get("image_sha256") not in staged for page in prediction["pages"]):
        raise ValueError("The annotation does not refer to a staged page of this source.")
    path = Path(record) / "pending-review.json"
    if path.exists():
        raise FileExistsError("This material already has a pending review record.")
    save(path, {"status": "pending_review", "annotation_origin": "prediction",
                "ground_truth": False, "source_sha256": provenance["sha256"], "prediction": prediction})
    return path


def approve(record, labels, *, reviewer):
    """Import separately authored, full-coverage gold for a collected page."""
    provenance = load(record / "source.json")
    if not reviewer.strip() or provenance["source_kind"] != DIRECT or provenance.get("synthetic"):
        raise ValueError("An identified reviewer and direct MCQ source are required.")
    if (labels.get("schema_version") != "inkgrade.mcq.gold.1" or
            labels.get("annotation_origin") != "human_verified" or labels.get("human_verified") is not True or
            labels.get("synthetic") is not False or labels.get("coverage_confirmed") is not True or
            labels.get("source_sha256") != provenance["sha256"]):
        raise ValueError("Only audited, human-verified labels linked to the collected original can become gold.")
    labels = {**labels, "source_kind": DIRECT, "scope": provenance["split"], "reviewer": reviewer,
              "permission_reference": provenance["permission_reference"], "licence": provenance["licence"]}
    pages = _gold_pages(labels)
    if set(pages) != set(range(1, len(provenance["pages"])+1)):
        raise ValueError("Reviewed page coverage differs from the recorded material.")
    for number, page in pages.items():
        staged = _safe_child(record, provenance["pages"][number-1])
        image, _ = read_image(staged)
        if image.shape[:2] != (page["image_height"], page["image_width"]):
            raise ValueError("Reviewed geometry differs from the staged original.")
        page["image_sha256"] = sha256(staged.read_bytes()).hexdigest()
    path = record / "gold.json"
    if path.exists():
        raise FileExistsError("This revision already has approved gold.")
    save(path, labels)
    return path


def _gold_pages(gold):
    pages = {}
    for page in gold["pages"]:
        number = page["page_number"]
        width, height = page["image_width"], page["image_height"]
        if number in pages or min(number, width, height) < 1:
            raise ValueError("Invalid or duplicate gold page.")
        pages[number] = page
        counts = Counter(question["question_number"] for question in page["questions"])
        for question in page["questions"]:
            options = question["options"]
            labels = {option["label"] for option in options}
            answer = question["answer"]
            selected = answer["selected_options"]
            status = answer["status"]
            marks = question["marks"]
            if (counts[question["question_number"]] != 1 or labels != set("ABCD") or len(options) != 4 or
                status not in STATES or any(mark["kind"] not in MARK_KIND for mark in marks) or
                not set(selected) <= labels or
                (status == "answered" and len(selected) != 1) or
                (status == "multiple_selected" and len(set(selected)) < 2) or
                (status not in {"answered", "multiple_selected"} and selected)):
                raise ValueError("Incomplete, invalid or duplicated gold question labels.")
            if any(not inside(item["bbox"], width, height) for item in [question, *options, *marks]):
                raise ValueError("Gold bounding box must lie inside the original image.")
    return pages


def _pairs(expected, observed, threshold, *, key=None):
    if key is None:
        return matching_pairs([Box(0, tuple(item["bbox"])) for item in expected],
                              [Box(0, tuple(item["bbox"])) for item in observed], threshold)
    identifiers = {value: i for i, value in enumerate(dict.fromkeys(key(item) for item in [*expected, *observed]))}
    return matching_pairs([Box(identifiers[key(item)], tuple(item["bbox"])) for item in expected],
                          [Box(identifiers[key(item)], tuple(item["bbox"])) for item in observed], threshold)


def _ratio(value, denominator):
    return value / denominator if denominator else None


def _metric(counter):
    tp, total, detections = [counter[name] for name in ("tp", "truth", "predictions")]
    return {"matched": tp, "ground_truth": total, "predictions": detections,
            "precision": _ratio(tp, detections), "recall": _ratio(tp, total),
            "f1": _ratio(2*tp, total+detections)}


def _count_matches(counter, expected, observed, threshold, *, key=None):
    pairs = _pairs(expected, observed, threshold, key=key)
    counter.update(tp=len(pairs), truth=len(expected), predictions=len(observed))
    return pairs


def _question_marks(questions, kinds):
    return [{**mark, "question_number": question["question_number"]}
            for question in questions for mark in question["marks"] if mark["kind"] in kinds]


def evaluate(prediction, gold, *, scope, threshold=.50):
    validate_mcq(prediction)
    if not 0 < threshold <= 1 or gold.get("scope") != scope or gold.get("source_kind") != DIRECT:
        raise ValueError("Evaluation scope and source category must match the requested protocol.")
    if scope == "controlled_development":
        if gold.get("annotation_origin") != "authored_render_recipe" or gold.get("synthetic") is not True:
            raise ValueError("Controlled evaluation requires the authored render recipe.")
    elif scope == "public_visual_diagnostic":
        if (gold.get("annotation_origin") != "visual_diagnostic" or gold.get("human_verified") is not False
                or gold.get("synthetic") is not False or not gold.get("source_url")):
            raise ValueError("Public visual diagnostics require an attributable, separately recorded visual audit.")
    elif (scope not in {"development", "independent"} or gold.get("annotation_origin") != "human_verified"
          or gold.get("human_verified") is not True or gold.get("synthetic") is not False
          or gold.get("coverage_confirmed") is not True or not gold.get("reviewer")
          or not gold.get("permission_reference") or not gold.get("licence")):
        raise ValueError("Reviewed real labels with licence, complete coverage and reviewer are required.")
    if prediction.get("annotation_origin") != "prediction" or any(
            "original_prediction" in question for page in prediction["pages"] for question in page["questions"]):
        raise ValueError("Benchmark automatic predictions prior to any operator corrections.")
    expected = _gold_pages(gold)
    observed = {page["page_number"]: page for page in prediction["pages"]}
    if expected.keys() != observed.keys():
        raise ValueError("Prediction must cover exactly the gold pages.")
    tally = {key: Counter() for key in ("questions", "options", "selection_marks", "cross_out",
                                      "blank", "multiple_selected")}
    facts = Counter()
    latency = []
    for number, reference in expected.items():
        predicted = observed[number]
        if (reference["image_width"], reference["image_height"]) != (predicted["image_width"], predicted["image_height"]):
            raise ValueError("Predicted and gold page dimensions differ.")
        if scope != "controlled_development" and (
                not reference.get("image_sha256") or reference["image_sha256"] != predicted.get("image_sha256")):
            raise ValueError("Predictions and reviewed gold must reference the same original bytes.")
        actual, inferred = reference["questions"], predicted["questions"]
        pairs = _count_matches(tally["questions"], actual, inferred, threshold)
        by_truth = {left: inferred[right] for _, left, right in pairs}
        _count_matches(tally["options"], [option for question in actual for option in question["options"]],
                       [option for question in inferred for option in question["options"]], threshold)
        _count_matches(tally["cross_out"], _question_marks(actual, {"cross_out"}),
                       _question_marks(inferred, {"cross_out"}), threshold)
        marks, found = _question_marks(actual, POSITIVE_MARKS), _question_marks(inferred, POSITIVE_MARKS)
        matched = _count_matches(tally["selection_marks"], marks, found, threshold, key=lambda mark: mark["kind"])
        facts.update(mapped=sum(marks[left]["question_number"] == found[right]["question_number"] and
                                marks[left]["option_label"] == found[right]["option_label"] for _, left, right in matched),
                     selected_truth=len(marks), questions=len(actual), output_questions=len(inferred),
                     review=sum(question["answer"]["requires_review"] for question in inferred))
        for state in ("blank", "multiple_selected"):
            tally[state].update(truth=sum(q["answer"]["status"] == state for q in actual),
                                predictions=sum(q["answer"]["status"] == state for q in inferred))
        for index, question in enumerate(actual):
            got = by_truth.get(index)
            truth = question["answer"]
            facts.update(answered=truth["status"] == "answered")
            if got is not None and got["question_number"] == question["question_number"]:
                answer = got["answer"]
                exact = (truth["status"] == answer["status"] and
                         set(truth["selected_options"]) == set(answer["selected_options"]))
                facts.update(exact=exact, correct_selected=exact and truth["status"] == "answered",
                             correct_question_number=1)
                if exact and truth["status"] in {"blank", "multiple_selected"}:
                    tally[truth["status"]].update(tp=1)
        latency.append(predicted["latency_ms"]["total"])
    return {"scope": scope, "pages": len(expected), "iou_threshold": threshold,
            **{key: _metric(value) for key, value in tally.items()},
            "selected_answer_accuracy": _ratio(facts["correct_selected"], facts["answered"]),
            "question_answer_mapping_accuracy": _ratio(facts["mapped"], facts["selected_truth"]),
            "question_number_accuracy": _ratio(facts["correct_question_number"], facts["questions"]),
            "answer_state_and_selection_exact_match": _ratio(facts["exact"], facts["questions"]),
            "requires_review_rate": _ratio(facts["review"], facts["output_questions"]),
            "end_to_end_ms": {"mean": mean(latency), "median": median(latency), "per_page": latency},
            "support": dict(facts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    intake = sub.add_parser("collect")
    intake.add_argument("root", type=Path)
    intake.add_argument("input", type=Path)
    intake.add_argument("--kind", choices=(DIRECT, OMR), required=True)
    intake.add_argument("--source", required=True)
    intake.add_argument("--licence", required=True)
    intake.add_argument("--permission", required=True)
    intake.add_argument("--split", default="development", choices=("development", "independent"))
    intake.add_argument("--group")
    intake.add_argument("--privacy-reviewed", action="store_true")
    intake.add_argument("--synthetic", action="store_true")
    infer = sub.add_parser("infer")
    infer.add_argument("output", type=Path)
    inputs = infer.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--image", type=Path, action="append")
    inputs.add_argument("--pdf", type=Path)
    inputs.add_argument("--record", type=Path)
    infer.add_argument("--reference", type=Path)
    infer.add_argument("--page-start", type=int, default=1)
    infer.add_argument("--device", default="cpu")
    infer.add_argument("--auto", action="store_true")
    infer.add_argument("--closed-contours-only", action="store_true", help="Disable open ring recovery for comparison")
    infer.add_argument("--baseline-layout", action="store_true", help="Disable the additional raster layout pass")
    review = sub.add_parser("approve")
    review.add_argument("record", type=Path)
    review.add_argument("human_labels", type=Path)
    review.add_argument("--reviewer", required=True)
    score = sub.add_parser("evaluate")
    score.add_argument("predictions", type=Path)
    score.add_argument("gold", type=Path)
    score.add_argument("output", type=Path)
    score.add_argument("--scope", required=True, choices=("controlled_development", "public_visual_diagnostic",
                                                          "development", "independent"))
    args = parser.parse_args()
    if args.command == "collect":
        print(collect(args.root, args.input.read_bytes(), args.input.name, source_kind=args.kind,
                      source=args.source, license_name=args.licence, permission=args.permission,
                      privacy_reviewed=args.privacy_reviewed, split=args.split, group_id=args.group,
                      synthetic=args.synthetic))
    elif args.command == "approve":
        print(approve(args.record, load(args.human_labels), reviewer=args.reviewer))
    elif args.command == "evaluate":
        result = evaluate(load(args.predictions), load(args.gold), scope=args.scope)
        save(args.output, result)
        print(json.dumps(result, indent=2))
    else:
        run_inference(args)


def run_inference(args):
    if args.page_start < 1:
        raise ValueError("Page start must be positive.")
    if args.device == "cpu":
        import torch
        torch.set_num_threads(3)
    args.output.mkdir(parents=True, exist_ok=False)
    pdf = args.pdf.read_bytes() if args.pdf else None
    reference = args.reference.read_bytes() if args.reference else None
    if args.record:
        source = load(args.record / "source.json")
        if source["source_kind"] != DIRECT:
            raise ValueError("The direct MCQ recognizer cannot be applied to the OMR queue.")
        original = _safe_child(args.record, source["original"])
        if sha256(original.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError("Collected original no longer matches the source fingerprint.")
        if original.suffix.lower() == ".pdf":
            pdf = original.read_bytes()
        submitted = [DemoPage(_safe_child(args.record, name), i) for i, name in enumerate(source["pages"], 1)]
    elif args.image:
        submitted = [DemoPage(image, i) for i, image in enumerate(args.image, args.page_start)]
    else:
        submitted = stage_document(pdf, args.pdf.name, args.output / "input-pages")
    refs = stage_document(reference, args.reference.name, args.output / "reference-pages") if reference else []
    result = analyze_document(ExamService.from_config(device=args.device), submitted, source_pdf=pdf,
                              references=refs, reference_pdf=reference, auto=args.auto, image_page_number=args.page_start,
                              recover_open=not args.closed_contours_only, recover_layout=not args.baseline_layout)
    if result is None:
        save(args.output / "auto_rejected.json", {"status": "direct_mcq_layout_not_detected"})
        return
    document = result["result"]
    save(args.output / "prediction.json", document)
    for item, page in zip(submitted, document["pages"], strict=True):
        image, _ = read_image(item.path)
        write_image(args.output / f"page-{page['page_number']}-overlay.png", overlay(image, page))
    if args.record:
        enqueue(args.record, document)
    print(f"MCQ pages={len(document['pages'])} questions={document['question_count']}")


if __name__ == "__main__":
    main()
