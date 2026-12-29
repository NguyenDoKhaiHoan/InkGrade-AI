"""Load an exam definition and verify the reference image used for linkage."""

import hashlib
import json
from pathlib import Path

from .imaging import read_image


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_template(definition_path, *, approved=False):
    from .exam_matching import validate_definition

    path = Path(definition_path).resolve()
    definition = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(definition, dict):
        raise TypeError("Template definition must be a JSON object")
    question_ids = validate_definition(definition)
    if approved and definition.get("collection_status") != "approved":
        raise ValueError("Exam matching export requires an approved template definition")
    reference = definition.get("reference_image")
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Template definition requires reference_image")
    image_path = (path.parent / reference).resolve()
    image, orientation = read_image(image_path)
    height, width = image.shape[:2]
    if orientation != 1 or (width, height) != (definition.get("reference_width"), definition.get("reference_height")):
        raise ValueError("Reference image dimensions or orientation differ from the definition")
    fingerprint = file_hash(image_path)
    if definition.get("reference_sha256") not in (None, fingerprint):
        raise ValueError("Reference image SHA-256 differs from the template definition")
    if approved and definition.get("reference_sha256") != fingerprint:
        raise ValueError("An approved template must pin reference_sha256")
    return definition, image_path, fingerprint, sorted(question_ids)


def template_link(definition_path, submission_id):
    if not isinstance(submission_id, str) or not submission_id.strip():
        raise ValueError("Hãy nhập mã bài làm ẩn danh.")
    definition, image, fingerprint, questions = load_template(definition_path)
    return {
        **{key: definition[key] for key in ("exam_id", "template_version", "page_number")},
        "submission_id": submission_id.strip(), "template_image_path": str(image),
        "template_definition_path": str(Path(definition_path).resolve()),
        "template_fingerprint": fingerprint, "question_ids": questions,
    }
