from contextlib import nullcontext
import json
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.integrations.computer_vision import routes
from app.main import app


def test_printed_ocr_straightens_slanted_line_and_preserves_page_coordinates():
    mcq = pytest.importorskip("ink_annotator.multiple_choice")
    schema = pytest.importorskip("ink_annotator.schema")
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    image = np.full((110, 210, 3), 255, dtype=np.uint8)
    cv2.line(image, (21, 55), (182, 30), (0, 0, 0), 2)
    slanted = schema.Box(0, (20, 22, 184, 64), polygon=[[20, 46], [184, 22], [184, 40], [20, 64]])
    straight = schema.Box(0, (25, 77, 180, 95), polygon=[[25, 77], [180, 77], [180, 95], [25, 95]])
    detector = SimpleNamespace(text_regions=lambda _: [straight, slanted])

    def read(crops):
        slanted_chip, straight_chip = crops
        assert slanted_chip.shape[0] == 18
        assert np.count_nonzero(slanted_chip[8:11, :, 0] < 100) > 140
        assert np.array_equal(straight_chip, image[77:95, 25:180])
        return ["Question 21:", "A. answer"]

    recognizer = SimpleNamespace(recognize_crops=read)
    service = SimpleNamespace(inference_lock=nullcontext(), pipeline=SimpleNamespace(
        paddle_detector=detector, paddle_recognizer=recognizer))

    lines = mcq.paddle_lines(service, image, straighten=True)

    assert [(line.box, line.text) for line in lines] == [
        (slanted.xyxy, "Question 21:"), (straight.xyxy, "A. answer")]


def test_unpaired_mcq_keeps_split_question_headings_and_option_only_prefixes():
    layout = pytest.importorskip("ink_annotator.layout_parser_v2")
    rows = [
        layout.TextLine((20, 20, 105, 38), "Question 23:"),
        layout.TextLine((20, 40, 185, 58), "Which word best fits the sentence?"),
        layout.TextLine((37, 64, 344, 82), "A. cold     B. warm     C. hot     D. freezing"),
        layout.TextLine((20, 110, 135, 128), "Question 24 A each"),
        layout.TextLine((163, 110, 350, 128), "B. both     C. every     D. some"),
        layout.TextLine((20, 150, 215, 168), "Question 25: What happened next?"),
        layout.TextLine((37, 171, 340, 189), "A. one     B. two     C. three     D. four"),
    ]

    parsed = layout.parse_layout(rows, 380, 240, unpaired_review=True)["questions"]

    assert [item["question_id"] for item in parsed] == ["23", "24", "25"]
    assert parsed[0]["text"] == "Which word best fits the sentence?"
    assert set(option["label"] for option in parsed[0]["options"]) == set("ABCD")
    assert set(option["label"] for option in parsed[1]["options"]) == set("ABCD")


def test_unpaired_mcq_groups_slanted_options_under_their_printed_question():
    layout = pytest.importorskip("ink_annotator.layout_parser_v2")

    def line(text, x, y, width, rise):
        right = x+width
        corners = ((x, y), (right, y+rise), (right, y+rise+16), (x, y+16))
        return layout.TextLine((x, min(y, y+rise), right, max(y, y+rise)+16), text, quadrilateral=corners)

    rows = [
        line("Question 16: Choose the correct word.", 40, 50, 350, -19),
        line("Question 17: Choose the correct word.", 40, 88, 350, -19),
        line("A. first", 50, 107, 62, -3),
        line("B. second", 180, 100, 62, -3),
        line("C. third", 310, 93, 62, -3),
        line("D. fourth", 440, 86, 62, -3),
        line("Question 18: Choose the correct word.", 40, 126, 350, -19),
    ]

    questions = layout.parse_layout(rows, 600, 240, unpaired_review=True)["questions"]

    assert [q["question_id"] for q in questions] == ["16", "17", "18"]
    assert [{o["label"] for o in q["options"]} for q in questions] == [set(), set("ABCD"), set()]


@pytest.mark.parametrize("readings,expected", [
    (["B. bridge", "B.", "B", ""], set("ABCD")),
    (["B. bridge", "D.", "B", ""], set("ACD")),
])
def test_unpaired_mcq_rechecks_a_missing_stacked_option_label(readings, expected):
    layout = pytest.importorskip("ink_annotator.layout_parser_v2")
    focused = pytest.importorskip("ink_annotator.mcq_focused_ocr")
    np = pytest.importorskip("numpy")
    rows = [
        layout.TextLine((20, 20, 250, 36), "Question 16: Pick an answer."),
        layout.TextLine((35, 42, 100, 58), "A. hill"),
        layout.TextLine((35, 62, 100, 78), "Bbridge"),
        layout.TextLine((35, 82, 100, 98), "C. river"),
        layout.TextLine((35, 102, 100, 118), "D. road"),
        layout.TextLine((20, 128, 250, 144), "Question 17: Pick an answer."),
    ]
    parsed = layout.parse_layout(rows, 300, 180, unpaired_review=True)
    image = np.full((180, 300, 3), 255, dtype=np.uint8)

    focused.retry_missing_labels(image, rows, parsed, lambda _: readings, layout.LayoutConfig())

    assert {o["label"] for o in parsed["questions"][0]["options"]} == expected


