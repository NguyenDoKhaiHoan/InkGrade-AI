from io import BytesIO
from pathlib import PureWindowsPath
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree

from PIL import Image, ImageOps

from app.common.errors import ApiError


MAX_UPLOAD = 24 * 1024**2
MAX_TEXT = 1024**2
MAX_PAGES = 8


def pdf(data):
    import pymupdf

    document = pymupdf.open(stream=data, filetype="pdf")
    if not data.startswith(b"%PDF-") or document.needs_pass or not 1 <= len(document) <= MAX_PAGES:
        document.close()
        raise ValueError("PDF must be readable and bounded")
    return document


def extract_notes(data, suffix):
    if suffix == ".pdf":
        with pdf(data) as document:
            return "\n".join(page.get_text() for page in document)[:20000]
    if suffix == ".docx":
        with ZipFile(BytesIO(data)) as document:
            entry = document.getinfo("word/document.xml")
            if entry.file_size > MAX_TEXT:
                raise ValueError("Document text is too large")
            tree = ElementTree.fromstring(document.read(entry))
            return "\n".join(
                "".join(item.text or "" for item in paragraph.findall(".//{*}t"))
                for paragraph in tree.findall(".//{*}p")
            )[:20000]
    return data.decode("utf-8-sig")[:20000]


def checked_file(filename, data, role):
    name = PureWindowsPath(filename or "").name
    suffix = PureWindowsPath(name).suffix.lower()
    notes = role in {"answer_key", "rubric"}
    if not name or len(name) > 180 or not data or len(data) > MAX_UPLOAD:
        raise ApiError(422, "BAD_FILE", "Chọn tệp hợp lệ tối đa 24 MiB.")
    try:
        if suffix == ".pdf":
            if notes:
                extract_notes(data, suffix)
            else:
                with pdf(data):
                    pass
            return name, "application/pdf", data
        if (suffix in {".txt", ".json", ".docx"} or suffix == ".csv" and role == "answer_key") and notes and len(data) <= MAX_TEXT:
            extract_notes(data, suffix)
            return name, "application/octet-stream", data
        if suffix not in {".png", ".jpg", ".jpeg"} or notes:
            raise ValueError("Unsupported type for this role")
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
            expected = "PNG" if suffix == ".png" else "JPEG"
            if image.format != expected or image.width*image.height > 25_000_000 or getattr(image, "is_animated", False):
                raise ValueError("Image type or dimensions")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.info.clear()
            output = BytesIO()
            image.save(output, format=expected, quality=95)
        if output.tell() > MAX_UPLOAD:
            raise ValueError("Normalized image is too large")
        return name, f"image/{expected.lower()}", output.getvalue()
    except (OSError, ValueError, RuntimeError, SyntaxError, BadZipFile, KeyError, Image.DecompressionBombError) as error:
        raise ApiError(415, "BAD_FILE_TYPE", "Định dạng hoặc nội dung tệp không phù hợp với vai trò đã chọn.") from error
