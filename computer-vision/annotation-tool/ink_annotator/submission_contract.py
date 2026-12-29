"""Schema and cross-field invariants for the local submission contract."""
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .schema import inside

SCHEMA_PATH = Path(__file__).parent / "contracts" / "submission-result.schema.json"


@lru_cache(maxsize=1)
def validator():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_submission(result):
    # Also rejects non-finite floats and fields that could not be sent as JSON.
    json.dumps(result, allow_nan=False)
    validator().validate(result)
    numbers = set()
    for page in result["pages"]:
        if page["page_number"] in numbers:
            raise ValueError("Duplicate page number")
        numbers.add(page["page_number"])
        width, height = page["image_width"], page["image_height"]
        if page["status"] != "failed" and (width is None or height is None):
            raise ValueError("Processed page must have original image dimensions")
        line_by_id = {line["line_id"]: line for line in page["lines"]}
        if len(line_by_id) != len(page["lines"]):
            raise ValueError("Duplicate line ID")
        question_ids = {question["question_id"] for question in page["questions"]}
        if len(question_ids) != len(page["questions"]):
            raise ValueError("Duplicate question ID on page")
        boxes = [item["bounding_box"] for item in page["lines"] + page["layout_regions"]]
        for line in page["lines"]:
            if line["question_id"] is not None and (line["question_id"] not in question_ids
                                                     or page["matching_status"] != "matched"):
                raise ValueError("Line refers to an unresolved question")
            source = line.get("text_source")
            if source is not None and (line["recognized_text"] is None or source == "original_exam"):
                raise ValueError("Recognized lines must identify OCR or human provenance for actual text")
            engines = {"printed_ocr": "paddleocr", "handwritten_ocr": "trocr"}
            if source in engines and line.get("ocr_engine") != engines[source]:
                raise ValueError("Recognized text source disagrees with the selected OCR engine")
        for question in page["questions"]:
            if question.get("question_text_source") is not None and question["question_text"] is None:
                raise ValueError("Question text source requires actual question text")
            if question.get("text_source") is not None and question["recognized_answer"] is None:
                raise ValueError("Answer text source requires actual answer text")
            boxes.extend(question["bounding_boxes"])
            ids = question["line_ids"]
            if len(set(ids)) != len(ids) or any(
                    number not in line_by_id or line_by_id[number]["question_id"] != question["question_id"]
                    for number in ids):
                raise ValueError("Answer line IDs must refer to lines of the same question")
            if question["bounding_boxes"] != [line_by_id[number]["bounding_box"] for number in ids]:
                raise ValueError("Answer geometry must refer to the linked lines")
            if question["answer_status"] == "answered":
                texts = [line_by_id[number]["recognized_text"] for number in ids]
                if (not texts or any(text is None or not text.strip() for text in texts)
                        or question["recognized_answer"] != "\n".join(texts)):
                    raise ValueError("Answer text must preserve the linked raw OCR outputs")
            elif question["recognized_answer"] is not None:
                raise ValueError("Blank or unknown answer must have null text")
        if boxes and (width is None or height is None or any(not inside(box, width, height) for box in boxes)):
            raise ValueError("Bounding box must be within original image")
        used = set()
        for group in page.get("free_form_answers", []):
            if page.get("document_type") != "free_form_handwritten_answer_sheet" or page["matching_status"] == "matched":
                raise ValueError("Free-form groups require an unregistered handwritten page")
            ids = [fragment["line_id"] for fragment in group["answer_lines"]]
            number = group["detected_question_number"]
            if ((number is None) != (group["number_source"] == "unresolved") or (number is not None and int(number) <= 0)
                    or (group["question_id"] is not None and (number is None or group.get("question_binding") != "original_question_catalog"))
                    or ids[0] != group["anchor_line_id"]
                    or len(set(ids)) != len(ids) or used.intersection(ids)
                    or any(key not in line_by_id or line_by_id[key]["question_id"] is not None for key in ids)):
                raise ValueError("Invalid free-form answer line membership")
            selected = [line_by_id[key] for key in ids]
            words = [line["recognized_text"] for line in selected]
            if (words != [fragment["text"] for fragment in group["answer_lines"]]
                    or group["recognized_answer"] != ("\n".join(word for word in words if word) or None)
                    or group["bounding_boxes"] != [line["bounding_box"] for line in selected]):
                raise ValueError("Free-form answer must preserve linked line text and geometry")
            used.update(ids)
    return result