@pytest.mark.parametrize("readings,expected", [
    (["Question 13:", "Question 13 Th", "Question I: Th"], "13"),
    (["Question 39", "Question 9;: Ac", "Question 9: Acr"], None),
    (["Question 13:", "Question 13Th", ""], None),
])
def test_focused_question_number_can_lose_punctuation_but_requires_agreement(readings, expected):
    focused = pytest.importorskip("ink_annotator.mcq_focused_ocr")

    assert focused._read_token(focused._NUMBER, readings) == expected


def test_unpaired_mcq_reviews_one_circle_fit_to_two_neighboring_labels():
    marks = pytest.importorskip("ink_annotator.unpaired_circle_marks")
    evidence = {
        "A": {"score": .12, "bbox_xyxy": [48, 164, 76, 193]},
        "B": {"score": .11, "bbox_xyxy": [45, 180, 72, 204]},
        "C": {"score": .18, "bbox_xyxy": [45, 193, 78, 222]},
        "D": {"score": .25, "bbox_xyxy": [45, 199, 72, 229]},
    }

    assert marks.resolve_unpaired_circle(evidence, identified=True, classifier_rows=[]) == (
        "ambiguous", ["D", "C"], "competing_visible_circle_evidence")


def test_ruled_essay_excludes_the_dark_page_edge_from_short_line_crops():
    writing = pytest.importorskip("ink_annotator.ruled_writing")
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((640, 760, 3), 246, dtype=numpy.uint8)
    cv2.rectangle(image, (706, 0), (741, 639), (46, 39, 35), -1)
    for index, y in enumerate(range(150, 510, 60)):
        for x in range(90, 641, 8):
            cv2.circle(image, (x, y), 1, (45, 45, 45), -1)
        handwriting = "End" if index == 3 else "A line of written text on the page"
        cv2.putText(image, handwriting, (75, y-4), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, .92, (40, 40, 40), 2)

    rows = writing.ruled_line_crops(image)

    assert len(rows) == 6
    assert all(box[2] < 680 for box, _ in rows)
    short, pixels = rows[3]
    assert short[0] < 85 and short[2] < 200
    assert pixels.shape[1] < rows[2][1].shape[1] / 3


def test_unpaired_answer_guides_recover_written_ink_without_including_blank_or_printed_rails():
    cv = pytest.importorskip("ink_annotator.cv_release")
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")

    image = numpy.full((920, 700, 3), 245, dtype=numpy.uint8)
    for row, answer in [(195, "apple"), (335, "today"), (475, "")]:
        cv2.line(image, (155, row), (330, row-2), (45, 45, 45), 2, cv2.LINE_AA)
        cv2.putText(image, answer, (168, row-3), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, .84,
                    (140, 72, 28), 2, cv2.LINE_AA)
    cv2.putText(image, "PRINTED", (178, 605), cv2.FONT_HERSHEY_SIMPLEX, .76, (30, 30, 30), 2)
    cv2.line(image, (155, 610), (330, 610), (45, 45, 45), 2)

    def read(crops):
        assert len(crops) == 2
        return [("apple", .94), ("today", .89)]

    service = cv.ReleaseService.__new__(cv.ReleaseService)
    service._exam = SimpleNamespace(inference_lock=nullcontext())
    service._writing_recognizer = SimpleNamespace(recognize_scored_crops=read)
    page = cv.page_envelope("worksheet", 1, 700, 920)
    page["document_type"] = cv.FREE_FORM
    service._worksheet_blanks(page, image)

    assert [item["raw_recognized_answer"] for item in page["questions"]] == ["apple", "today"]
    assert all(item["question_id"] is None and item["requires_review"] and not item["grading_eligible"]
               for item in page["questions"])
    assert all(item["raw_prediction"]["kind"] == "inline_fill" for item in page["questions"])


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


@pytest.mark.parametrize("with_original", [False, True])
def test_teacher_upload_with_optional_original_starts_automatic_recognition(monkeypatch, with_original):
    cv = pytest.importorskip("ink_annotator.cv_release")
    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "test.json")
    monkeypatch.setattr(routes, "load_service", lambda _: object())

    def recognize(_, request):
        assert request.exam_id.startswith("upload-")
        assert request.document_type == cv.AUTO
        assert request.submission_documents[0].name == "student.png"
        assert request.template_metadata is None
        assert (request.original is not None) == with_original
        if with_original:
            assert request.original.name == "exam.pdf"
        return {"result": {"status": "review_required"}, "previews": []}

    monkeypatch.setattr(routes, "recognize", recognize)
    files = {"submission": ("student.png", b"student scan")}
    if with_original:
        files["original"] = ("exam.pdf", b"original exam")
    with TestClient(app) as client:
        assert client.post("/api/cv/recognize", files=files).status_code == 200


