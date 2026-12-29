import math
import shutil
import tempfile
from pathlib import Path

from .detectors import METHODS, build_detector
from .imaging import fingerprints, preprocess, read_image, transform_box, write_image
from .importers import FORMATS, read_source
from .quality import assign_splits
from .recognition import TrOCR
from .schema import (
    DEFAULT_CLASSES,
    SPLITS,
    class_map,
    inside,
    issue,
    probability,
    read_yaml,
    valid_geometry,
)
from .store import Project


def resolve_config(config, base):
    result = dict(config)

    def resolve_paths(mapping, keys):
        return {key: str((base / value).resolve()) if key in keys and value else value
                for key, value in mapping.items()}

    if result.get("classes_file"):
        result["classes"] = read_yaml(base / result["classes_file"])["classes"]
    datasets = []
    for original in result.get("datasets", []):
        dataset = resolve_paths(original, {"images", "annotations", "source_yaml", "metadata", "forms", "lines"})
        dataset["detector"] = resolve_paths(dataset.get("detector", {}), {"template", "weights", "model_dir"})
        datasets.append(dataset)
    result["datasets"] = datasets
    result["recognition"] = resolve_paths(result.get("recognition", {}), {"model_path"})
    return result


def normalize_boxes(sample, width, height, matrix, cvl_nominal_page_size=False):
    retained = []
    for note in sample.notes:
        if note["code"] != "source_dimensions":
            retained.append(note)
            continue
        dimensions = note["detail"].split(",")
        try:
            matches = all(not value or float(value) == actual for value, actual in zip(dimensions, (width, height)))
        except ValueError:
            matches = False
        if not matches:
            cvl_canvas = (cvl_nominal_page_size and dimensions == ["2480", "3507"]
                          and 2480 <= width <= 2852 and 3507 <= height <= 4033
                          and sample.boxes and all(inside(box.xyxy, width, height) for box in sample.boxes))
            code = "cvl_nominal_page_size" if cvl_canvas else "source_size_mismatch"
            retained.append(issue(code, f"Source {note['detail']} vs. actual {width},{height}"))
    sample.notes = retained
    for box in sample.boxes:
        if box.origin == "yolo-source":
            box.xyxy = tuple(coord*size for coord, size in zip(box.xyxy, (width, height, width, height)))
            box.xyxy = tuple(round(coord, 6) for coord in box.xyxy)
        if box.origin in {"iam-crop", "line-crop"}:
            box.xyxy = (0., 0., float(width), float(height))
        if valid_geometry(box.xyxy):
            if not inside(box.xyxy, width, height):
                sample.notes.append(issue("source_box_outside", str(box.xyxy)))
            transform_box(box, matrix)


