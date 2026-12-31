"""Verify the configured OpenAI project with one synthetic assessment."""

from pathlib import Path

from dotenv import load_dotenv

from app.integrations.nlp.openai_assessment import AnalysisUnavailable, analyze, openai_status


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    settings = openai_status()
    if not settings["configured"]:
        print("OPENAI_API_KEY is missing. Set it in backend/.env or the environment.")
        return 2

    rubric = {
        "criteria": [{"id": "day", "description": "Xác định đúng thứ trong tuần.", "max_points": 1}],
        "reference_answers": ["Wednesday"],
        "teacher_instructions": "Đánh giá câu trả lời theo ngày được nêu.",
    }
    try:
        result = analyze("On which day is the practice?", "Wednesday.", rubric)
    except AnalysisUnavailable as error:
        print(f"Could not verify the OpenAI response ({error}).")
        return 1

    criterion = result["criteria"][0]
    if criterion["finding"] != "supported" or not criterion["evidence"]:
        print("OpenAI returned valid output, but its analysis did not match the test answer.")
        return 1
    print(f"Verified OpenAI model {result['model']}. Evidence matches the test answer.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
