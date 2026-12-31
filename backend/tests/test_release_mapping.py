import pytest

from app.modules.recognition.service import convert


def test_release_to_teacher_dto():
    item = {"question_id": "q1", "raw_recognized_answer": "goes", "confidence": {"recognition": 0.81},
            "bounding_boxes": [{"bbox_xyxy": [10, 20, 35, 70]}]}
    blank = {**item, "question_id": "q2", "raw_recognized_answer": None,
             "resolved_prediction": {"answer_state": "blank"}}
    page = {"page_number": 1, "questions": [item, blank, {**item, "question_id": "unrelated"}]}
    dto = convert({"status": "review_required", "pages": [page]}, "s1", [{"id": "q1"}, {"id": "q2"}])
    assert dto["submission_id"] == "s1"
    assert dto["regions"][0]["bbox"] == {"x": 10, "y": 20, "width": 25, "height": 50}
    assert dto["regions"][0]["recognized_text"]["confidence"] == 0.81
    assert [match["question_id"] for match in dto["question_matches"]] == ["q1", "q2"]
    assert dto["question_matches"][0]["needs_review"] is True
    assert dto["extracted_answers"][0]["text"] == "goes"
    assert dto["extracted_answers"][1]["text"] == ""
    with pytest.raises(ValueError):
        convert({"status": "blocked", "pages": [page]}, "s1", [{"id": "q1"}])


def test_numberless_paragraph_is_linked_for_review_in_a_single_question_exam():
    paragraph = {"question_id": None, "question_text": None, "raw_recognized_answer": "A handwritten paragraph",
                 "raw_prediction": {"kind": "ruled_writing_task"}, "confidence": {}, "bounding_boxes": []}
    result = {"status": "review_required", "pages": [{"page_number": 1, "questions": [paragraph]}]}
    question = {"id": "q1", "kind": "open", "prompt": "Write about your school."}
    dto = convert(result, "s1", [question])
    assert dto["extracted_answers"][0]["text"] == "A handwritten paragraph"
    assert dto["question_matches"][0]["needs_review"]
    assert not dto["manual_entry"]
    assert convert(result, "s1", [question, {**question, "id": "q2"}])["manual_entry"]
