import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { Button, buttonClass } from "../../components/Button";
import { EmptyState, Spinner } from "../../components/StatusViews";
import * as api from "../../services/api";
import { ApiError, errorMessage } from "../../services/errors";
import { useCatalog } from "../../stores/catalog";
import { useSession } from "../../stores/session";
import type { Exam, QuestionKind } from "../../types";
import { formatPoints } from "../../utils/format";
import { KIND_LABEL } from "../grading/summary";
import {
  blankQuestion,
  checkDraft,
  draftFromExam,
  draftToInput,
  draftTotal,
  emptyDraft,
  fieldId,
  sameDraft,
  type ExamDraft,
  type QuestionDraft,
} from "./examDraft";
import { QuestionCard } from "./QuestionCard";

const INPUT =
  "box-border min-h-11 w-full rounded-[10px] border border-edge bg-white px-3 py-2 aria-[invalid=true]:border-2 aria-[invalid=true]:border-pen disabled:bg-tint";

/** Thông báo cho trang Bộ đề sau khi lưu hoặc xóa. */
export type ExamsNotice = { notice: string };

type Lock = "checking" | "open" | "locked";
type Busy = null | "save" | "delete";
type Pending = null | "cancel" | "delete";

/** Trang soạn bộ đề: /exams/new (kèm ?classroom= hoặc ?from= để nhân bản) và /exams/:examId/edit. */
export function ExamEditorPage() {
  const { examId } = useParams();
  const [params] = useSearchParams();
  const { exams } = useCatalog();

  if (examId) {
    const exam = exams.find((e) => e.id === examId);
    if (!exam) {
      return (
        <main id="noi-dung" className="px-6">
          <EmptyState
            title="Không tìm thấy bộ đề"
            action={
              <Link to="/exams" className={buttonClass("primary")}>
                Về danh sách bộ đề
              </Link>
            }
          >
            Bộ đề này không tồn tại hoặc đã bị xóa.
          </EmptyState>
        </main>
      );
    }
    return <ExamEditor key={exam.id} exam={exam} />;
  }

  const source = exams.find((e) => e.id === params.get("from"));
  return <ExamEditor key={`new-${params.toString()}`} copyOf={source} classroomId={params.get("classroom")} />;
}

type EditorProps = {
  /** Bộ đề đang sửa. Không có là tạo mới. */
  exam?: Exam;
  /** Bộ đề nguồn khi nhân bản. */
  copyOf?: Exam;
  classroomId?: string | null;
};

