"""Read existing measurements with their original evaluation scope."""
import json
from pathlib import Path
from xml.etree import ElementTree

from .dataset_isolation import FIXED_CVL_SHA256


def _read(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _metrics(values, fields):
    return {title: values.get(key) for title, key in fields.items()}


def benchmarks(artifacts, dataset, demo):
    artifacts, dataset, demo = map(Path, (artifacts, dataset, demo))
    detection_file = artifacts / "cv-detector-combined-20261226/benchmark.json"
    iam_file = artifacts / "kaggle-inktrain-v387811218/iam-yolo-test-n_a5afb0/yolo-metrics.json"
    trocr_file = artifacts / "cv-trocr-comparison-20261226.json"
    routing_file = artifacts / "printed-routing-stages-20261226.json"
    detector, iam, trocr, routing = map(_read, (detection_file, iam_file, trocr_file, routing_file))
    detection = {"Precision": "precision", "Recall": "recall", "F1": "f1"}
    detectors = [{"Model": name, **_metrics(row, detection),
                  "IoU": row.get("mean_matched_iou"), "ms / ảnh": row.get("ms_per_image"),
                  "Thiết bị": row.get("device")} for name, row in detector.get("methods", {}).items()]
    yolo = _metrics(iam, {**detection, "mAP50": "map50", "mAP50–95": "map50_95",
                           "ms / ảnh": "inference_ms_per_image"}) if iam else {}
    recognizers = []
    if trocr.get("manifest_sha256") == FIXED_CVL_SHA256:
        for key, name in (("small_pretrained_archived", "Small pretrained"), ("base_pretrained", "Base pretrained"),
                          ("base_iam_finetuned", "Base fine-tuned IAM")):
            if row := trocr.get(key):
                recognizers.append({"TrOCR": name, **_metrics(row, {"CER": "cer", "WER": "wer",
                    "ms / crop": "ms_per_crop"}), "Exact Match": row.get("exact_match", row.get("exact_match_accuracy")),
                    "Thiết bị": row.get("device", trocr.get("protocol", {}).get("device"))})
    routes = []
    for key, label in (("baseline", "MVP trước"), ("template_aware", "Template-aware")):
        if row := routing.get(key):
            routes.append({"Pipeline": label, **_metrics(row, {"Dòng GT": "ground_truth_lines",
                "Định tuyến Paddle": "routed_to_paddle", "Khớp nguyên văn": "exact_matches",
                "CER": "recognition_cer_on_routed_text", "WER": "recognition_wer_on_routed_text"})})
    auxiliary = next(iter(sorted((dataset / "reports").glob("auxiliary-evaluation*.json"), reverse=True)), None)
    aux = _read(auxiliary) if auxiliary else {}
    test_file = demo / "reports/pytest.xml"
    software = []
    if test_file.is_file():
        try:
            suites = ElementTree.parse(test_file).getroot().iter("testsuite")
            software = [{key: entry.attrib.get(key, "0") for key in ("tests", "failures", "errors", "skipped", "time")}
                        for entry in suites]
        except ElementTree.ParseError:
            pass
    confusion = next(iter(sorted(iam_file.parent.glob("**/confusion_matrix.png"))), None)
    evidence = next(iter(sorted((dataset / "previews").glob("auxiliary-evaluation*-errors.jpg"), reverse=True)), None)
    return {"detectors": detectors, "detector_images": detector.get("images"),
            "detector_splits": detector.get("by_split", {}), "yolo": yolo, "recognizers": recognizers,
            "routing": routes, "auxiliary": aux, "confusion": confusion, "failures": evidence,
            "software": software, "sources": [path.name for path in
            (detection_file, iam_file, trocr_file, routing_file, test_file) if path.is_file()]}
