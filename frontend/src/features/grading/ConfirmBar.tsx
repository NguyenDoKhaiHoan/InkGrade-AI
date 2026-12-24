import { useState } from "react";
import { Button } from "../../components/Button";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Exam, Submission } from "../../types";
import { formatScore, formatTime } from "../../utils/format";
import { computeTotals, questionNumbers } from "./summary";

type Props = {
  exam: Exam;
  submission: Submission;
  hasNext: boolean;
  onNext: () => void;
  onUpdated: (submission: Submission) => void;
};

function statusMessage(exam: Exam, submission: Submission): string {
  if (submission.status === "confirmed" && submission.confirmed) {
    return `Đã xác nhận ${formatScore(submission.confirmed.points, computeTotals(exam, submission).max)} lúc ${formatTime(submission.confirmed.at)}. Đây là điểm chính thức.`;
  }
  if (submission.status === "recognized") {
    const totals = computeTotals(exam, submission);
    const doubts = [
      totals.uncertainWords ? `${totals.uncertainWords} chữ AI đọc chưa chắc` : "",
      totals.matchIssues.length ? `câu ${questionNumbers(totals.matchIssues)} có thể bị ghép nhầm` : "",
    ].filter(Boolean);
    const doubtText = doubts.length ? ` Còn ${doubts.join(" và ")}, nên kiểm tra trước.` : "";
    return `AI đã đọc xong chữ, chưa chấm.${doubtText} Khi chữ đã đúng, yêu cầu AI chấm theo chữ bạn đã duyệt.`;
  }
  if (submission.status !== "in_review") {
    return "Bài này chưa sẵn sàng để xác nhận.";
  }
  const totals = computeTotals(exam, submission);
  const score = `Tạm tính ${formatScore(totals.total, totals.max)}.`;
  if (!submission.studentId) {
    return `${score} Bài chưa ghép với học viên nào: chọn học viên ở đầu tờ bài để xác nhận.`;
  }
  if (totals.missing.length) {
    const numbers = questionNumbers(totals.missing);
    return `${score} Câu ${numbers} chưa có điểm: cho điểm câu ${numbers} để xác nhận cả bài. Điểm chỉ thành chính thức khi bạn xác nhận.`;
  }
  const doubts = [
    submission.studentMatch?.needsReview ? "tên học viên AI chưa chắc" : "",
    totals.uncertainWords ? `${totals.uncertainWords} chữ AI đọc chưa chắc` : "",
    totals.matchIssues.length ? `câu ${questionNumbers(totals.matchIssues)} có thể bị ghép nhầm` : "",
  ].filter(Boolean);
  const doubtText = doubts.length ? ` Còn ${doubts.join(" và ")}, nên kiểm tra trước.` : "";
  return `${score}${doubtText} Điểm chỉ thành chính thức khi bạn xác nhận.`;
}

/** Thanh đỏ cuối trang: tổng tạm tính, chuyển bài và xác nhận điểm cả bài. */
export function ConfirmBar({ exam, submission, hasNext, onNext, onUpdated }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirmed = submission.status === "confirmed";
  const canConfirm =
    submission.status === "in_review" &&
    Boolean(submission.studentId) &&
    computeTotals(exam, submission).missing.length === 0;

  async function run(action: () => Promise<Submission>) {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await action());
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <footer className="sticky bottom-0 z-10 px-3 pb-3 sm:px-8 sm:pb-4">
      <div className="mx-auto box-border flex w-full max-w-[1240px] flex-wrap items-center gap-x-3 gap-y-2.5 rounded-[22px] border-[1.5px] border-card-edge bg-white px-4 py-3 sm:gap-x-5 sm:gap-y-3 sm:px-5 sm:py-3.5 shadow-[0_18px_40px_-20px_rgba(92,10,22,0.5)]">
      <div className="m-0 flex flex-[1_1_320px] flex-col gap-1">
        <p id="confirm-status" aria-live="polite" className="m-0 text-sm sm:text-base">
          {statusMessage(exam, submission)}
        </p>
        {error && (
          <p role="alert" className="m-0 font-extrabold text-pen">
            {error}
          </p>
        )}
      </div>
      <Button variant="outline" className="min-h-12 rounded-full! px-4 sm:px-[22px]" disabled={!hasNext} onClick={onNext}>
        Bài sau
      </Button>
      {confirmed ? (
        <Button
          variant="outline"
          className="min-h-12 flex-1 rounded-full! border-pen! px-4 text-pen! sm:flex-none sm:px-[26px]"
          disabled={busy}
          onClick={() => run(() => api.reopenSubmission(submission.id))}
        >
          {busy ? "Đang mở lại…" : "Mở lại để điều chỉnh"}
        </Button>
      ) : submission.status === "recognized" ? (
        <button
          type="button"
          aria-describedby="confirm-status"
          disabled={busy}
          onClick={() => run(() => api.requestGrading(submission.id))}
          className="min-h-12 flex-1 rounded-full bg-pen px-4 font-extrabold sm:flex-none sm:px-[26px] text-white hover:bg-pen-dark disabled:cursor-not-allowed disabled:bg-pen-soft disabled:text-pen-deep"
        >
          {busy ? "Đang gửi…" : "Yêu cầu AI chấm bài này"}
        </button>
      ) : submission.status === "in_review" ? (
        <button
          type="button"
          aria-describedby="confirm-status"
          disabled={!canConfirm || busy}
          onClick={() => run(() => api.confirmSubmission(submission.id))}
          className="min-h-12 flex-1 rounded-full bg-pen px-4 font-extrabold sm:flex-none sm:px-[26px] text-white hover:bg-pen-dark disabled:cursor-not-allowed disabled:bg-pen-soft disabled:text-pen-deep"
        >
          {busy ? "Đang xác nhận…" : "Xác nhận điểm cả bài"}
        </button>
      ) : null}
      </div>
    </footer>
  );
}