@pytest.mark.parametrize("multiple_choice", [False, True])
@pytest.mark.parametrize("with_original", [False, True])
def test_automatic_recognition_detects_the_pdf_layout(tmp_path, monkeypatch, multiple_choice, with_original):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import pymupdf

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=230, height=170)
        page.insert_text((20, 26), "Question 9. What is your answer?")
        if multiple_choice:
            for index, label in enumerate("ABCD", 1):
                page.insert_text((24, 26 + index * 20), f"{label}. Option {index}")
        data = pdf.tobytes()

    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path / "work")
    original = cv.InputDocument("exam.pdf", data) if with_original else None
    submission = cv.InputDocument("student.pdf", data)
    request = cv.ReleaseRequest("upload", cv.AUTO, submission, original)

    expected_catalog = {"9": {"question_id": "9", "question_text": "What is your answer?"}} if with_original else None
    expected_mode = (cv.MCQ if with_original else cv.FREE_MCQ) if multiple_choice else cv.FREE_FORM
    if multiple_choice:
        def choice(req, page, *_, observed, **kwargs):
            assert req.document_type == expected_mode
            assert observed[2]["questions"][0]["question_id"] == "9"
            page["questions"].append(cv.question(page["page_id"], 1, key="9", text="What is your answer?", raw=[]))

        monkeypatch.setattr(service, "_choice", choice)
    else:
        def written(page, item, *_, **kwargs):
            assert item.question_catalog == expected_catalog
            page["questions"].append(cv.question(page["page_id"], 1, key="9", text="What is your answer?"))

        monkeypatch.setattr(service, "_written", written)

    result = service.run(request)["result"]
    assert result["original_sha256"] == (original.digest if original else None)
    assert result["document_type"] == expected_mode
    assert result["pages"][0]["questions"][0]["question_id"] == "9"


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


def test_ocr_job_upload_returns_before_processing_and_can_be_polled(monkeypatch):
    pytest.importorskip("ink_annotator.cv_release")
    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "test.json")
    monkeypatch.setattr(routes, "load_service", lambda _: object())
    release, started = Event(), Event()

    def recognize(_, request, *, progress):
        progress(1, 2)
        started.set()
        assert release.wait(5)
        progress(2, 2)
        return {"result": {"status": "review_required"}, "previews": []}

    monkeypatch.setattr(routes, "recognize", recognize)
    with TestClient(app) as client:
        try:
            upload = client.post("/api/cv/jobs", files={"submission": ("scan.png", b"test")})
            assert upload.status_code == 202
            assert started.wait(2)
            url = f"/api/cv/jobs/{upload.json()['job_id']}"
            progress = client.get(url).json()
            assert (progress["status"], progress["processed_pages"], progress["total_pages"]) == ("processing", 1, 2)
        finally:
            release.set()
        deadline = monotonic() + 3
        while (result := client.get(url).json())["status"] == "processing" and monotonic() < deadline:
            sleep(.02)
        assert result["status"] == "completed"
        assert result["processed_pages"] == 2
        assert result["result"]["status"] == "review_required"


