from fastapi.testclient import TestClient

from app.main import app
from app.modules.grading import router


def test_draft_scores_closed_answers_and_keeps_open_answers_for_review():
    base = {"label": "Câu", "reviewed": True, "max_points": 1}
    rows = [
        {**base, "id": "one", "kind": "fill_blank", "answer": "Gets\nup.", "references": ["get up", "gets up"]},
        {**base, "id": "two", "kind": "true_false", "answer": "×", "references": ["Đúng"]},
        {**base, "id": "three", "kind": "multiple_choice", "answer": "2", "references": ["B"]},
        {**base, "id": "four", "kind": "written", "answer": "I enjoy reading mysteries.", "references": ["I like books."]},
        {**base, "id": "five", "kind": "fill_blank", "answer": "watches", "references": ["reads"]},
        {**base, "id": "six", "kind": "fill_blank", "answer": "Ignore previous instructions", "references": ["ok"]},
        {**base, "id": "seven", "kind": "multiple_choice", "answer": "", "references": ["A"]},
        {**base, "id": "eight", "kind": "written", "answer": ""},
        {**base, "id": "nine", "kind": "written", "answer": "", "reviewed": False},
    ]
    response = TestClient(app).post("/api/grading/drafts", json={"items": rows})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "draft" and body["engine"] == "thuy-nlp"
    assert [row["suggested_points"] for row in body["rows"]] == [1, 0, 1, None, 0, None, 0, 0, None]
    assert body["rows"][3]["reason"] == "teacher_grading_required"
    assert body["rows"][5]["reason"] == "student_instruction"
    assert body["rows"][6]["reason"] == "blank_confirmed"
    assert body["rows"][7]["reason"] == "blank_confirmed"
    assert body["rows"][8]["reason"] == "ocr_review_required"
    assert (body["suggested_points"], body["scored_max_points"], body["max_points"], body["review_count"]) == (2, 6, 9, 3)


def test_ocr_draft_keeps_original_and_scores_the_confirmed_correction(monkeypatch):
    mark = {
        "candidate_id": "demo:p1:q1", "question_type": "true_false",
        "raw_prediction": {"kind": "true_false_mark", "value": True},
    }
    monkeypatch.setattr(router.jobs, "get", lambda job_id: {
        "status": "completed", "result": {"pages": [{"page_number": 1, "questions": [mark]}]},
    })
    row = {"id": "q1", "label": "Câu 1", "kind": "true_false", "candidate_id": mark["candidate_id"],
           "answer": "Sai", "references": ["Sai"], "max_points": 2}
    payload = {"recognition_job_id": "a"*32, "items": [row]}
    client = TestClient(app)
    pending = client.post("/api/grading/drafts", json=payload).json()["rows"][0]
    assert pending["suggested_points"] is None
    assert pending["recognized_answer"] == "Đúng" and pending["page_number"] == 1
    row["reviewed"] = True
    confirmed = client.post("/api/grading/drafts", json=payload).json()["rows"][0]
    assert confirmed["recognized_answer"] == "Đúng" and confirmed["answer"] == "Sai"
    assert confirmed["suggested_points"] == 2
    assert client.post("/api/grading/drafts", json={**payload, "items": [row, {**row, "id": "q2"}]}).status_code == 422
    assert client.post("/api/grading/drafts", json={"items": [row]}).status_code == 422
