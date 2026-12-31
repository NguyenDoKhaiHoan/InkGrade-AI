from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.database.models import Base, Teacher
from app.database.session import get_db, make_engine
from app.main import app
from app.modules.auth.router import passwords
from app.modules.submissions import service


def login(client, name="an"):
    response = client.post("/api/auth/login", json={"email": name + "@example.org", "password": "fixture only"})
    assert response.status_code == 200
    data = response.json()
    assert data["teacher"]["name"] == name
    client.headers["Authorization"] = "Bearer " + data["access_token"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("INKGRADE_CV_MANIFEST", raising=False)
    engine = make_engine(f"sqlite:///{(tmp_path / 'teacher.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for name in ["an", "binh"]:
            db.add(Teacher(name=name, email=name + "@example.org", password_hash=passwords.hash("fixture only")))
        db.commit()

    def override():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as c:
            login(c)
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def post(c, path, data):
    response = c.post("/api" + path, json=data)
    assert response.is_success, response.text
    return response.json()


@pytest.fixture
def catalog(client):
    cid = post(client, "/classrooms", {"name": "Tiếng Anh", "code": "A1"})["id"]
    students = post(client, f"/classrooms/{cid}/students", {"students": [{"name": "Lan"}, {"name": "Mai"}]})
    data = {"title": "Unit 1", "classroom_id": cid, "questions": [
        {"number": 1, "kind": "fill_blank", "prompt": "She ___ home.", "reference_answer": "goes",
         "max_points": 2, "rubric": {"criteria": [{"description": "Verb", "max_points": 2}]}},
        {"number": 2, "kind": "open", "prompt": "Why?", "max_points": 3, "reference_answer": "Because.",
         "rubric": {"criteria": [{"description": "Reason", "max_points": 3}]}}
    ]}
    exam = post(client, "/exams", data)
    return cid, students, exam


def upload(c, exam, auto=False):
    image = BytesIO()
    Image.new("RGB", (50, 30), "white").save(image, "PNG")
    url = "/api/exams/" + exam["id"] + "/submissions"
    result = c.post(url, files={"file": ("scan.png", image.getvalue())}, data={"auto_grade": str(auto).lower()})
    assert result.status_code == 202, result.text
    assert result.json()["status"] == "recognizing"
    return "/api/submissions/" + result.json()["id"]


def test_ownership_and_logout(client, catalog):
    cid, students, exam = catalog
    path = upload(client, exam)
    assert client.get(path + "/image").headers["content-type"] == "image/png"
    login(client, "binh")
    for route in ["students", "classrooms", "exams", "exams/summaries"]:
        assert client.get("/api/" + route).json() == []
    assert client.get(path + "/image").status_code == 404
    assert client.delete(path).status_code == 404
    assert client.delete("/api/students/" + students[0]["id"]).status_code == 404
    assert client.get(f"/api/classrooms/{cid}/results").status_code == 404
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/exams").status_code == 401
    assert client.post("/api/auth/login", json={"email": "an@example.org", "password": "bad"}).status_code == 401
    invalid = client.post("/api/auth/login", json={"password": "never-echo-this"})
    assert invalid.status_code == 422 and "never-echo-this" not in invalid.text


def test_catalog_and_rubric(client, catalog):
    cid, students, exam = catalog
    duplicate = client.post("/api/classrooms", json={"code": "a1", "name": "Other"})
    assert duplicate.json()["error"]["code"] == "CLASSROOM_CODE_TAKEN"
    room = f"/api/classrooms/{cid}"
    assert client.put(room, json={"code": "A2", "name": "English"}).json()["code"] == "A2"
    assert client.delete(room).status_code == 409
    sid = students[0]["id"]
    assert client.patch(f"/api/students/{sid}", json={"name": "Anh"}).json()["name"] == "Anh"
    assert client.delete(f"/api/students/{sid}").status_code == 204
    path = "/api/exams/" + exam.pop("id")
    for q in exam["questions"]:
        q["rubric"] = {"criteria": q["rubric"]["criteria"]}
    criterion = exam["questions"][0]["rubric"]["criteria"][0]
    criterion["max_points"] = 1
    assert client.put(path, json=exam).status_code == 422
    criterion.update(max_points=2, description="Updated")
    saved = client.put(path, json=exam).json()
    assert saved["questions"][0]["rubric"]["version"] == 2
    assert saved["questions"][1]["rubric"]["version"] == 1
    assert client.delete(path).status_code == 204
    assert client.delete(room).status_code == 204
    assert client.get("/api/students").json() == []


def test_review_grading_and_results(client, catalog):
    cid, students, exam = catalog
    path = upload(client, exam)
    exam_path = "/api/exams/" + exam["id"]
    result_path = f"/api/classrooms/{cid}/results"
    assert client.delete(exam_path).json()["error"]["code"] == "EXAM_LOCKED"
    assert client.get(exam_path + "/submissions").json()[0]["status"] == "recognized"
    q1, q2 = [path + "/questions/" + q["id"] for q in exam["questions"]]
    assert client.patch(q1, json={"points": 1}).status_code == 409
    assert client.patch(q1, json={"answer_text": "goes", "reviewed": True}).is_success
    assert client.post(path + "/grade").json()["status"] == "grading"
    row = client.get(exam_path + "/submissions").json()[0]
    assert row["status"] == "in_review"
    assert [g["suggested_points"] for g in row["grading"]] == [2, None]
    assert client.post(path + "/confirm").json()["error"]["code"] == "STUDENT_REQUIRED"
    sid = students[0]["id"]
    assert client.put(path + "/student", json={"student_id": sid}).json()[0]["student_id"] == sid
    assert client.delete("/api/students/" + sid).status_code == 409
    assert client.post(path + "/confirm").json()["error"]["code"] == "MISSING_POINTS"
    assert client.patch(q2, json={"points": 4}).status_code == 422
    assert client.patch(q2, json={"points": 2.5, "feedback": "Good"}).is_success
    assert client.post(path + "/confirm").json()["confirmed_points"] == 4.5
    assert client.patch(q2, json={"points": 1}).status_code == 409
    assert client.get(result_path).json()[0]["max_points"] == 5
    assert client.get("/api/exams/summaries").json() == [
        {"exam_id": exam["id"], "roster_size": 2, "submitted": 1, "confirmed": 1, "processing": 0}]
    assert client.post(path + "/reopen").json()["status"] == "in_review"
    assert client.get(result_path).json() == []
    assert client.delete(path).status_code == 204


def test_swap_and_regrade(client, catalog):
    _, students, exam = catalog
    first, second = [upload(client, exam, True) for _ in students]
    for student, path in zip(students, [first, second]):
        assert client.put(path + "/student", json={"student_id": student["id"]}).is_success
    swapped = client.put(first + "/student", json={"student_id": students[1]["id"]}).json()
    assert swapped[1]["student_id"] == students[0]["id"]
    assert swapped[1]["student_match"]["needs_review"]
    q1, q2 = exam["questions"]
    url = first + "/questions/" + q1["id"]
    assert client.post(url + "/regrade", json={"answer_text": "goes"}).json()["grading"][0]["suggested_points"] == 2
    moved = client.post(url + "/reassign", json={"target_question_id": q2["id"]}).json()
    assert moved["grading"][0]["suggested_points"] is None
    assert moved["reviews"][1]["answer_text"] == "goes"


def test_upload_failure_and_retry(client, catalog, monkeypatch):
    _, _, exam = catalog
    url = "/api/exams/" + exam["id"] + "/submissions"
    assert client.post(url, files={"file": ("fake.png", b"bad")}).status_code == 415
    with monkeypatch.context() as scoped:
        scoped.setattr(service, "recognize", lambda *_: None)
        path = upload(client, exam)
    assert client.get(url).json()[0]["status"] == "recognition_failed"
    assert client.post(path + "/recognize").status_code == 202
    assert client.get(url).json()[0]["status"] == "recognized"
    assert client.post(path + "/recognize").status_code == 409


def test_cv_bridge_uses_exam_ids_and_keeps_teacher_in_control(client, catalog, monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    from app.integrations.computer_vision import routes

    _, _, exam = catalog
    qid = exam["questions"][0]["id"]

    class FixtureService:
        def run(self, request):
            assert request.exam_id == exam["id"]
            assert request.document_type == cv.AUTO
            assert len(request.submission_documents) == 1
            item = {"question_id": qid, "raw_recognized_answer": "goes", "confidence": {},
                    "bounding_boxes": [{"bbox_xyxy": [0, 0, 10, 10]}]}
            return {"result": {"status": "review_required", "pages": [{"page_number": 1, "questions": [item]}]}}

    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "fixture.json")
    monkeypatch.setattr(routes, "load_service", lambda _: FixtureService())
    path = upload(client, exam, auto=True)
    row = client.get("/api/exams/" + exam["id"] + "/submissions").json()[0]
    assert row["status"] == "in_review"
    assert row["recognition"]["question_matches"][0]["question_id"] == qid
    assert row["recognition"]["extracted_answers"][0]["text"] == "goes"
    assert row["grading"][0]["suggested_points"] is None
    normalized = client.post(path + f"/questions/{qid}/regrade", json={"answer_text": " GOES. "})
    assert normalized.status_code == 200
    score = normalized.json()["grading"][0]
    assert score["suggested_points"] == 2
    assert score["criterion_scores"][0]["criterion_id"] == exam["questions"][0]["rubric"]["criteria"][0]["id"]
    open_id = exam["questions"][1]["id"]
    original = client.post(path + f"/questions/{open_id}/regrade", json={"answer_text": "I have my own reasons."})
    assert original.json()["grading"][1]["suggested_points"] is None