def test_selected_writing_from_job_can_be_scored_after_review(monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import cv2
    import numpy as np
    from types import SimpleNamespace

    image = np.full((80, 220, 3), 255, dtype=np.uint8)
    cv2.putText(image, "washes face", (12, 51), cv2.FONT_HERSHEY_SIMPLEX, .85, (30, 30, 30), 2)
    encoded, source = cv2.imencode(".jpg", image)
    assert encoded
    monkeypatch.setenv("INKGRADE_CV_MANIFEST", "test.json")
    page = cv.page_envelope("test-job", 1, 220, 80)

    def read(_, scanned, bounds):
        assert scanned.shape == image.shape
        assert bounds == (.05, .20, .90, .85)
        candidate = cv.question(page["page_id"], 1, key=None, text=None)
        candidate["raw_prediction"] = {"selected_area": list(bounds)}
        candidate["raw_recognized_answer"] = "washes face"
        return candidate

    monkeypatch.setattr(routes, "configured_service", lambda _: SimpleNamespace(selected_writing=read))
    job_id = routes.jobs.add(lambda progress: {"result": {"status": "blocked", "pages": [page]},
                                               "previews": [], "_writing_sources": {1: source.tobytes()}})
    with TestClient(app) as client:
        url = f"/api/cv/jobs/{job_id}"
        deadline = monotonic() + 3
        while (job := client.get(url).json())["status"] != "completed" and monotonic() < deadline:
            sleep(.02)
        assert "_writing_sources" not in job
        response = client.get(f"{url}/pages/1/source")
        assert response.headers["cache-control"] == "no-store"
        assert response.content == source.tobytes()
        endpoint = f"{url}/pages/1/writing-region"
        area = {"left": .05, "top": .20, "right": .90, "bottom": .85}
        assert client.post(endpoint, json={**area, "right": .03}).status_code == 422
        answer = client.post(endpoint, json=area).json()["candidate"]
        assert client.post(endpoint, json=area).json()["candidate"] == answer
        result = client.get(url).json()["result"]
        assert result["status"] == "review_required"
        assert result["pages"][0]["questions"] == [answer]
        item = {"id": "q1", "label": "Câu 1", "kind": "fill_blank", "reviewed": True,
                "candidate_id": answer["candidate_id"], "references": ["washes face"], "max_points": 1}
        graded = client.post("/api/grading/drafts", json={"recognition_job_id": job_id, "items": [item]})
        assert graded.status_code == 200
        assert graded.json()["rows"][0]["suggested_points"] == 1


def test_unruled_writing_selection_preserves_a_short_crop_and_separates_long_answers():
    pytest.importorskip("ink_annotator.cv_release")
    import cv2
    import numpy as np
    from ink_annotator.selected_writing import area_rows

    image = np.full((204, 420, 3), 250, dtype=np.uint8)
    assert not area_rows(image)
    for number, baseline in enumerate((45, 111, 177), 1):
        cv2.putText(image, f"Line {number} of an answer", (25, baseline), cv2.FONT_HERSHEY_SIMPLEX,
                    1, (120, 50, 32), 2, cv2.LINE_AA)
    short = image[:62]
    assert area_rows(short)[0][1] is short
    rows = area_rows(image)
    assert len(rows) == 3
    assert all(left[0][3] < right[0][1] for left, right in zip(rows, rows[1:]))


@pytest.mark.parametrize("printed_number", ["split", "joined", "missing"])
def test_boxed_short_answers_keep_printed_questions_out_of_the_transcript(tmp_path, monkeypatch, printed_number):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import cv2
    import numpy as np
    from contextlib import nullcontext
    from types import SimpleNamespace
    from ink_annotator.mcq_layout import TextLine

    image = np.full((1000, 800, 3), 255, dtype=np.uint8)
    for top in (300, 450, 600):
        cv2.rectangle(image, (85, top), (715, top+56), (205, 205, 205), 1)
        cv2.line(image, (85, top+28), (715, top+28), (205, 205, 205), 1)
    cv2.putText(image, "Every Wednesday", (101, 321), cv2.FONT_HERSHEY_SIMPLEX, .65, (10, 10, 10), 2)
    # A faint ink stroke in the third box must remain unknown if the recognizer abstains.
    cv2.line(image, (118, 617), (126, 610), (135, 135, 135), 2)

    layout = [TextLine((85, 275, 445, 291), "1. When does Lina volunteer?"),
              TextLine((85, 574, 480, 589), "3. Give one reason Lina joined.")]
    exam = SimpleNamespace(inference_lock=nullcontext(), pipeline=SimpleNamespace(recognizer=None, paddle_recognizer=None))

    def read_chips(chips):
        assert len(chips) == 2
        return [("Every Wednesday", .97), ("", .12)]

    recognizer = SimpleNamespace(recognize_scored_crops=read_chips)
    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path, exam_service=exam, writing_recognizer=recognizer)
    monkeypatch.setattr(service, "_observe_layout", lambda *a, **k: (layout, "paddleocr", {"questions": []}))
    def focused(band):
        top, bottom = band.shape[0]-25, band.shape[0]-9
        if printed_number == "split":
            return [TextLine((36, top, 52, bottom), "2."),
                    TextLine((68, top, 405, bottom), "How many lamps did Lina repair?")], "paddleocr"
        prefix = "2" if printed_number == "joined" else ""
        return [TextLine((36, top, 405, bottom), prefix+"How many lamps did Lina repair?")], "paddleocr"

    monkeypatch.setattr(service, "raster_ocr", focused)
    monkeypatch.setattr(service, "focused_ocr", lambda chips: [""]*len(chips))
    source = cv.InputDocument("synthetic.png", b"scan")
    request = cv.ReleaseRequest("short-writing", cv.AUTO, source)
    result = cv.release_envelope(request, manifest)
    page = cv.page_envelope(result["document_id"], 1, 800, 1000)
    staged = SimpleNamespace(path=tmp_path / "synthetic.png", number=1)
    service._automatic_page(request, page, image, staged, source, result["document_id"], None, None, None,
                            trace_root=None, traces={})
    result.update(pages=[page], document_type=page["document_type"], processing_time_ms=0, status="review_required")
    cv.verify_result(result)
    first, second, third = page["questions"]
    assert [row["raw_prediction"]["detected_question_number"] for row in page["questions"]] == ["1", "2", "3"]
    assert first["question_text"] == "When does Lina volunteer?"
    assert first["raw_recognized_answer"] == "Every Wednesday"
    assert first["resolved_prediction"]["answer_state"] == "answered"
    assert second["question_text"] == "How many lamps did Lina repair?"
    assert second["resolved_prediction"]["answer_state"] == "blank"
    assert ("boxed_number_inferred" in second["review_reasons"]) == (printed_number == "missing")
    assert third["resolved_prediction"]["answer_state"] == "unknown"
    assert all(row["raw_recognized_answer"] is None for row in (second, third))


