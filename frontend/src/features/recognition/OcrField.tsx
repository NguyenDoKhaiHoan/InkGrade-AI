import type { Ref } from "react";
import type { QuestionReview } from "../../types";
import { formatPercent } from "../../utils/format";

type Props = {
  id: string;
  value: string;
  onChange: (value: string) => void;
  review: QuestionReview;
  disabled?: boolean;
  /** Câu hướng dẫn cuối, tùy bài đã chấm hay chưa. */
  afterHint?: string;
  ref?: Ref<HTMLInputElement>;
};

/** Ô sửa chữ AI đọc được. Giáo viên sửa rồi chấm lại theo chữ đã sửa. */
export function OcrField({ id, value, onChange, review, disabled, afterHint, ref }: Props) {
  const hintId = `${id}-hint`;
  const doubt = review.uncertainWords;

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="font-bold">
        AI đọc được
      </label>
      <input
        ref={ref}
        id={id}
        value={value}
        disabled={disabled}
        autoComplete="off"
        spellCheck={false}
        aria-describedby={hintId}
        onChange={(e) => onChange(e.target.value)}
        className={`box-border h-11 w-full rounded-[10px] border bg-white px-3 ${doubt.length ? "border-2 border-dotted border-doubt" : "border-edge"}`}
      />
      <span id={hintId} className="text-sm text-muted-rose">
        {doubt.length > 0 && (
          <strong className="text-doubt-ink">
            AI chưa chắc chữ {doubt.map((w) => `“${w.word}” (${formatPercent(w.confidence)})`).join(", ")}.{" "}
          </strong>
        )}
        {review.textCorrected
          ? "Bạn đã sửa chữ AI đọc. "
          : `Chắc ${formatPercent(review.textConfidence)}. `}
        {afterHint ?? "Nếu AI đọc sai, sửa ở đây rồi bấm Chấm lại."}
      </span>
    </div>
  );
}
