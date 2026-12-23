from fastapi import FastAPI

app = FastAPI(title="InkGrade AI")


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
