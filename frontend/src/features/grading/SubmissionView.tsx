import { useState } from "react";
import { Link } from "react-router";
import { Button } from "../../components/Button";
import { Spinner } from "../../components/StatusViews";
import { USE_MOCK } from "../../config";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Exam, Student, Submission } from "../../types";
import { formatPercent } from "../../utils/format";
import { hasPageImages, PageImagesProvider, usePageImages } from "../recognition/pageImages";
import { PhotoView } from "../recognition/PhotoView";
import { PaperToolbar, type PaperView } from "./PaperToolbar";
import { QuestionRow, type QuestionPhase } from "./QuestionRow";
import type { EditorFocus } from "./QuestionEditor";
import { ScoreStamp } from "./ScoreStamp";
import { StudentEditor } from "./StudentEditor";
import { computeTotals, UNASSIGNED_NAME } from "./summary";

type Props = {
  exam: Exam;
  /** null khi bài chưa ghép được với học viên nào. */
  student: Student | null;
  roster: Student[];
  /** Mọi bài của bộ đề, để khung đổi học viên biết ai đã có bài. */
  submissions: Submission[];
  submission: Submission;
  onUpdated: (submission: Submission) => void;
  onDeleted: (submissionId: string) => void;
  onUploadAgain: () => void;
};

const ZOOM_STEPS = [0.7, 0.8, 0.9, 1, 1.15, 1.3, 1.5];

function ProcessingCard({ student, submission }: { student: Student | null; submission: Submission }) {
  return (
    <section
      aria-labelledby="processing-title"
      className="flex w-full max-w-[1080px] flex-col gap-3 rounded-3xl border-2 border-dashed border-pen-soft bg-busy p-8"
    >
      <h1 id="processing-title" className="m-0 text-[28px] font-extrabold">
        {student?.name ?? UNASSIGNED_NAME}
      </h1>
      <p role="status" className="m-0 flex items-center gap-3 font-semibold">
        <Spinner />
        {submission.status === "recognizing"
          ? "AI đang nhận diện chữ trên ảnh. Bài sẽ tự mở khi xong."
          : "AI đang đề xuất điểm theo rubric. Bài sẽ tự mở khi xong."}
      </p>
      <p className="m-0 text-sm text-muted">Bạn có thể chấm bài khác trong lúc chờ.</p>
    </section>
  );
}

