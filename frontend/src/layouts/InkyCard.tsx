import { RobotChibi } from "../components/Chibi";
import { Bone } from "../components/Skeleton";
import { sumSummaries, useExamSummaries, type SummaryTotals } from "../hooks/useExamSummaries";

/** Lời Inky nói, ghép từ số liệu thật của mọi bộ đề. */
export function inkyMessage({ submitted, confirmed, processing }: SummaryTotals): string {
  if (submitted === 0) return "Chưa có bài nào. Tải ảnh bài làm để mình đọc giúp nhé!";
  // Không biết số bài đang xử lý thì chỉ nói số bài đã nhận.
  const waiting = Math.max(0, submitted - confirmed - (processing ?? 0));
  if (confirmed === submitted) return `Bạn đã xác nhận hết ${confirmed} bài rồi, nghỉ tay chút nha!`;

  const head =
    processing === null
      ? `Inky đã nhận ${submitted} bài`
      : `Inky đã đọc xong ${submitted - processing} bài${processing ? `, đang đọc ${processing} bài` : ""}`;
  return waiting ? `${head}, còn ${waiting} bài chờ bạn xác nhận.` : `${head}.`;
}

/** Khung Inky ở thanh bên. Ẩn hẳn khi không tải được số liệu, để thanh bên vẫn dùng được. */
export function InkyCard({ refreshKey }: { refreshKey: string }) {
  const state = useExamSummaries(refreshKey);
  if (state.status === "error") return null;

  return (
    <div className="hidden flex-col items-center gap-2 rounded-3xl bg-white p-4 text-center lg:flex">
      <RobotChibi className="block w-[92px]" />
      {state.status === "loading" ? (
        <div role="status" className="flex w-full flex-col items-center gap-1.5">
          <span className="sr-only">Inky đang đếm bài…</span>
          <Bone className="h-3.5 w-4/5" />
          <Bone className="h-3.5 w-3/5" />
        </div>
      ) : (
        <p aria-live="polite" className="m-0 font-pen text-sm font-medium">
          {inkyMessage(sumSummaries(state.summaries))}
        </p>
      )}
    </div>
  );
}