function ExamEditor({ exam, copyOf, classroomId }: EditorProps) {
  const { classrooms, upsertExam, removeExam } = useCatalog();
  const session = useSession();
  const navigate = useNavigate();

  const [initial] = useState<ExamDraft>(() => {
    if (exam) return draftFromExam(exam);
    if (copyOf) return draftFromExam(copyOf, true);
    const classroom = classrooms.find((c) => c.id === classroomId) ?? classrooms[0];
    return emptyDraft(classroom?.id ?? "");
  });
  const [draft, setDraft] = useState(initial);
  const [lock, setLock] = useState<Lock>(exam ? "checking" : "open");
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [focusTarget, setFocusTarget] = useState<string | null>(null);
  /** Tăng mỗi lần cần đưa con trỏ tới khung lỗi, sau khi khung đã hiện ra. */
  const [summaryFocus, setSummaryFocus] = useState(0);
  const summaryRef = useRef<HTMLDivElement>(null);
  const leavingRef = useRef(false);

  const dirty = !sameDraft(initial, draft);
  const check = useMemo(() => checkDraft(draft), [draft]);
  const errors = useMemo(
    () => new Map(attempted ? check.errors.map((e) => [e.field, e.message] as const) : []),
    [attempted, check.errors],
  );
  const locked = lock === "locked";
  const disabled = locked || lock === "checking" || busy !== null;
  const total = draftTotal(draft);

  // Bộ đề đã có bài nộp thì khóa, vì sửa câu hỏi sẽ làm lệch điểm của các bài đã chấm.
  useEffect(() => {
    if (!exam) return;
    let active = true;
    api
      .getExamSummaries()
      .then((list) => {
        if (!active) return;
        const summary = list.find((s) => s.examId === exam.id);
        setLock(summary && summary.submitted > 0 ? "locked" : "open");
      })
      // Không kiểm tra được thì vẫn cho soạn. Backend vẫn chặn bằng lỗi EXAM_LOCKED khi lưu.
      .catch(() => active && setLock("open"));
    return () => {
      active = false;
    };
  }, [exam]);

  // Cảnh báo khi đóng tab hoặc tải lại trang lúc còn thay đổi chưa lưu.
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (leavingRef.current) return;
      event.preventDefault();
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  useEffect(() => {
    if (summaryFocus) summaryRef.current?.focus();
  }, [summaryFocus]);

  useEffect(() => {
    if (!focusTarget) return;
    document.getElementById(focusTarget)?.focus();
    setFocusTarget(null);
  }, [focusTarget]);

  function leave(notice?: string) {
    leavingRef.current = true;
    navigate("/exams", notice ? { state: { notice } satisfies ExamsNotice } : undefined);
    window.scrollTo(0, 0);
  }

  function setQuestion(index: number, question: QuestionDraft) {
    setDraft((d) => ({ ...d, questions: d.questions.map((q, i) => (i === index ? question : q)) }));
  }

  function addQuestion(kind: QuestionKind) {
    const question = blankQuestion(kind);
    setDraft((d) => ({ ...d, questions: [...d.questions, question] }));
    setFocusTarget(fieldId.prompt(question));
  }

  function moveQuestion(index: number, offset: -1 | 1) {
    setDraft((d) => {
      const questions = [...d.questions];
      const [moved] = questions.splice(index, 1);
      questions.splice(index + offset, 0, moved);
      return { ...d, questions };
    });
  }

  function removeQuestion(index: number) {
    const rest = draft.questions.filter((_, i) => i !== index);
    setDraft({ ...draft, questions: rest });
    const neighbor = rest[Math.min(index, rest.length - 1)];
    setFocusTarget(neighbor ? `${neighbor.key}-heading` : "add-question");
  }

  async function save() {
    setAttempted(true);
    setServerError(null);
    if (check.errors.length) {
      setSummaryFocus((n) => n + 1);
      return;
    }
    setBusy("save");
    try {
      const input = draftToInput(draft);
      const saved = exam ? await api.updateExam(exam.id, input) : await api.createExam(input);
      upsertExam(saved);
      leave(`Đã lưu bộ đề “${saved.title}”.`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "EXAM_LOCKED") setLock("locked");
      setServerError(errorMessage(e));
      setBusy(null);
      setSummaryFocus((n) => n + 1);
    }
  }

  async function remove() {
    if (!exam) return;
    setBusy("delete");
    setServerError(null);
    try {
      await api.deleteExam(exam.id);
      removeExam(exam.id);
      if (session.examId === exam.id) session.selectExam(null);
      leave(`Đã xóa bộ đề “${exam.title}”.`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "EXAM_LOCKED") setLock("locked");
      setServerError(errorMessage(e));
      setPending(null);
      setBusy(null);
    }
  }

  function cancel() {
    if (dirty) setPending("cancel");
    else leave();
  }

  const title = exam ? (locked ? "Xem bộ đề" : "Sửa bộ đề") : copyOf ? "Nhân bản bộ đề" : "Soạn bộ đề mới";
  const showSummary = serverError || (attempted && check.errors.length > 0);

  return (
    <main id="noi-dung" className="mx-auto box-border flex w-full max-w-[920px] flex-col gap-6 px-5 pt-7 pb-6 sm:px-10">
      <div className="flex flex-col gap-1">
        <Link to="/exams" className="self-start font-bold text-exams underline underline-offset-4">
          ← Bộ đề
        </Link>
        <h1 className="m-0 font-display text-[36px] leading-tight font-extrabold">{title}</h1>
        <p className="m-0 text-muted-rose">
          {copyOf
            ? `Bản sao của “${copyOf.title}”. Bản sao là bộ đề mới, chưa có bài nộp.`
            : "Bộ đề lưu được khi còn thiếu đáp án mẫu hoặc rubric, nhưng chỉ chấm được khi mọi câu đã đủ."}
        </p>
      </div>

      {lock === "checking" && (
        <p role="status" className="m-0 flex items-center gap-3 font-semibold text-muted-rose">
          <Spinner />
          Đang kiểm tra bộ đề đã có bài nộp chưa…
        </p>
      )}
      {locked && exam && (
        <div role="status" className="flex flex-col gap-3 rounded-3xl bg-doubt-bg p-6">
          <strong className="text-lg font-extrabold text-doubt-ink">Bộ đề đã có bài nộp nên chỉ xem được</strong>
          <p className="m-0">
            Sửa câu hỏi, đáp án hoặc rubric lúc này sẽ làm lệch điểm của các bài đã chấm. Nhân bản bộ đề để soạn
            bản mới.
          </p>
          <Link to={`/exams/new?from=${encodeURIComponent(exam.id)}`} className={buttonClass("outline", "self-start")}>
            Nhân bản bộ đề này
          </Link>
        </div>
      )}

      {showSummary && (
        <div
          ref={summaryRef}
          role="alert"
          tabIndex={-1}
          className="flex flex-col gap-2 rounded-3xl border-[1.5px] border-pen-soft bg-white p-6"
        >
          <strong className="text-lg font-extrabold">
            {serverError ? "Chưa lưu được bộ đề" : `Còn ${check.errors.length} chỗ cần sửa trước khi lưu`}
          </strong>
          {serverError && <p className="m-0">{serverError}</p>}
          {!serverError && (
            <ul className="m-0 flex flex-col gap-1 pl-5">
              {check.errors.map((issue) => (
                <li key={`${issue.field}-${issue.message}`}>
                  <a
                    href={`#${issue.field}`}
                    onClick={(e) => {
                      e.preventDefault();
                      document.getElementById(issue.field)?.focus();
                    }}
                    className="font-semibold"
                  >
                    {issue.message}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <fieldset disabled={disabled} className="m-0 flex min-w-0 flex-col gap-6 border-0 p-0">
        <legend className="sr-only">Nội dung bộ đề</legend>
        <div className="flex flex-wrap gap-4 rounded-3xl border-[1.5px] border-card-edge bg-white p-6">
          <div className="flex min-w-0 flex-[1_1_200px] flex-col gap-1">
            <label htmlFor={fieldId.classroom} className="font-bold">
              Lớp
            </label>
            <select
              id={fieldId.classroom}
              value={draft.classroomId}
              aria-invalid={errors.has(fieldId.classroom) || undefined}
              aria-describedby={errors.has(fieldId.classroom) ? `${fieldId.classroom}-error` : undefined}
              onChange={(e) => setDraft({ ...draft, classroomId: e.target.value })}
              className={INPUT}
            >
              {!draft.classroomId && <option value="">Chọn lớp</option>}
              {classrooms.map((c) => (
                <option key={c.id} value={c.id}>
                  Lớp {c.code}. {c.name}
                </option>
              ))}
            </select>
            {errors.has(fieldId.classroom) && (
              <span id={`${fieldId.classroom}-error`} className="text-sm font-bold text-pen">
                {errors.get(fieldId.classroom)}
              </span>
            )}
            {classrooms.length === 0 && (
              <span className="text-sm">
                Chưa có lớp nào.{" "}
                <Link to="/classes" className="font-bold">
                  Tạo lớp trước
                </Link>
                .
              </span>
            )}
          </div>
          <div className="flex min-w-0 flex-[2_1_320px] flex-col gap-1">
            <label htmlFor={fieldId.title} className="font-bold">
              Tên bộ đề
            </label>
            <input
              id={fieldId.title}
              value={draft.title}
              placeholder="Ví dụ: Grammar Quiz 4"
              aria-invalid={errors.has(fieldId.title) || undefined}
              aria-describedby={errors.has(fieldId.title) ? `${fieldId.title}-error` : undefined}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              className={INPUT}
            />
            {errors.has(fieldId.title) && (
              <span id={`${fieldId.title}-error`} className="text-sm font-bold text-pen">
                {errors.get(fieldId.title)}
              </span>
            )}
          </div>
        </div>

        {draft.questions.map((question, index) => (
          <QuestionCard
            key={question.key}
            question={question}
            index={index}
            count={draft.questions.length}
            errors={errors}
            disabled={disabled}
            onChange={(q) => setQuestion(index, q)}
            onMove={(offset) => moveQuestion(index, offset)}
            onRemove={() => removeQuestion(index)}
          />
        ))}

        <div
          id="add-question"
          tabIndex={-1}
          role="group"
          aria-label="Thêm câu hỏi"
          className="flex flex-wrap items-center gap-2 rounded-3xl border-2 border-dashed border-pen-soft bg-white/70 p-5"
        >
          <strong className="mr-2">Thêm câu:</strong>
          {(Object.keys(KIND_LABEL) as QuestionKind[]).map((kind) => (
            <Button key={kind} variant="soft" onClick={() => addQuestion(kind)}>
              + {KIND_LABEL[kind]}
            </Button>
          ))}
        </div>
      </fieldset>

      {exam && lock === "open" && (
        <section aria-labelledby="delete-exam" className="flex flex-col gap-2 rounded-xl border border-line bg-white p-5">
          <h2 id="delete-exam" className="m-0 text-lg font-extrabold">
            Xóa bộ đề
          </h2>
          <p className="m-0 text-muted">Bộ đề chưa có bài nộp nên xóa được. Không hoàn tác được.</p>
          {pending === "delete" ? (
            <div role="group" aria-label="Xác nhận xóa bộ đề" className="flex flex-wrap items-center gap-2">
              <strong>Xóa hẳn “{exam.title}”?</strong>
              <Button variant="primary" disabled={busy !== null} onClick={remove}>
                {busy === "delete" ? "Đang xóa…" : "Xóa bộ đề"}
              </Button>
              <Button variant="ghost" disabled={busy !== null} onClick={() => setPending(null)}>
                Không xóa
              </Button>
            </div>
          ) : (
            <Button className="self-start" disabled={busy !== null} onClick={() => setPending("delete")}>
              Xóa bộ đề này
            </Button>
          )}
        </section>
      )}

      <div className="sticky bottom-4 z-10 rounded-[22px] border-[1.5px] border-card-edge bg-white shadow-[0_18px_40px_-20px_rgba(92,10,22,0.5)]">
        <div className="box-border flex w-full flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
          <div className="mr-auto flex min-w-0 flex-col">
            <strong>
              {draft.questions.length} câu, {Number.isFinite(total) ? `${formatPoints(total)} điểm` : "điểm chưa hợp lệ"}
            </strong>
            <span className="text-sm text-muted">
              {check.warnings.length
                ? `Chưa chấm được: ${check.warnings.map((w) => w.message.replace(/\.$/, "")).join("; ")}.`
                : locked
                  ? "Đủ đáp án mẫu và rubric."
                  : "Đủ đáp án mẫu và rubric, chấm được ngay sau khi lưu."}
            </span>
          </div>
          {pending === "cancel" ? (
            <div role="group" aria-label="Bỏ thay đổi chưa lưu" className="flex flex-wrap items-center gap-2">
              <strong>Bỏ các thay đổi chưa lưu?</strong>
              <Button variant="primary" onClick={() => leave()}>
                Bỏ thay đổi
              </Button>
              <Button variant="ghost" onClick={() => setPending(null)}>
                Soạn tiếp
              </Button>
            </div>
          ) : (
            <>
              <Button variant="ghost" disabled={busy !== null} onClick={cancel}>
                {locked ? "Quay lại" : "Hủy"}
              </Button>
              {!locked && (
                <Button variant="primary" disabled={disabled} onClick={save}>
                  {busy === "save" ? "Đang lưu…" : exam ? "Lưu thay đổi" : "Lưu bộ đề"}
                </Button>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  );
}
