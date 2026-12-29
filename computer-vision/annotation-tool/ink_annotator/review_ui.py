"""Shared Streamlit review form used by Ink Annotator and the CV demo."""
from dataclasses import replace

import cv2
import pandas as pd
import streamlit as st

from .exam_templates import template_link
from .exporters import annotate_image
from .imaging import read_image
from .quality import inspect
from .review import save_review
from .schema import COLORS, DEFAULT_CLASSES, REGION_ROLES, TASKS, TEXT_TYPES, class_map


def render_review(project, samples=None):
    samples = project.samples() if samples is None else samples
    metadata = project.metadata()
    classes = class_map(metadata["classes"])
    threshold = metadata["confidence_threshold"]
    overlap = metadata["duplicate_iou"]
    internet_review = metadata.get("internet_review", False)
    c1, c2, c3, c4 = st.columns([2, 1.2, 1.4, 1.6])
    query = c1.text_input("Tìm ảnh theo tên hoặc ID")
    split = c2.selectbox("Tập dữ liệu", ["Tất cả", "train", "valid", "test"])
    filters = ["Tất cả", "Chờ duyệt", "Confidence thấp", "Có lỗi QA", "Đã duyệt"]
    if internet_review:
        filters += ["Detector bất đồng", "Có thể bỏ sót", "Đã từ chối"]
    state = c3.selectbox("Hàng đợi", filters)
    review_threshold = c4.slider("Ngưỡng confidence", 0., 1., threshold, .01)
    visible = {}
    low_codes = {"low_confidence", "low_text_confidence"}
    for sample in samples:
        if query.lower() not in sample.id.lower() or (split != "Tất cả" and split != sample.split):
            continue
        issues = inspect(sample, classes, review_threshold, overlap)
        codes = {entry["code"] for entry in issues}
        pending = (not sample.boxes and not sample.reviewed_empty) or any(
            b.review_status != "approved" for b in sample.boxes
        )
        rejected = internet_review and sample.review_state == "rejected"
        if internet_review:
            pending = sample.review_state not in {"human_verified", "rejected"}
        matches = {"Tất cả": True, "Chờ duyệt": pending, "Đã duyệt": not pending,
                   "Có lỗi QA": bool(codes), "Confidence thấp": bool(codes & low_codes),
                   "Detector bất đồng": bool(codes & {"detector_disagreement", "paddle_detector_disagreement"}),
                   "Đã từ chối": rejected}
        matches["Có thể bỏ sót"] = bool(codes & {"missing_detection_candidate", "image_without_annotation",
                                                "no_handwriting_detected", "answer_region_unconfirmed",
                                                "unassigned_answer_line", "detector_disagreement"})
        matches["Đã duyệt"] &= not rejected
        if matches[state]:
            visible[sample.id] = sample
    if not visible:
        st.info("Không có ảnh phù hợp với bộ lọc.")
        return
    selected = st.selectbox(f"Ảnh trong hàng đợi ({len(visible):,})", list(visible))
    sample = visible[selected]
    rejected = internet_review and sample.review_state == "rejected"
    image_col, edit_col = st.columns([1.05, 1])
    with image_col:
        image, _ = read_image(project.root / sample.image_path)
        show_boxes = st.toggle("Hiện nhãn", value=True) if internet_review else True
        preview = annotate_image(image, sample.boxes, classes) if show_boxes else image
        st.image(cv2.cvtColor(preview, cv2.COLOR_BGR2RGB), width="stretch")
        if internet_review:
            st.caption(f"{sample.review_state} · {sample.dataset} · trang {sample.page_number}")
        st.caption(f"{sample.width} × {sample.height} px · {sample.split} · {sample.writer_id or 'Chưa có ID người viết'}")
        legend = " ".join(f"<span style='white-space:nowrap;color:{COLORS.get(name, '#0891B2')}'>●</span> {name}"
                          for name in DEFAULT_CLASSES.values() if name in classes.values())
        st.markdown(legend, unsafe_allow_html=True)
    with edit_col:
        st.subheader("Bounding box")
        st.caption("Tọa độ XYXY theo pixel. Dùng hàng cuối để thêm box, hoặc chọn hàng và dùng nút xóa của bảng.")
        class_key = "class"
        fields = ["id", class_key, "x0", "y0", "x1", "y1", "text_type", "region_role", "question_id", "ground_truth_text",
                  "recognized_text", "confidence", "text_confidence", "review_status"]
        if internet_review:
            fields.extend(["answer_status", "annotation_decision"])
        rows = []
        for index, box in enumerate(sample.boxes, 1):
            rows.append(dict(zip(fields, [index, classes.get(box.class_id), *box.xyxy,
                                          box.text_type, box.region_role, box.question_id,
                                          box.ground_truth_text, box.recognized_text, box.confidence,
                                          box.text_confidence, box.review_status])))
            if internet_review:
                rows[-1]["answer_status"] = box.answer_status
                rows[-1]["annotation_decision"] = "keep"
        frame = pd.DataFrame(rows, columns=fields).astype({
            "id": "Int64", "x0": "float64", "y0": "float64", "x1": "float64", "y1": "float64",
            "confidence": "float64", "text_confidence": "float64",
            **{key: "string" for key in fields if key not in {"id", "x0", "y0", "x1", "y1", "confidence", "text_confidence"}},
        })
        edited = st.data_editor(frame, hide_index=True, num_rows="dynamic", width="stretch",
                                key=f"edit:{project.root}:{sample.id}:{sample.revision}",
                                column_config={"id": None, "class": st.column_config.SelectboxColumn(
                                    "Class", options=list(classes.values()), required=True),
                                    "text_type": st.column_config.SelectboxColumn("Loại chữ", options=TEXT_TYPES),
                                    "region_role": st.column_config.SelectboxColumn("Vai trò vùng", options=REGION_ROLES),
                                    "ground_truth_text": "Bản chép xác minh", "recognized_text": "OCR đề xuất",
                                    "answer_status": st.column_config.SelectboxColumn("Tình trạng trả lời",
                                        options=["unknown", "answered", "blank", "crossed_out", "unreadable"]),
                                    "annotation_decision": st.column_config.SelectboxColumn("Quyết định dòng",
                                        options=["keep", "approve", "reject"],
                                        help="keep giữ trạng thái, approve duyệt dòng, reject loại dòng theo ID."),
                                    "confidence": "Điểm detector", "text_confidence": "Điểm OCR",
                                    "review_status": "Trạng thái"},
                                disabled=["id", "recognized_text", "confidence", "text_confidence", "review_status"])
        key = f"link:{project.root}:{sample.id}:{sample.revision}"
        with st.expander("Liên kết với đề gốc"):
            if sample.exam_id:
                st.caption(f"{sample.exam_id} · {sample.template_version} · trang {sample.page_number} · "
                           f"câu {', '.join(sample.question_ids or [])}")
            definition = st.text_input("Đường dẫn JSON định nghĩa đề", value=sample.template_definition_path or "",
                                       key=f"{key}:definition")
            submission = st.text_input("Mã bài làm ẩn danh", value=sample.submission_id or "", key=f"{key}:submission")
        coverage = set(sample.complete_tasks)
        options = sorted(TASKS if sample.annotation_level == "exam" else
                         {"text-detection", "text-classification", "text-line", "recognition"} | coverage)
        with st.expander("Coverage đã kiểm tra cho ảnh"):
            st.caption("Chỉ chọn tác vụ đã kiểm tra đủ nhãn trên ảnh. Coverage được lưu khi xác nhận.")
            checked_tasks = st.multiselect("Tác vụ", options, default=sorted(coverage), key=f"{key}:coverage")
        problems = inspect(sample, classes, review_threshold, overlap)
        if problems:
            with st.expander(f"Vấn đề QA ({len(problems)})"):
                st.dataframe(pd.DataFrame(problems), hide_index=True, width="stretch")
        retained_count = len(edited)
        if internet_review and "annotation_decision" in edited:
            retained_count -= int(edited["annotation_decision"].eq("reject").sum())
        if not retained_count:
            confirmed_empty = st.checkbox("Xác nhận ảnh không chứa đối tượng cần gán nhãn")
        else:
            confirmed_empty = True
        save_col, approve_col = st.columns(2)
        save = save_col.button("Lưu nháp")
        approve = approve_col.button("Xác nhận annotation", type="primary", disabled=not confirmed_empty)
        if internet_review and st.button("Từ chối trang", disabled=rejected):
            try:
                project.update(replace(sample, review_state="rejected", complete_tasks=[]))
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if save or approve:
            try:
                clean = edited.astype(object).where(pd.notna(edited), None)
                linkage = template_link(definition, submission) if definition.strip() else {}
                if approve and set(checked_tasks) != coverage:
                    linkage["complete_tasks"] = checked_tasks
                save_review(project, sample, clean.to_dict("records"), classes, review_threshold, overlap, approve,
                            linkage=linkage)
                st.toast("Đã lưu annotation.")
                st.rerun()
            except (TypeError, ValueError, OSError) as error:
                st.error(str(error))
