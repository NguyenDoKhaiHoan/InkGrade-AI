import { useMemo } from "react";
import { Link, Navigate, useNavigate, useOutletContext, useParams } from "react-router";
import { buttonClass } from "../../components/Button";
import { BannerSheet, CompactBanner } from "../../components/PageBanner";
import { GradingPageSkeleton } from "../../components/Skeleton";
import { EmptyState, ErrorState } from "../../components/StatusViews";
import { useCurrentExam } from "../../hooks/useCurrentExam";
import type { LayoutContext } from "../../layouts/AppLayout";
import * as api from "../../services/api";
import { useSubmissions } from "../../stores/submissions";
import { ConfirmBar } from "./ConfirmBar";
import { SubmissionList } from "./SubmissionList";
import { SubmissionView } from "./SubmissionView";
import { buildEntries, countConfirmed, nextEntry, waitingForGrading } from "./summary";

export function GradingPage() {
  const { submissionId } = useParams();
  const navigate = useNavigate();
  const { openUpload } = useOutletContext<LayoutContext>();
  const { exam, classroom, roster } = useCurrentExam();
  const submissions = useSubmissions();

  const entries = useMemo(
    () => (exam ? buildEntries(exam, roster, submissions.list) : []),
    [exam, roster, submissions.list],
  );

  if (!exam) {
    return (
      <main id="noi-dung" className="px-5 sm:px-10">
        <EmptyState
          title="Chưa chọn bộ đề"
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Link to="/recognition" className={buttonClass("primary")}>Nhận diện và chấm bài</Link>
              <Link to="/exams" className={buttonClass("outline")}>Chọn bộ đề</Link>
            </div>
          }
        >
          Chọn lớp và bộ đề đã có câu hỏi, đáp án mẫu và rubric trước khi chấm.
        </EmptyState>
      </main>
    );
  }

  if (submissions.status === "loading" || submissions.status === "idle") {
    return <GradingPageSkeleton label="Đang tải bài làm…" />;
  }
  if (submissions.status === "error") {
    return <ErrorState message={submissions.error ?? ""} onRetry={submissions.refresh} />;
  }

  const current = submissions.list.find((s) => s.id === submissionId);
  const confirmedCount = countConfirmed(entries);
  const waiting = waitingForGrading(submissions.list);

  async function gradeAll() {
    const results = await Promise.allSettled(waiting.map((s) => api.requestGrading(s.id)));
    for (const result of results) {
      if (result.status === "fulfilled") submissions.apply(result.value);
    }
    const failed = results.filter((r) => r.status === "rejected").length;
    if (failed) throw new Error(`${failed}/${results.length} bài chưa gửi được yêu cầu chấm. Thử lại.`);
  }

  if (!submissionId) {
    const first = entries.find((e) => e.openable && e.submission);
    if (first?.submission) return <Navigate to={`/grading/${first.submission.id}`} replace />;
  }

  const student = current?.studentId ? (roster.find((s) => s.id === current.studentId) ?? null) : null;
  const next = nextEntry(entries, current?.id);

  // Lời Inky trên banner: bài cần giáo viên xem kỹ, hoặc bài chờ yêu cầu chấm.
  const needLook = entries.filter((e) => e.submission && (e.tone === "alert" || e.tone === "doubt")).length;
  const bubble = needLook
    ? `Có ${needLook} bài cần bạn xem kỹ trước nha!`
    : waiting.length
      ? `${waiting.length} bài đọc xong, chờ bạn yêu cầu chấm.`
      : "Không còn bài nào cần xem kỹ!";

  return (
    <>
      <div className="mx-auto box-border flex w-full max-w-[1240px] flex-col gap-5 px-5 pt-7 pb-5 sm:px-8">
        <CompactBanner
          theme="grading"
          title="Chấm bài"
          subtitle={classroom ? `${exam.title} · Lớp ${classroom.code}` : exam.title}
          progress={{ label: "Đã xác nhận", value: confirmedCount, max: roster.length }}
          action={
            <div className="flex flex-wrap gap-2">
              <Link to="/recognition" className={buttonClass("onPen")}>Nhận diện và chấm bài</Link>
              <button type="button" onClick={openUpload}
                className="min-h-12 rounded-full bg-white px-[22px] font-extrabold text-grading hover:bg-white/90">
                Tải vào danh sách lớp
              </button>
            </div>
          }
          bubble={bubble}
        />
        <BannerSheet className="-mt-5 pt-5">
          <div className="flex flex-wrap items-start gap-[22px]">
          <SubmissionList entries={entries} currentId={current?.id} waitingCount={waiting.length} onGradeAll={gradeAll} />
          <main id="noi-dung" className="box-border flex min-w-0 flex-[999_1_520px] flex-col gap-3.5">
            {current ? (
              <SubmissionView
                key={current.id}
                exam={exam}
                student={student}
                roster={roster}
                submissions={submissions.list}
                submission={current}
                onUpdated={submissions.apply}
                onUploadAgain={openUpload}
                onDeleted={(id) => {
                  submissions.remove(id);
                  navigate("/grading", { replace: true });
                }}
              />
            ) : (
              <EmptyState
                title={submissionId ? "Không tìm thấy bài làm" : submissions.list.length ? "Chưa có bài mở được" : "Chưa có bài làm"}
                action={
                  <button type="button" className={buttonClass("primary")} onClick={openUpload}>
                    Tải ảnh bài làm
                  </button>
                }
              >
                {submissionId
                  ? "Bài này có thể đã bị xóa. Chọn bài khác trong danh sách."
                  : submissions.list.length
                    ? "AI đang nhận diện và chấm các bài đã tải lên. Bài sẽ tự mở khi xong."
                    : `Lớp chưa có bài nào cho ${exam.title}. Tải ảnh bài làm để AI nhận diện và đề xuất điểm.`}
              </EmptyState>
            )}
          </main>
          </div>
        </BannerSheet>
      </div>
      {current && (
        <ConfirmBar
          key={current.id}
          exam={exam}
          submission={current}
          hasNext={Boolean(next)}
          onNext={() => next?.submission && navigate(`/grading/${next.submission.id}`)}
          onUpdated={submissions.apply}
        />
      )}
    </>
  );
}
