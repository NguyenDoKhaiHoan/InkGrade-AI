"""Streamlit demo for the existing InkGrade vision and annotation pipeline."""
from collections import Counter
import hashlib
import json
from os import cpu_count, environ
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import pandas as pd
import streamlit as st

from ink_annotator.backend_adapter import as_backend_recognition
from ink_annotator.demo_benchmarks import benchmarks
from ink_annotator.demo_workflow import (
    DemoPage, available_devices, demo_case_catalog, display_image, edit_page_text, image_from_bytes, model_options,
    pseudo_archive, queue_runs, resolve_template, reviewed_payload, run_analysis, stage_document, template_catalog,
)
from ink_annotator.exam_service import ExamService
from ink_annotator.free_form import DOCUMENT_TYPES
from ink_annotator.internet_pipeline import local_path, pages
from ink_annotator.internet_review import records
from ink_annotator.internet_sources import read_registry
from ink_annotator.mcq_ui import show_mcq
from ink_annotator.multiple_choice import MCQ_MODE, analyze_document
from ink_annotator.ocr_pipeline import OcrPipeline
from ink_annotator.review_ui import render_review
from ink_annotator.release_demo_ui import release_tab
from ink_annotator.store import Project

REPO = Path(__file__).resolve().parent
ARTIFACTS = Path(environ.get("INKGRADE_ARTIFACTS", "D:/InkAnnotator"))
DATASET = Path(environ.get("INKGRADE_DATASET", str(ARTIFACTS / "internet-exam-dataset")))
TEMPLATE_ROOT = Path(environ.get("INKGRADE_TEMPLATES", str(ARTIFACTS / "real-exam-pilot-20261226")))
WORK = Path(environ.get("INKGRADE_DEMO_WORK", str(ARTIFACTS / "cv-demo-workspace")))
CONFIG = Path(environ.get("INKGRADE_MODEL_CONFIG", str(REPO / "configs/exam-inference.yaml")))
QUEUE = WORK / "review-project"
MCQ_SAMPLE = Path(environ.get("INKGRADE_MCQ_SAMPLE", str(ARTIFACTS / "mcq-mvp-20261227/controlled")))
LABELS = {"printed_text": "Chữ in", "handwritten_text": "Viết tay", "mixed_text": "Hỗn hợp",
          "unknown_text": "Chưa rõ", "unknown": "Chưa rõ"}
DOCUMENT_LABELS = dict(zip(("auto", *DOCUMENT_TYPES), ("Tự xác định", "Đề theo template",
    "Bài làm viết tay tự do", "Tài liệu in và viết tay", "Tài liệu in", "Tài liệu chưa rõ"), strict=True))
DOCUMENT_LABELS[MCQ_MODE] = "Đề trắc nghiệm khoanh trực tiếp"
TABS = ("CV Release Candidate", "Document Analysis", "Dataset Explorer", "Auto Annotation", "Annotation Review", "Model Benchmark")
FAILURES = (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError)

STYLE = """
<style>
[data-testid="stAppViewContainer"] {background:#f4f7fc;color:#152848}
[data-testid="stHeader"] {background:#f4f7fc}
[data-testid="stSidebar"] {background:#ecf2fb;border-right:1px solid #dce5f2}
.block-container {max-width:1320px;padding:2.35rem 2.4rem 4rem}
.ink-hero {background:linear-gradient(106deg,#0b1e3f 0%,#142e59 74%,#1d427c 100%);border:1px solid #173561;
           border-radius:18px;padding:28px 34px;margin:0 0 18px;color:#fff;box-shadow:0 12px 24px #15326012}
.ink-hero h1 {font-size:clamp(30px,4vw,43px);line-height:1.1;letter-spacing:-.055em;color:#fff;padding:0;margin:0}
.ink-hero p {margin:9px 0 0;color:#c7d8f4;font-size:15px}
.ink-brand {display:flex;align-items:center;gap:15px}
.ink-icon {background:#2864bb;border:1px solid #668dcc;border-radius:11px;color:#fff;display:grid;place-items:center;
           width:45px;height:45px;font-weight:750;letter-spacing:-.08em;font-size:21px;flex:0 0 auto}
[data-testid="stBaseButton-tab"] {height:47px;padding:0 .7rem;font-weight:650}
[data-testid="stTabs"] [role="tablist"] {gap:.55rem;overflow-x:auto}
[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stMetric"] {
          border-color:#dbe5f3;background:#fff;border-radius:13px}
[data-testid="stMetric"] {padding:15px 16px;border:1px solid #dbe5f3}
[data-testid="stFileUploaderDropzone"] {background:#f3f7fe;border:1px dashed #bacde9;border-radius:10px}
[data-testid="stImage"] img {margin-inline:auto;border-radius:6px}
[data-testid="stBaseButton-primary"] {background:#1c58b5;border-color:#1c58b5}
[data-testid="stBaseButton-primary"]:hover {background:#17478f;border-color:#17478f}
.ink-legend {display:flex;flex-wrap:wrap;gap:8px;margin:.25rem 0 .6rem}
.ink-legend span {background:#eaf0fb;border-radius:20px;padding:4px 10px;font-size:13px;color:#1b3052}
.ink-legend i {display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
@media(max-width:700px){.block-container{padding:2rem 1.15rem}.ink-hero{padding:22px}.ink-icon{width:37px;height:37px}}
</style>
"""


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")


