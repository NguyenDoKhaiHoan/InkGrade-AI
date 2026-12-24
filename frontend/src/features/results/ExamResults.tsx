import { useMemo, useState } from "react";
import { Link } from "react-router";
import { Button, buttonClass } from "../../components/Button";
import { ResultsSkeleton } from "../../components/Skeleton";
import { ErrorState } from "../../components/StatusViews";
import { DockedStats } from "../../components/DockedStats";
import { StatTile } from "../../components/Tiles";
import { useCurrentExam } from "../../hooks/useCurrentExam";
import { useSubmissions } from "../../stores/submissions";
import type { Classroom, Exam } from "../../types";
import { downloadCsv } from "../../utils/csv";
import { formatPoints, formatScore, formatTime } from "../../utils/format";
import { buildEntries, computeTotals, countConfirmed, examMaxPoints, type Entry } from "../grading/summary";

type Filter = "all" | "confirmed" | "pending";

const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "confirmed", label: "Đã xác nhận" },
  { id: "pending", label: "Chưa xác nhận" },
];

function downloadExamCsv(exam: Exam, classroom: Classroom, entries: Entry[]) {
  const header = ["Học viên", ...exam.questions.map((q) => `Câu ${q.number}`), "Tổng", "Xác nhận lúc"];
  const rows = entries
    .filter((e) => e.kind === "student" && e.submission?.status === "confirmed")
    .map((e) => {
      const submission = e.submission!;
      return [
        e.name,
        ...exam.questions.map((q) => formatPoints(submission.questions.find((r) => r.questionId === q.id)?.points ?? null)),
        formatPoints(submission.confirmed?.points ?? 0),
        submission.confirmed ? formatTime(submission.confirmed.at) : "",
      ];
    });
  downloadCsv(`${exam.title} - ${classroom.code}.csv`, [header, ...rows]);
}

/** Ô điểm một câu: đủ điểm xanh, được một phần cam, 0 điểm hồng. */
function scoreCellClass(points: number | null, max: number): string {
  if (points === null) return "bg-chip text-muted";
  if (points >= max) return "bg-ok-bg text-ok-deep";
  if (points <= 0) return "bg-tint-2 text-pen-dark";
  return "bg-doubt-bg text-doubt-ink";
}

