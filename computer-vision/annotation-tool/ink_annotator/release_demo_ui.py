"""Streamlit release tab sharing the same upload, inference and review contract as the CLI."""
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

import cv2
import streamlit as st
from jsonschema import ValidationError

from .cv_release import MCQ, WRITTEN, FREE_FORM, FREE_MCQ, InputDocument, ReleaseRequest, ReleaseService
from .demo_workflow import MAX_DOCUMENT_PAGES, image_from_bytes
from .release_demo_support import EXAM_SUITE, FOCUSED_MCQ_CACHE, HANDWRITING_AUDIT, demo_request, demo_result, load_catalog, overlay
from .release_review import ReviewLedger


MODE_LABELS = {MCQ: "Trắc nghiệm có đề gốc", WRITTEN: "Bài viết theo template",
               FREE_FORM: "Bài viết tay tự do", FREE_MCQ: "Trắc nghiệm không đề gốc · thử nghiệm"}
FILE_TYPES = ["pdf", "png", "jpg", "jpeg"]
OCR_STATUS = {"not_routed": "Chưa đủ bằng chứng để chọn OCR", "empty_output": "OCR trả chuỗi rỗng",
              "inference_failed": "OCR báo lỗi khi chạy", "engine_unavailable": "Thiếu OCR engine",
              "recognized": "Có bản chép OCR"}
ANSWER_EVIDENCE = {"unresolved": "Chưa xác định được vùng trả lời", "mapping_uncertain": "Chưa khớp vùng với câu",
                   "recognized": "Có bản chép OCR", "blank_candidate": "Nghi bỏ trống",
                   "ocr_failed": "OCR gặp lỗi", "ocr_empty": "OCR trả chuỗi rỗng",
                   "ink_without_handwriting_detection": "Có nét mực, chưa tìm được dòng đủ tin cậy",
                   "incomplete_or_conflicting_lines": "Các dòng thiếu dữ liệu hoặc mâu thuẫn"}


@st.cache_resource(show_spinner=False)
def service_for(manifest_path, manifest_digest, work):
    import torch

    torch.set_num_threads(3)
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    return ReleaseService(manifest, Path(work))


def file_input(widget):
    return InputDocument(widget.name, widget.getvalue()) if widget else None


def fingerprint(request):
    values = [request.exam_id, request.document_type, request.submission_digest,
              request.original.digest if request.original else None,
              request.reference_raster.digest if request.reference_raster else None, request.template_metadata]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode("utf-8")).hexdigest()


def retry_without_original():
    st.session_state["cv-rc-mode"] = FREE_MCQ
    st.session_state["cv-rc-retry-unpaired"] = True


def ordered_uploads(files):
    if len(files) > MAX_DOCUMENT_PAGES:
        st.error(f"Mỗi bài tối đa {MAX_DOCUMENT_PAGES} trang, tính cả các trang trong PDF.")
        return ()
    if len(files) < 2:
        return tuple(files)
    ordered = sorted(files, key=lambda file: [int(part) if index % 2 else part
                                              for index, part in enumerate(re.split(r"([0-9]+)", file.name.casefold()))])
    widget_id = hashlib.sha256(json.dumps([file.file_id for file in ordered]).encode("utf-8")).hexdigest()
    st.caption("Tệp được xếp theo tên. Sửa cột Thứ tự nếu cần. Các trang trong từng PDF giữ thứ tự gốc.")
    ranks = st.data_editor(
        [{"Thứ tự": index, "Tệp bài làm": file.name} for index, file in enumerate(ordered, 1)],
        key=f"cv-rc-order:{widget_id}", hide_index=True, disabled=["Tệp bài làm"],
        column_config={"Thứ tự": st.column_config.NumberColumn(min_value=1, max_value=len(ordered), step=1,
                                                               required=True)},
    )
    order = [row["Thứ tự"] for row in ranks]
    if set(order) != set(range(1, len(ordered)+1)):
        st.warning("Mỗi tệp cần một số thứ tự riêng.")
        return ()
    return tuple(file for _, file in sorted(zip(order, ordered, strict=True), key=lambda item: item[0]))


