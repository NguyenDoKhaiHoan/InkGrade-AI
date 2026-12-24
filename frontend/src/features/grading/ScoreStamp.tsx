import { formatPoints, formatScore } from "../../utils/format";
import type { Totals } from "./summary";

/** Con dấu điểm đóng ở góc tờ bài, như giáo viên chấm tay. */
export function ScoreStamp({
  totals,
  confirmedPoints,
  notGraded = false,
}: {
  totals: Totals;
  confirmedPoints?: number;
  /** Bài AI đã đọc nhưng chưa chấm: con dấu trống. */
  notGraded?: boolean;
}) {
  if (notGraded) {
    return (
      <div
        role="img"
        aria-label={`Chưa chấm, tối đa ${formatPoints(totals.max)} điểm`}
        className="flex size-[132px] flex-none -rotate-[5deg] flex-col items-center justify-center rounded-full border-4 border-dashed border-edge text-center font-pen text-muted-rose"
      >
        <strong className="text-[26px] leading-none font-bold">chưa chấm</strong>
        <span className="text-[15px] leading-tight font-medium">tối đa {formatPoints(totals.max)}</span>
      </div>
    );
  }

  const confirmed = confirmedPoints !== undefined;
  const score = formatScore(confirmed ? confirmedPoints : totals.total, totals.max);
  const missing = totals.missing.length;
  const label = confirmed
    ? `Điểm chính thức ${score}`
    : `Điểm tạm tính ${score}${missing ? `, còn ${missing} câu chưa có điểm` : ""}`;

  return (
    <div
      role="img"
      aria-label={label}
      className={`flex size-[132px] flex-none -rotate-[5deg] flex-col items-center justify-center rounded-full border-4 text-center font-pen ${
        confirmed ? "border-solid border-pen text-pen" : "border-dashed border-pen text-pen"
      }`}
    >
      <strong className={`leading-none font-bold ${score.length > 4 ? "text-[32px]" : "text-[40px]"}`}>{score}</strong>
      <span className="text-[15px] leading-tight font-medium">
        {confirmed ? (
          "chính thức"
        ) : (
          <>
            tạm tính
            <br />
            {missing ? `còn ${missing} câu` : "đủ các câu"}
          </>
        )}
      </span>
    </div>
  );
}