function FailedCard({
  exam,
  student,
  submission,
  onUpdated,
  onDeleted,
  onUploadAgain,
}: Pick<Props, "exam" | "student" | "submission" | "onUpdated" | "onDeleted" | "onUploadAgain">) {
  const [busy, setBusy] = useState<null | "retry" | "delete">(null);
  const [error, setError] = useState<string | null>(null);
  // Lỗi tạm thời (dịch vụ nhận diện, mạng) thì nhận diện lại chính ảnh này là cách nhanh nhất.
  const retryFirst = submission.error?.retryable === true;

  async function run(kind: "retry" | "delete", action: () => Promise<void>) {
    setBusy(kind);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(null);
    }
  }

  const retry = () => run("retry", async () => onUpdated(await api.retryRecognition(submission.id)));
  const remove = () =>
    run("delete", async () => {
      await api.deleteSubmission(submission.id);
      onDeleted(submission.id);
    });

  return (
    <section
      aria-labelledby="failed-title"
      className="flex w-full max-w-[1080px] flex-col items-start gap-3 rounded-3xl border-[1.5px] border-pen-soft bg-white p-8 shadow-[0_26px_50px_-30px_rgba(92,10,22,0.55)]"
    >
      <h1 id="failed-title" className="m-0 text-[28px] font-extrabold">
        {student?.name ?? UNASSIGNED_NAME}
      </h1>
      <p role="alert" className="m-0 text-lg font-bold text-pen">
        {submission.error?.message ?? "AI không đọc được ảnh bài làm."}
      </p>
      <p className="m-0 text-muted">
        Ảnh: {submission.pages.map((p) => p.file_name ?? p.image_ref).join(", ")}.{" "}
        {retryFirst
          ? "Lỗi này thường tự hết. Nhận diện lại chính ảnh này trước; nếu vẫn lỗi, chụp lại rồi tải ảnh khác."
          : "Chụp lại rõ nét, đủ sáng, thấy cả tờ giấy rồi tải lên lại. Nhận diện lại ảnh cũ ít khi đọc được hơn."}
      </p>
      {hasPageImages(submission.pages) && (
        <div className="w-full max-w-[480px]">
          <PhotoView exam={exam} submission={submission} showBoxes={false} zoom={1} rotation={0} />
        </div>
      )}
      {error && (
        <p role="alert" className="m-0 font-bold text-pen">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant={retryFirst ? "primary" : "outline"} onClick={retry} disabled={busy !== null}>
          {busy === "retry" ? "Đang gửi…" : "Nhận diện lại ảnh này"}
        </Button>
        <Button variant={retryFirst ? "outline" : "primary"} onClick={onUploadAgain} disabled={busy !== null}>
          Tải ảnh khác
        </Button>
        <Button variant="ghost" onClick={remove} disabled={busy !== null}>
          {busy === "delete" ? "Đang xóa…" : "Xóa bài này"}
        </Button>
      </div>
    </section>
  );
}

const promptButton = "min-h-11 self-start rounded-[10px] px-3.5 text-left font-bold font-sans text-base";

/** Lời nhắc dưới tên học viên: bài chưa rõ của ai, AI chưa chắc tên, hoặc nút đổi học viên. */
function StudentPrompt({ student, submission, onOpen }: { student: Student | null; submission: Submission; onOpen: () => void }) {
  const match = submission.studentMatch;
  if (!student) {
    return (
      <button type="button" onClick={onOpen} className={`${promptButton} border-2 border-pen bg-tint-2 text-pen hover:bg-white`}>
        {match?.nameText
          ? `AI không ghép được tên “${match.nameText}” với học viên nào trong lớp. Chọn học viên`
          : "AI không đọc được tên trên bài. Chọn học viên"}
      </button>
    );
  }
  if (match?.needsReview) {
    return (
      <button
        type="button"
        onClick={onOpen}
        className={`${promptButton} border-2 border-dotted border-doubt bg-doubt-bg text-doubt-ink hover:bg-[#ffecd2]`}
      >
        AI chưa chắc đây là bài của {student.name} ({formatPercent(match.confidence)}). Kiểm tra
      </button>
    );
  }
  return (
    <button type="button" onClick={onOpen} className="min-h-11 self-start px-1 font-sans font-semibold underline underline-offset-4 hover:text-pen">
      Đổi học viên
    </button>
  );
}

/** Tờ bài làm theo phương án D: chấm ngay trên giấy, sửa tại dòng. Chế độ Ảnh gốc hiện ảnh học viên nộp. */
export function SubmissionView(props: Props) {
  const { exam, student, roster, submissions, submission, onUpdated, onDeleted, onUploadAgain } = props;
  const [view, setView] = useState<PaperView>("paper");
  const [showBoxes, setShowBoxes] = useState(true);
  const [zoomIndex, setZoomIndex] = useState(ZOOM_STEPS.indexOf(1));
  const [rotation, setRotation] = useState(0);
  const [open, setOpen] = useState<{ questionId: string; focus: EditorFocus } | null>(null);
  const [editingStudent, setEditingStudent] = useState(false);
  const images = usePageImages(submission.pages);

  if (submission.status === "recognizing" || submission.status === "grading") {
    return <ProcessingCard student={student} submission={submission} />;
  }
  if (submission.status === "recognition_failed") {
    return (
      <PageImagesProvider value={images}>
        <FailedCard
          exam={exam}
          student={student}
          submission={submission}
          onUpdated={onUpdated}
          onDeleted={onDeleted}
          onUploadAgain={onUploadAgain}
        />
      </PageImagesProvider>
    );
  }

  const locked = submission.status === "confirmed";
  // Bài AI đã đọc nhưng chưa chấm: giáo viên duyệt chữ và liên kết câu hỏi, chưa có điểm.
  const phase: QuestionPhase = submission.status === "recognized" ? "read" : "grade";
  const totals = computeTotals(exam, submission);
  const name = student?.name ?? UNASSIGNED_NAME;
  const nameText = submission.studentMatch?.nameText;

  function openQuestion(questionId: string) {
    setView("paper");
    setOpen({ questionId, focus: "text" });
  }

  function openStudent() {
    setView("paper");
    setOpen(null);
    setEditingStudent(true);
  }

  return (
    <PageImagesProvider value={images}>
      {!USE_MOCK && <Link className="w-fit font-bold underline" to={`/workspace?exam=${encodeURIComponent(exam.id)}&submission=${encodeURIComponent(submission.id)}`}>
        Phân tích bài trong hội thoại
      </Link>}
      {submission.manualEntry && !locked && (
        <p role="status" className="m-0 w-full max-w-[1080px] rounded-xl bg-doubt-bg p-3 font-semibold text-doubt-ink">
          Bài này cần nhập chữ thủ công. Mở Ảnh gốc để đối chiếu, rồi nhập câu trả lời trước khi chấm.
        </p>
      )}
      <PaperToolbar
        view={view}
        onViewChange={setView}
        hasPhoto={hasPageImages(submission.pages)}
        showBoxes={showBoxes}
        onToggleBoxes={() => setShowBoxes((v) => !v)}
        canZoomOut={zoomIndex > 0}
        canZoomIn={zoomIndex < ZOOM_STEPS.length - 1}
        onZoomOut={() => setZoomIndex((i) => Math.max(0, i - 1))}
        onZoomIn={() => setZoomIndex((i) => Math.min(ZOOM_STEPS.length - 1, i + 1))}
        onRotate={() => setRotation((r) => (r + 90) % 360)}
      />
      {view === "photo" ? (
        <section
          aria-label={`Ảnh gốc bài làm của ${name}`}
          className="box-border flex w-full max-w-[1080px] flex-col gap-3 rounded-xl bg-white px-5 pt-5 pb-6 shadow-[0_26px_50px_-30px_rgba(92,10,22,0.55)] sm:px-8"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h1 className="m-0 text-[28px] leading-tight font-extrabold">{name}</h1>
            <span className="text-sm text-muted">
              {locked
                ? "Ảnh học viên nộp. Bài đã xác nhận nên chỉ xem được."
                : "Ảnh học viên nộp. Bấm vào khung để kiểm tra câu đó trên tờ chấm."}
            </span>
          </div>
          <PhotoView
            exam={exam}
            submission={submission}
            showBoxes={showBoxes}
            zoom={ZOOM_STEPS[zoomIndex]}
            rotation={rotation}
            onPickQuestion={locked ? undefined : openQuestion}
            onPickName={locked ? undefined : openStudent}
          />
        </section>
      ) : (
        <div className="w-full max-w-[1080px] overflow-auto pb-6">
          <section
            aria-label={`Tờ chấm bài của ${name}`}
            style={{ zoom: ZOOM_STEPS[zoomIndex] }}
            className="box-border w-full rounded-xl bg-white px-5 pt-[30px] pb-[34px] shadow-[0_26px_50px_-30px_rgba(92,10,22,0.55)] sm:px-10"
          >
            <div className="flex flex-wrap items-center justify-between gap-4 border-b-2 border-ink pb-[18px]">
              <div className="flex min-w-0 flex-[1_1_320px] flex-col items-start gap-1">
                <h1 className={`m-0 text-[28px] leading-tight font-extrabold ${student ? "" : "text-pen"}`}>{name}</h1>
                <span className="font-print text-lg">
                  {exam.title.toUpperCase()}. Name:{" "}
                  <span className={`font-hand text-xl text-hand ${showBoxes ? "border-[1.5px] border-box" : ""} px-1.5`}>
                    {nameText || <span className="font-sans text-base text-muted">(không đọc được)</span>}
                  </span>
                </span>
                {!locked && !editingStudent && <StudentPrompt student={student} submission={submission} onOpen={openStudent} />}
                <span className="block text-sm text-muted">
                  {locked
                    ? "Bài đã xác nhận. Bấm Mở lại để điều chỉnh ở thanh dưới nếu cần sửa."
                    : phase === "read"
                      ? "AI đã đọc xong nhưng chưa chấm. Kiểm tra chữ AI đọc và câu được ghép, rồi bấm Yêu cầu AI chấm ở thanh dưới."
                      : "Bấm vào nét bút đỏ để sửa điểm, nhận xét hoặc chữ AI đọc được."}
                </span>
              </div>
              <ScoreStamp totals={totals} confirmedPoints={submission.confirmed?.points} notGraded={phase === "read"} />
              {editingStudent && !locked && (
                <div className="basis-full">
                  <StudentEditor
                    submission={submission}
                    student={student}
                    roster={roster}
                    submissions={submissions}
                    onClose={() => setEditingStudent(false)}
                    onUpdated={(list) => list.forEach(onUpdated)}
                  />
                </div>
              )}
            </div>
            {exam.questions.map((question) => (
              <QuestionRow
                key={question.id}
                submissionId={submission.id}
                question={question}
                questions={exam.questions}
                review={submission.questions.find((r) => r.questionId === question.id)}
                phase={phase}
                showBoxes={showBoxes}
                locked={locked}
                openFocus={open?.questionId === question.id ? open.focus : null}
                onOpen={(focus) => setOpen({ questionId: question.id, focus })}
                onClose={() => setOpen(null)}
                onUpdated={onUpdated}
              />
            ))}
          </section>
        </div>
      )}
    </PageImagesProvider>
  );
}
