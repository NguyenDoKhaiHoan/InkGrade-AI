"""Reviewable answer blocks ordered by visual position, not question value."""
import re
from collections import Counter
from statistics import median

from .ocr_pipeline import EXCLUDED_LINE_WARNINGS
from .question_numbers import decide_number

NUMBER = re.compile(
    r"^\s*(?:(?P<label>question|q)\s*)?(?P<number>[0-9]{1,3})(?P<mark>\s*[.)])?(?=\s|$)",
    re.IGNORECASE,
)


def question_prefix(text):
    """Keep the observed digits. A label or punctuation separates an anchor from prose."""
    if match := NUMBER.match(text or ""):
        if (match["label"] or match["mark"]) and int(match["number"]) > 0:
            return match["number"], bool(match["label"])
    return None


def isolated_prefix(text):
    marker = question_prefix(text)
    if marker:
        return marker
    if re.fullmatch(r"\s*[0-9]{1,3}\s*", text or "") and int(text) > 0:
        return text.strip(), False
    return None


def _eligible(line):
    return (line["text_type"] not in {"printed_text", "mixed_text"}
            and line.get("region_role") not in {"student_information", "crossed_out_text"}
            and EXCLUDED_LINE_WARNINGS.isdisjoint(line.get("warnings", [])))


def _continuation(line, latest, anchor, line_height, width):
    x0, y0, x1, y1 = line["bounding_box"]
    lx, ly, rx, ry = latest["bounding_box"]
    sx, _, ex, _ = anchor["bounding_box"]
    same_column = x1 > sx - .04 * width and x0 < max(ex, rx) + 2 * line_height
    gap = (y0 + y1 - ly - ry) / 2
    indent = x0 - sx
    return (same_column and -.4 * line_height <= gap <= 3.1 * line_height
            and -max(.03 * width, 1.2 * line_height) <= indent <= .42 * width)


def group_answers(lines, width, *, overrides=None, prefixes=None, number_observations=None, catalog=None):
    overrides, prefixes = overrides or {}, prefixes or {}
    lines = [line for line in lines if _eligible(line)]
    if not lines or width <= 0:
        return [], []
    line_height = median(line["bounding_box"][3]-line["bounding_box"][1] for line in lines)
    # The leftmost few text lines estimate the answer margin without bias from indented paragraphs.
    starts = sorted(line["bounding_box"][0] for line in lines)
    margin = median(starts[:max(1, (len(starts)+3)//4)])
    margin_width = max(width * .030, 1.3 * line_height)
    groups, ambiguous, active = [], [], None
    for line in lines:
        line_id = line["line_id"]
        bbox = line["bounding_box"]
        marker = question_prefix(line.get("recognized_text"))
        is_margin = abs(bbox[0] - margin) <= margin_width
        disagree = False
        unresolved_prefix = False
        source = "line_ocr"
        if line_id in overrides:
            entered = overrides[line_id]
            if entered is not None and (not re.fullmatch(r"[0-9]{1,3}", entered) or int(entered) < 1):
                raise ValueError("Số câu phải là số nguyên dương tối đa ba chữ số.")
            marker = (entered, True) if entered else None
            source = "operator"
        elif number_observations is not None and (is_margin or marker and marker[1] and bbox[0] <= margin+width*.15):
            observation = number_observations.get(line_id, {})
            decision = decide_number(marker, observation, catalog)
            if decision["candidate"] is None and decision["reason"] != "no_number_evidence":
                if is_margin:
                    ambiguous.append(line_id)
                    active = {"anchor": line, "number": None, "source": "unresolved", "lines": [line],
                              "disagree": True, "number_reason": decision["reason"]}
                    groups.append(active)
                else:
                    active = None
                continue
            if decision["candidate"] is not None:
                marker = (decision["candidate"], marker[1] if marker else False)
                source = decision["source"]
        elif is_margin and line_id in prefixes:
            prefix = isolated_prefix(prefixes[line_id])
            if prefix and not marker:
                if prefix[1] or int(prefix[0]) >= 10:
                    marker, source = prefix, "prefix_ocr"
                elif line["text_type"] == "handwritten_text":
                    # A bare digit seen only in a short crop can be a fragment or bullet.
                    unresolved_prefix = True
            elif prefix and marker and int(prefix[0]) != int(marker[0]):
                disagree = True
            elif not marker and line["text_type"] == "handwritten_text":
                unresolved_prefix = bool(re.fullmatch(r"\s*[0-9]\s+[0-9]\s*\.?\s*", prefixes[line_id] or ""))
        can_anchor = marker and (is_margin or source == "operator" or
                                 marker[1] and bbox[0] <= margin + width * .15)
        if can_anchor:
            active = {"anchor": line, "number": marker[0], "source": source, "lines": [line],
                      "disagree": disagree}
            groups.append(active)
        elif unresolved_prefix:
            ambiguous.append(line_id)
            active = None
        elif marker and line["recognized_text"] and not is_margin:
            # Numbered, indented sub-lists are possible continuations. Record the ambiguity.
            ambiguous.append(line_id)
            if active and _continuation(line, active["lines"][-1], active["anchor"], line_height, width):
                active["lines"].append(line)
        elif active and _continuation(line, active["lines"][-1], active["anchor"], line_height, width):
            active["lines"].append(line)
        elif active and abs((bbox[1] + bbox[3]) - sum(
                active["lines"][-1]["bounding_box"][index] for index in (1, 3))) > 1.3 * line_height:
            # An unrelated fragment in the same reading band must not end the answer below it.
            active = None
    counts = Counter(int(group["number"]) for group in groups if group["number"] is not None)
    result = []
    for group in groups:
        members = group["lines"]
        anchor_id = group["anchor"]["line_id"]
        texts = [line["recognized_text"] for line in members if line["recognized_text"]]
        types = {line["text_type"] for line in members}
        engines = {line.get("ocr_engine") for line in members if line.get("ocr_engine")}
        observed_number = group["number"]
        repeated = observed_number is not None and counts[int(observed_number)] > 1
        canonical = (catalog or {}).get(str(int(observed_number))) if observed_number and not repeated else None
        warnings = ["draft_requires_review"]
        if canonical is None:
            warnings.insert(0, "question_not_linked_to_original_exam")
        if repeated:
            warnings.append("repeated_detected_question_number")
        if any(line["line_id"] in ambiguous for line in members):
            warnings.append("ambiguous_numbered_continuation")
        if len(texts) < len(members):
            warnings.append("answer_contains_missing_transcript")
        if group["source"] == "operator":
            warnings.append("number_edited_in_demo")
        if group["disagree"]:
            warnings.append(group.get("number_reason", "question_number_ocr_disagrees"))
        result.append({
            "anchor_line_id": anchor_id, "detected_question_number": observed_number, "number_source": group["source"],
            "question_id": canonical["question_id"] if canonical else None,
            "question_text": canonical.get("question_text") if canonical else None,
            "recognized_answer": "\n".join(texts) if texts else None,
            "answer_lines": [{"line_id": line["line_id"], "text": line["recognized_text"]} for line in members],
            "bounding_boxes": [line["bounding_box"] for line in members],
            "text_type": next(iter(types)) if len(types) == 1 else "unknown",
            "ocr_engine": next(iter(engines)) if len(engines) == 1 else None,
            "matching_status": "not_requested", "requires_review": True, "warnings": warnings,
            **({"question_binding": "original_question_catalog"} if canonical else {}),
        })
    return result, ambiguous
