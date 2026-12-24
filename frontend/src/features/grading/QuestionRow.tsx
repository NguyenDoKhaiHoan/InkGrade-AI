import { useEffect, useRef, type Ref } from "react";
import type { Question, QuestionReview, Submission } from "../../types";
import { formatPercent, formatScore } from "../../utils/format";
import { AnswerInk, type InkEmphasis } from "../recognition/AnswerInk";
import { QuestionEditor, type EditorFocus } from "./QuestionEditor";
import { SecurityPanel } from "./SecurityPanel";

/** read: AI đã đọc nhưng chưa chấm, giáo viên duyệt chữ. grade: đã có điểm đề xuất. */
export type QuestionPhase = "read" | "grade";

type Props = {
  submissionId: string;
  question: Question;
  questions: Question[];
  review?: QuestionReview;
  phase: QuestionPhase;
  showBoxes: boolean;
  locked: boolean;
  openFocus: EditorFocus | null;
  onOpen: (focus: EditorFocus) => void;
  onClose: () => void;
  onUpdated: (submission: Submission) => void;
};

function CheckMark() {
  return (
    <svg role="img" aria-label="Đúng" width="36" height="32" viewBox="0 0 36 32" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 18 L13 27 L32 4" />
    </svg>
  );
}

function PrintedQuestion({ question, review, showBoxes, emphasis }: { question: Question; review?: QuestionReview; showBoxes: boolean; emphasis: InkEmphasis }) {
  const hint = question.hint ? ` ${question.hint}` : "";
  if (question.kind === "fill_blank") {
    const [before, after = ""] = question.prompt.split("___");
    return (
      <>
        {question.number}. {before}
        <AnswerInk review={review} showBoxes={showBoxes} emphasis={emphasis} inline />
        {after}
        {hint}
      </>
    );
  }
  return (
    <>
      {question.number}. {question.prompt}
      {hint}
      <div className="mt-1.5">
        <AnswerInk review={review} showBoxes={showBoxes} emphasis={emphasis} inline={false} />
      </div>
    </>
  );
}

function PenMark({ question, review, locked, onOpen, ref }: { question: Question; review: QuestionReview; locked: boolean; onOpen: () => void; ref?: Ref<HTMLButtonElement> }) {
  const full = review.points !== null && review.points === question.max_points;
  const body = (
    <>
      <strong className="w-[70px] flex-none text-[26px] font-bold">{formatScore(review.points, question.max_points)}</strong>
      <span className="flex flex-col gap-0.5">
        {full && !review.feedback ? <CheckMark /> : <span>{review.feedback}</span>}
        {(review.editedByTeacher || review.textCorrected) && (
          <span className="font-sans text-sm font-semibold text-muted">
            {review.editedByTeacher ? "Bạn đã sửa điểm hoặc nhận xét" : "Bạn đã sửa chữ AI đọc"}
          </span>
        )}
      </span>
    </>
  );
  const className = "flex items-center gap-3.5 py-1.5 text-left font-pen text-lg leading-snug font-medium text-pen";
  if (locked) return <div className={className}>{body}</div>;
  return (
    <button ref={ref} type="button" onClick={onOpen} className={`${className} -mx-2 rounded-lg px-2 hover:bg-tint-2`}>
      <span className="sr-only">Sửa câu {question.number}: </span>
      {body}
    </button>
  );
}

/** Ở bước duyệt chữ: chưa có điểm, chỉ mở khung sửa chữ và liên kết câu hỏi. */
function ReadMark({ question, review, onOpen, ref }: { question: Question; review: QuestionReview; onOpen: () => void; ref?: Ref<HTMLButtonElement> }) {
  return (
    <button
      ref={ref}
      type="button"
      onClick={onOpen}
      className="-mx-2 flex flex-col items-start gap-0.5 rounded-lg px-2 py-1.5 text-left hover:bg-tint-2"
    >
      <span className="font-bold underline underline-offset-4">
        Sửa chữ hoặc câu được ghép<span className="sr-only"> của câu {question.number}</span>
      </span>
      <span className="text-sm text-muted">
        {review.textCorrected
          ? "Bạn đã sửa chữ AI đọc. Chưa chấm."
          : review.text
            ? `AI đọc chắc ${formatPercent(review.textConfidence)}. Chưa chấm.`
            : "AI không thấy chữ ở câu này. Chưa chấm."}
      </span>
    </button>
  );
}

const doubtButton =
  "min-h-11 self-start rounded-[10px] border-2 border-dotted border-doubt bg-doubt-bg px-3.5 text-left font-bold text-doubt-ink hover:bg-[#ffecd2]";

/** Một câu trên tờ bài làm: đề in, chữ viết tay bên trái; nét chấm hoặc khung sửa bên phải. */
export function QuestionRow(props: Props) {
  const { submissionId, question, questions, review, phase, showBoxes, locked, openFocus, onOpen, onClose, onUpdated } = props;
  const flagged = Boolean(review?.securityWarnings.length);
  const open = openFocus !== null && !flagged && !locked && review !== undefined;
  const emphasis: InkEmphasis = flagged ? "flagged" : open ? "open" : "normal";
  const lowestDoubt = review?.uncertainWords.reduce((min, w) => Math.min(min, w.confidence), 1) ?? 1;
  const penRef = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(open);

  // Đóng khung sửa thì trả focus về nét chấm của câu đó.
  useEffect(() => {
    if (wasOpen.current && !open) penRef.current?.focus();
    wasOpen.current = open;
  }, [open]);

  return (
    <div
      className={`flex flex-wrap gap-x-8 border-b border-line py-[18px] last:border-b-0 last:pb-0 ${
        open ? "-mx-4 items-start gap-y-3 bg-tint px-4 last:pb-[18px]" : flagged ? "items-start gap-y-3" : "items-center gap-y-2"
      }`}
    >
      <div className={`min-w-0 flex-[3_1_400px] font-print text-xl ${open || flagged ? "pt-3.5" : ""}`}>
        <PrintedQuestion question={question} review={review} showBoxes={showBoxes} emphasis={emphasis} />
      </div>
      <div className="flex min-w-0 flex-[2_1_320px] flex-col gap-1.5">
        {!review ? (
          <span className="text-muted">Chưa có câu trả lời cho câu này.</span>
        ) : flagged ? (
          <SecurityPanel submissionId={submissionId} question={question} review={review} locked={locked} onUpdated={onUpdated} />
        ) : open ? (
          <QuestionEditor
            submissionId={submissionId}
            question={question}
            questions={questions}
            review={review}
            phase={phase}
            focus={openFocus}
            onClose={onClose}
            onUpdated={onUpdated}
          />
        ) : (
          <>
            {phase === "read" ? (
              <ReadMark ref={penRef} question={question} review={review} onOpen={() => onOpen("text")} />
            ) : (
              <PenMark ref={penRef} question={question} review={review} locked={locked} onOpen={() => onOpen("mark")} />
            )}
            {!locked && review.uncertainWords.length > 0 && (
              <button type="button" className={doubtButton} onClick={() => onOpen("text")}>
                AI chưa chắc chữ {review.uncertainWords.map((w) => `“${w.word}”`).join(", ")} ({formatPercent(lowestDoubt)}). Kiểm tra
              </button>
            )}
            {!locked && review.matchNeedsReview && (
              <button type="button" className={doubtButton} onClick={() => onOpen("link")}>
                AI chưa chắc đây là câu trả lời của câu {question.number} ({formatPercent(review.matchConfidence)}). Kiểm tra
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
