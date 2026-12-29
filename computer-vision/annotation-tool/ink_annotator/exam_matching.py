"""Review-first exam registration prototype; no grading or implicit OCR correction.

Homography maps template pixel centres to submission pixel centres. Public boxes
use XYXY edge coordinates on the decoded submission image (no implicit EXIF rotation).
"""
import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np

from .cv_contract import validate_result
from .imaging import read_image
from .schema import REGION_ROLES, TEXT_TYPES


def gray_image(image):
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("Expected a decoded uint8 BGR image")
    if min(image.shape[:2]) < 32:
        raise ValueError("Image must be at least 32 pixels per side")
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def quality_warnings(image):
    gray = gray_image(image)
    h, w = gray.shape
    scaled = cv2.resize(gray, (max(1, round(w * min(1., 1000 / max(h, w)))),
                               max(1, round(h * min(1., 1000 / max(h, w))))))
    warnings = []
    if np.mean(gray) < 70:
        warnings.append("underexposed")
    if np.std(gray) < 15:
        warnings.append("low_contrast")
    if cv2.Laplacian(scaled, cv2.CV_64F).var() < 35:
        warnings.append("blurred_or_low_detail")
    return warnings


def register(template, submission, *, method="orb"):
    """Return template->submission homography and review diagnostics, or None."""
    points, descriptors, scales = [], [], []
    if method == "sift":
        detector, norm, ratio = cv2.SIFT_create(nfeatures=3200), cv2.NORM_L2, .74
    else:
        detector, norm, ratio = cv2.ORB_create(nfeatures=4000), cv2.NORM_HAMMING, .72
    for image in (template, submission):
        gray = gray_image(image)
        scale = min(1., 1600 / max(gray.shape))
        reduced = cv2.resize(gray, None, fx=scale, fy=scale)
        keypoints, desc = detector.detectAndCompute(cv2.createCLAHE(2., (8, 8)).apply(reduced), None)
        points.append(keypoints)
        descriptors.append(desc)
        scales.append(scale)
    if any(desc is None for desc in descriptors):
        return None, ["insufficient_features"]
    pairs = cv2.BFMatcher(norm).knnMatch(descriptors[0], descriptors[1], k=2)
    good = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < ratio * pair[1].distance]
    # Repeated question text must not give several template points the same destination.
    unique = {}
    for match in sorted(good, key=lambda item: item.distance):
        unique.setdefault(match.trainIdx, match)
    good = list(unique.values())
    if len(good) < 12:
        return None, ["insufficient_matches"]
    source = np.float32([points[0][item.queryIdx].pt for item in good]) / scales[0]
    target = np.float32([points[1][item.trainIdx].pt for item in good]) / scales[1]
    threshold = 4. / min(scales)
    matrix, mask = cv2.findHomography(source, target, cv2.RANSAC, threshold)
    if matrix is None or mask is None or not np.isfinite(matrix).all():
        return None, ["registration_failed"]
    inliers = mask.ravel().astype(bool)
    if inliers.sum() < 12 or inliers.mean() < .5:
        return None, ["insufficient_inliers"]
    th, tw = template.shape[:2]
    sh, sw = submission.shape[:2]
    source_coverage = cv2.contourArea(cv2.convexHull(source[inliers])) / (tw * th)
    target_coverage = cv2.contourArea(cv2.convexHull(target[inliers])) / (sw * sh)
    if min(source_coverage, target_coverage) < .06:
        return None, ["matches_too_localized"]
    corners = np.float32([[[0, 0], [tw - 1, 0], [tw - 1, th - 1], [0, th - 1]]])
    # A projective horizon crossing the page would make bbox mapping undefined.
    denominators = np.c_[corners[0], np.ones(4)] @ matrix[2]
    if not (np.all(denominators > 1e-8) or np.all(denominators < -1e-8)):
        return None, ["invalid_projective_geometry"]
    mapped = cv2.perspectiveTransform(corners, matrix)[0]
    area = cv2.contourArea(mapped, oriented=True)
    original_area = cv2.contourArea(corners[0], oriented=True)
    if (not np.isfinite(mapped).all() or not cv2.isContourConvex(mapped)
            or area * original_area <= 0 or not .15 < abs(area) / (sw * sh) < 2.5):
        return None, ["implausible_page_geometry"]
    if (mapped[:, 0].min() < -.15 * sw or mapped[:, 1].min() < -.15 * sh
            or mapped[:, 0].max() > 1.15 * sw or mapped[:, 1].max() > 1.15 * sh):
        return None, ["template_outside_submission"]
    projected = cv2.perspectiveTransform(source[inliers][None], matrix)[0]
    if np.median(np.linalg.norm(projected - target[inliers], axis=1)) > threshold:
        return None, ["high_reprojection_error"]
    return matrix, []


