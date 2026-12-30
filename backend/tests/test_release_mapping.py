import pytest

from app.modules.recognition.service import convert


def test_release_to_teacher_dto():
    item = {"question_id": "q1", "raw_recognized_answer": "goes", "confidence": {"recognition": 0.81},
            "bounding_boxes": [{"bbox_xyxy": [10, 20, 35, 70]}]}
    page = {"page_number": 1, "questions": [item, {**item, "question_id": "unrelated"}]}
    dto = convert({"status": "review_required", "pages": [page]}, "s1", [{"id": "q1"}])
    assert dto["submission_id"] == "s1"
    assert dto["regions"][0]["bbox"] == {"x": 10, "y": 20, "width": 25, "height": 50}
    assert dto["regions"][0]["recognized_text"]["confidence"] == 0.81
    assert len(dto["question_matches"]) == 1
    assert dto["question_matches"][0]["needs_review"] is True
    assert dto["extracted_answers"][0]["text"] == "goes"
    with pytest.raises(ValueError):
        convert({"status": "blocked", "pages": [page]}, "s1", [{"id": "q1"}])