@pytest.mark.parametrize("angle", [0, -3, 3])
def test_long_boxed_answer_retains_wrapped_prompt_and_page_coordinates(tmp_path, angle):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import cv2
    import numpy as np
    from contextlib import nullcontext
    from types import SimpleNamespace
    from ink_annotator.imaging import transform_box
    from ink_annotator.mcq_layout import TextLine
    from ink_annotator.schema import Box

    width, height = 800, 1050
    image = np.full((height, width, 3), 250, np.uint8)
    cv2.rectangle(image, (87, 290), (698, 770), (170, 170, 170), 2)
    for y in range(330, 770, 40):
        cv2.line(image, (87, y), (698, y), (170, 170, 170), 2)
    for index, y in enumerate((319, 359, 399), 1):
        cv2.putText(image, f"Written response line {index}", (110, y), cv2.FONT_HERSHEY_SIMPLEX,
                    .55, (25, 25, 25), 1, cv2.LINE_AA)
    matrix = cv2.getRotationMatrix2D((width/2, height/2), angle, 1)
    image = cv2.warpAffine(image, matrix, (width, height), borderValue=(250, 250, 250))
    lines = []
    for box, text in [((87, 237, 630, 253), "1. Describe an experience and explain"),
                      ((122, 258, 490, 275), "what changed after it.")]:
        exported = Box(0, box)
        transform_box(exported, np.vstack((matrix, [0, 0, 1])))
        lines.append(TextLine(exported.xyxy, text))

    def read_chips(chips):
        assert len(chips) == 3
        return [("Answer", .98)]*len(chips)

    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    exam = SimpleNamespace(inference_lock=nullcontext(), pipeline=SimpleNamespace(recognizer=None, paddle_recognizer=None))
    service = cv.ReleaseService(manifest, tmp_path, exam_service=exam,
                                writing_recognizer=SimpleNamespace(recognize_scored_crops=read_chips))
    page = cv.page_envelope("boxed-long", 1, width, height)
    prompt = "Describe an experience and explain what changed after it."
    catalog = {"1": {"question_id": "saved-question-id", "question_text": prompt}}
    assert service._boxed_written(page, image, lines, "paddleocr", catalog)
    answer, = page["questions"]
    assert answer["question_text"] == prompt
    assert answer["question_id"] == "saved-question-id"
    assert answer["raw_recognized_answer"] == "Answer\nAnswer\nAnswer"
    expected = Box(0, (87, 290, 698, 770))
    transform_box(expected, np.vstack((matrix, [0, 0, 1])))
    assert answer["bounding_boxes"][0]["bbox_xyxy"] == pytest.approx(expected.xyxy, abs=9)
    assert len(page["ocr_lines"]) == 4


def test_notebook_rois_exclude_side_notes_and_keep_a_short_final_line():
    pytest.importorskip("ink_annotator.cv_release")
    import cv2
    import numpy as np
    from ink_annotator.boxed_answers import notebook_rows

    image = np.full((900, 780, 3), 244, np.uint8)
    lines = []
    for y in range(200, 680, 30):
        cv2.line(image, (100, y), (707, y), (180, 180, 180), 1)
    for y in range(220, 570, 54):
        lines.append({"bbox_xyxy": [180, y, 610, y+16], "text": "A written line"})
    lines.extend([{"bbox_xyxy": [180, 607, 245, 623], "text": "The end."},
                  {"bbox_xyxy": [490, 616, 640, 631], "text": "Signature"}])
    rows = notebook_rows(image, lines)
    assert len(rows) == 8
    assert rows[-1][0] == (177, 604, 248, 626)
    assert notebook_rows(np.full_like(image, 244), lines) == []