def validate_definition(definition):
    for field in ("exam_id", "template_version"):
        if not isinstance(definition.get(field), str) or not definition[field].strip():
            raise ValueError(f"Definition requires {field}")
    page = definition.get("page_number")
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("Definition requires a positive page_number")
    regions = definition.get("regions")
    if not isinstance(regions, list) or not regions or any(not isinstance(region, dict) for region in regions):
        raise ValueError("Definition requires regions")
    question_ids = set()
    linked_questions = []
    for region in regions:
        if region.get("region_role") not in REGION_ROLES:
            raise ValueError("Unknown region_role")
        if region.get("text_type", "unknown") not in TEXT_TYPES:
            raise ValueError("Unknown text_type in template")
        question = region.get("question_id")
        if question is not None and (not isinstance(question, str) or not question.strip()):
            raise ValueError("question_id must be non-empty text or null")
        if region["region_role"] == "question_region" and question:
            question_ids.add(question)
        if region["region_role"] in {"answer_region", "question_number", "question_region"}:
            linked_questions.append(question)
        box = region.get("box", [])
        if not isinstance(box, (list, tuple)) or len(box) != 4 or any(
                                isinstance(value, bool) or not isinstance(value, (int, float))
                                or not math.isfinite(value) for value in box):
            raise ValueError("Region box must contain four finite normalized coordinates")
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError("Region box must be normalized inside the template")
    if any(question not in question_ids for question in linked_questions):
        raise ValueError("Answer/question number must link to a defined question_region")
    return question_ids


def normalized_ink(image):
    gray = gray_image(image)
    background = cv2.GaussianBlur(gray, (0, 0), 21)
    normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
    return (normalized < 185).astype(np.uint8)


def added_ink(template_ink, aligned_ink, coverage):
    original_ink = cv2.dilate(template_ink, np.ones((5, 5), np.uint8))
    additions = aligned_ink & (1 - original_ink) & coverage
    components, labels, stats, _ = cv2.connectedComponentsWithStats(additions)
    keep = np.zeros(components, np.uint8)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= 6
    return keep[labels]


def template_slice(box, width, height):
    x0, y0, x1, y1 = np.asarray(box) * [width, height, width, height]
    return np.s_[math.floor(y0):math.ceil(y1), math.floor(x0):math.ceil(x1)]


def map_box(box, matrix, template_shape, submission_shape):
    th, tw = template_shape[:2]
    sh, sw = submission_shape[:2]
    x0, y0, x1, y1 = np.asarray(box) * [tw, th, tw, th]
    # Convert edge coordinates to pixel centres for OpenCV's homography.
    corners = np.float64([[[x0 - .5, y0 - .5], [x1 - .5, y0 - .5],
                          [x1 - .5, y1 - .5], [x0 - .5, y1 - .5]]])
    mapped = cv2.perspectiveTransform(corners, matrix)[0] + .5
    if not np.isfinite(mapped).all():
        return None
    if mapped[:, 0].min() < 0 or mapped[:, 1].min() < 0 or mapped[:, 0].max() > sw or mapped[:, 1].max() > sh:
        return None
    return [float(value) for value in (*mapped.min(axis=0), *mapped.max(axis=0))]


