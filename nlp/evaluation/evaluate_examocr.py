"""Compare local OCR and NLP drafts with labeled ExamOCRBench Task 1 pages."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from nlp.src.text_normalization import normalize_text


def kind_of(unit):
    form = unit.get("response_form")
    return {
        "single_choice": "multiple_choice", "boolean": "true_false", "multi_text_slots": "fill_blank",
        "single_text": "fill_blank", "free_form_text": "written",
    }.get(form)


def student_value(value, kind):
    if not isinstance(value, str):
        return None
    if kind == "true_false":
        text = value.strip().casefold()
        if "\\surd" in text or text in {"✓", "√", "t", "true", "đúng"}:
            return "Đúng"
        if "\\times" in text or text in {"×", "x", "f", "false", "sai"}:
            return "Sai"
    return value.strip()


def references(unit, kind):
    variants = unit.get("reference_answers") or []
    return list(dict.fromkeys(value for raw in [unit.get("reference_answer"), *variants]
                              if (value := student_value(raw, kind))))


def candidate_type(candidate):
    raw = candidate.get("raw_prediction")
    kind = raw.get("kind") if isinstance(raw, dict) else None
    return {"inline_fill": "fill_blank", "ruled_writing_task": "written", "true_false_mark": "true_false"}.get(
        kind, candidate["question_type"])


def candidate_answer(candidate):
    raw = candidate.get("raw_prediction")
    raw = raw if isinstance(raw, dict) else {}
    if raw.get("kind") == "true_false_mark":
        decision = raw.get("value")
        return ("Đúng" if decision else "Sai") if type(decision) is bool else None
    if candidate["question_type"] == "multiple_choice":
        options = candidate["resolved_prediction"]["selected_options"]
        return options[0] if len(options) == 1 else None
    return candidate.get("raw_recognized_answer")


def overlap(first, second):
    def area(box):
        return max(box[2]-box[0], 0)*max(box[3]-box[1], 0)
    intersection = area([max(first[0], second[0]), max(first[1], second[1]),
                         min(first[2], second[2]), min(first[3], second[3])])
    union = area(first)+area(second)-intersection
    return intersection/union if union else 0


def detected_number(candidate):
    raw = candidate.get("raw_prediction")
    token = raw.get("detected_question_number") if isinstance(raw, dict) else None
    token = str(token or candidate.get("question_id") or "")
    return int(token) if token.isdecimal() else None


def match_units(page, units):
    candidates = [candidate for candidate in page.get("questions", []) if candidate_answer(candidate)]
    pairs = []
    for unit in units:
        box = unit.get("bbox")
        if not box or len(box) != 4:
            continue
        kind = kind_of(unit)
        for candidate in candidates:
            actual = candidate_type(candidate)
            if kind in {"multiple_choice", "true_false"} and actual not in {kind, "written"}:
                continue
            if kind not in {"multiple_choice", "true_false"} and actual in {"multiple_choice", "true_false"}:
                continue
            score = max((overlap(box, item["bbox_xyxy"]) for item in candidate["bounding_boxes"]), default=0)
            if score >= .25:
                pairs.append((score, unit["answer_unit_id"], candidate))
    result, used = {}, set()
    for _, unit_id, candidate in sorted(pairs, key=lambda pair: pair[0], reverse=True):
        key = candidate["candidate_id"]
        if unit_id not in result and key not in used:
            result[unit_id] = candidate
            used.add(key)

    # Some ground truth records include printed numbers but no boxes.
    numbers = defaultdict(list)
    for unit in units:
        if match := re.match(r"^\s*(\d+)[.．)]", unit.get("question_text") or ""):
            numbers[int(match[1])].append(unit)
    for number, matching_units in numbers.items():
        if len(matching_units) != 1:
            continue
        unit = matching_units[0]
        options = [candidate for candidate in candidates if detected_number(candidate) == number]
        if (not unit.get("bbox") and unit["answer_unit_id"] not in result and len(options) == 1
                and options[0]["candidate_id"] not in used and candidate_type(options[0]) == kind_of(unit)):
            result[unit["answer_unit_id"]] = options[0]
            used.add(options[0]["candidate_id"])
    return result


def comparable_units(units):
    for unit in units:
        kind = kind_of(unit)
        refs = references(unit, kind)
        gold = unit.get("gold_awarded_score")
        answer = student_value(unit.get("student_answer"), kind)
        if not kind or type(gold) not in {int, float} or not 0 <= gold <= 1 or not refs:
            continue
        if answer is None and unit.get("answer_state") == "blank":
            answer = ""
        if kind == "multiple_choice" and any(not re.fullmatch(r"[A-Da-d1-4][.]?", ref) for ref in refs):
            continue
        if kind == "true_false" and any(ref not in {"Đúng", "Sai"} for ref in refs):
            continue
        if answer is not None:
            yield unit, kind, refs, answer, gold


def grade(api, items, job_id=None):
    if not items:
        return []
    payload = {"items": items, "recognition_job_id": job_id}
    request = Request(api+"/grading/drafts", data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=20) as response:
        return json.load(response)["rows"]


def assess(directory, sample, api):
    name = sample["id"]
    annotated = json.loads((directory/(name+".json")).read_text(encoding="utf-8"))
    ocr = json.loads((directory/(name+"-ocr.json")).read_text(encoding="utf-8"))
    pages = (ocr.get("result") or {}).get("pages", [])
    page = pages[0] if len(pages) == 1 else {}
    if page and (page["image_width"], page["image_height"]) != (annotated["image_width"], annotated["image_height"]):
        raise ValueError("The annotated boxes and OCR image use different coordinate systems")
    gold = annotated["truth"]
    visible = [unit for unit in gold if kind_of(unit) and student_value(unit.get("student_answer"), kind_of(unit))]
    matched = match_units(page, visible)
    exact = sum(normalize_text(candidate_answer(matched[unit["answer_unit_id"]])) == normalize_text(
        student_value(unit["student_answer"], kind_of(unit))) for unit in visible if unit["answer_unit_id"] in matched)
    recorded, confirmed, targets = [], [], {}
    for unit, kind, keys, answer, points in comparable_units(gold):
        identity = unit["answer_unit_id"]
        item = {"id": identity, "label": identity, "kind": kind, "question": unit.get("question_text") or "",
                "references": keys, "reviewed": True, "max_points": 1}
        confirmed.append({**item, "answer": answer})
        targets[identity] = points
        if identity in matched:
            candidate = matched[identity]
            recognized = candidate_answer(candidate)
            recorded.append({**item, "candidate_id": candidate["candidate_id"], "answer": recognized})
    after_review = grade(api, confirmed)
    job_id = ocr.get("job_id")
    used_job = bool(job_id and recorded)
    if used_job:
        try:
            from_ocr = grade(api, recorded, job_id)
        except HTTPError as error:
            if error.code != 404:
                raise
            used_job = False
    if not used_job:
        from_ocr = grade(api, [{key: value for key, value in item.items() if key != "candidate_id"} for item in recorded])

    def scores(rows):
        available = [row for row in rows if row["suggested_points"] is not None]
        return len(available), sum(row["suggested_points"] == targets[row["id"]] for row in available)

    ocr_scored, ocr_agree = scores(from_ocr)
    nlp_scored, nlp_agree = scores(after_review)
    return {**sample, "ocr_status": ocr["status"], "candidates": len(page.get("questions", [])),
            "ocr_lines": sum(bool(line.get("text")) for line in page.get("ocr_lines", [])),
            "annotated_units": len(gold), "visible_transcripts": len(visible), "linked": len(matched), "exact": exact,
            "score_comparable": len(confirmed), "ocr_scored": ocr_scored, "ocr_agree": ocr_agree,
            "reviewed_scored": nlp_scored, "reviewed_agree": nlp_agree, "used_recognition_job": used_job}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Local selection.json, publisher labels and OCR job results")
    parser.add_argument("--api", default="http://127.0.0.1:5174/api")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    selection = json.loads((args.directory/"selection.json").read_text(encoding="utf-8"))
    rows = [assess(args.directory, sample, args.api) for sample in selection["samples"]]
    counts = Counter()
    for row in rows:
        counts.update({key: value for key, value in row.items() if type(value) is int and key != "dataset_index"})
    report = {"seed": selection["seed"], "samples": rows, "totals": dict(counts)}
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    print(payload)
    if args.output:
        args.output.write_text(payload+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