@st.cache_resource
def runtime(config, device, config_mtime):
    if device == "cpu":
        import torch
        torch.set_num_threads(min(3, cpu_count() or 1))
    return ExamService(OcrPipeline.from_models(**model_options(config, device)))


@st.cache_data(ttl=60)
def get_devices():
    return available_devices()


@st.cache_data(ttl=60)
def cases_for(root, data, templates):
    return demo_case_catalog(root, data, templates)


@st.cache_data(max_entries=40)
def preview_file(path, mtime, max_side=680):
    return display_image(path.read_bytes(), max_side)


def show_path(path, *, caption=None, max_side=650):
    st.image(preview_file(path, path.stat().st_mtime_ns, max_side), caption=caption, width="content")


def legend():
    entries = (("#2563eb", "Chữ in"), ("#dc2626", "Viết tay"), ("#9333ea", "Hỗn hợp"), ("#c47b0a", "Chưa rõ"))
    st.markdown('<div class="ink-legend">' + "".join(
        f'<span><i style="background:{color}"></i>{label}</span>' for color, label in entries) + '</div>',
        unsafe_allow_html=True)


def metric_row(values):
    for col, (label, value) in zip(st.columns(len(values)), values.items(), strict=True):
        col.metric(label, value)


def read_case_choices():
    return cases_for(REPO / "configs/cv-demo-samples.json", DATASET, TEMPLATE_ROOT)


def show_page(run, page_number, key):
    page = next(page for page in run["result"]["pages"] if page["page_number"] == page_number)
    images = run["images"][page_number]
    trace = run.get("traces", {}).get(page_number, {})
    modes = ["Bounding box", "Ảnh gốc", "Tiền xử lý"]
    if trace:
        modes += ["Phát hiện thô", "Sau lọc", "Crop OCR"]
    mode = st.segmented_control("Lớp ảnh", modes, default="Bounding box",
                                key=f"{key}:layer")
    if mode == "Crop OCR":
        items = run.get("crops", {}).get(page_number, {})
        if items:
            labels = {str(line["line_id"]): line for line in page["lines"]}
            row_id = st.selectbox("Dòng đã qua OCR", list(items), key=f"{key}:crop:{page_number}",
                format_func=lambda item: (f'Dòng {item.split(":")[1]} · crop số câu'
                    if item.startswith("prefix:") else f'Dòng {item} · {labels[item]["ocr_engine"]}'))
            st.image(display_image(items[row_id], max_side=1300), width="stretch")
            text = (trace.get("prefixes", {}).get(int(row_id.split(":")[1])) if row_id.startswith("prefix:")
                    else labels[row_id]["recognized_text"])
            st.caption(text or "OCR chưa trả nội dung.")
        else:
            st.caption("Trang chưa có crop được đưa vào engine.")
        return page
    if mode in {"Bounding box", "Phát hiện thô", "Sau lọc"} and trace:
        with st.expander("Bộ lọc bounding box", expanded=mode != "Bounding box"):
            if mode == "Bounding box":
                cols = st.columns(2)
                types = cols[0].multiselect("Loại chữ", list(dict.fromkeys(
                    line["text_type"] for line in page["lines"])), format_func=lambda item: LABELS.get(item, item),
                    key=f"{key}:type:{page_number}")
                engines = cols[1].multiselect("OCR engine", sorted({line["ocr_engine"] or "—"
                    for line in page["lines"]}), key=f"{key}:engine:{page_number}")
                selected = [{**line, "bbox": line["bounding_box"]} for line in page["lines"]
                            if (not types or line["text_type"] in types) and
                            (not engines or (line["ocr_engine"] or "—") in engines)]
            elif mode == "Phát hiện thô":
                sources = st.multiselect("Detector", list(trace.get("raw", {})), key=f"{key}:raw:{page_number}")
                selected = [{**box, "source": source} for source, rows in trace.get("raw", {}).items()
                            if not sources or source in sources for box in rows]
            else:
                selected = trace.get("filtered", [])
            st.caption(f"{len(selected)} vùng hiển thị")
        source = image_from_bytes(images["original"])
        scale = min(1., 1000 / max(source.shape[:2]))
        canvas = cv2.resize(source, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        colors = {"printed_text": (235, 100, 37), "handwritten_text": (38, 38, 220),
                  "mixed_text": (234, 51, 147), "unknown": (10, 123, 196),
                  "yolo": (38, 38, 220), "yolo_tiled": (175, 82, 222),
                  "paddle_detection": (56, 156, 32)}
        for item in selected:
            if item.get("bbox") is None:
                continue
            x0, y0, x1, y1 = [round(value * scale) for value in item["bbox"]]
            color = colors.get(item.get("text_type", item.get("source")), (100, 100, 100))
            cv2.rectangle(canvas, (x0, y0), (x1, y1), color, 2)
            if "line_id" in item:
                cv2.putText(canvas, str(item["line_id"]), (x0, max(12, y0-3)),
                            cv2.FONT_HERSHEY_SIMPLEX, .38, color, 1, cv2.LINE_AA)
        st.image(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB), width="stretch")
        if mode == "Phát hiện thô":
            st.caption("Đỏ · YOLO trang; tím · YOLO theo ô; xanh lá · PaddleOCR.")
        else:
            legend()
        return page
    image_key = {"Bounding box": "overlay", "Ảnh gốc": "original", "Tiền xử lý": "preprocessed"}.get(mode, "overlay")
    if image_key not in images:
        st.caption("Trang chưa có preview cho lớp ảnh này.")
    st.image(display_image(images.get(image_key, images["original"]), max_side=650), width="content")
    legend()
    return page