def run_pipeline(config, destination: Path, progress=None):
    classes = class_map(config.get("classes", DEFAULT_CLASSES))
    datasets = config.get("datasets", [])
    if not datasets or any(not item.get("name") for item in datasets):
        raise ValueError("Provide at least one named dataset")
    if len({item["name"] for item in datasets}) != len(datasets):
        raise ValueError("Dataset names must be unique")
    ratios = config.get("split", {"train": .8, "valid": .1, "test": .1})
    if set(ratios) != set(SPLITS):
        raise ValueError("Provide train, valid and test split ratios")
    ratios = {key: probability(value) for key, value in ratios.items()}
    if not math.isclose(sum(ratios.values()), 1.) or not ratios["train"]:
        raise ValueError("Split ratios must sum to 1 and train must be positive")
    device = config.get("device", "auto")
    if device not in {"auto", "cpu", "cuda"} and not (device.startswith("cuda:") and device[5:].isdigit()):
        raise ValueError("device must be auto, cpu, cuda or cuda:N")
    threshold = probability(config.get("confidence_threshold", .55))
    overlap = probability(config.get("duplicate_iou", .9))
    if not overlap:
        raise ValueError("duplicate_iou must be greater than zero")
    radius = config.get("near_duplicate_distance", 3)
    if radius is not None and (not isinstance(radius, int) or not 0 <= radius <= 16):
        raise ValueError("near_duplicate_distance must be null or an integer in [0, 16]")

    destination = destination.resolve()
    if destination.exists():
        raise ValueError(f"Choose a new project path: {destination}")
    bundles = []
    problems = []
    for dataset in datasets:
        if dataset["format"] not in FORMATS or dataset.get("method", "source") not in METHODS:
            raise ValueError(f"Unsupported import format or detector in {dataset['name']}")
        images = Path(dataset["images"]).resolve()
        if destination == images or destination.is_relative_to(images):
            raise ValueError("Project output must be outside the input images directory")
        samples, issues = read_source(dataset, classes)
        bundles.append((dataset, samples))
        problems.extend(dict(problem, detail=f"{dataset['name']}: {problem['detail']}") for problem in issues)

    destination.parent.mkdir(parents=True, exist_ok=True)
    total = sum(len(samples) for _, samples in bundles)
    retained = []
    recognizer = None
    recognition = config.get("recognition", {})
    line_id = next((key for key, value in classes.items() if value == "handwritten_line"), None)
    if recognition.get("enabled") and line_id is None:
        raise ValueError("TrOCR requires the handwritten_line class")
    with tempfile.TemporaryDirectory(prefix=".ink-", dir=destination.parent) as temporary:
        root = Path(temporary) / "project"
        root.mkdir()
        count = 0
        for dataset, samples in bundles:
            detector = None
            method = dataset.get("method", "source")
            options = {**config.get("preprocess", {}), **dataset.get("preprocess", {})}
            for sample in samples:
                count += 1
                if progress:
                    progress(count - 1, total, sample.id)
                source = Path(sample.source_image)
                original_rel = Path("originals") / f"{count:08d}{source.suffix.lower()}"
                copied = root / original_rel
                try:
                    copied.parent.mkdir(exist_ok=True)
                    shutil.copyfile(source, copied)
                    image, exif = read_image(copied)
                except (OSError, ValueError) as error:
                    copied.unlink(missing_ok=True)
                    problems.append(issue("unreadable_image", f"{sample.id}: {error}"))
                    continue
                height, width = image.shape[:2]
                output_rel = Path("images") / f"{count:08d}.png"
                sample.original_path = original_rel.as_posix()
                sample.image_path = output_rel.as_posix()
                final, matrix = preprocess(image, exif, options)
                sample.fingerprint, sample.dhash = fingerprints(final)
                if final is not image:
                    sample.original_fingerprint, _ = fingerprints(image)
                else:
                    sample.original_fingerprint = sample.fingerprint
                sample.height, sample.width = final.shape[:2]
                normalize_boxes(sample, width, height, matrix,
                                dataset["format"] == "cvl" and dataset.get("cvl_nominal_page_size", False))
                if method != "source" and not sample.has_source_labels:
                    if detector is None:
                        detector = build_detector(method, dataset.get("detector", {}), classes, device)
                    sample.boxes = detector(final)
                if recognition.get("enabled"):
                    boxes = [box for box in sample.boxes if box.class_id == line_id
                             and inside(box.xyxy, sample.width, sample.height)]
                    if boxes:
                        if recognizer is None:
                            recognizer = TrOCR(recognition, device)
                        recognizer(final, boxes)
                write_image(root / output_rel, final)
                retained.append(sample)
            if detector and getattr(detector, "engine", None) and detector.engine.used_cpu_fallback:
                problems.append(issue("cpu_fallback", dataset["name"]))
        if recognizer and recognizer.engine.used_cpu_fallback:
            problems.append(issue("cpu_fallback", "TrOCR"))
        if not retained:
            raise ValueError("No images could be read")
        problems.extend(assign_splits(retained, ratios, int(config.get("seed", 42)), radius,
                                      config.get("preserve_source_splits", False)))
        Project.create(root, {"classes": classes, "confidence_threshold": threshold, "duplicate_iou": overlap,
                             "issues": problems, "provenance": {
                                 dataset["name"]: dataset["provenance"] for dataset in datasets
                                 if dataset.get("provenance")
                             }}, retained)
        if destination.exists():
            raise ValueError(f"Another process created the project path: {destination}")
        root.rename(destination)
    if progress:
        progress(total, total, "Đã hoàn tất")
    return Project(destination)
