from fastapi import FastAPI

from app.integrations.computer_vision.routes import router as cv_router
from app.modules.grading.router import router as grading_router

app = FastAPI(title="InkGrade AI")
app.include_router(cv_router)
app.include_router(grading_router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