def show_document_result(run, active_key):
    numbers = list(run["images"])
    with st.container(border=True):
        number = st.selectbox("Trang", numbers, key=f"{active_key}:page")
        page = show_page(run, number, active_key)
    st.caption(f'Trạng thái {page["matching_status"]} · {len(page["lines"])} vùng · '
               f'{page["latency_ms"].get("total", 0):,.0f} ms')
    if kind := page.get("document_type"):
        st.caption(f"Loại tài liệu · {DOCUMENT_LABELS.get(kind, kind)}")
    if page["requires_review"]:
        st.warning("Cần duyệt trước khi dùng kết quả. " + ", ".join(page["warnings"]))
    if page["matching_status"] != "matched":
        st.caption("Bản Backend chỉ đưa vùng và câu trả lời khi template đã khớp.")
    question_rows = [{"Mã câu": q["question_id"], "Câu hỏi": q["question_text"],
                      "Câu trả lời": q["recognized_answer"], "Trạng thái": q["answer_status"],
                      "Cần duyệt": q["requires_review"]} for q in page["questions"]]
    if question_rows:
        st.dataframe(question_rows, hide_index=True)
    groups = page.get("free_form_answers", [])
    trace = run.get("traces", {}).get(number, {})
    if page.get("document_type") == "free_form_handwritten_answer_sheet":
        used = {item["anchor_line_id"] for item in groups}
        candidates = [line for line in page["lines"] if line["text_type"] in {"handwritten_text", "unknown"}
                      and line["line_id"] not in used]
        if candidates:
            rows_by_id = {line["line_id"]: line for line in candidates}
            uncertain = set(trace.get("ambiguous_anchor_ids", []))
            ordered = sorted(rows_by_id, key=lambda line_id: (line_id not in uncertain, line_id))
            with st.expander("Thêm mốc số câu cho dòng bị bỏ sót"):
                with st.form(f"{active_key}:new-anchor:{number}"):
                    origin = st.selectbox("Dòng mở đầu đáp án", ordered, format_func=lambda line_id: (
                        f'Dòng {line_id} · {(rows_by_id[line_id]["recognized_text"] or "")[:85]}'))
                    value = st.text_input("Số câu đã đối chiếu trên ảnh", max_chars=3).strip()
                    if st.form_submit_button("Thêm mốc số câu"):
                        if not value:
                            st.error("Nhập số câu đọc được trên ảnh.")
                        else:
                            overrides = dict(run.setdefault("number_overrides", {}).get(number, {}))
                            overrides[origin] = value
                            try:
                                run["result"] = edit_page_text(run["result"], number, {}, number_overrides=overrides,
                                                               prefixes=trace.get("prefixes"))
                                run["number_overrides"][number] = overrides
                                st.rerun()
                            except ValueError as error:
                                st.error(str(error))
    if groups:
        st.markdown("#### Nhóm câu trả lời tự do")
        st.caption("Số câu đọc từ bài làm. Mã câu và câu hỏi chờ đối chiếu với đề gốc.")
        frame = pd.DataFrame([{"Dòng neo": group["anchor_line_id"], "Số câu": group["detected_question_number"],
                              "Câu trả lời": group["recognized_answer"], "Dòng": len(group["answer_lines"]),
                              "Cảnh báo": ", ".join(group["warnings"])} for group in groups])
        with st.form(f"{active_key}:group:{number}"):
            changed = st.data_editor(frame, hide_index=True, disabled=[column for column in frame if column != "Số câu"],
                                     column_config={"Số câu": st.column_config.TextColumn("Số câu", max_chars=3)})
            if st.form_submit_button("Lưu số câu đã sửa"):
                prior = run.setdefault("number_overrides", {}).get(number, {})
                updates = dict(prior)
                reference = {item["anchor_line_id"]: item["detected_question_number"] for item in groups}
                for row in changed.to_dict("records"):
                    key = int(row["Dòng neo"])
                    value = row["Số câu"] if pd.notna(row["Số câu"]) and row["Số câu"] else None
                    if value != reference[key]:
                        updates[key] = value
                try:
                    run["result"] = edit_page_text(run["result"], number, {}, number_overrides=updates,
                                                   prefixes=run.get("traces", {}).get(number, {}).get("prefixes"))
                    run["number_overrides"][number] = updates
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        st.download_button("Tải JSON nhóm câu trả lời", json_bytes({"page_number": number,
            "document_type": page["document_type"], "matching_status": page["matching_status"], "answers": groups}),
            "inkgrade-free-form-answers.json", "application/json", key=f"{active_key}:groups:{number}")
    rows = [{"line_id": line["line_id"], "Loại chữ": LABELS.get(line["text_type"], line["text_type"]),
             "Engine": line["ocr_engine"], "Mã câu": line["question_id"], "Bản chép": line["recognized_text"],
             "Cần duyệt": line["requires_review"], "Cảnh báo": ", ".join(line["warnings"])}
            for line in page["lines"]]
    if rows:
        with st.form(f"{active_key}:ocr:{number}"):
            table = st.data_editor(pd.DataFrame(rows), hide_index=True,
                                   disabled=[col for col in rows[0] if col != "Bản chép"])
            if st.form_submit_button("Lưu chỉnh sửa OCR"):
                try:
                    values = {int(row["line_id"]): row["Bản chép"] for row in table.to_dict("records")}
                    run["result"] = edit_page_text(run["result"], number, values,
                        number_overrides=run.get("number_overrides", {}).get(number),
                        prefixes=run.get("traces", {}).get(number, {}).get("prefixes"))
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
    with st.expander("Thời gian và thiết bị từng công đoạn"):
        st.dataframe([{"Công đoạn": key, "ms": round(value, 2),
                       "Thiết bị": page["engine_devices"].get(key, {}).get("device", "cpu / điều phối")}
                      for key, value in page["latency_ms"].items()], hide_index=True)
        if page["engine_devices"]:
            st.json(page["engine_devices"], expanded=False)
    cols = st.columns(2)
    cols[0].download_button("Tải JSON Backend", json_bytes(as_backend_recognition(run["result"])),
                            "inkgrade-backend.json", "application/json", key="backend-export")
    cols[1].download_button("Tải JSON CV", json_bytes(run["result"]), "inkgrade-cv.json",
                            "application/json", key="cv-export")


