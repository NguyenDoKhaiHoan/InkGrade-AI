"""Separate pen-layer workspace in Ink Annotator."""
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import cv2
import pandas as pd
import streamlit as st

from .imaging import read_image
from .mark_dataset import CLASSES, file_in, finalize_review, load, rasterize, save


def render_mark_review():
    queue = st.text_input("Đường dẫn manifest hàng đợi", key="mark_queue_manifest")
    if not queue.strip():
        return
    try:
        path = Path(queue).resolve()
        pending = load(path)
        if not pending.get("pages"):
            raise ValueError("Hàng đợi chưa có trang")
        pages = {page["id"]: page for page in pending["pages"]}
        item_id = st.selectbox("Trang cần duyệt", list(pages))
        page = pages[item_id]
        photo = file_in(path.parent, page["image"])
        if sha256(photo.read_bytes()).hexdigest() != page["sha256"]:
            raise ValueError("Ảnh không khớp fingerprint")
        image, _ = read_image(photo)
        defaults = {mark["id"]: mark for mark in page["instances"]}
        rows = [{"ID": mark["id"], "Loại": mark["class"], "x0": mark["bbox"][0], "y0": mark["bbox"][1],
                 "x1": mark["bbox"][2], "y1": mark["bbox"][3], "Polygon xy": json.dumps(mark["polygon"])
                 if "polygon" in mark else ""} for mark in defaults.values()]
        columns = ("ID", "Loại", "x0", "y0", "x1", "y1", "Polygon xy")
        left, right = st.columns((1, 1))
        data = pd.DataFrame(rows, columns=columns).astype({key: "float64" for key in ("x0", "y0", "x1", "y1")})
        with right:
            edited = st.data_editor(data, num_rows="dynamic", hide_index=True, key=f"penrows:{path}:{item_id}",
                                    column_config={"Loại": st.column_config.SelectboxColumn(options=list(CLASSES), required=True),
                                                   "Polygon xy": st.column_config.TextColumn(help="Ví dụ [[10,20],[15,20],[15,24]]")})
            reviewer = st.text_input("Mã người duyệt")
            coverage = st.checkbox("Đã kiểm tra toàn trang và bổ sung mọi dấu còn thiếu")
            approve = st.button("Lưu bản đã duyệt", type="primary")
        cleaned = []
        for i, row in enumerate(edited.to_dict("records")):
            key = f"new-{i+1}" if pd.isna(row["ID"]) or not row["ID"] else str(row["ID"])
            coords = [row[axis] for axis in ("x0", "y0", "x1", "y1")]
            if any(pd.isna(value) or not float(value).is_integer() for value in coords):
                raise ValueError("Tọa độ bounding box phải là số nguyên")
            original = defaults.get(key, {})
            mark = {**original, "id": key, "class": row["Loại"], "bbox": list(map(int, coords)), "status": "reviewed"}
            if mark["bbox"] != original.get("bbox"):
                mark.pop("mask", None)
            mark.pop("polygon", None)
            if row["Polygon xy"] and not pd.isna(row["Polygon xy"]):
                mark.pop("mask", None)
                mark["polygon"] = json.loads(row["Polygon xy"])
            mask = rasterize(mark, page["width"], page["height"])
            x0, y0, x1, y1 = mark["bbox"]
            if mask is not None:
                region = image[y0:y1, x0:x1]
                region[mask != 0] = (34, 170, 230)
            cv2.rectangle(image, (x0, y0), (x1, y1), (29, 177, 68), 1)
            cv2.putText(image, f"{key} {mark['class']}", (x0, max(10, y0-4)), cv2.FONT_HERSHEY_SIMPLEX,
                        .35, (29, 120, 68), 1, cv2.LINE_AA)
            cleaned.append(mark)
        with left:
            st.image(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), caption="Lớp dấu bút")
        if approve:
            verified = finalize_review(page, cleaned, reviewer, coverage_complete=coverage)
            revision = path.parent / f"review-{uuid4().hex[:10]}.json"
            save(revision, {"schema": pending["schema"], "pages": [verified], "supersedes": path.name})
            st.success(f"Đã lưu {revision.name}")
    except (OSError, KeyError, TypeError, ValueError, cv2.error) as error:
        st.error(str(error))