/** Kết quả của bộ đề đang chọn: từng câu của từng học viên. */
export function ExamResults() {
  const { exam, classroom, roster } = useCurrentExam();
  const submissions = useSubmissions();
  const [filter, setFilter] = useState<Filter>("all");

  const entries = useMemo(() => {
    if (!exam) return [];
    // Học viên theo tên; bài chưa rõ học viên hoặc trùng học viên xếp cuối.
    return buildEntries(exam, roster, submissions.list).sort(
      (a, b) => Number(a.kind !== "student") - Number(b.kind !== "student") || a.name.localeCompare(b.name, "vi"),
    );
  }, [exam, roster, submissions.list]);

  if (!exam || !classroom) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-3xl border-[1.5px] border-card-edge bg-white p-7">
        <strong className="font-display text-xl font-extrabold">Chưa chọn bộ đề</strong>
        <span className="text-muted">Chọn bộ đề để xem điểm từng câu, hoặc xem điểm cả lớp qua mọi bộ đề.</span>
        <Link to="/exams" className={buttonClass("primary")}>
          Chọn bộ đề
        </Link>
      </div>
    );
  }
  if (submissions.status === "loading" || submissions.status === "idle") return (
      <ResultsSkeleton
        label="Đang tải kết quả…"
        columns={exam.questions.length + 3}
        rows={Math.min(roster.length || 6, 10)}
      />
    );
  if (submissions.status === "error") return <ErrorState message={submissions.error ?? ""} onRetry={submissions.refresh} />;

  const max = examMaxPoints(exam);
  const confirmed = entries.filter((e) => e.kind === "student" && e.submission?.status === "confirmed");
  const average = confirmed.length
    ? confirmed.reduce((sum, e) => sum + (e.submission?.confirmed?.points ?? 0), 0) / confirmed.length
    : null;
  const notSubmitted = entries.filter((e) => !e.submission).length;
  const pending = entries.filter((e) => e.submission && e.submission.status !== "confirmed").length;
  const confirmedLabel = `${countConfirmed(entries)}/${roster.length}`;
  const averageLabel = average === null ? "–" : `${average.toFixed(1)}/${formatPoints(max)}`;
  const visible = entries.filter((e) =>
    filter === "all" ? true : filter === "confirmed" ? e.submission?.status === "confirmed" : e.submission?.status !== "confirmed",
  );

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <p className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-muted-rose">
          <span className="inline-flex min-h-10 items-center rounded-full bg-tint-2 px-4 font-extrabold text-ink">
            {exam.title} · Lớp {classroom.code}
          </span>
          Chỉ điểm đã xác nhận mới là điểm chính thức.
        </p>
        <Button variant="primary" disabled={!confirmed.length} onClick={() => downloadExamCsv(exam, classroom, entries)}>
          Tải CSV điểm chính thức
        </Button>
      </div>

      <DockedStats
        stats={
          <div className="flex flex-wrap gap-4">
            <StatTile tone="ok" label="Đã xác nhận" value={confirmedLabel} />
            <StatTile tone="rose" label="Điểm trung bình (chính thức)" value={averageLabel} />
            <StatTile tone="doubt" label="Chờ duyệt hoặc đang xử lý" value={String(pending)} />
            <StatTile tone="info" label="Chưa nộp" value={String(notSubmitted)} />
          </div>
        }
        summary={[
          { label: "Đã xác nhận", value: confirmedLabel },
          { label: "Điểm TB", value: averageLabel },
          { label: "Chờ duyệt", value: pending },
          { label: "Chưa nộp", value: notSubmitted },
        ]}
        head={
          <div role="group" aria-label="Lọc kết quả" className="flex flex-wrap gap-1.5">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                aria-pressed={filter === f.id}
                onClick={() => setFilter(f.id)}
                className={`min-h-11 rounded-full px-[18px] ${
                  filter === f.id ? "bg-ink font-extrabold text-white" : "border-[1.5px] border-line bg-white font-bold hover:bg-tint-2"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        }
      >

        <div className="overflow-x-auto rounded-3xl border-[1.5px] border-card-edge bg-white">
          <table className="w-full min-w-[760px] border-collapse text-left">
            <caption className="sr-only">Kết quả {exam.title}, lớp {classroom.code}</caption>
            <thead>
              <tr className="border-b border-line text-[13px] font-extrabold text-muted-rose">
                <th scope="col" className="px-4 py-3">Học viên</th>
                <th scope="col" className="px-3 py-3">Trạng thái</th>
                {exam.questions.map((q) => (
                  <th key={q.id} scope="col" className="px-2 py-3 text-center">
                    Câu {q.number}
                  </th>
                ))}
                <th scope="col" className="px-3 py-3 text-right">Tổng</th>
                <th scope="col" className="px-3 py-3">Xác nhận lúc</th>
                <th scope="col" className="px-4 py-3">
                  <span className="sr-only">Mở bài</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {visible.map((entry) => {
                const submission = entry.submission;
                const official = submission?.status === "confirmed";
                const reviewable = submission && (submission.status === "in_review" || official);
                const totals = reviewable ? computeTotals(exam, submission) : null;
                return (
                  <tr key={entry.key} className="border-b border-card-edge last:border-b-0 hover:bg-canvas">
                    <th scope="row" className={`px-4 py-3 font-bold ${entry.student ? "" : "text-pen"}`}>
                      {entry.name}
                    </th>
                    <td className="px-3 py-3">
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 text-[13px] font-bold ${
                          official
                            ? "bg-ok-bg text-ok"
                            : entry.tone === "alert"
                              ? "bg-tint-2 text-pen"
                              : entry.tone === "doubt"
                                ? "bg-doubt-bg text-doubt-ink"
                                : "bg-chip text-muted-rose"
                        }`}
                      >
                        {official ? "Chính thức" : entry.label}
                      </span>
                    </td>
                    {exam.questions.map((q) => {
                      const review = reviewable ? submission.questions.find((r) => r.questionId === q.id) : undefined;
                      return (
                        <td key={q.id} className="px-2 py-3 text-center tabular-nums">
                          {review &&
                            (official ? (
                              <span className={`inline-block min-w-[34px] rounded-[10px] px-1.5 py-0.5 font-extrabold ${scoreCellClass(review.points, q.max_points)}`}>
                                {formatPoints(review.points)}
                              </span>
                            ) : (
                              <span className="text-muted italic">{formatPoints(review.points)}</span>
                            ))}
                        </td>
                      );
                    })}
                    <td className={`px-3 py-3 text-right font-extrabold tabular-nums ${official ? "" : "text-muted italic"}`}>
                      {official && submission.confirmed ? (
                        <span className="flex items-center justify-end gap-2.5">
                          <span
                            aria-hidden="true"
                            className="hidden h-2 w-16 overflow-hidden rounded-full bg-chip sm:block"
                          >
                            <span
                              className="block h-full rounded-full bg-pen"
                              style={{ width: `${max ? Math.min(100, (submission.confirmed.points / max) * 100) : 0}%` }}
                            />
                          </span>
                          {formatScore(submission.confirmed.points, max)}
                        </span>
                      ) : totals ? (
                        `${formatScore(totals.total, max)} tạm tính`
                      ) : (
                        ""
                      )}
                    </td>
                    <td className="px-3 py-3 text-sm">{official && submission.confirmed ? formatTime(submission.confirmed.at) : ""}</td>
                    <td className="px-4 py-3">
                      {submission && entry.openable && (
                        <Link to={`/grading/${submission.id}`} className="font-extrabold underline-offset-4">
                          Mở bài<span className="sr-only"> của {entry.name}</span>
                        </Link>
                      )}
                    </td>
                  </tr>
                );
              })}
              {visible.length === 0 && (
                <tr>
                  <td colSpan={exam.questions.length + 5} className="px-4 py-6 text-center text-muted">
                    Không có bài nào khớp bộ lọc.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </DockedStats>
    </div>
  );
}