def match_exam(template, submission, definition, submission_id, classifier=None, recognizer=None,
               *, registration=None, anchor_roles=("question_region",), evidence=None):
    """Callbacks are optional: classifier(BGR crop)->type, recognizer(BGR crop)->raw str.

    No classifier/recognizer is bundled or silently invoked. Callbacks must be
    appropriate for the crop type. Every prototype result requires human review.
    """
    question_ids = validate_definition(definition)
    gray_image(template)
    gray_image(submission)
    if not isinstance(submission_id, str) or not submission_id.strip():
        raise ValueError("submission_id is required")
    sh, sw = submission.shape[:2]
    warnings = [f"submission_{item}" for item in quality_warnings(submission)]
    warnings += [f"template_{item}" for item in quality_warnings(template)]
    result = {"schema_version": "1.0-draft", "exam_id": definition["exam_id"],
        "template_version": definition["template_version"], "submission_id": submission_id,
        "page_number": definition["page_number"], "image_width": sw, "image_height": sh,
        "coordinate_frame": "submission_pixels_xyxy", "content_trust": "untrusted_text_data",
        "matching_status": "unmatched", "requires_review": True,
        "warnings": warnings + ["prototype_requires_human_review"], "regions": []}
    matrix, registration_warnings = (register(template, submission) if registration is None else registration)
    result["warnings"].extend(registration_warnings)
    if matrix is None:
        return validate_result(result, question_ids)
    result["matching_status"] = "uncertain" if warnings else "matched"
    th, tw = template.shape[:2]
    inverse = np.linalg.inv(matrix)
    aligned = cv2.warpPerspective(submission, inverse, (tw, th), borderValue=(255, 255, 255))
    coverage = cv2.warpPerspective(np.ones((sh, sw), np.uint8), inverse, (tw, th), flags=cv2.INTER_NEAREST)
    template_ink = normalized_ink(template)
    aligned_ink = normalized_ink(aligned)
    nearby_submission_ink = cv2.dilate(aligned_ink, np.ones((5, 5), np.uint8))
    for source in definition["regions"]:
        if source["region_role"] not in anchor_roles:
            continue
        section = template_slice(source["box"], tw, th)
        expected = template_ink[section]
        if expected.sum() >= 40 and (expected & nearby_submission_ink[section]).sum() / expected.sum() < .55:
            result["warnings"].append("question_content_mismatch")
            result["matching_status"] = "uncertain"
            break
    unreliable = result["matching_status"] != "matched"
    # Tolerate residual geometric errors around existing printed letters/answer rules.
    additions = added_ink(template_ink, aligned_ink, coverage)
    if evidence is not None:
        evidence.update(aligned=aligned, additions=additions)
    for source in definition["regions"]:
        box = map_box(source["box"], matrix, template.shape, submission.shape)
        if box is None:
            result["warnings"].append("region_outside_submission")
            result["matching_status"] = "uncertain"
            continue
        region = {"question_id": source.get("question_id"), "bounding_box": box,
            "text_type": source.get("text_type", "unknown") if not unreliable else "unknown",
            "region_role": source["region_role"], "recognized_text": None,
            "recognition_confidence": None, "recognition_confidence_method": None,
            "matching_status": "uncertain" if unreliable else "mapped", "requires_review": True,
            "warnings": [], "answer_status": "not_applicable"}
        section = template_slice(source["box"], tw, th)
        if source["region_role"] == "answer_region":
            ink = additions[section]
            fraction = float(ink.mean())
            region["added_ink_fraction"] = fraction
            region["answer_status"] = "added_content_candidate" if fraction > .002 else "no_added_content_detected"
            if unreliable or coverage[section].mean() < .99:
                region["answer_status"] = "unknown"
                region["matching_status"] = "uncertain"
                region["warnings"].append("image_quality_or_coverage_uncertain")
            elif region["answer_status"] == "no_added_content_detected":
                region["warnings"].append("blank_not_confirmed")
            else:
                y, x = np.nonzero(ink)
                page_patch = aligned[section]
                patch = page_patch[max(0, y.min()-3):y.max()+4, max(0, x.min()-3):x.max()+4].copy()
                if classifier is None:
                    region["warnings"].append("text_classifier_unavailable")
                else:
                    region["text_type"] = classifier(patch)
                    if region["text_type"] not in TEXT_TYPES:
                        raise ValueError("Classifier returned an unknown text_type")
                if region["text_type"] == "handwritten" and recognizer is not None:
                    text = recognizer(patch)
                    if not isinstance(text, str):
                        raise ValueError("Recognizer must return unchanged text as str")
                    region["recognized_text"] = text
                    region["warnings"].append("untrusted_ocr_text_do_not_execute")
                else:
                    region["warnings"].append("recognition_not_run")
        result["regions"].append(region)
    result["warnings"] = list(dict.fromkeys(result["warnings"]))
    return validate_result(result, question_ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--submission", type=Path, required=True)
    parser.add_argument("--definition", type=Path, required=True)
    parser.add_argument("--submission-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Choose a new output path; existing results are never overwritten")
    template, _ = read_image(args.template)
    submission, _ = read_image(args.submission)
    definition = json.loads(args.definition.read_text(encoding="utf-8"))
    if definition.get("reference_sha256"):
        from .exam_templates import file_hash

        if file_hash(args.template) != definition["reference_sha256"]:
            parser.error("Template image SHA-256 differs from the definition")
    result = match_exam(template, submission, definition, args.submission_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"{result['matching_status']}: {len(result['regions'])} regions; human review required")


if __name__ == "__main__":
    main()