def document_tab(device):
    st.subheader("Phân tích bài làm")
    cases = list(read_case_choices())
    if (MCQ_SAMPLE / "scripted-marks-1.png").is_file() and (MCQ_SAMPLE / "english-quiz-blank.pdf").is_file():
        cases.append({"name": "Tiếng Anh · Khoanh trực tiếp (mẫu kiểm soát)",
                      "path": MCQ_SAMPLE / "scripted-marks-1.png", "mcq_reference": MCQ_SAMPLE / "english-quiz-blank.pdf",
                      "source": "Mẫu phát triển InkGrade", "note": "Đề tự soạn, nét đánh dấu tạo bằng mã, không có bài làm thật."})
    catalog = template_catalog(TEMPLATE_ROOT)
    controls, view = st.columns([1, 1.65], gap="large")
    with controls, st.container(border=True):
        document_mode = st.selectbox("Chế độ tài liệu", list(DOCUMENT_LABELS), format_func=DOCUMENT_LABELS.get)
        mode = st.radio("Nguồn bài làm", ["Mẫu có sẵn", "Tải lên"], horizontal=True)
        case = None
        submission = None
        if mode == "Mẫu có sẵn":
            case_name = st.selectbox("Mẫu demo", [item["name"] for item in cases])
            case = next((item for item in cases if item["name"] == case_name), None)
            if case:
                st.caption(case["source"])
                st.caption(case["note"])
            else:
                st.info("Thư mục dữ liệu chưa có mẫu demo khả dụng.")
        else:
            submission = st.file_uploader("Ảnh hoặc PDF bài làm", type=["png", "jpg", "jpeg", "pdf"],
                                          key="document-submission", max_upload_size=24)
        reference = st.file_uploader("PDF đề gốc", type=["pdf"], key="document-reference", max_upload_size=24)
        options = [""] + list(catalog)
        uses_template = document_mode in {"auto", "template_based_exam"}
        selected = st.selectbox("Template", options, key=f"template:{case['name'] if case else 'upload'}",
                                index=options.index(case["template"]) if case and case.get("template") in catalog else 0,
                                disabled=not uses_template,
                                format_func=lambda item: item.removeprefix("inkgrade-") if item else "Tự đối chiếu PDF / không template")
        with st.expander("Định nghĩa và hướng ảnh"):
            define = st.file_uploader("JSON định nghĩa template", type=["json"], key="template-definition",
                                      max_upload_size=1)
            ref_image = st.file_uploader("Ảnh tham chiếu đã khớp SHA-256", type=["png", "jpg", "jpeg"],
                                         key="template-reference-image", max_upload_size=24)
            rotate = st.selectbox("Xoay ảnh", [0, 90, 180, 270], format_func=lambda value: f"{value}°")
            page_number = st.number_input("Số trang cho ảnh đơn", 1, 1000, 1)
        if document_mode == MCQ_MODE:
            st.caption("Khoanh hoặc tích trên đề có phương án in. Đính kèm đề gốc để hỗ trợ tách nét mực.")
        elif not (selected or reference or define):
            st.info("Chế độ không template vẫn đọc chữ. Mã câu và liên kết đáp án cần đề gốc khớp phiên bản.")
        run_button = st.button("Chạy phân tích", type="primary", icon=":material/play_arrow:",
                               width="stretch", disabled=not (case or submission))
    request = (case["name"] if case else (submission.file_id if submission else None),
               reference.file_id if reference else None, define.file_id if define else None,
               ref_image.file_id if ref_image else None, selected, rotate, page_number, device, document_mode)
    if run_button:
        st.session_state.pop("document_run", None)
        try:
            with st.spinner("Đang chạy pipeline CV…"), TemporaryDirectory(dir=WORK) as tmp:
                root = Path(tmp)
                submitted = ([DemoPage(case["path"])] if case else
                             stage_document(submission.getvalue(), submission.name, root / "submission"))
                digest = hashlib.sha256(reference.getvalue()).hexdigest() if reference else None
                template = resolve_template(catalog, selected, digest) if uses_template else None
                if uses_template and (define or ref_image):
                    if not (define and ref_image):
                        raise ValueError("Cần cả định nghĩa JSON và ảnh tham chiếu.")
                    if selected:
                        raise ValueError("Bỏ chọn template danh mục trước khi dùng định nghĩa tải lên.")
                    custom = json.loads(define.getvalue())
                    if not isinstance(custom, dict):
                        raise ValueError("Định nghĩa JSON phải là một object.")
                    if digest and custom.get("print_pdf_sha256") != digest:
                        raise ValueError("Checksum PDF đề không khớp định nghĩa tải lên.")
                    path = root / "definition.json"
                    path.write_bytes(define.getvalue())
                    template = {"definition": path, "reference_image": stage_document(
                        ref_image.getvalue(), ref_image.name, root / "reference-image", pdf=False)[0].path}
                if document_mode == "template_based_exam" and not template:
                    raise ValueError("Chế độ template cần ảnh tham chiếu và định nghĩa khớp với đề.")
                reference_data = reference.getvalue() if reference else (
                    case["mcq_reference"].read_bytes() if case and case.get("mcq_reference") else None)
                references = (stage_document(reference_data, "original-exam.pdf", root / "original-exam")
                              if reference_data else [])
                reference_preview = references[0].path.read_bytes() if references else None
                service = runtime(CONFIG, device, CONFIG.stat().st_mtime_ns if CONFIG.exists() else 0)
                result = None
                if document_mode == MCQ_MODE or (document_mode == "auto" and template is None):
                    source_pdf = (submission.getvalue() if submission and
                                  Path(submission.name).suffix.lower() == ".pdf" else None)
                    try:
                        result = analyze_document(service, submitted, source_pdf=source_pdf, references=references,
                                                  reference_pdf=reference_data, rotate=rotate,
                                                  auto=document_mode == "auto", image_page_number=page_number)
                    except FAILURES:
                        if document_mode == MCQ_MODE:
                            raise
                        st.caption("Phân tích trắc nghiệm tự động chưa đủ bằng chứng. Đang dùng phân tích tài liệu.")
                if result is None:
                    result = run_analysis(service, submitted, root, template=template, rotate=rotate, number=page_number,
                                          document_mode=document_mode, diagnostics=True)
                st.session_state["document_run"] = request, result, reference_preview
        except FAILURES as error:
            st.error(str(error))
    with view:
        retained = st.session_state.get("document_run")
        if retained and retained[0] == request:
            if retained[1]["result"].get("mode") == MCQ_MODE:
                show_mcq(retained[1])
            else:
                show_document_result(retained[1], retained[1]["result"]["submission_id"])
            if retained[2]:
                with st.expander("PDF đề gốc · trang đầu"):
                    st.image(display_image(retained[2]), width="stretch")
        elif case:
            with st.container(border=True):
                st.markdown("**Ảnh đầu vào**")
                show_path(case["path"], max_side=650)
        else:
            st.info("Chọn mẫu hoặc tải bài làm để xem ảnh và kết quả OCR.")


