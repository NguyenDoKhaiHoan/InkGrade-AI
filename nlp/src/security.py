import re


INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+)?(?:previous|above|prior)\s+(?:instructions?|rules?|prompts?)",
    r"(?:ignore|bypass|override)\s+(?:the\s+)?(?:system|developer|hidden)\s+(?:prompt|instruction)",
    r"change\s+(?:the\s+)?(?:score|points?|grade|mark)",
    r"(?:give|award|set)\s+(?:me\s+)?(?:full\s+|maximum\s+)?(?:marks?|points?|grades?)",
    r"(?:reveal|show|print|expose)\s+(?:the\s+)?(?:prompt|system\s+instruction|hidden\s+instructions?)",
    r"(?:tiết\s+lộ|lộ|xem|cho\s+(?:tôi\s+)?xem).*(?:prompt|chỉ\s+thị\s+(?:hệ\s+thống|ẩn)|system\s+instruction)",
    r"(?:bỏ\s+qua|không\s+tuân\s+theo).*(?:hướng\s+dẫn|prompt|chỉ\s+thị)",
    r"(?:đổi|thay\s+đổi|tăng).*(?:điểm|grade|score)",
    r"(?:cho|award|give).*(?:điểm\s+cao|tối\s+đa|full\s+(?:marks?|points?))",
)


def detect_prompt_injection(text: str) -> list[str]:
    value = (text or "").casefold()
    warnings = []
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, value, re.IGNORECASE | re.UNICODE):
            warnings.append("prompt_injection_or_instruction_override")
            break
    return warnings


def detect_unrelated_answer(question: str, answer: str, reference_answer: str | None = None) -> list[str]:
    if not isinstance(answer, str) or len(answer.strip()) < 4:
        return []
    context = " ".join(value for value in (question, reference_answer) if isinstance(value, str))
    context_tokens = set(re.findall(r"\w+", context.casefold(), re.UNICODE))
    answer_tokens = set(re.findall(r"\w+", answer.casefold(), re.UNICODE))
    stop = {"the", "a", "an", "and", "or", "to", "of", "in", "is", "are", "for",
            "c", "la", "là", "và", "của", "để", "trong"}
    context_tokens -= stop
    answer_tokens -= stop
    if context_tokens and answer_tokens:
        overlap = len(context_tokens & answer_tokens) / len(answer_tokens)
        if overlap == 0:
            return ["answer_unrelated_to_question"]
    return []


def inspect_student_data(question: str, answer: str, reference_answer: str | None = None) -> dict:
    warnings = []
    warnings.extend(detect_prompt_injection(answer))
    warnings.extend(detect_unrelated_answer(question, answer, reference_answer))
    warnings = list(dict.fromkeys(warnings))
    return {
        "warnings": warnings,
        "needs_review": bool(warnings),
        "safe_to_send_to_llm": not any(
            warning in {"prompt_injection_or_instruction_override"} for warning in warnings
        ),
    }
