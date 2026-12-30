import re


def rewrite_text(text: str) -> str:
    """Apply conservative, deterministic rewriting for OCR answer text."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text


def check_grammar(text: str) -> dict:
    rewritten = rewrite_text(text)
    issues = []
    if text and text != rewritten:
        issues.append({"code": "NORMALIZE_SENTENCE", "suggestion": rewritten})
    return {"rewritten": rewritten, "issues": issues, "needs_review": bool(issues)}