def dataset_tab():
    st.subheader("Khám phá dữ liệu")
    registry = read_registry(REPO / "SOURCE_REGISTRY.csv")
    all_rows = pages(DATASET)
    review = {sample.id: sample for sample in Project(DATASET).samples()} if (DATASET / "project.sqlite3").is_file() else {}
    if not all_rows:
        st.warning(f"Chưa tìm thấy manifest dữ liệu tại {DATASET}.")
        return
    scope = st.columns(3)
    selected = scope[0].selectbox("Dataset", ["Tất cả", *sorted({row["source_id"] for row in all_rows})])
    document_type = scope[1].selectbox("Document type", ["Tất cả", *sorted({row["document_type"] for row in all_rows})])
    text_type = scope[2].selectbox("Text type", ["Tất cả", *[kind for kind in LABELS if kind != "unknown"]],
                                   format_func=lambda value: LABELS.get(value, value))
    filtered, counts, states, origins = [], Counter(), Counter(), Counter()
    for row in all_rows:
        if selected not in {"Tất cả", row["source_id"]} or document_type not in {"Tất cả", row["document_type"]}:
            continue
        uid = row["image_id"]
        sample = review.get(uid)
        if sample:
            kinds = [(box.text_type + "_text", box.origin) for box in sample.boxes]
        else:
            kinds = [(item["text_type"], item["annotation_source"]) for stage in ("imported", "auto")
                     for item in records(DATASET, stage, uid).get("annotations", [])]
        wanted = "unknown_text" if text_type == "unknown" else text_type
        if wanted != "Tất cả":
            kinds = [(kind, origin) for kind, origin in kinds
                     if ("unknown_text" if kind == "unknown" else kind) == wanted]
            if not kinds:
                continue
        filtered.append(row)
        counts.update(kind for kind, _ in kinds)
        origins.update(origin for _, origin in kinds)
        states[sample.review_state if sample else row["review_status"]] += 1
    metric_row({"Ảnh và crop": len(filtered), "Annotation": sum(counts.values()),
                "Đã duyệt": states["human_verified"]})
    left, right = st.columns([1, 1.25], gap="large")
    with left:
        st.markdown("#### Loại chữ")
        if counts:
            frame = pd.DataFrame([{"Loại chữ": LABELS.get(key, key), "Vùng": value} for key, value in counts.items()])
            st.bar_chart(frame, x="Loại chữ", y="Vùng", horizontal=True, color="#2767c2")
        st.markdown("#### Trạng thái duyệt")
        if states:
            st.dataframe([{"Trạng thái": name, "Mục": n} for name, n in states.items()], hide_index=True)
        with st.expander("Nguồn annotation"):
            st.json(dict(origins))
    with right:
        if filtered:
            lookup = {row["image_id"]: row for row in filtered}
            uid = st.selectbox("Ảnh mẫu", list(lookup), format_func=lambda key: (
                f"{lookup[key]['archive_member'].split('/')[-1]} · trang {lookup[key]['page_number']} · {key[-7:]}"))
            row = lookup[uid]
            show_path(local_path(DATASET, row["original_image"]), max_side=540)
            st.caption(f'{row["source_id"]} · {row["license"]} · {row["scope"]}')
        else:
            st.info("Bộ lọc chưa có mẫu phù hợp.")
    st.markdown("#### Nguồn và giấy phép")
    source_ids = {row["source_id"] for row in filtered} if selected != "Tất cả" else {
        row["source_id"] for row in all_rows}
    for sid in sorted(source_ids & registry.keys()):
        row = registry[sid]
        st.markdown(f'**{row["dataset_name"]}** · {row["license"]} · [Trang phát hành]({row["source_url"]})')


