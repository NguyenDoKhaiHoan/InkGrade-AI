from fastapi import FastAPI

from app.integrations.computer_vision.routes import router as cv_router

app = FastAPI(title="InkGrade AI")
app.include_router(cv_router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
