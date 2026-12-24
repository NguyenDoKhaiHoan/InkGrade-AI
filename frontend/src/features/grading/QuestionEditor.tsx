import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Button } from "../../components/Button";
import { ScoreStepper } from "../../components/ScoreStepper";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Question, QuestionReview, Submission } from "../../types";
import { formatPoints, formatScore } from "../../utils/format";
import { AnswerLinkField } from "../recognition/AnswerLinkField";
import { OcrField } from "../recognition/OcrField";
import { RegionCrop } from "../recognition/RegionCrop";
import type { QuestionPhase } from "./QuestionRow";
import { KIND_LABEL } from "./summary";

export type EditorFocus = "mark" | "text" | "link";

type Props = {
  submissionId: string;
  question: Question;
  questions: Question[];
  review: QuestionReview;
  /** read: bài chưa chấm, chỉ sửa chữ AI đọc và liên kết câu hỏi. */
  phase: QuestionPhase;
  focus: EditorFocus;
  onClose: () => void;
  onUpdated: (submission: Submission) => void;
};

/** Khung sửa một câu, mở ngay tại dòng khi giáo viên bấm vào nét bút đỏ. */
export function QuestionEditor({ submissionId, question, questions, review, phase, focus, onClose, onUpdated }: Props) {
  const reading = phase === "read";
  const id = useId();
  const [text, setText] = useState(review.text);
  const [points, setPoints] = useState(review.points);
  const [feedback, setFeedback] = useState(review.feedback);
  const [busy, setBusy] = useState<null | "save" | "regrade" | "link">(null);
  const [error, setError] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const textRef = useRef<HTMLInputElement>(null);
  const linkRef = useRef<HTMLSelectElement>(null);

  useEffect(() => {
    const target = focus === "text" ? textRef.current : focus === "link" ? linkRef.current : rootRef.current;
    target?.focus();
  }, [focus]);

  const textChanged = text.trim() !== review.text.trim();

  async function run(kind: "save" | "regrade" | "link", action: () => Promise<Submission>, closeAfter: boolean) {
    setBusy(kind);
    setError(null);
    try {
      const submission = await action();
      onUpdated(submission);
      const updated = submission.questions.find((q) => q.questionId === question.id);
      if (closeAfter || !updated || updated.securityWarnings.length) {
        onClose();
        return;
      }
      setText(updated.text);
      setPoints(updated.points);
      setFeedback(updated.feedback);
      setBusy(null);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(null);
    }
  }

  const save = () =>
    run(
      "save",
      () =>
        api.updateQuestion(
          submissionId,
          question.id,
          reading
            ? { text: textChanged ? text.trim() : undefined, reviewed: true }
            : { text: textChanged ? text.trim() : undefined, points, feedback: feedback.trim(), reviewed: true },
        ),
      true,
    );
  const regrade = () => run("regrade", () => api.regradeQuestion(submissionId, question.id, text), false);
  const reassign = (targetId: string) =>
    run("link", () => api.reassignAnswer(submissionId, question.id, targetId), true);

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape" && !busy) {
      event.stopPropagation();
      onClose();
    }
  }

  return (
    <div
      ref={rootRef}
      role="group"
      aria-label={`Sửa câu ${question.number}`}
      aria-busy={busy !== null}
      tabIndex={-1}
      onKeyDown={onKeyDown}
      className="box-border flex min-w-0 flex-col gap-2.5 rounded-xl border-2 border-pen bg-tint-2 px-4 py-3.5"
    >
      <div className="flex justify-between gap-2.5">
        <strong>
          Câu {question.number}. {KIND_LABEL[question.kind]}
        </strong>
        <span>{formatPoints(question.max_points)} điểm</span>
      </div>

      <RegionCrop regions={review.regions} label={`Ảnh gốc câu trả lời đang gắn với câu ${question.number}`} />

      <OcrField
        id={`${id}-ocr`}
        ref={textRef}
        value={text}
        onChange={setText}
        review={review}
        disabled={busy !== null}
        afterHint={
          reading
            ? "Nếu AI đọc sai, sửa ở đây rồi bấm Lưu. AI sẽ chấm theo chữ đã duyệt."
            : "Nếu AI đọc sai, sửa ở đây rồi bấm Chấm lại."
        }
      />

      <AnswerLinkField
        id={`${id}-link`}
        ref={linkRef}
        question={question}
        questions={questions}
        review={review}
        busy={busy === "link"}
        onReassign={reassign}
      />

      <span>
        Đáp án mẫu: <strong>{question.reference_answer}</strong>
      </span>
      {!reading && (
        <>
          {question.rubric && (
            <ul className="m-0 list-disc pl-5 text-sm text-muted-rose">
              {question.rubric.criteria.map((c) => {
                const score = review.criterionScores.find((s) => s.criterion_id === c.id);
                return (
                  <li key={c.id}>
                    {c.description} ({formatPoints(c.max_points)} điểm)
                    {score && (
                      <>
                        . AI đề xuất <strong>{formatScore(score.suggested_points, c.max_points)}</strong>
                        {score.feedback && score.feedback !== review.aiFeedback ? `: ${score.feedback}` : ""}
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
            <strong className="mr-auto">Điểm</strong>
            <ScoreStepper
              value={points}
              max={question.max_points}
              label={`câu ${question.number}`}
              onChange={setPoints}
              disabled={busy !== null}
            />
          </div>
          {review.aiPoints !== null && points !== review.aiPoints && (
            <span className="text-sm text-muted-rose">AI đề xuất {formatScore(review.aiPoints, question.max_points)}.</span>
          )}

          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-feedback`} className="font-bold">
              Nhận xét
            </label>
            <input
              id={`${id}-feedback`}
              value={feedback}
              disabled={busy !== null}
              onChange={(e) => setFeedback(e.target.value)}
              className="box-border h-11 w-full rounded-[10px] border border-edge bg-white px-3"
            />
          </div>
        </>
      )}

      {error && (
        <p role="alert" className="m-0 font-bold text-pen">
          {error}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button variant="primary" className="flex-[1_1_100px]" disabled={busy !== null} onClick={save}>
          {busy === "save" ? "Đang lưu…" : "Lưu"}
        </Button>
        {!reading && (
          <Button variant="soft" className="flex-[1_1_150px]" disabled={busy !== null} onClick={regrade}>
            {busy === "regrade" ? "AI đang chấm lại…" : textChanged ? "Chấm lại theo chữ đã sửa" : "Chấm lại"}
          </Button>
        )}
        <Button variant="ghost" disabled={busy !== null} onClick={onClose}>
          Hủy
        </Button>
      </div>
    </div>
  );
}
