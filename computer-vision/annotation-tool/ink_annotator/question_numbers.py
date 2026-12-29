"""Number OCR uses left-margin geometry, two OCR engines and explicit abstention."""
import re
from statistics import median

import cv2

from .free_form import number_prefix_crop
from .ocr_pipeline import timed
from .recognition import TrOCR


def exact_number(text):
    match = re.fullmatch(r"\s*(?:(?:question|q)\s*)?([0-9]{1,3})\s*[.)]?\s*", text or "", re.IGNORECASE)
    return str(int(match[1])) if match and int(match[1]) else None


def original_question_catalog(metadata, exam_id, source_sha256):
    if (not source_sha256 or metadata.get("exam_id") != exam_id or
            metadata.get("original_sha256") != source_sha256 or metadata.get("verified") is not True):
        raise ValueError("Question catalog must identify the verified original exam")
    rows = metadata.get("questions")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Original question catalog must contain questions")
    catalog, identifiers = {}, set()
    for row in rows:
        number = row.get("number") if isinstance(row, dict) else None
        key = row.get("question_id") if isinstance(row, dict) else None
        text = row.get("question_text") if isinstance(row, dict) else None
        if (not isinstance(number, str) or not re.fullmatch(r"[0-9]{1,3}", number) or int(number) <= 0 or
                not isinstance(key, str) or not key.strip() or key in identifiers or
                str(int(number)) in catalog or (text is not None and not isinstance(text, str))):
            raise ValueError("Original catalog contains an invalid or duplicate question")
        catalog[str(int(number))] = {"question_id": key, "question_text": text}
        identifiers.add(key)
    return catalog


def decide_number(marker, observation, allowed=None):
    full = str(int(marker[0])) if marker else None
    trocr = exact_number(observation.get("trocr"))
    paddle = exact_number(observation.get("paddle"))
    values = list(dict.fromkeys(value for value in (full, trocr, paddle) if value))
    cues = [observation.get(key) or "" for key in ("trocr", "paddle")]
    fragmented = any(re.fullmatch(r"\s*[0-9](?:\s+[0-9]){1,2}\s*[.)]?\s*", cue) for cue in cues)
    selected, source, reason = None, "unresolved", "no_number_evidence"
    if len(values) > 1:
        reason = "conflicting_number_observations"
    elif full and (allowed is None or full in allowed):
        selected, source = full, "line_ocr"
        reason = "line_and_crop_agree" if trocr or paddle else "explicit_full_line_marker"
    elif trocr and paddle and trocr == paddle and (allowed is None or trocr in allowed):
        selected, source, reason = trocr, "prefix_ocr", "two_crop_engines_agree"
    elif values and allowed is not None and values[0] not in allowed:
        reason = "outside_original_question_catalog"
    elif values or fragmented:
        reason = "unconfirmed_crop_number"
    return {"candidate": selected, "source": source, "reason": reason, "observed_candidates": values,
            "line_candidate": full, "trocr_candidate": trocr, "paddle_candidate": paddle}


def inspect_number_crops(image, lines, recognizer, paddle, latencies, warnings):
    if not lines:
        return {}, {}
    height = median(line.height for line in lines)
    starts = sorted(line.box[0] for line in lines)
    margin = median(starts[:max(1, (len(starts)+3)//4)])
    tolerance = max(.03*image.shape[1], 1.3*height)
    selected = []
    for line in lines:
        if abs(line.box[0]-margin) > tolerance:
            continue
        result = number_prefix_crop(image, line.box, geometry=True)
        if result is not None and result[0].size:
            selected.append((line, *result))
    if len(selected) > 32:
        warnings.append("question_number_crop_limit_reached")
        selected = selected[:32]
    if not selected:
        return {}, {}
    crops, observations = {}, {}
    for line, patch, box in selected:
        h, w = patch.shape[:2]
        pad = max(3, round(.13*h))
        extra = max(0, round((h-w)/2))
        padded = cv2.copyMakeBorder(patch, pad, pad, pad+extra, pad+extra,
                                   cv2.BORDER_CONSTANT, value=(255, 255, 255))
        crops[id(line)] = padded
        answer_bbox = (box[2], *line.box[1:]) if line.box[2]-box[2] > .7*line.height else None
        observations[id(line)] = {"bbox": box, "answer_text_bbox": answer_bbox,
                                  "trocr": None, "trocr_token_score": None, "paddle": None}
    images = list(crops.values())
    for key, engine in (("trocr", recognizer), ("paddle", paddle)):
        if engine is None:
            continue
        with timed(latencies, f"question_number_{key}"):
            try:
                results = (engine.recognize_crops(images, max_new_tokens=12) if isinstance(engine, TrOCR)
                           else engine.recognize_crops(images))
                for row, result in zip(observations.values(), results, strict=True):
                    if key == "trocr":
                        row[key], row["trocr_token_score"] = result
                    else:
                        row[key] = result
            except (ValueError, RuntimeError, OSError, cv2.error):
                warnings.append(f"question_number_{key}_failed")
    return observations, crops
