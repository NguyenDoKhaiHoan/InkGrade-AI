from .answer_grouping import assemble_answers
from .answer_matching import evaluate_answer
from .grammar_checking import check_grammar
from .prompts import build_grading_prompt
from .rubrics import validate_llm_score, validate_rubric
from .security import inspect_student_data


def _invoke_text_llm(llm_resolver, prompt_request, *, answer, reference, rubric):
    try:
        response = llm_resolver(prompt_request)
    except TypeError:
        response = llm_resolver(answer, reference, rubric)
    return response


def grade_recognition(recognition, reference_answers, *, rubrics=None,
                      embedder=None, llm_resolver=None):
    """Build a reviewable grading draft from recognition and exam reference data."""
    references = reference_answers if isinstance(reference_answers, dict) else {}
    rubrics = rubrics if isinstance(rubrics, dict) else {}
    rows = []
    for assembled in assemble_answers(recognition):
        question_id = assembled["question_id"]
        reference = references.get(question_id)
        rubric = rubrics.get(question_id)
        if isinstance(reference, dict):
            reference = reference.get("reference_answer") or reference.get("answer")
        question_text = ""
        for match in assembled.get("question_matches", []):
            if isinstance(match, dict):
                question_text = match.get("question_text") or question_text
        if not question_text:
            question_text = str(reference or "")
        answer = assembled["answer"]
        security = inspect_student_data(question_text, answer, str(reference or ""))
        safe_rubric = rubric
        if isinstance(rubric, dict):
            try:
                safe_rubric = validate_rubric(rubric)
            except ValueError:
                safe_rubric = None

        prompt_request = None
        safe_llm_resolver = None
        if llm_resolver is not None and security["safe_to_send_to_llm"] and isinstance(safe_rubric, dict):
            prompt_request = build_grading_prompt(
                question=question_text,
                reference_answer=str(reference or ""),
                rubric=safe_rubric,
                student_answer=answer,
            )

            def safe_llm_resolver(answer_text, reference_text, rubric_text):
                response = _invoke_text_llm(
                    llm_resolver, prompt_request,
                    answer=answer_text, reference=reference_text, rubric=rubric_text,
                )
                if isinstance(response, dict):
                    return validate_llm_score(safe_rubric, response)
                raise ValueError("LLM resolver must return an object")

        matching = evaluate_answer(
            answer,
            str(reference or ""),
            rubric=rubric,
            embedder=embedder,
            llm_resolver=safe_llm_resolver,
        )
        grammar = check_grammar(answer)
        rows.append({
            "question_id": question_id,
            "answer": answer,
            "reference_answer": reference,
            "matching": matching,
            "grammar": grammar,
            "security": security,
            "prompt_policy": {
                "allow_images": False,
                "llm_called": bool(safe_llm_resolver),
            } if prompt_request is not None else {
                "allow_images": False,
                "llm_called": False,
            },
            "needs_review": matching["needs_review"] or grammar["needs_review"] or security["needs_review"],
        })
    return {"status": "draft", "answers": rows}
