import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring, parse

from .schema import TASKS, Box, Sample, class_map, issue, probability, read_yaml

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
FORMATS = ("images", "iam-xml", "iam-ascii", "iam-lines", "cvl", "yolo", "coco", "line-crops")
CVL_ENGLISH_PROMPTS = {"1", "2", "4", "7", "8"}


def read_source(dataset, classes):
    root = Path(dataset["images"])
    if not root.is_dir():
        raise ValueError(f"Image directory does not exist: {root}")
    paths = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)
    if not paths:
        raise ValueError(f"No supported images in {root}")
    fmt = dataset["format"]
    default_level = "line" if fmt.startswith("iam") or fmt in {"cvl", "line-crops"} else "unknown"
    default_tasks = {
        "iam-xml": ["text-line", "recognition"], "iam-ascii": ["text-line", "recognition"],
        "iam-lines": ["recognition"], "line-crops": ["recognition"], "cvl": ["text-line", "recognition"],
    }
    tasks = dataset.get("complete_tasks", default_tasks.get(fmt, []))
    level = dataset.get("annotation_level", default_level)
    if not isinstance(tasks, list) or not set(tasks) <= TASKS:
        raise ValueError(f"complete_tasks must use these task names: {', '.join(sorted(TASKS))}")
    if level not in {"line", "word", "region", "exam", "unknown"}:
        raise ValueError(f"Unsupported annotation_level: {level}")
    if (set(tasks) & {"text-line", "recognition"} and level not in {"line", "exam"}
            or set(tasks) & {"exam-layout", "exam-printed-question"} and level != "exam"):
        raise ValueError("Annotation level and declared tasks are inconsistent")
    if fmt in default_tasks and not set(tasks) <= set(default_tasks[fmt]):
        raise ValueError(f"{fmt} cannot supply the requested annotation coverage")
    language = dataset.get("language", "en" if fmt.startswith("iam") else "unknown")
    samples = {
        p.relative_to(root).as_posix(): Sample(
            id=f"{dataset['name']}:{p.relative_to(root).as_posix()}",
            source_image=str(p.absolute()), source_split=image_split(p.relative_to(root)) or image_split(Path(root.name)),
            dataset=dataset["name"], language=language, annotation_level=level, complete_tasks=list(tasks),
        )
        for p in paths
    }
    for key, sample in samples.items():
        page_name = Path(key).stem.split(".rf.", 1)[0]
        sample.source_id = page_name if dataset["format"] == "yolo" else str(Path(key).with_suffix(""))
    issues = []
    annotations = Path(dataset["annotations"]) if dataset.get("annotations") else None
    if annotations is not None and not annotations.exists():
        raise ValueError(f"Annotation path does not exist: {annotations}")
    if fmt in {"iam-xml", "iam-ascii", "cvl", "coco"} and annotations is None:
        raise ValueError(f"annotations is required for {fmt}")
    if fmt.startswith("iam") or fmt == "cvl":
        handwritten = class_id("handwritten_line", classes)
        if fmt == "cvl":
            read_cvl(samples, annotations, handwritten, issues, dataset.get("cvl_word_transcription", False))
        else:
            read_iam(samples, dataset, annotations, handwritten, issues)
    elif fmt == "yolo":
        read_yolo(samples, root, annotations, dataset, classes, issues)
    elif fmt == "coco":
        read_coco(samples, annotations, dataset, classes, issues)

    if fmt == "line-crops" and not dataset.get("metadata"):
        raise ValueError("line-crops requires a CSV with image_path and ground_truth_text")
    if dataset.get("metadata"):
        with open(dataset["metadata"], newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                key = row["image_path"].replace("\\", "/")
                sample = samples.get(key)
                if sample is None:
                    issues.append(issue("metadata_without_image", key))
                    continue
                sample.writer_id = row.get("writer_id") or sample.writer_id
                sample.source_id = row.get("source_id") or sample.source_id
                for field in ("exam_id", "template_version", "submission_id", "template_image_path"):
                    if row.get(field):
                        setattr(sample, field, row[field])
                if row.get("page_number"):
                    sample.page_number = int(row["page_number"])
                if row.get("question_ids"):
                    sample.question_ids = json.loads(row["question_ids"])
                declared = row.get("language")
                if fmt == "cvl" and sample.language in {"en", "de"} and declared and declared != sample.language:
                    sample.notes.append(issue("language_metadata_conflict", f"CVL {sample.language}, CSV {declared}"))
                else:
                    sample.language = declared or sample.language
                if fmt == "line-crops" and row.get("ground_truth_text"):
                    sample.has_source_labels = True
                    sample.boxes = [Box(class_id("handwritten_line", classes), (0., 0., 1., 1.),
                                        "line-crop", ground_truth_text=row["ground_truth_text"])]
                if row.get("split"):
                    sample.source_split = image_split(Path(row["split"]))
                    if sample.source_split is None:
                        raise ValueError(f"Unknown split in metadata: {row['split']}")
    for sample in samples.values():
        if level in {"word", "region"} and any(classes.get(box.class_id) == "handwritten_line" for box in sample.boxes):
            raise ValueError(f"Cannot import {level}-level boxes as handwritten_line: {sample.id}")
        sample.source_id = f"{dataset.get('source_namespace', dataset['name'])}:{sample.source_id}"
        if sample.writer_id is not None:
            sample.writer_id = f"{dataset.get('writer_namespace', dataset['name'])}:{sample.writer_id}"
    return list(samples.values()), issues


def image_split(relative):
    aliases = {"train": "train", "trainset": "train", "val": "valid", "valid": "valid",
               "validation": "valid", "test": "test", "testset": "test"}
    return next((aliases[part.lower()] for part in relative.parts if part.lower() in aliases), None)


def class_id(name, classes):
    for number, value in classes.items():
        if value == name:
            return number
    raise ValueError(f"Unknown class {name!r}. Available classes: {', '.join(classes.values())}")


def remap(source_id, names, mapping, classes):
    name = names.get(source_id)
    target = mapping.get(source_id, mapping.get(str(source_id), mapping.get(name, name)))
    if target is None:
        if source_id in mapping or str(source_id) in mapping or name in mapping:
            return None
        raise ValueError(f"Source ID {source_id} has no name or explicit mapping")
    if isinstance(target, int) and target in classes:
        return target
    if not isinstance(target, int):
        return class_id(target, classes)
    raise ValueError(f"Invalid target class ID: {target}")


def by_stem(samples):
    lookup = defaultdict(list)
    for key, sample in samples.items():
        lookup[Path(key).stem].append(sample)
    return lookup


def xml_files(path):
    return sorted(path.rglob("*.xml")) if path.is_dir() else [path]


def element_name(node):
    return node.tag.rsplit("}", 1)[-1]


def elements(node, name):
    return (child for child in node.iter() if element_name(child) == name)


def bounds(parts):
    return (
        min(p[0] for p in parts), min(p[1] for p in parts),
        max(p[2] for p in parts), max(p[3] for p in parts),
    )


def xywh(x, y, w, h):
    return x, y, x + w, y + h


def xml_xywh(node):
    attributes = node.attrib
    width = "w" if "w" in attributes else "width"
    height = "h" if "h" in attributes else "height"
    return xywh(*(float(attributes[key]) for key in ("x", "y", width, height)))


def ascii_rows(path):
    for row in path.read_text(encoding="utf-8-sig").splitlines():
        if row.strip() and not row.lstrip().startswith("#"):
            yield row


def read_iam(samples, dataset, path, handwritten, issues):
    lookup = by_stem(samples)
    cropped = dataset["format"] == "iam-lines"
    if cropped:
        for stem, entries in lookup.items():
            for sample in entries:
                sample.source_id = stem.rsplit("-", 1)[0]
    writers = {}
    forms = Path(dataset["forms"]) if dataset.get("forms") else None
    if forms is None and path:
        candidate = (path if path.is_dir() else path.parent) / "forms.txt"
        forms = candidate if candidate.is_file() else None
    if forms:
        for row in ascii_rows(forms):
            form, writer, *_ = row.split()
            writers[form] = writer
    seen = set()

    def add(form_id, line_id, box, text, status):
        key = line_id if cropped else form_id
        if key not in lookup:
            if key not in seen:
                issues.append(issue("annotation_without_image", key))
            seen.add(key)
            return
        if line_id in seen:
            return
        seen.add(line_id)
        for sample in lookup[key]:
            sample.source_id = form_id
            sample.has_source_labels = True
            # Unit rectangle is expanded to the image dimensions in the pipeline for IAM crops.
            rect = (0., 0., 1., 1.) if cropped else box
            if rect is None:
                sample.notes.append(issue("missing_line_geometry", line_id))
                continue
            sample.boxes.append(Box(handwritten, rect, "iam-crop" if cropped else "iam",
                                    ground_truth_text=text, review_status=status))

    if path:
        for file in xml_files(path) if path.is_dir() or path.suffix.lower() == ".xml" else []:
            try:
                root = parse(file).getroot()
                form_id = root.get("id", file.stem)
                writer = root.get("writer-id") or root.get("wid")
                if writer:
                    writers[form_id] = writer
                block_name = "hw" if element_name(root) == "frm" else "handwritten-part"
                line_name = "lin" if block_name == "hw" else "line"
                for handwritten_block in elements(root, block_name):
                    for line in elements(handwritten_block, line_name):
                        line_id = line.attrib["id"]
                        parts = [xml_xywh(c) for c in elements(line, "cmp")]
                        attributes = line.attrib
                        line_has_box = (
                            {"x", "y"} <= attributes.keys()
                            and ("w" in attributes or "width" in attributes)
                            and ("h" in attributes or "height" in attributes)
                        )
                        rect = xml_xywh(line) if line_has_box else (
                            bounds(parts) if parts else None
                        )
                        status = "pending" if line.get("segmentation", line.get("seg", "ok")).lower() != "ok" else "approved"
                        add(form_id, line_id, rect, line.get("text", line.get("txt")), status)
            except (ValueError, KeyError, SyntaxError, DefusedXmlException) as error:
                issues.append(issue("invalid_annotation", f"{file}: {error}"))
    ascii_file = Path(dataset["lines"]) if dataset.get("lines") else None
    if ascii_file is None and path:
        candidate = path / "lines.txt" if path.is_dir() else path
        ascii_file = candidate if candidate.is_file() and candidate.suffix == ".txt" else None
    if ascii_file:
        for index, row in enumerate(ascii_rows(ascii_file), 1):
            try:
                line_id, status, _, _, x, y, w, h, text = row.split(maxsplit=8)
                add(line_id.rsplit("-", 1)[0], line_id, xywh(*map(float, (x, y, w, h))),
                    text.replace("|", " "), "approved" if status == "ok" else "pending")
            except ValueError as error:
                issues.append(issue("invalid_annotation", f"{ascii_file}:{index}: {error}"))
    if dataset["format"] == "iam-ascii" and not ascii_file:
        raise ValueError("IAM ASCII requires lines.txt")
    if cropped and not path and not ascii_file:
        raise ValueError("IAM Lines requires local XML or lines.txt")
    for sample in samples.values():
        sample.writer_id = writers.get(sample.source_id)


def cvl_lines(node, inherited_font=None):
    font = node.get("fontType", inherited_font)
    if element_name(node) == "AttrRegion" and node.get("attrType") == "2" and font == "2":
        yield node
    else:
        for child in node:
            yield from cvl_lines(child, font)


def cvl_rect(node):
    coordinate_nodes = [
        point for child in node if element_name(child) == "minAreaRect"
        for point in elements(child, "Point")
    ]
    points = [(float(p.attrib["x"]), float(p.attrib["y"])) for p in coordinate_nodes]
    if points:
        return bounds([(x, y, x, y) for x, y in points])
    return None


def read_cvl(samples, path, handwritten, issues, word_transcription=False):
    lookup = by_stem(samples)
    for file in xml_files(path):
        try:
            xml = file.read_bytes()
            fixed, repaired = re.subn(br'^(<\?xml[^>]+encoding=["\x27])UTF-16(["\x27])',
                                      br"\1UTF-8\2", xml, count=1, flags=re.IGNORECASE)
            encoding = "UTF-8"
            if repaired:
                # The release contains both UTF-8 and Windows-1252 XML with a
                # stale UTF-16 declaration. Decode the text without replacing characters.
                try:
                    fixed.decode("utf-8")
                except UnicodeDecodeError:
                    encoding = "windows-1252"
                    fixed = fixed.decode("cp1252").encode("utf-8")
            page = next(elements(fromstring(fixed), "Page"))
            stem = Path(page.get("imageFilename") or file.stem.removesuffix("_attributes")).stem
            if stem not in lookup:
                issues.append(issue("annotation_without_image", stem))
                continue
            for sample in lookup[stem]:
                sample.writer_id = page.get("writerId") or stem.split("-")[0]
                sample.source_id = stem
                prompt = stem.rsplit("-", 1)[-1]
                if prompt == "6":
                    sample.language = "de"
                elif sample.language == "unknown":
                    sample.language = "en" if prompt in CVL_ENGLISH_PROMPTS else "unknown"
                sample.has_source_labels = True
                if repaired:
                    sample.notes.append(issue("source_xml_encoding_repaired", f"UTF-16 declaration, {encoding} bytes"))
                sample.notes.append(issue("source_dimensions", f"{page.get('imageWidth', '')},{page.get('imageHeight', '')}"))
                for line in cvl_lines(page):
                    word_nodes = [word for word in elements(line, "AttrRegion") if word.get("attrType") == "1"]
                    rect = cvl_rect(line)
                    if rect is None:
                        words = [cvl_rect(word) for word in word_nodes]
                        words = [word for word in words if word is not None]
                        rect = bounds(words) if words else None
                    if rect is not None:
                        text = line.get("text") or None
                        provenance = "source_line" if text else None
                        tokens = [word.get("text") for word in word_nodes]
                        if not text and word_transcription and tokens and all(tokens):
                            text = " ".join(tokens)
                            provenance = "cvl_source_words_joined"
                        sample.boxes.append(Box(handwritten, rect, "cvl", ground_truth_text=text,
                                                ground_truth_origin=provenance))
                    else:
                        sample.notes.append(issue("missing_line_geometry", stem))
        except (ValueError, KeyError, SyntaxError, StopIteration, DefusedXmlException) as error:
            issues.append(issue("invalid_annotation", f"{file}: {error}"))


def yolo_label_locations(relative, root, labels):
    parts = list(relative.parts)
    if "images" in parts:
        index = parts.index("images")
        outside = parts[:index] + parts[index + 1:]
        if labels:
            yield (labels / Path(*outside)).with_suffix(".txt")
            yield (labels / Path(*parts[index + 1:])).with_suffix(".txt")
        parts[index] = "labels"
        yield (root / Path(*parts)).with_suffix(".txt")
    elif labels:
        yield (labels / relative).with_suffix(".txt")
    elif root.name.lower() == "images":
        yield (root.parent / "labels" / relative).with_suffix(".txt")


def read_yolo(samples, root, labels, dataset, classes, issues):
    yaml_path = Path(dataset["source_yaml"]) if dataset.get("source_yaml") else None
    if yaml_path is None:
        yaml_path = next((p for parent in (root, root.parent, root.parent.parent)
                          for p in (parent / "data.yaml", parent / "data.yml") if p.is_file()), None)
    names = class_map(read_yaml(yaml_path)["names"]) if yaml_path else {}
    mapping = dataset.get("remap", {})
    kind = dataset.get("label_kind", "bbox")
    if kind not in {"bbox", "polygon"}:
        raise ValueError("YOLO label_kind must be bbox or polygon")
    used = set()
    for key, sample in samples.items():
        locations = yolo_label_locations(Path(key), root, labels)
        label = next((p for p in locations if p.is_file()), None)
        if label is None:
            continue
        used.add(label.resolve())
        sample.has_source_labels = True
        for index, row in enumerate(ascii_rows(label), 1):
            try:
                fields = row.split()
                source, *coordinates = fields
                if kind == "polygon":
                    rect = polygon_rect(coordinates)
                    confidence = None
                else:
                    if len(coordinates) not in {4, 5}:
                        raise ValueError("Expected detect TXT with five fields or optional sixth confidence")
                    x, y, w, h = map(float, coordinates[:4])
                    rect = xywh(x-w/2, y-h/2, w, h)
                    confidence = probability(coordinates[4]) if len(coordinates) == 5 else None
                target = remap(int(source), names, mapping, classes)
                if target is not None:
                    sample.boxes.append(Box(target, rect, "yolo-source", confidence,
                                            review_status="pending" if confidence is not None else "approved"))
            except ValueError as error:
                code = "invalid_class" if "class" in str(error).lower() or "source id" in str(error).lower() else "invalid_annotation"
                sample.notes.append(issue(code, f"{label}:{index}: {error}"))
    candidates = list(labels.rglob("*.txt")) if labels and labels.is_dir() else [
        p for p in root.rglob("*.txt") if "labels" in p.relative_to(root).parts
    ]
    if not labels and root.name.lower() == "images":
        candidates.extend((root.parent / "labels").rglob("*.txt"))
    for path in set(candidates):
        if path.resolve() not in used and path.name != "classes.txt":
            issues.append(issue("annotation_without_image", str(path)))


def polygon_rect(coordinates):
    if len(coordinates) < 6 or len(coordinates) % 2:
        raise ValueError("A polygon needs at least three XY points")
    points = list(zip(map(float, coordinates[::2]), map(float, coordinates[1::2])))
    return bounds([(x, y, x, y) for x, y in points])


def coco_rect(row, kind):
    if kind == "bbox" and row.get("bbox"):
        return xywh(*map(float, row["bbox"]))
    segmentation = row["segmentation"]
    if isinstance(segmentation, list) and segmentation:
        return bounds([polygon_rect(polygon) for polygon in segmentation])
    if isinstance(segmentation, dict):
        from pycocotools import mask

        encoded = segmentation
        if isinstance(segmentation["counts"], list):
            height, width = segmentation["size"]
            encoded = mask.frPyObjects(segmentation, height, width)
        return xywh(*map(float, mask.toBbox(encoded)))
    raise ValueError("Missing valid COCO bbox or segmentation")


def read_coco(samples, path, dataset, classes, issues):
    kind = dataset.get("label_kind", "bbox")
    if kind not in {"bbox", "polygon"}:
        raise ValueError("COCO label_kind must be bbox or polygon")
    files = sorted(path.rglob("*.json")) if path.is_dir() else [path]
    stems = by_stem(samples)
    for file in files:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        names = {int(category["id"]): category["name"] for category in data["categories"]}
        index = {}
        for image in data["images"]:
            key = image["file_name"].replace("\\", "/")
            source_split = image_split(Path(key).parent) or image_split(file.parent)
            possibilities = stems.get(Path(key).stem, [])
            if source_split:
                matching_split = [s for s in possibilities if s.source_split == source_split]
                possibilities = matching_split or possibilities
            sample = samples.get(key) or (possibilities[0] if len(possibilities) == 1 else None)
            if sample is None:
                issues.append(issue("annotation_without_image", f"{file}: {key}"))
                continue
            index[image["id"]] = sample
            sample.has_source_labels = True
            sample.source_split = sample.source_split or source_split
            if image.get("writer_id") is not None:
                sample.writer_id = str(image["writer_id"])
            if image.get("source_id") is not None:
                sample.source_id = str(image["source_id"])
            for field in ("exam_id", "template_version", "submission_id", "template_image_path",
                          "page_number", "question_ids"):
                if field in image:
                    setattr(sample, field, image[field])
            if "width" in image and "height" in image:
                sample.notes.append(issue("source_dimensions", f"{image['width']},{image['height']}"))
        missing = Counter()
        for row in data["annotations"]:
            sample = index.get(row["image_id"])
            if sample is None:
                missing[row["image_id"]] += 1
                continue
            try:
                target = remap(int(row["category_id"]), names, dataset.get("remap", {}), classes)
            except (ValueError, KeyError) as error:
                sample.notes.append(issue("invalid_class", f"{file} #{row.get('id')}: {error}"))
                continue
            try:
                if target is not None:
                    score = row.get("confidence", row.get("score"))
                    status = "pending" if score is not None else "approved"
                    sample.boxes.append(Box(target, coco_rect(row, kind), "coco",
                                            confidence=probability(score) if score is not None else None,
                                            question_id=str(row["question_id"]) if row.get("question_id") is not None else None,
                                            ground_truth_text=row.get("ground_truth_text"), review_status=status,
                                            text_type=row.get("text_type", "unknown"),
                                            region_role=row.get("region_role", "unknown")))
            except (ValueError, TypeError, KeyError) as error:
                sample.notes.append(issue("invalid_annotation", f"{file} #{row.get('id')}: {error}"))
        for key, count in missing.items():
            issues.append(issue("annotation_without_image", f"{file} image_id={key} ({count} labels)"))
