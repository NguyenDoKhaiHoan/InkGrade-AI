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