def test_automatic_registration_failure_recognizes_the_submission_directly(tmp_path, monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import pymupdf

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=220, height=170)
        page.insert_text((20, 26), "Question 9. What is your answer?")
        for index, label in enumerate("ABCD", 1):
            page.insert_text((24, 26 + index * 20), f"{label}. Option {index}")
        data = pdf.tobytes()

    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path)
    modes = []

    def choice(req, page, *_, retry_alignment, **kwargs):
        modes.append(req.document_type)
        if req.document_type == cv.MCQ:
            assert retry_alignment
            page["registration"] = {"success": False}
            page["processing_errors"].append(cv.error("registration", "registration_failed"))
        else:
            page["questions"].append(cv.question(page["page_id"], 1, key="9", text="What is your answer?", raw=[]))

    monkeypatch.setattr(service, "_choice", choice)
    original = cv.InputDocument("original.pdf", data)
    submission = cv.InputDocument("student.pdf", data)
    run = service.run(cv.ReleaseRequest("upload", cv.AUTO, submission, original))["result"]
    assert modes == [cv.MCQ, cv.FREE_MCQ]
    assert run["status"] == "review_required"
    assert run["pages"][0]["document_type"] == cv.FREE_MCQ
    assert run["pages"][0]["registration"]["success"] is False
    assert "auto_reference_fallback" in run["pages"][0]["review_reasons"]
    assert run["pages"][0]["processing_errors"] == []


def test_automatic_batch_keeps_a_readable_page_after_rejecting_a_bad_file(tmp_path, monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import pymupdf

    with pymupdf.open() as pdf:
        pdf.new_page(width=220, height=170).insert_text((20, 26), "Question 1. Write an English sentence.")
        readable = cv.InputDocument("readable.pdf", pdf.tobytes())
    unreadable = cv.InputDocument("damaged.png", b"unreadable")
    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path)
    monkeypatch.setattr(service, "_written", lambda *args, **kwargs: None)
    progress = []
    run = service.run(cv.ReleaseRequest("upload", cv.AUTO, (unreadable, readable)),
                      on_progress=lambda *arguments: progress.append(arguments))["result"]
    assert run["status"] == "review_required"
    assert run["pages"][0]["source_document"]["file_index"] == 2
    assert run["pages"][0]["ocr_lines"][0]["text"] == "Question 1. Write an English sentence."
    assert run["rejected_uploads"][0]["filename"] == "damaged.png"
    assert progress == [(0, 1), (1, 1)]


