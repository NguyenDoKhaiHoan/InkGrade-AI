"""Streamlit rendering and accountable answer editing for direct MCQ."""
import json
from uuid import uuid4

import cv2
import pandas as pd
import streamlit as st

from .demo_workflow import image_from_bytes
from .mcq_marks import STATES
from .multiple_choice import PALETTE, overlay, review_answers


DISPLAY_ROLES = {"printed_text": "Chữ in", "handwritten_text": "Ghi chú viết tay",
                 "question_region": "Câu hỏi", "option_region": "Phương án",
                 "selection_mark": "Dấu chọn", "cross_out_mark": "Dấu gạch bỏ", "unknown": "Chưa rõ"}
DISPLAY_STATES = {"answered": "Đã chọn", "blank": "Bỏ trống", "multiple_selected": "Chọn nhiều",
                  "ambiguous": "Chưa rõ lựa chọn cuối", "unknown": "Thiếu bằng chứng"}


def show_mcq(run):
    result = run["result"]
    key = result["document_id"]
    number = st.selectbox("Trang", [item["page_number"] for item in result["pages"]], key=f"{key}:page")
    page = next(item for item in result["pages"] if item["page_number"] == number)
    cards = st.columns(3)
    cards[0].metric("Mã đề", page["exam_code"] or "Chưa đọc")
    cards[1].metric("Câu nhận diện", page["question_count"])
    cards[2].metric("Câu cần duyệt", sum(item["answer"]["requires_review"] for item in page["questions"]))
    declared = page["declared_question_count"]
    evidence = {"registered_difference": "Đề gốc đã căn chỉnh", "image_only": "Phân tích mực từ ảnh"}
    st.caption(f"Trang in {page['printed_page_number'] or 'chưa đọc'} · Số câu khai báo {declared or 'chưa đọc'} · "
               f"{evidence[page['ink_evidence']]} · {page['latency_ms']['total']:,.0f} ms")
    if page["requires_review"]:
        st.warning("Có vùng hoặc câu cần xác minh trước khi dùng.")
    st.markdown("##### Đáp án nhận diện")
    if page["questions"]:
        reverse = {value: key for key, value in DISPLAY_STATES.items()}
        table = pd.DataFrame([{"Câu": row["question_number"], "Kết quả": DISPLAY_STATES[row["answer"]["status"]],
                              "Chọn": ", ".join(row["answer"]["selected_options"]),
                              "Cần duyệt": row["answer"]["requires_review"]} for row in page["questions"]])
        with st.form(f"{key}:review:{number}:{run.get('edit_revision', '')}"):
            edited = st.data_editor(table, hide_index=True, disabled=["Câu", "Cần duyệt"],
                                    column_config={"Kết quả": st.column_config.SelectboxColumn(
                                        options=list(reverse), required=True),
                                        "Chọn": st.column_config.TextColumn(help="Nhập A, B, C hoặc D. Tách bằng dấu phẩy.")})
            if st.form_submit_button("Lưu chỉnh sửa đáp án"):
                try:
                    changes = {}
                    for index, row in enumerate(edited.to_dict("records")):
                        text = row["Chọn"] or ""
                        fields = sorted({letter.strip().upper() for letter in text.split(",") if letter.strip()})
                        intended = reverse[row["Kết quả"]]
                        if intended not in STATES:
                            raise ValueError("Trạng thái đáp án không hợp lệ.")
                        changes[index] = {"status": intended, "selected_options": fields}
                    run["result"] = review_answers(result, number, changes)
                    run["edit_revision"] = uuid4().hex[:6]
                    st.rerun()
                except (ValueError, KeyError, TypeError) as error:
                    st.error(str(error))
        with st.expander("Văn bản câu hỏi và phương án"):
            for row in page["questions"]:
                st.write(f"Câu {row['question_number']} · {row['question_text'] or 'Chưa đọc được nội dung'}")
                st.dataframe([{"Nhãn": item["label"], "Nội dung": item["text"]} for item in row["options"]],
                             hide_index=True)
                if row["marks"]:
                    st.caption(", ".join(f'{mark["option_label"] or "?"} {mark["kind"]}' for mark in row["marks"]))
    else:
        st.info("Chưa phát hiện cấu trúc câu hỏi và phương án trên đề.")
    st.download_button("Tải JSON trắc nghiệm", json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
                       file_name="inkgrade-multiple-choice.json", mime="application/json", key=f"{key}:export")
    with st.expander("Hiển thị bounding box", expanded=True):
        roles = st.multiselect("Lớp vùng", list(PALETTE), format_func=DISPLAY_ROLES.get,
                               default=["question_region", "option_region", "selection_mark",
                                        "cross_out_mark", "handwritten_text"],
                               key=f"{key}:roles")
        image = image_from_bytes(run["originals"][number])
        image = cv2.cvtColor(overlay(image, page, roles), cv2.COLOR_BGR2RGB)
        st.image(image, width="stretch")
    if page["warnings"]:
        with st.expander("Cảnh báo kỹ thuật"):
            st.write(page["warnings"])
