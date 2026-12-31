import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button, buttonClass } from "../../components/Button";
import { Spinner } from "../../components/StatusViews";
import { API_BASE_URL } from "../../config";
import { PAGE_CONTAINER } from "../../layouts/pageTheme";
import { formatBytes } from "../../utils/format";
import { DraftGradingPanel, type AnswerRegion } from "./DraftGradingPanel";
import { WritingAreaPicker } from "./WritingAreaPicker";

type ProcessingError = { stage: string; code: string };
export type Candidate = {
  candidate_id: string;
  question_id: string | null;
  question_type?: "multiple_choice" | "true_false" | "written";
  question_text: string | null;
  raw_recognized_answer: string | null;
  raw_prediction?: {
    detected_question_number?: string | null;
    kind?: "ruled_writing_task" | "boxed_answer" | "true_false_mark" | "inline_fill";
    value?: boolean | null;
    section?: number;
    selected_area?: number[];
    answer_lines?: { line_number: number; text: string | null; needs_review?: boolean }[];
  } | unknown[] | null;
  resolved_prediction: { answer_state: string; selected_options: string[]; canceled_options: string[]; ambiguous_options: string[] };
  review_reasons: string[];
};
type RecognitionResult = {
  document_id: string;
  status: "review_required" | "blocked";
  warnings?: string[];
  rejected_uploads?: { filename: string; file_index: number }[];
  processing_errors: ProcessingError[];
  pages: {
    page_id: string;
    page_number: number;
    source_document?: { filename: string; page_number: number };
    questions: Candidate[];
    ocr_lines: { text?: string | null }[];
    processing_errors: ProcessingError[];
    review_reasons: string[];
  }[];
};
type RecognitionResponse = {
  result: RecognitionResult;
  previews: { page_number: number; jpeg_base64: string }[];
};
type RecognitionJob = {
  status: "queued" | "processing" | "completed" | "failed";
  processed_pages: number;
  total_pages: number | null;
  error: string | null;
} & Partial<RecognitionResponse>;

const STATES: Record<string, string> = {
  answered: "Có câu trả lời",
  blank: "Có thể bỏ trống",
  unknown: "Chưa xác định",
  multiple_selected: "Chọn nhiều đáp án",
  ambiguous: "Chưa rõ đáp án",
  crossed_out: "Có dấu gạch xóa",
};
const ERRORS: Record<string, string> = {
  invalid_submission_document: "Không đọc được tệp bài làm.",
  invalid_original_document: "Không đọc được tệp đề gốc.",
  submission_page_limit_exceeded: "Bài làm vượt quá 8 trang.",
  page_count_mismatch: "Số trang của bài làm và đề gốc khác nhau.",
  written_template_identity_mismatch: "Mã đề hoặc ảnh tham chiếu không khớp với định nghĩa mẫu.",
  registration_failed: "Chưa căn được trang bài làm với đề gốc. Kiểm tra đúng đề và thứ tự trang.",
  exif_rotation_requires_normalized_upload: "Hãy xoay ảnh về đúng chiều và lưu lại trước khi tải lên.",
  pipeline_failed: "CV xử lý trang thất bại. Kiểm tra nhật ký Backend và cấu hình mô hình.",
};
const WARNINGS: Record<string, string> = {
  auto_layout_detection_failed: "Một số trang không đủ dữ liệu để xác định bố cục tự động.",
  auto_original_questions_unavailable: "Chưa đọc được số câu trên đề gốc. Hãy kiểm tra kết quả OCR của bài làm.",
  auto_invalid_original_document: "Không đọc được đề gốc. Hệ thống đã thử nhận diện trực tiếp trên bài làm.",
  auto_original_page_count_mismatch: "Chưa ghép được các trang với đề gốc theo thứ tự. Hệ thống đã xử lý từng trang riêng.",
  auto_reference_fallback: "Trang này được nhận diện trực tiếp vì chưa căn được với đề gốc.",
  auto_written_fallback: "Đã chuyển sang đọc chữ và số câu trên trang này.",
  writing_lines_need_review: "Đối chiếu các dòng được đánh dấu với ảnh bài làm.",
  selected_writing_needs_review: "Kiểm tra bản chép của vùng tự luận vừa khoanh trước khi chấm.",
  true_false_mark_review: "Đối chiếu dấu học sinh đã đánh với ảnh bài làm.",
  inline_fill_needs_review: "Đối chiếu chữ trong ô với ảnh bài làm.",
  worksheet_guide_answer_needs_review: "Đối chiếu vùng chữ vừa tách từ dòng kẻ và ghép đúng câu trước khi chấm.",
  boxed_answer_needs_review: "Đối chiếu phần chữ trong khung trả lời trước khi chấm.",
  boxed_number_inferred: "Số câu được suy ra từ hai câu bên cạnh. Hãy đối chiếu với đề.",
  worksheet_writing_needs_review: "Cần kiểm tra phần viết bên dưới các câu Đúng/Sai.",
};
const DOCUMENTS = ".pdf,.png,.jpg,.jpeg";
const MAX_FILES = 8;
const MIB = 1024 ** 2;