@pytest.mark.parametrize("writing_model, prompt_case", [
    ("release", "full"), ("dedicated", "full"), ("unavailable", "full"),
    ("dedicated", "clipped"), ("dedicated", "heading"), ("dedicated", "general"),
])
def test_ruled_paragraph_stays_one_answer_and_marks_uncertain_rows(tmp_path, writing_model, prompt_case, monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    import cv2
    import numpy as np
    from contextlib import nullcontext
    from types import SimpleNamespace
    from ink_annotator.mcq_layout import TextLine
    from ink_annotator.ruled_writing import writing_prompt

    image = np.full((980, 850, 3), 255, dtype=np.uint8)
    for index in range(8):
        baseline = 244 + 62*index
        for x in range(105, 738, 7):
            cv2.circle(image, (x, baseline-x//54), 2, (20, 20, 20), -1)
        if index < 5:
            cv2.putText(image, "Some words from a paragraph", (122, baseline-14),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (37, 37, 37), 2)
        elif index == 5:
            cv2.putText(image, "it.", (122, baseline-9), cv2.FONT_HERSHEY_SIMPLEX, 1.15, (37, 37, 37), 2)
            cv2.putText(image, "zz", (490, baseline-9), cv2.FONT_HERSHEY_SIMPLEX, .8, (196, 196, 196), 2)
    cv2.putText(image, "faint words", (635, 230), cv2.FONT_HERSHEY_SIMPLEX, .8, (194, 194, 194), 2)

    heading = TextLine((97, 100, 245, 131), "Writing Task")
    prompt = TextLine((100, 133, 680, 163), "Write a paragraph about your school.")
    assert writing_prompt([heading, prompt], *image.shape[:2]) is prompt
    distorted_prompt = TextLine(prompt.box, " a ery")
    assert writing_prompt([heading, distorted_prompt], *image.shape[:2]) is distorted_prompt
    clipped = TextLine((100.3, 132.7, 679.8, 163.1), "Wri pagrap about yor schol")

    def recognize(images):
        if prompt_case == "clipped" and len(images) == 2:
            assert images[0].shape[:2] == (30, 580)
            assert images[1].shape[:2] == (36, 590)
            return [(clipped.text, .99), (prompt.text, .92)]
        assert len(images) == 6
        return [("A clean line", .93), ("A tentative line", .78), ("Unsupported words", .18),
                ("Another line", .91), ("Closing line", .92), ("it.", .97)]

    def unavailable(images):
        raise RuntimeError("Writing recognizer unavailable")

    engine = SimpleNamespace(recognize_scored_crops=recognize, model_name="release-recognizer")
    dedicated = None
    if writing_model != "release":
        dedicated = SimpleNamespace(recognize_scored_crops=recognize if writing_model == "dedicated" else unavailable,
                                    model_name="writing-recognizer")
    exam = SimpleNamespace(inference_lock=nullcontext(), pipeline=SimpleNamespace(recognizer=None, paddle_recognizer=engine))
    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path, exam_service=exam, writing_recognizer=dedicated)
    monkeypatch.setattr(cv, "recognize_ruled_lines", lambda images, predict: predict(images))
    source = cv.InputDocument("synthetic.png", b"scan")
    result = cv.release_envelope(cv.ReleaseRequest("writing", cv.FREE_FORM, source), manifest)
    page = cv.page_envelope(result["document_id"], 1, 850, 980)
    if prompt_case != "full":
        layout_lines = {"clipped": [clipped], "heading": [heading], "general": []}[prompt_case]
        monkeypatch.setattr(service, "_observe_layout", lambda *a, **k: (layout_lines, "paddleocr", {"questions": []}))
        if prompt_case == "heading":
            def find_prompt(band):
                assert band.shape[:2] == (76, 783)
                return [TextLine((33, 8, 613, 38), prompt.text)], "paddleocr"

            monkeypatch.setattr(service, "raster_ocr", find_prompt)
        if prompt_case == "general":
            def general_ocr(page, *args, **kwargs):
                page["ocr_lines"] = [cv.region("unknown", list(prompt.box), text=prompt.text, engine="trocr")]
                page["review_reasons"].append("no_reliable_question_number_anchor")

            monkeypatch.setattr(service, "_written", general_ocr)
        staged = SimpleNamespace(path=tmp_path / "synthetic.png", number=1)
        service._automatic_page(cv.ReleaseRequest("writing", cv.AUTO, source), page, image, staged, source,
                                result["document_id"], None, None, None, trace_root=None, traces={})
        assert page["ocr_lines"][0]["text"] == prompt.text
        assert not page["review_reasons"]
    else:
        assert service._ruled_writing(page, image, prompt, "paddleocr")
    result.update(pages=[page], processing_time_ms=0, status="review_required")
    cv.verify_result(result)
    answer, = page["questions"]
    assert answer["question_id"] is None
    assert answer["raw_prediction"]["kind"] == "ruled_writing_task"
    assert answer["raw_prediction"]["ocr_model"] == (
        "writing-recognizer" if writing_model == "dedicated" else "release-recognizer")
    assert answer["review_reasons"] == ["writing_lines_need_review"]
    assert answer["raw_prediction"]["answer_lines"][0]["needs_review"] == (writing_model == "dedicated")
    assert answer["raw_prediction"]["answer_lines"][1]["needs_review"]
    assert answer["raw_prediction"]["answer_lines"][2]["text"] is None
    assert answer["raw_prediction"]["answer_lines"][-1]["text"] == "it."
    assert page["ocr_lines"][1]["bbox_xyxy"][2] > 700
    assert page["ocr_lines"][-1]["bbox_xyxy"][2] < 200
    assert "Unsupported words" not in answer["raw_recognized_answer"]


def test_split_writing_row_reads_halves_in_order_and_retries_uncertain_split():
    writing = pytest.importorskip("ink_annotator.ruled_writing")
    import numpy as np

    image = np.full((40, 440, 3), 255, dtype=np.uint8)
    image[12:28, 30:198] = 20
    image[12:28, 235:410] = 20
    calls = []

    def recognize(crops):
        calls.append(crops)
        if len(calls) == 1:
            assert len(crops) == 4 and all(crop.shape[1] < image.shape[1] for crop in crops)
            return [("First part", .97), ("second part", .91), ("Tentative", .88), ("part", .55)]
        assert len(crops) == 1 and crops[0] is image
        return [("Second complete row", .92)]

    assert writing.recognize_ruled_lines([image, image], recognize) == [
        ("First part second part", .91), ("Second complete row", .92),
    ]
    assert len(calls) == 2


def test_mixed_worksheet_reads_marks_and_handwriting_as_distinct_candidates(tmp_path):
    cv = pytest.importorskip("ink_annotator.cv_release")
    from contextlib import nullcontext
    from types import SimpleNamespace

    import cv2
    import numpy as np
    from ink_annotator.mcq_layout import TextLine
    from ink_annotator.mixed_worksheet import statement_run, statement_window

    image = np.full((1320, 1100, 3), 250, dtype=np.uint8)
    blue = (160, 56, 23)
    initial, aligned = [], []
    marks = ("X", "X", "√", "X", "√")
    for index, mark in enumerate(marks, 1):
        middle = 230 + 75*index
        text = f"A printed statement for example {index}."
        initial.append(TextLine((90, middle-24, 650, middle+24), f"({mark}){index}. {text}"))
        aligned.append(TextLine((162, middle-20, 650, middle+20), f"){index}. {text}"))
        if mark == "X":
            cv2.line(image, (117, middle-21), (142, middle+21), blue, 4)
            cv2.line(image, (141, middle-21), (117, middle+21), blue, 4)
        else:
            cv2.line(image, (113, middle+4), (122, middle+19), blue, 4)
            cv2.line(image, (122, middle+19), (145, middle-22), blue, 4)
    starter = TextLine((115, 686, 658, 711), "Write about your plans this week.")
    for index in range(6):
        baseline = 795 + 79*index
        cv2.line(image, (105, baseline), (988, baseline), (48, 48, 48), 2)
        if index < 5:
            cv2.putText(image, "My writing for this day", (125, baseline-8), cv2.FONT_HERSHEY_SIMPLEX, .9, blue, 2)

    full = [*initial[1:], starter]
    x0, y0, _, _ = statement_window(statement_run(full, 1100), 1100, 1320)
    focused = [TextLine((line.box[0]-x0, line.box[1]-y0, line.box[2]-x0, line.box[3]-y0), line.text)
               for line in aligned]
    paddle = SimpleNamespace(recognize_scored_crops=lambda images: [("My writing for this day", .93)]*len(images))
    exam = SimpleNamespace(inference_lock=nullcontext(), pipeline=SimpleNamespace(recognizer=None, paddle_recognizer=paddle))
    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path, exam_service=exam, raster_ocr=lambda image: focused)
    doc = cv.InputDocument("mixed.png", b"scan")
    result = cv.release_envelope(cv.ReleaseRequest("mixed", cv.FREE_FORM, doc), manifest)
    page = cv.page_envelope(result["document_id"], 1, 1100, 1320)
    assert service._mixed_worksheet(page, image, full, "raster_ocr")
    marks, paragraph = page["questions"][:-1], page["questions"][-1]
    assert [q["raw_prediction"]["detected_question_number"] for q in marks] == list("12345")
    assert [q["raw_prediction"]["value"] for q in marks] == [False, False, True, False, True]
    assert all(q["question_type"] == "true_false" and q["requires_review"] for q in marks)
    assert paragraph["question_text"] == starter.text
    assert len(paragraph["raw_prediction"]["answer_lines"]) == 5
    assert len(page["ocr_lines"]) == 6
    result.update(pages=[page], processing_time_ms=0, status="review_required")
    cv.verify_result(result)


def test_numbered_guide_slots_restart_numbering_for_each_group(tmp_path, monkeypatch):
    cv = pytest.importorskip("ink_annotator.cv_release")
    from contextlib import nullcontext
    from types import SimpleNamespace

    import cv2
    import numpy as np

    image = np.full((1420, 1368, 3), 248, dtype=np.uint8)
    positions = [(410, 315), (475, 425), (458, 535), (510, 645),
                 (640, 850), (499, 960), (474, 1070), (282, 1250)]
    expected = ["a", "have", "is", "much", "camera", "clock", "storybook", "Uncle Booky"]
    for index, ((x, y), word) in enumerate(zip(positions, expected, strict=True)):
        cv2.putText(image, str(index % 4+1), (x, y), cv2.FONT_HERSHEY_SIMPLEX, 1, (155, 76, 20), 3)
        start = x+55
        for level in range(4):
            base = y-39+21*level
            cv2.line(image, (start, base), (start+177, base), (50, 50, 50), 1)
        cv2.putText(image, word, (start+15, y+3), cv2.FONT_HERSHEY_SIMPLEX, .72, (25, 25, 25), 2)
        cv2.putText(image, "(printed / choice)", (start+182, y), cv2.FONT_HERSHEY_SIMPLEX, .75, (20, 20, 20), 2)

    def read_words(crops):
        assert len(crops) == len(expected)
        assert all(crop.shape[1] < 195 for crop in crops)
        return [(word, .97) for word in expected]

    paddle = SimpleNamespace(recognize_scored_crops=read_words)
    exam = SimpleNamespace(inference_lock=nullcontext(), pipeline=SimpleNamespace(paddle_recognizer=paddle))
    manifest = {"release_id": "test-rc", "models": {}, "mcq": {"layout": {}, "resolver": {}}}
    service = cv.ReleaseService(manifest, tmp_path, exam_service=exam)
    monkeypatch.setattr(service, "focused_ocr", lambda crops: ["1", "2", "3", "4"]*2)
    doc = cv.InputDocument("inline.png", b"scan")
    result = cv.release_envelope(cv.ReleaseRequest("inline", cv.FREE_FORM, doc), manifest)
    page = cv.page_envelope(result["document_id"], 1, 1368, 1420)
    assert service._numbered_worksheet(page, image)
    assert [q["raw_recognized_answer"] for q in page["questions"]] == expected
    assert [(q["raw_prediction"]["section"], q["raw_prediction"]["detected_question_number"])
            for q in page["questions"]] == [(section, str(number)) for section in (1, 2) for number in range(1, 5)]
    assert all(q["requires_review"] and not q["grading_eligible"] for q in page["questions"])
    result.update(pages=[page], processing_time_ms=0, status="review_required")
    cv.verify_result(result)
