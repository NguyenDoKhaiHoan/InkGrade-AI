from fastapi import HTTPException
from fastapi.responses import JSONResponse


class ApiError(HTTPException):
    def __init__(self, status, code, message, retryable=False):
        super().__init__(status, {"code": code, "message": message, "retryable": retryable})


def api_error(_, exc):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


def conflict(request, _):
    return api_error(request, ApiError(409, "CONFLICT", "Dữ liệu đã thay đổi. Hãy tải lại.", True))


def invalid(message):
    raise ApiError(422, "VALIDATION_ERROR", message)


def required(row):
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy dữ liệu.")
    return row
