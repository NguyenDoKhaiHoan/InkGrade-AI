import re
import unicodedata


DEFAULT_MEANINGLESS_PUNCTUATION = r"""[\t\r\n]+|[ \t]+(?=[,.!?;:\)\]])|(?<=[(\[])[ \t]+"""


def normalize_unicode(text: str) -> str:
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(" " if char.isspace() else char for char in text
                   if char.isspace() or not unicodedata.category(char).startswith("C"))
    return text.translate(str.maketrans({
        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
        "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"',
        "\u201d": '"', "\uff1a": ":", "\uff0c": ",", "\uff1b": ";",
        "\uff01": "!", "\uff1f": "?", "\u3002": ".",
    }))


def normalize_text(text: str, *, lowercase: bool = True) -> str:
    normalized = normalize_unicode(text)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    normalized = re.sub(r"(?<!\d)[.!?,;:]+$", "", normalized).strip()
    normalized = re.sub(r"\b([.!?,;])\b", r"\1", normalized)
    normalized = re.sub(r"\s+([,.!?;:])", r"\1", normalized)
    return normalized.casefold() if lowercase else normalized


def remove_answer_stop_phrases(text: str, phrases: list[str] | tuple[str, ...] | None = None) -> str:
    normalized = normalize_text(text)
    values = phrases or (
        "the answer is", "answer is", "the correct answer is", "my answer is",
        "cau tra loi la", "câu trả lời là", "dap an la", "đáp án là",
    )
    for phrase in values:
        candidate = normalize_text(str(phrase))
        if normalized == candidate:
            return ""
        if normalized.startswith(candidate + " "):
            normalized = normalized[len(candidate):].strip(" -,:")
    return normalized
