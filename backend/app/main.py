from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.common.errors import ApiError, api_error, conflict
from app.integrations.computer_vision.routes import router as cv_router
from app.modules.auth.router import router as auth_router
from app.modules.classrooms.router import router as classes_router
from app.modules.conversations.router import router as conversations_router
from app.modules.exams.router import router as exams_router
from app.modules.grading.router import router as grading_router
from app.modules.submissions.router import router as submissions_router

app = FastAPI(title="InkGrade AI")
app.add_exception_handler(ApiError, api_error)
app.add_exception_handler(IntegrityError, conflict)
app.add_exception_handler(StaleDataError, conflict)
app.include_router(auth_router)
app.include_router(classes_router)
app.include_router(exams_router)
app.include_router(submissions_router)
app.include_router(cv_router)
app.include_router(grading_router)
app.include_router(conversations_router)


@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    # Never echo passwords or uploaded data in validation errors.
    fields = [str(part) for part in exc.errors()[0]["loc"] if part not in ("body", "query", "path")]
    message = "Dữ liệu không hợp lệ."
    if fields:
        message = f"Kiểm tra lại trường {'.'.join(fields)}."
    return api_error(request, ApiError(422, "VALIDATION_ERROR", message))


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
