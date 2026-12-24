import { useState, type Ref } from "react";
import { Button } from "../../components/Button";
import type { Question, QuestionReview } from "../../types";
import { formatPercent } from "../../utils/format";

type Props = {
  id: string;
  question: Question;
  questions: Question[];
  review: QuestionReview;
  busy: boolean;
  onReassign: (targetQuestionId: string) => void;
  ref?: Ref<HTMLSelectElement>;
};

/** Sửa liên kết giữa câu trả lời và câu hỏi khi AI ghép nhầm. */
export function AnswerLinkField({ id, question, questions, review, busy, onReassign, ref }: Props) {
  const [target, setTarget] = useState(question.id);
  const targetQuestion = questions.find((q) => q.id === target);
  const changed = target !== question.id && targetQuestion;
  const hintId = `${id}-hint`;

  return (
    <div
      className={`flex flex-col gap-1 ${review.matchNeedsReview ? "rounded-[10px] border-2 border-dotted border-doubt bg-doubt-bg p-2.5" : ""}`}
    >
      <label htmlFor={id} className="font-bold">
        Câu trả lời này thuộc
      </label>
      <select
        ref={ref}
        id={id}
        value={target}
        disabled={busy}
        aria-describedby={hintId}
        onChange={(e) => setTarget(e.target.value)}
        className="box-border h-11 w-full rounded-[10px] border border-edge bg-white px-3"
      >
        {questions.map((q) => (
          <option key={q.id} value={q.id}>
            Câu {q.number}
          </option>
        ))}
      </select>
      <span id={hintId} className="text-sm text-muted-rose">
        {review.matchNeedsReview
          ? `AI chỉ chắc ${formatPercent(review.matchConfidence)} rằng đây là câu trả lời của câu ${question.number}.`
          : `AI ghép với câu ${question.number}, chắc ${formatPercent(review.matchConfidence)}.`}
        {changed && ` Câu trả lời của câu ${question.number} và câu ${targetQuestion.number} sẽ đổi chỗ, AI chấm lại cả hai.`}
      </span>
      {changed && (
        <Button variant="soft" className="self-start" disabled={busy} onClick={() => onReassign(target)}>
          {busy ? "Đang đổi và chấm lại…" : `Chuyển sang câu ${targetQuestion.number}`}
        </Button>
      )}
    </div>
  );
}
