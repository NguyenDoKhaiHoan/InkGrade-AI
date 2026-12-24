import { useState } from "react";
import { ScoreStepper } from "../../components/ScoreStepper";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Question, QuestionReview, Submission } from "../../types";
import { RegionCrop } from "../recognition/RegionCrop";

type Props = {
  submissionId: string;
  question: Question;
  review: QuestionReview;
  locked: boolean;
  onUpdated: (submission: Submission) => void;
};

/** Câu có cảnh báo an toàn: AI không chấm, giáo viên tự cho điểm. */
export function SecurityPanel({ submissionId, question, review, locked, onUpdated }: Props) {
  const [value, setValue] = useState(review.points);
  const [error, setError] = useState<string | null>(null);
  const injection = review.securityWarnings.some((w) => w.code === "PROMPT_INJECTION");

  async function change(next: number) {
    const previous = value;
    setValue(next);
    setError(null);
    try {
      onUpdated(await api.updateQuestion(submissionId, question.id, { points: next, reviewed: true }));
    } catch (e) {
      setValue(previous);
      setError(errorMessage(e));
    }
  }

  return (
    <div
      role="group"
      aria-label={`Chấm câu ${question.number}`}
      className="box-border flex min-w-0 flex-col gap-2.5 rounded-xl bg-ink px-4 py-3.5 text-white"
    >
      <div>
        <strong className="block text-[17px]">
          {injection ? "Câu trả lời có lệnh gửi cho AI" : "AI cần bạn xem câu này"}
        </strong>
        <span>
          {injection
            ? "AI đã bỏ qua và không chấm câu này. Bạn đọc bài rồi tự cho điểm."
            : review.securityWarnings.map((w) => w.message).join(" ")}
        </span>
      </div>
      <RegionCrop
        regions={review.regions}
        tone="dark"
        caption="Bài học viên viết"
        label={`Ảnh gốc câu trả lời câu ${question.number}`}
      />
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <strong className="mr-auto">Điểm câu {question.number}</strong>
        <ScoreStepper
          tone="dark"
          value={value}
          max={question.max_points}
          label={`câu ${question.number}`}
          onChange={change}
          disabled={locked}
        />
      </div>
      {error && (
        <p role="alert" className="m-0 font-bold text-pen-soft">
          {error}
        </p>
      )}
      {injection && <span className="text-sm text-on-ink">Thuật ngữ kỹ thuật: prompt injection.</span>}
    </div>
  );
}
