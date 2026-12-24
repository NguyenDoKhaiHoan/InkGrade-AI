import type { ReactNode } from "react";
import type { AnswerSegment, QuestionReview, UncertainWord } from "../../types";

export type InkEmphasis = "normal" | "open" | "flagged";

function escapeRegExp(text: string) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Gạch chân chấm vàng những chữ AI đọc chưa chắc. */
function withDoubt(text: string, uncertain: UncertainWord[]): ReactNode {
  if (!uncertain.length) return text;
  const pattern = new RegExp(`\\b(${uncertain.map((w) => escapeRegExp(w.word)).join("|")})\\b`, "gi");
  const parts = text.split(pattern);
  return parts.map((part, i) =>
    i % 2 === 1 ? (
      <span key={i} className="border-b-[3px] border-dotted border-doubt">
        {part}
        <span className="sr-only"> (AI đọc chưa chắc)</span>
      </span>
    ) : (
      part
    ),
  );
}

function Segment({ segment, uncertain }: { segment: AnswerSegment; uncertain: UncertainWord[] }) {
  const content = withDoubt(segment.text, uncertain);
  switch (segment.mark) {
    case "circle":
      return (
        <span className="rounded-[50%] border-[3px] border-pen px-4 pt-0.5">
          {content}
          <span className="sr-only"> (AI khoanh: sai)</span>
        </span>
      );
    case "strike":
      return (
        <span className="line-through decoration-pen decoration-[3px]">
          {content}
          <span className="sr-only"> (AI gạch: sai)</span>
        </span>
      );
    case "wavy":
      return (
        <span className="underline decoration-pen decoration-wavy decoration-2 underline-offset-[5px]">
          {content}
          <span className="sr-only"> (AI gạch chân: lỗi)</span>
        </span>
      );
    default:
      return <>{content}</>;
  }
}

type Props = {
  review?: QuestionReview;
  showBoxes: boolean;
  emphasis: InkEmphasis;
  inline: boolean;
};

/** Chữ viết tay của học viên, vẽ lại bằng mực xanh, kèm khung nhận diện và nét chấm của AI. */
export function AnswerInk({ review, showBoxes, emphasis, inline }: Props) {
  const frame =
    emphasis === "flagged"
      ? "border-2 border-dashed border-pen"
      : !showBoxes
        ? "border-[1.5px] border-transparent"
        : emphasis === "open"
          ? "border-[3px] border-box"
          : "border-[1.5px] border-box";
  const layout = inline ? "inline-block px-3 leading-tight" : "block px-3";
  const Tag = inline ? "span" : "div";

  return (
    <Tag className={`font-hand text-[26px] text-hand ${frame} ${layout}`}>
      {review && review.text ? (
        review.segments.map((segment, i) => <Segment key={i} segment={segment} uncertain={review.uncertainWords} />)
      ) : (
        <span className="font-sans text-base text-muted">(bỏ trống)</span>
      )}
    </Tag>
  );
}