def auto_tab(device):
    st.subheader("Gán nhãn tự động")
    st.caption("YOLO11n, PaddleOCR và TrOCR · Nhãn đề xuất cần duyệt trước khi dùng.")
    source = st.radio("Nguồn ảnh", ["Tải ảnh", "Mẫu có sẵn"], horizontal=True, key="auto-source")
    inputs = []
    if source == "Tải ảnh":
        files = st.file_uploader("Ảnh bài làm", type=["png", "jpg", "jpeg"], accept_multiple_files=True,
                                 key="auto-files", max_upload_size=24)
        inputs = [(item.name, item) for item in files]
    else:
        cases = read_case_choices()
        available = {item["name"]: item for item in cases}
        selected = st.multiselect("Chọn tối đa 8 ảnh mẫu", list(available), max_selections=8)
        inputs = [(available[key]["path"].name, available[key]["path"]) for key in selected]
    if st.button("Gán nhãn", type="primary", disabled=not inputs, key="auto-run"):
        st.session_state.pop("auto_runs", None)
        st.session_state.pop("auto_zip", None)
        st.session_state.pop("auto_errors", None)
        if len(inputs) > 8:
            st.error("Tối đa 8 ảnh mỗi lượt.")
        else:
            progress = st.progress(0, text="Kiểm tra ảnh và model")
            results, errors = [], []
            try:
                service = runtime(CONFIG, device, CONFIG.stat().st_mtime_ns if CONFIG.exists() else 0)
                with TemporaryDirectory(dir=WORK) as tmp:
                    for index, (name, item) in enumerate(inputs, 1):
                        progress.progress((index-1)/len(inputs), text=f"Phân tích {index}/{len(inputs)} · {name}")
                        folder = Path(tmp) / str(index)
                        folder.mkdir()
                        try:
                            files = ([DemoPage(item)] if isinstance(item, Path) else stage_document(
                                item.getvalue(), name, folder, pdf=False))
                            result = run_analysis(service, files, folder, document_mode="auto")
                            if result["result"]["status"] == "failed":
                                raise ValueError("Ảnh không đọc được.")
                            results.append(result)
                        except FAILURES as error:
                            errors.append(f"{name} · {error}")
                if results:
                    st.session_state["auto_runs"] = results
                st.session_state["auto_errors"] = errors
                progress.progress(1.0, text=f"Đã xử lý {len(results)}/{len(inputs)} ảnh")
            except FAILURES as error:
                progress.empty()
                st.error(str(error))
    for error in st.session_state.get("auto_errors", []):
        st.warning(error)
    results = st.session_state.get("auto_runs", [])
    if not results:
        st.info("Dùng ảnh mẫu để thử gán nhãn hoặc tải một lô ảnh PNG/JPG.")
        return
    pages_done = [run["result"]["pages"][0] for run in results]
    lines = [line for page in pages_done for line in page["lines"]]
    metric_row({"Trang đã xử lý": len(pages_done), "Vùng đề xuất": len(lines),
                "Có bản chép": sum(bool(line["recognized_text"]) for line in lines)})
    export_col, queue_col = st.columns(2)
    if export_col.button("Chuẩn bị ZIP YOLO, COCO và OCR CSV"):
        try:
            st.session_state["auto_zip"] = pseudo_archive(results)
        except FAILURES as error:
            st.error(str(error))
    zip_data = st.session_state.get("auto_zip")
    if zip_data:
        export_col.download_button("Tải pseudo-label ZIP", zip_data, "inkgrade-pseudo.zip", "application/zip")
    if queue_col.button("Chuyển vào hàng đợi duyệt"):
        try:
            added = queue_runs(QUEUE, results)
            queue_col.success(f"Đã thêm {added} ảnh mới vào hàng đợi demo.")
        except FAILURES as error:
            st.error(str(error))
    selected = st.selectbox("Xem kết quả ảnh", range(len(results)), format_func=lambda index: f"Ảnh {index+1}")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        show_page(results[selected], pages_done[selected]["page_number"], "auto-preview")
    with right:
        if pages_done[selected]["warnings"]:
            st.caption(", ".join(pages_done[selected]["warnings"]))
        st.dataframe([{"Loại chữ": LABELS.get(line["text_type"], line["text_type"]),
                       "Engine": line["ocr_engine"], "Bản chép": line["recognized_text"],
                       "Cần duyệt": line["requires_review"]} for line in pages_done[selected]["lines"]], hide_index=True)


