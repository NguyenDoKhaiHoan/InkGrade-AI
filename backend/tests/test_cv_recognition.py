import json

import pytest
from fastapi.testclient import TestClient

from app.integrations.computer_vision import routes
from app.main import app


def test_unconfigured_cv_returns_503(monkeypatch):
    monkeypatch.delenv("INKGRADE_CV_MANIFEST", raising=False)
    with TestClient(app) as client:
        response = client.post("/api/cv/recognize")

    assert response.status_code == 503


def test_requests_over_total_upload_limit_return_413(monkeypatch):
    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "test.json")
    monkeypatch.setattr(routes, "load_service", lambda _: object())
    monkeypatch.setattr(routes, "MAX_BODY_BYTES", 64)
    with TestClient(app) as client:
        response = client.post("/api/cv/recognize", files={"submission": ("scan.png", b"test")})

    assert response.status_code == 413


def test_multipart_preserves_submission_order_and_returns_the_cv_result(monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    service = object()
    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "test.json")
    monkeypatch.setattr(routes, "load_service", lambda _: service)

    def recognize(worker, request):
        assert worker is service
        assert request.exam_id == "test-exam"
        assert request.document_type == cv.FREE_FORM
        assert [file.name for file in request.submission_documents] == ["first.png", "second.pdf"]
        return {"result": {"status": "review_required"}, "previews": []}

    monkeypatch.setattr(routes, "recognize", recognize)
    files = [("submission", ("first.png", b"first")), ("submission", ("second.pdf", b"second"))]
    with TestClient(app) as client:
        response = client.post("/api/cv/recognize",
                               data={"exam_id": "test-exam", "document_type": cv.FREE_FORM}, files=files)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {"result": {"status": "review_required"}, "previews": []}


def test_teacher_upload_generates_reference_from_saved_exam(monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    from ink_annotator.question_numbers import original_question_catalog

    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "test.json")
    monkeypatch.setattr(routes, "load_service", lambda _: object())

    def recognize(_, request):
        assert request.exam_id == "exam-1"
        assert request.document_type == cv.FREE_FORM
        assert request.reference_raster is None
        assert request.original.name == "exam.txt"
        assert request.original.data.decode("utf-8") == "Bài kiểm tra\n\n1. Viết lại câu.\n4. Điền từ còn thiếu."
        assert original_question_catalog(request.template_metadata, request.exam_id, request.original.digest) == {
            "1": {"question_id": "question-1", "question_text": "Viết lại câu."},
            "4": {"question_id": "question-4", "question_text": "Điền từ còn thiếu."},
        }
        assert request.submission_documents[0].data == b"student scan"
        return {"result": {"status": "review_required"}, "previews": []}

    monkeypatch.setattr(routes, "recognize", recognize)
    exam = {"id": "exam-1", "title": "Bài kiểm tra", "questions": [
        {"id": "question-4", "number": 4, "text": "Điền từ còn thiếu."},
        {"id": "question-1", "number": 1, "text": "Viết lại câu."},
    ]}
    files = {"submission": ("scan.png", b"student scan")}
    with TestClient(app) as client:
        response = client.post("/api/cv/recognize", data={"exam": json.dumps(exam)}, files=files)
        assert response.status_code == 200

        exam["questions"][1]["number"] = 4
        response = client.post("/api/cv/recognize", data={"exam": json.dumps(exam)}, files=files)
        assert response.status_code == 422
