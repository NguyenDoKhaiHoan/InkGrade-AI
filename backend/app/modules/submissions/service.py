from io import BytesIO
import logging
from pathlib import PureWindowsPath

from PIL import Image, ImageOps
from sqlalchemy.orm import Session, undefer

from app.common.errors import ApiError
from app.database.models import Exam, Submission
from app.modules.grading.service import grade
from app.modules.recognition.service import recognize

logger = logging.getLogger(__name__)
MAX_IMAGE = 15 * 1024 * 1024


def read_image(upload):
    data = upload.file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise ApiError(413, "FILE_TOO_LARGE", "Ảnh vượt quá 15 MiB.")
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 25_000_000 or getattr(image, "is_animated", False):
                raise ApiError(422, "IMAGE_UNREADABLE", "Ảnh quá lớn hoặc có nhiều khung hình.")
            # Normalize orientation and WebP for CV. Drop embedded metadata.
            ext = "png" if image.format == "PNG" else "jpeg"
            clean = ImageOps.exif_transpose(image).convert("RGB")
            clean.info.clear()
            out = BytesIO()
            clean.save(out, format=ext.upper(), quality=95)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ApiError(415, "UNSUPPORTED_FILE", "Cần ảnh JPG, PNG hoặc WebP hợp lệ.") from exc
    if out.tell() > 24 * 1024**2:
        raise ApiError(413, "FILE_TOO_LARGE", "Ảnh sau khi chuyển đổi vượt quá 24 MiB.")
    stem = PureWindowsPath(upload.filename or "submission").stem[:160] or "submission"
    return {"file_name": f"{stem}.{ext}", "media_type": f"image/{ext}", "image": out.getvalue()}


def dto(row):
    fields = ("id", "exam_id", "student_id", "student_match", "status", "error", "recognition",
              "grading", "reviews", "confirmed_points", "confirmed_at", "updated_at")
    return {**{key: getattr(row, key) for key in fields},
            "pages": [{"page_number": 1, "image_ref": row.id, "file_name": row.file_name,
                       "image_url": f"/submissions/{row.id}/image"}]}


def process(engine, sid, phase):
    # Do not hold a database connection or transaction while running OCR.
    result = None
    if phase == "recognizing":
        with Session(engine) as db:
            row = db.get(Submission, sid, options=[undefer(Submission.image)])
            if not row or row.status != phase:
                return
            exam = db.get(Exam, row.exam_id)
            db.expunge_all()
        try:
            result = recognize(row, exam)
        except Exception:
            logger.exception("OCR failed for submission %s", sid)
    with Session(engine) as db:
        row = db.get(Submission, sid, with_for_update=True)
        if not row or row.status != phase:
            return
        if phase == "recognizing":
            if result is None:
                row.status = "recognition_failed"
                row.error = {"code": "RECOGNITION_FAILED", "message": "Không đọc được bài. Kiểm tra OCR và thử lại.",
                             "retryable": True}
                db.commit()
                return
            row.recognition = result
            row.status = "recognized"
        if phase == "grading" or row.auto_grade:
            grade(row, db.get(Exam, row.exam_id))
        db.commit()