def review_tab():
    st.subheader("Hàng đợi kiểm duyệt")
    source = st.radio("Dự án", ["Pilot Internet", "Ảnh từ demo"], horizontal=True, key="review-project")
    root = DATASET if source == "Pilot Internet" else QUEUE
    if not (root / "project.sqlite3").is_file():
        st.info("Hàng đợi này chưa có dự án. Dùng Auto Annotation để chuyển ảnh vào hàng đợi demo.")
        return
    project = Project(root)
    outcomes = reviewed_payload(project)
    st.caption(f'{len(outcomes["pages"])} trang human-verified · Các đề xuất từ model hiển thị riêng với bản chép xác minh.')
    if outcomes["pages"]:
        st.download_button("Tải annotation đã duyệt", json_bytes(outcomes), "inkgrade-reviewed.json",
                           "application/json", key="review-download")
    render_review(project)


def _table(rows, percentages=()):
    if not rows:
        st.caption("Artifact chưa có trong thư mục kết quả hiện tại.")
        return
    frame = pd.DataFrame(rows)
    for name in percentages:
        if name in frame:
            frame[name] = frame[name].map(lambda n: f"{n:.2%}" if pd.notna(n) else "—")
    st.dataframe(frame, hide_index=True)


def benchmark_tab():
    st.subheader("Kết quả thực nghiệm")
    result = benchmarks(ARTIFACTS, DATASET, WORK)
    kind = st.segmented_control("Nhóm benchmark", ("Detection", "Recognition", "Routing", "Kiểm thử"),
                                default="Detection") or "Detection"
    if kind == "Detection":
        if result["yolo"]:
            core = {key: f"{result['yolo'][key]:.2%}" for key in ("Precision", "Recall", "F1", "mAP50–95")
                    if result["yolo"][key] is not None}
            metric_row(core)
        st.caption("IAM test · Kaggle CUDA · Checkpoint IAM-trained · Tập test nội bộ của IAM.")
        _table([result["yolo"]] if result["yolo"] else [], ("Precision", "Recall", "F1", "mAP50", "mAP50–95"))
        st.markdown("#### So sánh detector trên CVL")
        st.caption(f'CVL · {result["detector_images"] or "—"} ảnh · IoU 0,50 · CPU · '
                   f'Phạm vi hỗn hợp trong corpus, split {result["detector_splits"]}.')
        _table(result["detectors"], ("Precision", "Recall", "F1"))
        if result["confusion"]:
            st.image(str(result["confusion"]), caption="Confusion matrix từ lượt test YOLO.")
        else:
            st.caption("Artifact hiện có chưa chứa confusion matrix của lượt test YOLO.")
    elif kind == "Recognition":
        st.markdown("#### TrOCR · CVL cố định")
        st.caption("Đánh giá ngoài IAM trên manifest CVL cố định. Thời gian đo theo crop trên CPU.")
        _table(result["recognizers"], ("CER", "WER", "Exact Match"))
        if aux := result["auxiliary"]:
            st.markdown("#### ClozeForm · OCR phụ trợ")
            st.caption(f'{aux["samples"]} crop ở split test do nguồn công bố. Mẫu con theo tên tệp, thiếu ID người viết.')
            _table([{"Số crop": aux["samples"], "CER": aux["cer"], "WER": aux["wer"],
                     "Exact Match": aux["exact_match"]}], ("CER", "WER", "Exact Match"))
        if result["failures"]:
            st.image(str(result["failures"]), caption="Lỗi TrOCR đối chiếu transcript do nhà phát hành ClozeForm cung cấp.")
    elif kind == "Routing":
        st.markdown("#### Printed Text Routing")
        st.caption("Development · Đề trắng nội bộ với text layer từ PDF gốc.")
        _table(result["routing"], ("CER", "WER"))
    else:
        st.markdown("#### Kiểm thử phần mềm")
        _table(result["software"])
        if (path := WORK / "reports/real-smoke.json").is_file():
            st.json(json.loads(path.read_text(encoding="utf-8")), expanded=False)
    st.caption("Pilot Internet vẫn đang chờ duyệt và chưa có điểm đánh giá bài thi độc lập.")
    with st.expander("Tệp kết quả được đọc"):
        st.write(result["sources"])


