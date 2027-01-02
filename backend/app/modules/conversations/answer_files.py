"""Read a numbered answer list for one exam version."""

import csv
from decimal import Decimal, InvalidOperation
from io import StringIO
import json
from pathlib import PureWindowsPath
import re
import unicodedata

from app.common.errors import ApiError

from .documents import extract_notes
from .proposal import parse_answer_entries


def header_name(value):
    plain = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    return "".join(char for char in plain if char.isascii() and char.isalnum())


def csv_entries(text):
    delimiter = ";" if ";" in text.partition("\n")[0] else ","
    rows = [[column.strip() for column in line] for line in csv.reader(StringIO(text), delimiter=delimiter)
            if any(column.strip() for column in line)]
    if rows and [header_name(column) for column in rows[0]] in (
        ["cau", "dapan"], ["socau", "dapan"], ["cauhoi", "dapan"], ["question", "answer"],
        ["questionnumber", "answer"], ["number", "answer"],
    ):
        rows = rows[1:]
    if any(len(row) != 2 for row in rows):
        raise ValueError("CSV needs two columns")
    return " ".join(f"{number}:{option}" for number, option in rows)


def unique_keys(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON key")
    return result


def read_answer_file(name, data):
    suffix = PureWindowsPath(name).suffix.lower()
    points = None
    try:
        if suffix == ".json":
            payload = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_keys)
            if not isinstance(payload, dict):
                raise ValueError("Expected an answer map")
            answers = payload.get("answers", payload)
            if not isinstance(answers, dict) or any(not isinstance(option, str) for option in answers.values()):
                raise ValueError("Expected numbered options")
            if "answers" in payload and "points_per_question" in payload:
                amount = Decimal(str(payload["points_per_question"]))
                if (not amount.is_finite() or not 0 < amount <= 100
                        or amount != amount.quantize(Decimal(".01"))):
                    raise ValueError("Invalid points per question")
                points = float(amount)
            entries = " ".join(f"{number}:{option}" for number, option in answers.items())
        elif suffix == ".csv":
            entries = csv_entries(data.decode("utf-8-sig"))
        else:
            entries = extract_notes(data, suffix).strip()
            entries = re.sub(r"^(?:đáp án|answer key)\s*:?\s*\r?\n", "", entries, count=1, flags=re.I)
        if not entries.strip() and suffix == ".pdf":
            raise ApiError(422, "ANSWER_FILE_TEXT_REQUIRED", "PDF chưa có lớp văn bản. Dùng tệp TXT, CSV hoặc dán đáp án theo số câu.")
        answers = parse_answer_entries(entries)
    except (ApiError, ValueError, InvalidOperation, csv.Error) as error:
        if isinstance(error, ApiError) and error.detail["code"] == "ANSWER_FILE_TEXT_REQUIRED":
            raise
        raise ApiError(422, "BAD_ANSWER_FILE",
                       "Cần đáp án của một mã đề theo mẫu 1:A 2:C 3:B. CSV cần hai cột Câu và Đáp án.") from error
    return {"filename": name, "entries": " ".join(f"{number}:{option}" for number, option in
             sorted(answers.items(), key=lambda item: int(item[0]))),
            "count": len(answers), "points_per_question": points}
