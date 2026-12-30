import math
import re
from difflib import SequenceMatcher
from typing import Callable, Iterable

from .text_normalization import normalize_text, remove_answer_stop_phrases


def cosine_similarity(left: Iterable[float], right: Iterable[float]) -> float:
    a, b = list(left), list(right)
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x*y for x, y in zip(a, b, strict=True))
    denom = math.sqrt(sum(x*x for x in a)) * math.sqrt(sum(y*y for y in b))
    return dot/denom if denom else 0.0


def lexical_similarity(left: str, right: str) -> float:
    left, right = normalize_text(left), normalize_text(right)
    if not left or not right:
        return 1.0 if left == right else 0.0
    if left == right:
        return 1.0
    tokens_a = set(re.findall(r"\w+", left, flags=re.UNICODE))
    tokens_b = set(re.findall(r"\w+", right, flags=re.UNICODE))
    if tokens_a or tokens_b:
        return len(tokens_a & tokens_b)/max(1, len(tokens_a | tokens_b))
    return SequenceMatcher(None, left, right).ratio()


def _rubric_stop_phrases(rubric):
    if not isinstance(rubric, dict):
        return None
    if rubric.get("allow_stop_phrases") is not True:
        return None
    phrases = rubric.get("stop_phrases")
    return phrases if isinstance(phrases, (list, tuple)) else None


def evaluate_answer(answer: str, reference_answer: str, *, rubric=None,
                    embedder: Callable[[list[str]], list[list[float]]] | None = None,
                    llm_resolver: Callable[[str, str, dict | None], dict] | None = None):
    """Evaluate fill-in-the-blank/short and rewritten answers.

    Exact matching is independent of embeddings. Embeddings are used only when
    a separate lexical signal agrees and a configured threshold is met.
    """
    stop_phrases = _rubric_stop_phrases(rubric)
    raw_answer, raw_reference = answer or "", reference_answer or ""
    normalized_answer = normalize_text(raw_answer)
    normalized_reference = normalize_text(raw_reference)

    if stop_phrases is not None:
        normalized_answer = remove_answer_stop_phrases(normalized_answer, stop_phrases)
        normalized_reference = remove_answer_stop_phrases(normalized_reference, stop_phrases)

    if normalized_answer and normalized_answer == normalized_reference:
        return {
            "status": "matched", "matching_status": "exact", "score": 1.0,
            "confidence": 1.0, "needs_review": False, "normalized_answer": normalized_answer,
            "normalized_reference": normalized_reference,
        }
    if not normalized_answer or not normalized_reference:
        return {
            "status": "review", "matching_status": "needs_review", "score": 0.0,
            "confidence": 0.0, "needs_review": True, "normalized_answer": normalized_answer,
            "normalized_reference": normalized_reference,
        }

    lexical = lexical_similarity(normalized_answer, normalized_reference)
    semantic = None
    if embedder is not None:
        try:
            vectors = embedder([normalized_answer, normalized_reference])
            if isinstance(vectors, (list, tuple)) and len(vectors) == 2:
                semantic = cosine_similarity(vectors[0], vectors[1])
        except Exception:
            semantic = None

    ambiguous = semantic is not None or lexical >= 0.60
    result = {
        "status": "review" if ambiguous else "not_matched",
        "matching_status": "needs_review" if ambiguous else "not_matched",
        "score": max(lexical, semantic or 0.0),
        "confidence": 0.5 if ambiguous else max(lexical, semantic or 0.0),
        "needs_review": True,
        "lexical_similarity": lexical,
        "semantic_similarity": semantic,
        "normalized_answer": normalized_answer, "normalized_reference": normalized_reference,
    }
    if llm_resolver is not None:
        try:
            llm = llm_resolver(normalized_answer, normalized_reference, rubric)
            if isinstance(llm, dict):
                llm_status = llm.get("status")
                llm_confidence = float(llm.get("confidence", 0.0))
                if llm_status in {"matched", "not_matched"} and 0.0 <= llm_confidence <= 1.0:
                    result.update({
                        "status": llm_status,
                        "matching_status": "llm" if llm_status == "matched" else "llm_not_matched",
                        "score": llm_confidence,
                        "confidence": llm_confidence,
                        "needs_review": llm_confidence < 0.8,
                        "llm_reason": llm.get("reason"),
                    })
        except Exception as error:
            result["llm_error"] = type(error).__name__
    return result