type FileSlot = "submission" | "original";
type SelectedFile = { id: number; file: File };

function FilePicker({ slot, files, onPick, onRemove }: {
  slot: FileSlot;
  files: SelectedFile[];
  onPick: (files: File[]) => void;
  onRemove: (id: number) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const isSubmission = slot === "submission";
  const title = isSubmission ? "Tệp bài làm" : "Đề gốc (tùy chọn)";
  const action = isSubmission
    ? files.length ? "Thêm tệp bài làm" : "Chọn tệp bài làm"
    : files.length ? "Đổi tệp đề gốc" : "Chọn tệp đề gốc";

  return (
    <div className="min-w-0 rounded-2xl border border-card-edge bg-white p-4 sm:p-5">
      <h2 id={`recognition-${slot}-title`} className="m-0 text-lg font-extrabold">{title}</h2>
      <p id={`recognition-${slot}-hint`} className="mt-1 text-sm text-muted">
        {isSubmission ? "Tối đa 8 trang theo thứ tự của một bài làm." : "Dùng để đối chiếu câu hỏi trên bài làm."}
      </p>
      <div className="mt-4">
        <input
          ref={input}
          id={`recognition-${slot}`}
          type="file"
          name={slot}
          className="peer sr-only"
          aria-labelledby={`recognition-${slot}-title`}
          aria-describedby={`recognition-${slot}-hint`}
          aria-required={isSubmission}
          accept={DOCUMENTS}
          multiple={isSubmission}
          onChange={(event) => {
            const picked = Array.from(event.currentTarget.files ?? []);
            event.currentTarget.value = "";
            if (picked.length) onPick(picked);
          }}
        />
        <label
          htmlFor={`recognition-${slot}`}
          className={`flex min-h-14 cursor-pointer items-center justify-center gap-2.5 rounded-xl border border-dashed px-3 py-2 text-center font-extrabold transition-colors peer-disabled:cursor-not-allowed peer-disabled:opacity-60 peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-hand ${
            isSubmission ? "border-exams/45 bg-exams-pale/55 text-exams-deep hover:bg-exams-pale" : "border-line bg-tint text-ink hover:bg-tint-2"
          }`}
        >
          <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg bg-white text-xl leading-none">+</span>
          {action}
        </label>
      </div>
      {files.length > 0 && (
        <ul aria-label={isSubmission ? "Bài làm đã chọn" : "Đề gốc đã chọn"} className="mt-3 grid list-none gap-2 p-0">
          {files.map(({ id, file }) => (
            <li key={id} className="flex min-w-0 items-center gap-2 rounded-xl border border-card-edge bg-canvas px-3 py-1.5">
              <div className="min-w-0 flex-1">
                <p className="m-0 text-sm font-bold [overflow-wrap:anywhere]">{file.name}</p>
                <p className="m-0 text-xs text-muted">{formatBytes(file.size)}</p>
              </div>
              <button
                type="button"
                aria-label={`Xóa ${file.name}`}
                title={`Xóa ${file.name}`}
                onClick={() => {
                  onRemove(id);
                  input.current?.focus();
                }}
                className="grid size-11 shrink-0 place-items-center rounded-full bg-chip/75 text-2xl leading-none text-ink transition-colors hover:bg-pen-soft hover:text-pen-deep disabled:opacity-50"
              >
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ProcessingErrors({ errors }: { errors: ProcessingError[] }) {
  if (!errors.length) return null;
  return (
    <ul className="list-disc rounded-xl bg-tint-2 py-2 pr-3 pl-8 text-pen-deep">
      {errors.map(({ stage, code }, index) => <li key={`${stage}-${index}`}>{ERRORS[code] ?? `${stage} · ${code}`}</li>)}
    </ul>
  );
}

function gradingRegions(result: RecognitionResult): AnswerRegion[] {
  return result.pages.flatMap((page) => {
    const regions: AnswerRegion[] = page.questions.map((candidate, index) => {
      const raw = Array.isArray(candidate.raw_prediction) ? null : candidate.raw_prediction;
      const number = raw?.detected_question_number;
      const kind = raw?.kind === "true_false_mark" || candidate.question_type === "true_false" ? "true_false"
        : raw?.kind === "inline_fill" ? "fill_blank" : candidate.question_type === "multiple_choice" ? "multiple_choice" : "written";
      const description = raw?.selected_area ? `Vùng tự luận ${index+1}` : raw?.section ? `Nhóm ${raw.section} · Ô ${number}` : number ? `Câu ${number}`
        : raw?.kind === "ruled_writing_task" ? "Bài viết" : `Vùng ${index+1}`;
      const options = candidate.resolved_prediction.selected_options;
      const answer = kind === "true_false" && typeof raw?.value === "boolean" ? (raw.value ? "Đúng" : "Sai")
        : kind === "multiple_choice" ? (options.length === 1 ? options[0] : "") : candidate.raw_recognized_answer ?? "";
      return { id: candidate.candidate_id, questionId: candidate.question_id,
        label: `Trang ${page.page_number} · ${description}`, question: candidate.question_text ?? "", answer, kind };
    });
    return regions.map((region, index) => regions.some((other) => other.id !== region.id && other.label === region.label)
      ? { ...region, label: `${region.label} · Vùng ${index+1}` } : region);
  });
}

function Results({ result, previews, jobId, onRead }: RecognitionResponse & {
  jobId: string;
  onRead: (page: number, candidate: Candidate) => void;
}) {
  return (
    <section id="ocr-results" aria-label="Kết quả nhận diện" className="flex min-w-0 scroll-mt-24 flex-col gap-4" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-2xl font-extrabold">
          {result.status === "review_required" ? "Kết quả OCR cần kiểm tra" : "Chưa có kết quả đủ để đối chiếu"}
        </h2>
        <a href="#grading-draft" className={buttonClass("soft")}>Qua chấm bài</a>
      </div>
      <ProcessingErrors errors={result.processing_errors} />
      {result.rejected_uploads?.map((file) => (
        <p key={file.file_index} className="rounded-xl bg-tint-2 px-4 py-2 text-sm text-pen-deep">
          Không đọc được tệp {file.filename}.
        </p>
      ))}
      {result.warnings?.map((warning) => <p key={warning} className="text-sm text-muted">{WARNINGS[warning] ?? warning}</p>)}
      {result.pages.map((page) => {
        const preview = previews.find((item) => item.page_number === page.page_number);
        const lines = page.ocr_lines.flatMap(({ text }) => text ? [text] : []);
        const writingTasks = page.questions.filter(({ raw_prediction: raw }) =>
          raw && !Array.isArray(raw) && raw.kind === "ruled_writing_task" && !raw.selected_area);
        const selectedCount = page.questions.filter(({ raw_prediction: raw }) =>
          raw && !Array.isArray(raw) && raw.selected_area).length;
        const fillCount = page.questions.filter(({ raw_prediction: raw }) =>
          raw && !Array.isArray(raw) && raw.kind === "inline_fill").length;
        const markCount = page.questions.filter(({ raw_prediction: raw }) =>
          raw && !Array.isArray(raw) && raw.kind === "true_false_mark").length;
        const questionCount = page.questions.length - writingTasks.length - fillCount - markCount - selectedCount;
        const reasons = page.review_reasons.filter((reason) =>
          reason !== "registration_failed" || !page.review_reasons.includes("auto_reference_fallback"));
        const summary = [questionCount && `${questionCount} câu nhận diện`, markCount && `${markCount} câu Đúng/Sai`,
          fillCount && `${fillCount} ô điền từ`, writingTasks.length && "Bài viết", selectedCount && `${selectedCount} vùng đọc lại`]
          .filter(Boolean).join(" · ") || (lines.length ? `${lines.length} dòng OCR` : "Chưa đọc được nội dung");
        return (
          <details key={page.page_id} open={page.page_number === 1} className="rounded-3xl border border-line bg-white p-5">
            <summary className="cursor-pointer font-extrabold">
              Trang {page.page_number} · {summary}
              {page.source_document && <span className="ml-2 break-all text-sm font-normal text-muted">{page.source_document.filename}</span>}
            </summary>
            <div className="mt-4 grid gap-5 xl:grid-cols-2">
              {preview && <WritingAreaPicker jobId={jobId} page={page.page_number} preview={preview.jpeg_base64} onRead={onRead} />}
              <div className="flex min-w-0 flex-col gap-3">
                <ProcessingErrors errors={page.processing_errors} />
                {!!reasons.length && <p className="break-words text-sm text-muted">{reasons.map((reason) => WARNINGS[reason] ?? ERRORS[reason] ?? reason).join(" · ")}</p>}
                {page.questions.map((question) => {
                  const { answer_state, selected_options, canceled_options, ambiguous_options } = question.resolved_prediction;
                  const answer = question.raw_recognized_answer || selected_options.join(", ");
                  const raw = question.raw_prediction;
                  const detected = raw && !Array.isArray(raw) ? raw.detected_question_number : null;
                  const boxed = raw && !Array.isArray(raw) && raw.kind === "boxed_answer";
                  const writingLines = raw && !Array.isArray(raw) && (raw.kind === "ruled_writing_task" || boxed)
                    && raw.answer_lines?.length ? raw.answer_lines : null;
                  const isTrueFalse = raw && !Array.isArray(raw) && raw.kind === "true_false_mark";
                  const fillSection = raw && !Array.isArray(raw) && raw.kind === "inline_fill" ? raw.section : null;
                  const studentMark = isTrueFalse && typeof raw.value === "boolean"
                    ? (raw.value ? "Học sinh đánh dấu Đúng (✓)" : "Học sinh đánh dấu Sai (×)")
                    : null;
                  const reviewReasons = question.review_reasons.filter((reason) => reason !== "boxed_answer_blank");
                  const label = raw && !Array.isArray(raw) && raw.selected_area ? "Bản chép vùng tự luận"
                    : fillSection ? `Điền từ · Nhóm ${fillSection} · Ô ${detected}` : boxed ? `Câu ${detected}`
                    : writingLines ? "Bản chép bài viết"
                    : question.question_id ? `Câu ${question.question_id}`
                    : detected ? `Câu ${detected} · ${isTrueFalse ? "Đúng/Sai" : "cần đối chiếu"}` : "Chưa khớp số câu";
                  return (
                    <article key={question.candidate_id} className="rounded-xl border border-line p-3 [overflow-wrap:anywhere]">
                      <h3 className="font-extrabold">{label}</h3>
                      {question.question_text && <p>{question.question_text}</p>}
                      {!writingLines && <p className="text-sm font-bold text-pen-deep">{boxed && answer_state === "blank"
                        ? "Ô trả lời trống · cần xác nhận" : studentMark ?? STATES[answer_state] ?? answer_state}</p>}
                      {writingLines ? (
                        <div className="mt-2 grid gap-1">
                          {writingLines.map((line) => (
                            <p key={line.line_number} className={`m-0 whitespace-pre-wrap ${line.needs_review ? "rounded-sm bg-doubt-bg px-1 text-doubt-text" : ""}`}>
                              {line.text ?? `Dòng ${line.line_number} cần đối chiếu`}
                            </p>
                          ))}
                        </div>
                      ) : !isTrueFalse && answer && <p className="whitespace-pre-wrap">{answer}</p>}
                      {!!canceled_options.length && <p className="text-sm">Đã gạch: {canceled_options.join(", ")}</p>}
                      {!!ambiguous_options.length && <p className="text-sm">Chưa rõ: {ambiguous_options.join(", ")}</p>}
                      {!!reviewReasons.length && <p className="text-sm text-muted">
                        {reviewReasons.map((reason) => WARNINGS[reason] ?? reason).join(" · ")}
                      </p>}
                    </article>
                  );
                })}
                {!writingTasks.length && !!lines.length && (
                  <details open={page.questions.length === 0}>
                    <summary className="cursor-pointer font-bold">Văn bản OCR theo dòng</summary>
                    <p className="mt-2 whitespace-pre-wrap [overflow-wrap:anywhere]">{lines.join("\n")}</p>
                  </details>
                )}
              </div>
            </div>
          </details>
        );
      })}
    </section>
  );
}

export function RecognitionPage() {
  const [files, setFiles] = useState<Record<FileSlot, SelectedFile[]>>({ submission: [], original: [] });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState<(RecognitionResponse & { jobId: string }) | null>(null);
  const [lastWritingRegion, setLastWritingRegion] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const nextFileId = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  useEffect(() => () => activeRequest.current?.abort(), []);

  function addWritingCandidate(jobId: string, targetPage: number, candidate: Candidate) {
    setData((current) => {
      if (!current || current.jobId !== jobId) return current;
      const pages = current.result.pages.map((page) => page.page_number === targetPage
        && !page.questions.some((q) => q.candidate_id === candidate.candidate_id)
        ? { ...page, questions: [...page.questions, candidate] } : page);
      const status = current.result.processing_errors.length ? current.result.status : "review_required";
      return { ...current, result: { ...current.result, pages, status } };
    });
    setLastWritingRegion(candidate.candidate_id);
  }

  function updateFiles(slot: FileSlot, selection: SelectedFile[]) {
    setFiles((current) => ({ ...current, [slot]: selection }));
    setError("");
    setData(null);
    setLastWritingRegion(null);
  }

  function pickFiles(slot: FileSlot, picked: File[]) {
    if (slot === "submission" && files.submission.length + picked.length > MAX_FILES) {
      setError(`Chọn tối đa ${MAX_FILES} tệp bài làm.`);
      return;
    }
    const invalid = picked.find((file) => file.size === 0 || file.size > 24 * MIB || !/\.(?:pdf|png|jpe?g)$/i.test(file.name));
    if (invalid) {
      setError(`Tệp “${invalid.name}” phải là PDF, PNG hoặc JPEG, có nội dung và tối đa 24 MiB.`);
      return;
    }
    const added = picked.map((file) => ({ id: nextFileId.current++, file }));
    const selection = slot === "submission" ? [...files.submission, ...added] : added;
    const other = slot === "submission" ? files.original : files.submission;
    if ([...selection, ...other].reduce((total, { file }) => total + file.size, 0) > 96 * MIB) {
      setError("Tổng dung lượng tệp tải lên tối đa 96 MiB.");
      return;
    }
    updateFiles(slot, selection);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (activeRequest.current || !files.submission.length) return;
    const form = new FormData();
    for (const { file } of files.submission) form.append("submission", file);
    if (files.original[0]) form.set("original", files.original[0].file);
    const controller = new AbortController();
    activeRequest.current = controller;
    setError("");
    setData(null);
    setPending(true);
    setStatus("Đang tải tệp…");
    try {
      const { signal } = controller;
      const job = await cvResponse<{ job_id: string }>(`${API_BASE_URL}/cv/jobs`, { method: "POST", body: form, signal });
      setStatus("Đang chờ xử lý…");
      let connectionFailures = 0;
      for (;;) {
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
        signal.throwIfAborted();
        let progress: RecognitionJob;
        try {
          progress = await cvResponse(`${API_BASE_URL}/cv/jobs/${encodeURIComponent(job.job_id)}`, { signal });
          connectionFailures = 0;
        } catch (cause) {
          if (!(cause instanceof TypeError) || signal.aborted || ++connectionFailures >= 10) throw cause;
          setStatus("Đang kết nối lại để lấy kết quả…");
          continue;
        }
        if (progress.status === "failed") throw new Error(progress.error ?? "Lượt nhận diện gặp lỗi.");
        if (progress.status === "completed") {
          if (!progress.result || !progress.previews) throw new Error("Backend trả kết quả không đầy đủ.");
          setData({ result: progress.result, previews: progress.previews, jobId: job.job_id });
          break;
        }
        setStatus(progress.status === "queued" ? "Đang chờ xử lý…" : progress.total_pages
          ? `Đã xử lý ${progress.processed_pages}/${progress.total_pages} trang.` : "Đang chuẩn bị tài liệu…");
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(cause instanceof TypeError ? "Không kết nối được Backend OCR." : (cause as Error).message);
      }
    } finally {
      activeRequest.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <main id="noi-dung" className={PAGE_CONTAINER}>
      <header className="rounded-[28px] bg-linear-to-r from-exams-dark to-exams px-6 py-6 text-white shadow-sm sm:px-8 sm:py-8">
        <h1 className="m-0 font-display text-3xl leading-tight font-extrabold sm:text-4xl">Nhận diện bài làm</h1>
      </header>
      <form onSubmit={submit} aria-busy={pending} className="min-w-0 rounded-[28px] border border-card-edge bg-white p-4 shadow-sm sm:p-6">
        <fieldset disabled={pending} className="grid min-w-0 gap-4">
          <div className="grid gap-4 md:grid-cols-2">
            {(["submission", "original"] as const).map((slot) => (
              <FilePicker
                key={slot}
                slot={slot}
                files={files[slot]}
                onPick={(picked) => pickFiles(slot, picked)}
                onRemove={(id) => updateFiles(slot, files[slot].filter((item) => item.id !== id))}
              />
            ))}
          </div>
          {error && <p role="alert" className="m-0 rounded-xl bg-tint-2 px-4 py-3 text-sm font-bold text-pen-deep">{error}</p>}
          <div className="flex flex-col gap-3 border-t border-card-edge pt-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="m-0 text-sm text-muted" role="status">
              {pending ? status : "PDF, PNG hoặc JPEG · 24 MiB/tệp, 96 MiB/lượt"}
            </p>
            <Button type="submit" variant="primary" disabled={pending || files.submission.length === 0} className="self-stretch sm:self-auto">
              {pending && <Spinner />}
              {pending ? "Đang nhận diện…" : "Nhận diện"}
            </Button>
          </div>
        </fieldset>
      </form>
      {data && <Results key={data.result.document_id} {...data}
        onRead={(page, candidate) => addWritingCandidate(data.jobId, page, candidate)} />}
      {data && <DraftGradingPanel key={data.jobId} jobId={data.jobId} regions={gradingRegions(data.result)}
        newRegionId={lastWritingRegion} />}
    </main>
  );
}

async function cvResponse<T>(url: string, options: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === "string" ? body.detail : `Backend trả lỗi HTTP ${response.status}.`);
  }
  if (!body) throw new Error("Không đọc được phản hồi từ Backend OCR.");
  return body;
}