def detected_number(question):
    raw = question["raw_prediction"]
    return raw.get("detected_question_number") if isinstance(raw, dict) else None


def handwriting_diagnostics(page, bundle, image):
    with st.expander("Chẩn đoán chữ viết tay theo công đoạn"):
        if page.get("latency_ms"):
            st.dataframe([{"Công đoạn": name, "ms": round(ms, 2)} for name, ms in page["latency_ms"].items()], hide_index=True)
        if bundle and image:
            trace = bundle["trace"]
            stage = st.radio("Lớp chẩn đoán", ("Phát hiện thô", "Sau lọc", "Nét mực trong vùng đáp án", "Crop OCR"),
                             horizontal=True, key=f"rc-diagnostic:{page['page_id']}")
            if stage == "Crop OCR":
                crops = bundle["crops"]
                if crops:
                    names = {"line": "OCR cả dòng", "number": "Số câu", "answer": "Phần chữ sau số câu"}
                    selected = st.selectbox("Chọn crop", list(crops), format_func=lambda k: (
                        f"{names[k.split(':')[0]]} · dòng {k.split(':')[1]}"))
                    st.image(crops[selected], width=430)
                else:
                    st.info("Trang chưa có crop được gửi tới OCR.")
            else:
                if stage == "Phát hiện thô":
                    rows = [{**row, "source": name} for name, values in trace.get("raw", {}).items() for row in values]
                elif stage == "Sau lọc":
                    rows = trace.get("filtered", [])
                else:
                    rows = [{**candidate, "question_id": region["question_id"], "added_pixels": region["added_pixels"]}
                            for region in trace.get("template_ink", ()) for candidate in (region["candidates"] or [
                                {"bbox": region["bbox"], "decision": "no_coherent_added_ink_line"}])]
                visual = image_from_bytes(image)
                for row in rows:
                    if row.get("bbox"):
                        x, y, r, b = map(round, row["bbox"])
                        color = (45, 90, 220) if row.get("source", "").startswith("yolo") else (160, 110, 30)
                        cv2.rectangle(visual, (x, y), (r-1, b-1), color, max(2, visual.shape[1]//600))
                st.image(cv2.cvtColor(visual, cv2.COLOR_BGR2RGB), width=530)
                if rows:
                    st.dataframe([{**row, "bbox": str(row.get("bbox"))} for row in rows], hide_index=True)
                if stage == "Sau lọc" and trace.get("discarded"):
                    st.markdown("**Vùng bị loại hoặc thay thế**")
                    st.dataframe([{**row, "bbox": str(row["bbox"])} for row in trace["discarded"]], hide_index=True)
        if page.get("ocr_lines"):
            st.markdown("**OCR và liên kết vùng đáp án**")
            st.dataframe([{"Dòng": i, "ID câu": row.get("question_id"), "Engine": row.get("engine"),
                           "Trạng thái OCR": OCR_STATUS.get(row.get("ocr_status")), "OCR gốc": row.get("raw_ocr"),
                           "Bản chuẩn hóa": row.get("normalized_ocr"), "Điểm token": row.get("token_score"),
                           "Điểm phát hiện": row.get("detection_confidence"), "BBox": str(row["bbox_xyxy"]),
                           "Lý do": ", ".join(row.get("reasons", []))}
                          for i, row in enumerate(page["ocr_lines"], 1)], hide_index=True)
        numbers = page.get("question_number_evidence", {})
        if numbers:
            st.markdown("**Đối chiếu OCR số câu**")
            st.dataframe([{"Dòng": key, "OCR cả dòng": row.get("line_candidate"), "TrOCR crop số": row.get("trocr"),
                           "PaddleOCR crop số": row.get("paddle"), "Ứng viên": row.get("candidate"),
                           "Lý do": row.get("reason")} for key, row in numbers.items()
                          if row.get("bbox") or row.get("line_candidate")], hide_index=True)
            if page.get("unassigned_handwriting_line_ids"):
                st.caption("Dòng chưa liên kết · " + ", ".join(map(str, page["unassigned_handwriting_line_ids"])))


def save_correction(ledger, reviewer, correction):
    try:
        ledger.revise(actor=reviewer, prediction_sha256=ledger.prediction_sha256,
                      expected_revision=len(ledger.export()["review_revisions"]), request_id=uuid4().hex,
                      corrections=[correction])
        st.success("Đã lưu một lượt duyệt riêng.")
    except (TypeError, ValueError, KeyError) as problem:
        st.error(str(problem))


def review_detected_question(ledger, page):
    candidates = page["questions"]
    chosen = st.selectbox("Câu cần duyệt", range(len(candidates)), format_func=lambda k: (
        f"Câu {candidates[k]['question_id'] or detected_number(candidates[k]) or 'chưa rõ'} · mục {k+1}"),
        key=f"rc-choice:{page['page_id']}")
    q = candidates[chosen]
    token = q["candidate_id"]
    with st.form(f"cv-rc-review-form:{token}"):
        reviewer = st.text_input("Tên người duyệt", key=f"rc-reviewer:{token}")
        qid = st.text_input("Mã câu đã xác nhận", value=q["question_id"] or "", key=f"rc-qid:{token}")
        action = st.selectbox("Quyết định", ("needs_review", "verified", "rejected"),
                              format_func={"needs_review": "Cần xem lại", "verified": "Xác nhận", "rejected": "Từ chối"}.get)
        answer_state = st.radio("Tình trạng câu", ("answered", "blank"), horizontal=True,
                                format_func={"answered": "Đã trả lời", "blank": "Bỏ trống"}.get)
        if q["question_type"] == "multiple_choice":
            response = st.selectbox("Đáp án do người duyệt ghi", ("", "A", "B", "C", "D"))
        else:
            response = st.text_area("Bản chép do người duyệt ghi", value=q["raw_recognized_answer"] or "")
        blank_ok = st.checkbox("Tôi đã kiểm tra trực tiếp và xác nhận câu bỏ trống")
        note = st.text_input("Ghi chú")
        submitted = st.form_submit_button("Lưu lượt duyệt")
    if submitted:
        save_correction(ledger, reviewer, {"candidate_id": token, "disposition": action, "question_id": qid,
                        "answer_state": answer_state, "answer": response if answer_state == "answered" else None,
                        "note": note, "blank_confirmed": blank_ok})


def correction_panel(prediction, page):
    mcq = prediction["document_type"] in {MCQ, FREE_MCQ}
    if not page["questions"] and not mcq:
        st.info("Trang chưa có câu để xác nhận. Kiểm tra đề gốc hoặc chất lượng ảnh.")
        return
    doc_id = prediction["document_id"]
    ledger_key = f"rc-review:{doc_id}"
    if ledger_key not in st.session_state:
        st.session_state[ledger_key] = ReviewLedger(prediction)
    ledger = st.session_state[ledger_key]
    st.caption("Duyệt cục bộ trong phiên demo. JSON lưu riêng dự đoán, chỉnh sửa và lịch sử duyệt.")
    if page["questions"]:
        review_detected_question(ledger, page)
    if mcq:
        with st.expander("Bổ sung câu bị bỏ sót"):
            with st.form(f"cv-rc-missing:{page['page_id']}"):
                reviewer = st.text_input("Người xác nhận câu bổ sung")
                qid = st.text_input("Số câu trên ảnh")
                answer = st.selectbox("Dấu chọn quan sát được", ("", "A", "B", "C", "D", "Bỏ trống"))
                checked = st.checkbox("Tôi đã đối chiếu câu và dấu bút trên ảnh")
                if st.form_submit_button("Lưu câu bổ sung"):
                    if not checked or not answer:
                        st.error("Chọn đáp án và xác nhận đã đối chiếu ảnh.")
                    else:
                        blank = answer == "Bỏ trống"
                        save_correction(ledger, reviewer, {"manual_page_id": page["page_id"], "disposition": "verified",
                                        "question_id": qid.strip(), "answer_state": "blank" if blank else "answered",
                                        "answer": None if blank else answer, "blank_confirmed": blank})
    export = ledger.export()
    if mcq and export["verified_answers"]:
        st.dataframe([{"Câu đã xác nhận": row["question_id"], "Đáp án": row["answer"] or "Bỏ trống"}
                      for row in export["verified_answers"]], hide_index=True)
    st.download_button("Tải JSON đã xác nhận", json.dumps(export, ensure_ascii=False, indent=2),
                       f"{doc_id}-review.json", "application/json", disabled=not export["verified_answers"],
                       key=f"rc-review-export:{page['page_id']}")
    if export["review_revisions"]:
        with st.expander("Lịch sử duyệt"):
            st.json(export["review_revisions"], expanded=False)


def show_release(run, archived):
    result = run["result"]
    mcq = result["document_type"] in {MCQ, FREE_MCQ}
    st.caption(f"{result['release_id']} · {result['processing_time_ms']/1000:.2f} s · "
               + ("Kết quả inference đã lưu của mẫu demo" if archived else "Inference vừa chạy"))
    if result["experimental"]:
        st.warning("Trắc nghiệm thiếu đề gốc. Đối chiếu các dấu khoanh gợi ý với ảnh. "
                   "Dấu tích, dấu hủy và câu thiếu số vẫn cần kiểm tra trực tiếp.")
    for problem in result["processing_errors"]:
        if problem["code"] == "submission_page_limit_exceeded":
            st.warning(f"Bài làm có quá {MAX_DOCUMENT_PAGES} trang, tính cả các trang trong PDF.")
        else:
            st.warning(problem["stage"] + " · " + problem["code"])
    if result["pages"]:
        index = st.selectbox("Trang", range(len(result["pages"])), format_func=lambda k: f"Trang {k+1}",
                             key=f"rc-page:{result['document_id']}")
        page = result["pages"][index]
        if source := page.get("source_document"):
            st.caption(f"Tệp {source['file_index']} · {source['filename']} · trang {source['page_number']} trong tệp")
        images = run["previews"].get(page["page_number"], {})
        for problem in page["processing_errors"]:
            if problem["code"] == "registration_failed":
                st.warning("Không căn được trang bài làm với đề gốc. Kiểm tra thứ tự trang và dùng bản sạch "
                           "có cùng bố cục in. PDF đã dàn lại có thể đúng mã đề nhưng lệch vị trí chữ.")
            else:
                st.warning(problem["stage"] + " · " + problem["code"])
        if page["review_reasons"]:
            st.caption(", ".join(page["review_reasons"]))
        lines = page["ocr_lines"] or page.get("original_ocr_lines", [])
        if lines:
            with st.expander("Văn bản OCR và đề gốc"):
                st.dataframe([{"Văn bản": row.get("text"), "Engine": row.get("engine", page.get("layout_source")),
                               "Confidence OCR": row.get("confidence")} for row in lines], hide_index=True)
        if page["questions"] and mcq:
            states = {"answered": "Một lựa chọn dự đoán", "blank": "Nghi bỏ trống", "multiple_selected": "Nhiều lựa chọn dự đoán",
                      "ambiguous": "Dấu bút mơ hồ", "unknown": "Chưa đủ bằng chứng"}
            st.dataframe([{"Câu": q["question_id"] or "Chưa đọc được", "Nội dung": q["question_text"] or "",
                           "Model gợi ý": ", ".join(q["resolved_prediction"]["selected_options"]),
                           "Đã hủy": ", ".join(q["resolved_prediction"]["canceled_options"]),
                           "Mơ hồ": ", ".join(q["resolved_prediction"]["ambiguous_options"]),
                           "Trạng thái": states[q["resolved_prediction"]["answer_state"]]}
                          for q in page["questions"]], hide_index=True)
        elif page["questions"]:
            st.dataframe([{"ID câu": q["question_id"], "Số câu đọc được": detected_number(q),
                           "Nội dung": q["question_text"], "OCR": q["raw_recognized_answer"],
                           "Chọn": ", ".join(q["resolved_prediction"]["selected_options"]),
                           "Đã hủy": ", ".join(q["resolved_prediction"]["canceled_options"]),
                           "Mơ hồ": ", ".join(q["resolved_prediction"]["ambiguous_options"]),
                           "Trạng thái": q["resolved_prediction"]["answer_state"],
                           "Bằng chứng chữ viết": ANSWER_EVIDENCE.get(q["raw_prediction"].get("answer_evidence"))
                           if isinstance(q["raw_prediction"], dict) else None,
                           "Lý do duyệt": ", ".join(q["review_reasons"])} for q in page["questions"]], hide_index=True)
        if page["questions"]:
            with st.expander("Confidence và lý do cần duyệt theo câu"):
                st.json([{"question_id": q["question_id"], "review_reasons": q["review_reasons"], **q["confidence"]}
                         for q in page["questions"]], expanded=False)
        if images.get("submission"):
            show_raw = st.checkbox("Hiện vùng OCR thô", key=f"rc-show-raw:{page['page_id']}") if mcq else True
            shown_page = page if show_raw else {**page, "ocr_lines": []}
            st.image(overlay(images["submission"], shown_page), caption="Layout và bounding box trên bài làm", width=530)
            st.caption("Xanh dương · Câu hỏi | Xanh lá · Phương án | Vàng · Vùng trả lời | Tím · Vùng OCR và vùng khác")
            with st.expander("Ảnh bài làm gốc"):
                st.image(images["submission"], width=530)
        if images.get("original"):
            with st.expander("Ảnh đề gốc"):
                st.image(images["original"], width=530)
        if page.get("handwriting_pipeline_revision"):
            handwriting_diagnostics(page, run.get("traces", {}).get(page["page_number"]), images.get("submission"))
        correction_panel(result, page)
    st.download_button("Tải JSON dự đoán gốc", json.dumps(result, ensure_ascii=False, indent=2),
                       f"{result['document_id']}.json", "application/json", key=f"rc-prediction:{result['document_id']}")


def release_tab(artifacts, work, manifest_path):
    st.subheader("Phân tích và duyệt bài làm")
    if not manifest_path.is_file():
        st.warning("Chưa tìm thấy CV_RELEASE_MANIFEST.json.")
        return
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    left, right = st.columns([1, 1.75], gap="large")
    request, picked = None, None
    with left, st.container(border=True):
        kind = st.radio("Nguồn tài liệu", ("Mẫu release", "Tải bài mới"), horizontal=True, key="cv-rc-source")
        if kind == "Mẫu release":
            catalog = load_catalog(artifacts)
            if catalog:
                groups = ("Tất cả", "Đề và bài làm thật", "Đối chứng theo template")
                group = st.radio("Bộ mẫu", groups, horizontal=True, key="cv-rc-catalog-filter")
                if group != groups[0]:
                    catalog = {key: case for key, case in catalog.items()
                               if bool(case.get("real_exam") or key in {"free-form", "crossed-out"}) == (group == groups[1])}
            if catalog:
                picked = st.selectbox("Chọn dạng bài demo", list(catalog), format_func=lambda k: catalog[k]["name"])
                request = demo_request(catalog[picked])
                st.caption(MODE_LABELS[request.document_type])
                st.caption(catalog[picked]["note"])
                if catalog[picked].get("source_url"):
                    st.link_button("Mở nguồn dữ liệu", catalog[picked]["source_url"])
            else:
                st.info("Chưa có mẫu demo trên ổ dữ liệu.")
        else:
            selected = st.selectbox("Dạng tài liệu", list(MODE_LABELS), format_func=MODE_LABELS.get, key="cv-rc-mode")
            exam = st.text_input("Mã đề", key="cv-rc-exam")
            uploads = st.file_uploader("Ảnh hoặc PDF của một bài làm", type=FILE_TYPES, accept_multiple_files=True,
                                       key="cv-rc-submission", max_upload_size=24,
                                       help=f"Có thể chọn nhiều tệp. Mỗi bài tối đa {MAX_DOCUMENT_PAGES} trang.")
            submissions = ordered_uploads(uploads)
            original = None
            if selected != FREE_MCQ:
                original = st.file_uploader("Đề gốc", type=[*FILE_TYPES, "txt"] if selected == FREE_FORM else FILE_TYPES,
                                            key=f"cv-rc-original:{selected}", max_upload_size=24,
                                            help="Dùng bản sạch giữ đúng bố cục in và thứ tự trang." if selected == MCQ else None)
            metadata = None
            reference = None
            valid_metadata = True
            if selected in {WRITTEN, MCQ, FREE_FORM}:
                label = "JSON danh sách câu hỏi đề gốc" if selected == FREE_FORM else "JSON định nghĩa template"
                attachment = st.file_uploader(label, type=["json"], key=f"cv-rc-metadata:{selected}", max_upload_size=1)
                reference = st.file_uploader("Ảnh tham chiếu của template viết", type=["png", "jpg", "jpeg"],
                                             key="cv-rc-ref", max_upload_size=24) if selected == WRITTEN else None
                if attachment:
                    try:
                        metadata = json.loads(attachment.getvalue())
                    except (UnicodeDecodeError, ValueError):
                        st.error("JSON định nghĩa không hợp lệ.")
                        valid_metadata = False
            if submissions and exam.strip() and valid_metadata:
                request = ReleaseRequest(exam.strip(), selected, tuple(file_input(file) for file in submissions), file_input(original),
                                         metadata, file_input(reference))
        run_button = st.button("Chạy phân tích CV", type="primary", disabled=request is None, key="cv-rc-run")
    request_key = fingerprint(request) if request else None
    retry = st.session_state.pop("cv-rc-retry-unpaired", False)
    if request and (run_button or (retry and request.document_type == FREE_MCQ)):
        try:
            with st.spinner("Đang chạy CV và chuẩn bị kết quả duyệt…"):
                service = service_for(manifest_path, hashlib.sha256(raw).hexdigest(), work/"release-temp")
                st.session_state["rc-current"] = (request_key, service.run(request, diagnostics=True))
        except (RuntimeError, ValueError, OSError, ValidationError) as problem:
            st.error(str(problem))
    with right:
        retained = st.session_state.get("rc-current")
        cached = None
        if retained and retained[0] == request_key:
            if kind == "Tải bài mới" and request.document_type == MCQ:
                failed_pages = [str(page["page_number"]) for page in retained[1]["result"]["pages"]
                                if any(problem["code"] == "registration_failed" for problem in page["processing_errors"])]
                if failed_pages:
                    st.warning(f"Không căn được trang {', '.join(failed_pages)}. Bạn có thể chạy lại toàn bộ bài "
                               "ở chế độ thử nghiệm và duyệt các đáp án gợi ý.")
                    st.button("Chạy lại không dùng đề gốc", key="cv-rc-retry", on_click=retry_without_original,
                              help="Dùng lại các tệp bài làm và thứ tự trang hiện tại.")
            show_release(retained[1], archived=False)
        elif picked:
            cache_release = HANDWRITING_AUDIT if request.document_type in {WRITTEN, FREE_FORM} else "cv-release-rc1"
            if catalog[picked].get("real_exam") and (artifacts/EXAM_SUITE/"demo-results"/picked).is_dir():
                cache_release = EXAM_SUITE
            cache = artifacts/cache_release/"demo-results"
            focused = artifacts/EXAM_SUITE/FOCUSED_MCQ_CACHE
            if request.document_type == FREE_MCQ and (focused/picked/"result.json").is_file():
                cache = focused
            cached = demo_result(cache, catalog[picked], manifest["release_id"])
            if cached:
                show_release(cached, archived=True)
        if not (retained and retained[0] == request_key) and cached is None:
            st.info("Chọn mẫu hoặc tải tài liệu để xem bố cục và bản nhận dạng.")
