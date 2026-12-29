import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/Button";
import { BannerSheet, PageBanner } from "../../components/PageBanner";
import { Spinner } from "../../components/StatusViews";
import { API_BASE_URL } from "../../config";
import { PAGE_CONTAINER } from "../../layouts/pageTheme";

const DOCUMENT_TYPES = {
  free_form_handwritten_answers: "Bài viết tay tự do",
  template_based_written_answers: "Bài viết theo mẫu",
  template_based_multiple_choice: "Trắc nghiệm có đề gốc",
  template_free_multiple_choice: "Trắc nghiệm thiếu đề gốc (thử nghiệm)",
} as const;

type DocumentType = keyof typeof DOCUMENT_TYPES;
type ProcessingError = { stage: string; code: string };
type Candidate = {
  candidate_id: string;
  question_id: string | null;
  question_text: string | null;
  raw_recognized_answer: string | null;
  resolved_prediction: { answer_state: string; selected_options: string[]; canceled_options: string[]; ambiguous_options: string[] };
  review_reasons: string[];
};
type RecognitionResult = {
  document_id: string;
  status: "review_required" | "blocked";
  processing_errors: ProcessingError[];
  pages: {
    page_id: string;
    page_number: number;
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
  exif_rotation_requires_normalized_upload: "Hãy xoay ảnh về đúng chiều và lưu lại trước khi tải lên.",
  pipeline_failed: "CV xử lý trang thất bại. Kiểm tra nhật ký Backend và cấu hình mô hình.",
};
const DOCUMENTS = ".pdf,.png,.jpg,.jpeg";
const FIELD = "min-h-11 w-full min-w-0 rounded-xl border border-line bg-white px-3 py-2 text-ink";

function ProcessingErrors({ errors }: { errors: ProcessingError[] }) {
  if (!errors.length) return null;
  return (
    <ul className="list-disc rounded-xl bg-tint-2 py-2 pr-3 pl-8 text-pen-deep">
      {errors.map(({ stage, code }, index) => <li key={`${stage}-${index}`}>{ERRORS[code] ?? `${stage} · ${code}`}</li>)}
    </ul>
  );
}

function Results({ result, previews }: RecognitionResponse) {
  return (
    <section aria-label="Kết quả nhận diện" className="flex min-w-0 flex-col gap-4" aria-live="polite">
      <h2 className="text-2xl font-extrabold">
        {result.status === "review_required" ? "Kết quả OCR cần kiểm tra" : "Chưa có kết quả đủ để đối chiếu"}
      </h2>
      <ProcessingErrors errors={result.processing_errors} />
      {result.pages.map((page) => {
        const preview = previews.find((item) => item.page_number === page.page_number);
        const lines = page.ocr_lines.flatMap(({ text }) => text ? [text] : []);
        return (
          <details key={page.page_id} open={page.page_number === 1} className="rounded-3xl border border-line bg-white p-5">
            <summary className="cursor-pointer font-extrabold">Trang {page.page_number} · {page.questions.length} câu nhận diện</summary>
            <div className="mt-4 grid gap-5 xl:grid-cols-2">
              {preview && <img src={`data:image/jpeg;base64,${preview.jpeg_base64}`} alt={`Vùng nhận diện trên trang ${page.page_number}`} className="h-auto w-full rounded-xl border border-line" />}
              <div className="flex min-w-0 flex-col gap-3">
                <ProcessingErrors errors={page.processing_errors} />
                {!!page.review_reasons.length && <p className="break-words text-sm text-muted">{page.review_reasons.join(" · ")}</p>}
                {page.questions.map((question) => {
                  const { answer_state, selected_options, canceled_options, ambiguous_options } = question.resolved_prediction;
                  const answer = question.raw_recognized_answer || selected_options.join(", ");
                  return (
                    <article key={question.candidate_id} className="rounded-xl border border-line p-3 [overflow-wrap:anywhere]">
                      <h3 className="font-extrabold">{question.question_id ? `Câu ${question.question_id}` : "Chưa khớp số câu"}</h3>
                      {question.question_text && <p>{question.question_text}</p>}
                      <p className="text-sm font-bold text-pen-deep">{STATES[answer_state] ?? answer_state}</p>
                      {answer && <p className="whitespace-pre-wrap">{answer}</p>}
                      {!!canceled_options.length && <p className="text-sm">Đã gạch: {canceled_options.join(", ")}</p>}
                      {!!ambiguous_options.length && <p className="text-sm">Chưa rõ: {ambiguous_options.join(", ")}</p>}
                      {!!question.review_reasons.length && <p className="text-sm text-muted">{question.review_reasons.join(" · ")}</p>}
                    </article>
                  );
                })}
                {!!lines.length && (
                  <details>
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
  const [mode, setMode] = useState<DocumentType>("free_form_handwritten_answers");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState<RecognitionResponse | null>(null);
  const activeRequest = useRef<AbortController | null>(null);
  useEffect(() => () => activeRequest.current?.abort(), []);

  const freeForm = mode === "free_form_handwritten_answers";
  const written = mode === "template_based_written_answers";
  const originalRequired = written || mode === "template_based_multiple_choice";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (activeRequest.current) return;
    const form = new FormData(event.currentTarget);
    const files = form.getAll("submission");
    if (files.length > 8) {
      setError("Chọn tối đa 8 tệp bài làm.");
      setData(null);
      return;
    }
    for (const [name, entry] of Array.from(form)) {
      if (entry instanceof File && entry.size === 0 && !entry.name) form.delete(name);
    }
    const controller = new AbortController();
    activeRequest.current = controller;
    setError("");
    setData(null);
    setPending(true);
    try {
      const response = await fetch(`${API_BASE_URL}/cv/recognize`, { method: "POST", body: form, signal: controller.signal });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : `Backend trả lỗi HTTP ${response.status}.`);
      }
      const body: RecognitionResponse = await response.json();
      setData(body);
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
      <PageBanner theme="exams" title="Nhận diện bài làm" description="Tải bài làm lên để đối chiếu chữ viết và đáp án trên từng trang." />
      <BannerSheet>
        <form onSubmit={submit} aria-busy={pending} className="rounded-3xl border border-line bg-white p-5 sm:p-7">
          <fieldset disabled={pending} className="grid min-w-0 gap-4 sm:grid-cols-2">
            <label className="grid gap-1 font-bold">
              Mã đề
              <input name="exam_id" required maxLength={120} className={FIELD} />
            </label>
            <div className="grid gap-1 font-bold">
              <label htmlFor="cv-document-type">Dạng bài làm</label>
              <select id="cv-document-type" name="document_type" value={mode} onChange={(event) => setMode(event.target.value as DocumentType)} className={FIELD}>
                {Object.entries(DOCUMENT_TYPES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select>
            </div>
            <label className="grid gap-1 font-bold sm:col-span-2">
              Tệp bài làm
              <input type="file" name="submission" accept={DOCUMENTS} required multiple className={FIELD} />
              <span className="text-sm font-normal text-muted">PDF, PNG hoặc JPEG. Tối đa 8 trang, 24 MiB mỗi tệp và 96 MiB tổng lượt tải.</span>
            </label>
            <div key={mode} className="contents">
              {(originalRequired || freeForm) && (
                <label className="grid gap-1 font-bold">
                  Đề gốc {freeForm && "(tùy chọn cùng danh sách câu)"}
                  <input type="file" name="original" accept={freeForm ? `${DOCUMENTS},.txt` : DOCUMENTS} required={originalRequired} className={FIELD} />
                </label>
              )}
              {mode !== "template_free_multiple_choice" && (
                <label className="grid gap-1 font-bold">
                  {freeForm ? "Danh sách câu JSON (tùy chọn cùng đề gốc)" : "Định nghĩa mẫu JSON"}
                  <input type="file" name="metadata" accept=".json" required={written} className={FIELD} />
                </label>
              )}
              {written && (
                <label className="grid gap-1 font-bold">
                  Ảnh tham chiếu mẫu (tùy chọn)
                  <input type="file" name="reference" accept=".png,.jpg,.jpeg" className={FIELD} />
                </label>
              )}
            </div>
            <div className="sm:col-span-2">
              <Button type="submit" variant="primary">
                {pending && <Spinner />}
                {pending ? "Đang nhận diện…" : "Chạy nhận diện"}
              </Button>
            </div>
          </fieldset>
          {error && <p role="alert" className="mt-4 font-bold text-pen-deep">{error}</p>}
        </form>
        {data && <Results key={data.result.document_id} {...data} />}
      </BannerSheet>
    </main>
  );
}