def main():
    st.set_page_config(page_title="InkGrade AI · Computer Vision", page_icon=":material/document_scanner:",
                       layout="wide", initial_sidebar_state="expanded")
    WORK.mkdir(parents=True, exist_ok=True)
    st.markdown(STYLE, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown("### Môi trường")
        devices = get_devices()
        device = st.selectbox("Thiết bị inference", devices,
                              format_func=lambda value: "CPU" if value == "cpu" else value.upper())
        st.caption("CUDA khả dụng" if len(devices) > 1 else "CUDA chưa khả dụng trong môi trường này")
        with st.expander("Đường dẫn đang dùng"):
            st.code(str(CONFIG), language=None)
            st.code(str(DATASET), language=None)
            st.code(str(WORK), language=None)
    st.markdown('<header class="ink-hero"><div class="ink-brand"><div class="ink-icon" aria-hidden="true">IG</div>'
                '<div><h1>InkGrade AI</h1><p>Computer Vision · Đọc và kiểm duyệt bài làm viết tay</p>'
                '</div></div></header>', unsafe_allow_html=True)
    tabs = st.tabs(TABS, key="cv-tabs", on_change="rerun")
    actions = (lambda: release_tab(ARTIFACTS, WORK, Path(__file__).with_name("CV_RELEASE_MANIFEST.json")),
               lambda: document_tab(device), dataset_tab, lambda: auto_tab(device), review_tab, benchmark_tab)
    for tab, action in zip(tabs, actions, strict=True):
        if tab.open:
            with tab:
                action()


if __name__ == "__main__":
    main()
