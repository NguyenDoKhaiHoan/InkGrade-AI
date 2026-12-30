import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/Button";
import { API_BASE_URL } from "../../config";
import { useCatalog } from "../../stores/catalog";
import type { Rubric } from "../../types";

type Kind = "multiple_choice" | "true_false" | "fill_blank" | "rewrite" | "written";
export type AnswerRegion = {
  id: string;
  questionId: string | null;
  label: string;
  question: string;
  answer: string;
  kind: Kind;
};
type Item = {
  id: string;
  label: string;
  kind: Kind;
  candidateId: string;
  question: string;
  answer: string;
  reference: string;
  maxPoints: string;
  reviewed: boolean;
  rubric: Rubric | null;
  criteria?: { id: number; description: string; limit: string }[];
};
type Draft = {
  suggested_points: number;
  scored_max_points: number;
  max_points: number;
  review_count: number;
  rows: {
    id: string;
    label: string;
    reason: string;
    suggested_points: number | null;
    max_points: number;
    criterion_scores: { criterion_id: string; suggested_points: number }[];
  }[];
};

const kinds: Record<Kind, string> = {
  multiple_choice: "Trắc nghiệm A–D", true_false: "Đúng/Sai", fill_blank: "Điền từ",
  rewrite: "Viết lại câu", written: "Tự luận",
};
const reasons: Record<string, string> = {
  ocr_review_required: "Chờ đối chiếu bài làm",
  answer_missing: "Chưa có câu trả lời",
  missing_key: "Chưa có đáp án mẫu",
  student_instruction: "Cần kiểm tra nội dung bất thường",
  unclear_option: "Cần xác định lựa chọn",
  teacher_grading_required: "Cần giáo viên chấm theo rubric",
  matches_key: "Khớp đáp án",
  different_from_key: "Khác đáp án",
  blank_confirmed: "Đã xác nhận bỏ trống",
};
const field = "min-h-10 w-full rounded-lg border border-line bg-white px-2.5 py-1.5 text-sm focus:border-exams focus:outline-none";
const limit = 200;
const format = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 3 });

function rubricFor(item: Item): Rubric | null {
  if (!item.criteria) return item.rubric;
  return { id: item.id, version: 1, criteria: item.criteria.map((criterion) => ({
    id: String(criterion.id), description: criterion.description.trim(), max_points: Number(criterion.limit),
  })) };
}

function fromRegion(id: string, label: string, region?: AnswerRegion): Item {
  return {
    id, label, kind: region?.kind ?? "fill_blank", candidateId: region?.id ?? "",
    question: region?.question ?? "", answer: region?.answer ?? "", reference: "",
    maxPoints: "1", reviewed: false, rubric: null,
  };
}

function csvCell(text: string | number) {
  const value = String(text);
  const safe = /^[\s]*[=+\-@]/.test(value) ? "'" + value : value;
  return '"' + safe.replaceAll('"', '""') + '"';
}

export function DraftGradingPanel({ jobId, regions, newRegionId }: {
  jobId: string; regions: AnswerRegion[]; newRegionId?: string | null;
}) {
  const { exams } = useCatalog();
  const [examId, setExamId] = useState("");
  const [items, setItems] = useState<Item[]>(() => regions.length
    ? regions.slice(0, limit).map((region, index) => fromRegion(String(index+1), region.label, region))
    : [fromRegion("1", "Câu 1")]);
  const [nextId, setNextId] = useState(regions.length + 2);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [points, setPoints] = useState<Record<string, string>>({});
  const [criterionPoints, setCriterionPoints] = useState<Record<string, Record<string, string>>>({});
  const [confirmed, setConfirmed] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const added = useRef<string | null>(null);

  useEffect(() => {
    const region = regions.find((entry) => entry.id === newRegionId);
    if (examId || !region || added.current === region.id) return;
    added.current = region.id;
    setItems((current) => {
      if (current.some((item) => item.candidateId === region.id) || current.length >= limit) return current;
      const row = fromRegion(region.id, region.label, region);
      return current.length === 1 && current[0].id === "1" && !current[0].candidateId
        && !current[0].answer && !current[0].reference && !current[0].reviewed ? [row] : [...current, row];
    });
    setDraft(null);
    setConfirmed(false);
  }, [examId, newRegionId, regions]);

  function revise(rows: Item[]) {
    setItems(rows);
    setDraft(null);
    setConfirmed(false);
    setError("");
  }

  function patch(id: string, change: Partial<Item>) {
    revise(items.map((item) => item.id === id ? { ...item, ...change } : item));
  }

  function chooseExam(id: string) {
    const exam = exams.find((entry) => entry.id === id);
    if (exam && exam.questions.length > limit) {
      setError(`Bộ đề có hơn ${limit} câu. Hãy chọn bộ đề nhỏ hơn để chấm đủ số câu.`);
      return;
    }
    setExamId(id);
    if (!exam) {
      revise(regions.length ? regions.slice(0, limit).map((region, index) => fromRegion(String(index+1), region.label, region))
        : [fromRegion(String(nextId), "Câu 1")]);
      setNextId(Math.max(nextId+1, regions.length+2));
      return;
    }
    revise([...exam.questions].sort((a, b) => a.number-b.number).map((question) => {
      const matches = regions.filter((region) => region.questionId === question.id);
      const item = fromRegion(question.id, `Câu ${question.number}`, matches.length === 1 ? matches[0] : undefined);
      return {
        ...item, kind: question.kind === "open" ? "written" : question.kind,
        question: question.prompt, reference: question.reference_answer, maxPoints: String(question.max_points),
        rubric: question.rubric,
      };
    }));
  }

  function assignRegion(item: Item, id: string) {
    const region = regions.find((entry) => entry.id === id);
    patch(item.id, {
      candidateId: region?.id ?? "", answer: region?.answer ?? "", reviewed: false,
      ...(!examId && region ? { kind: region.kind, question: region.question,
        criteria: region.kind === "written" || region.kind === "rewrite" ? item.criteria : undefined } : {}),
    });
  }

  function setCriteria(item: Item, criteria: Item["criteria"]) {
    const total = criteria?.reduce((sum, row) => sum+Number(row.limit), 0);
    patch(item.id, { criteria, maxPoints: total === undefined ? item.maxPoints : String(Number(total.toFixed(3))) });
  }

  async function score(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !items.length) return;
    if (items.some((item) => item.criteria && (Number(item.maxPoints) > 100
      || item.criteria.some((criterion) => !criterion.description.trim())))) {
      setError("Nhập tên cho từng tiêu chí và giữ tổng điểm mỗi câu tối đa 100.");
      return;
    }
    setPending(true);
    setError("");
    setConfirmed(false);
    setDraft(null);
    try {
      const response = await fetch(`${API_BASE_URL}/grading/drafts`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recognition_job_id: items.some((item) => item.candidateId) ? jobId : null,
          items: items.map((item) => ({
            id: item.id, label: item.label, kind: item.kind, question: item.question,
            candidate_id: item.candidateId || null, reviewed: item.reviewed, answer: item.answer,
            references: (item.kind === "written" ? [item.reference] : item.reference.split(/\r?\n/))
              .map((value) => value.trim()).filter(Boolean),
            max_points: Number(item.maxPoints), rubric: rubricFor(item),
          })),
        }),
      });
      const value = await response.json();
      if (!response.ok) {
        throw new Error(typeof value.detail === "string" ? value.detail
          : "Kiểm tra đáp án, thang điểm và các vùng OCR đã ghép.");
      }
      const result = value as Draft;
      setDraft(result);
      setPoints(Object.fromEntries(result.rows.map((row) => [row.id, row.suggested_points?.toString() ?? ""])));
      setCriterionPoints(Object.fromEntries(result.rows.map((row) => [row.id, Object.fromEntries(
        row.criterion_scores.map((criterion) => [criterion.criterion_id, String(criterion.suggested_points)]),
      )])));
    } catch (cause) {
      setError(cause instanceof TypeError ? "Mất kết nối với Backend chấm bài." : (cause as Error).message);
    } finally {
      setPending(false);
    }
  }

  const complete = !!draft && items.every((item) => item.reviewed) && draft.rows.every((row) => {
    const point = points[row.id]?.trim();
    return !!point && Number.isFinite(Number(point)) && Number(point) >= 0 && Number(point) <= row.max_points;
  });
  const total = draft?.rows.reduce((sum, row) => sum + (Number(points[row.id]) || 0), 0) ?? 0;

  function scoreCriterion(rowId: string, criteria: Rubric["criteria"], criterionId: string, value: string) {
    const updated = { ...criterionPoints[rowId], [criterionId]: value };
    const valid = criteria.every((criterion) => {
      const point = updated[criterion.id]?.trim();
      return !!point && Number.isFinite(Number(point)) && Number(point) >= 0 && Number(point) <= criterion.max_points;
    });
    setCriterionPoints((current) => ({ ...current, [rowId]: updated }));
    const totalValue = valid
      ? String(Number(criteria.reduce((sum, criterion) => sum+Number(updated[criterion.id]), 0).toFixed(3))) : "";
    setPoints((current) => ({ ...current, [rowId]: totalValue }));
    setConfirmed(false);
  }

  function exportScores() {
    if (!draft || !complete || !confirmed) return;
    const lines: (string | number)[][] = [["Câu", "Điểm xác nhận", "Điểm tối đa"],
      ...draft.rows.map((row) => [row.label, Number(points[row.id]), row.max_points]),
      ["Tổng", Number(total.toFixed(3)), draft.max_points]];
    const url = URL.createObjectURL(new Blob(["\uFEFF", lines.map((line) => line.map(csvCell).join(",")).join("\r\n")], {
      type: "text/csv;charset=utf-8",
    }));
    const download = document.createElement("a");
    download.href = url;
    download.download = "inkgrade-diem-da-xac-nhan.csv";
    download.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <section id="grading-draft" aria-labelledby="grading-draft-title" className="scroll-mt-24 rounded-3xl border border-line bg-white p-5 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="grading-draft-title" className="m-0 text-2xl font-extrabold">Chấm bài sau nhận diện</h2>
          <p className="mt-1 text-sm text-muted">Ghép vùng OCR, kiểm tra bài làm rồi chấm theo đáp án và thang điểm.</p>
          <a href="#ocr-results" className="text-sm font-bold text-exams-deep underline underline-offset-4">Xem ảnh và kết quả OCR</a>
        </div>
        <label className="min-w-52 text-sm font-bold">
          Bộ đề
          <select className={field} value={examId} onChange={(event) => chooseExam(event.target.value)} disabled={pending}>
            <option value="">Nhập đáp án trực tiếp</option>
            {exams.filter((exam) => exam.questions.length).map((exam) => <option key={exam.id} value={exam.id}>{exam.title}</option>)}
          </select>
        </label>
      </div>
      {regions.length > limit && <p className="text-sm text-pen-deep">Mỗi bản chấm nhận tối đa {limit} câu. Các vùng OCR vẫn xem được ở trên.</p>}
      <form onSubmit={score} aria-busy={pending}>
        <fieldset disabled={pending} className="mt-4 grid gap-3">
          {items.map((item) => (
            <fieldset key={item.id} className="rounded-xl border border-line bg-canvas/60 p-3">
              <legend className="px-1 text-sm font-extrabold text-exams-deep">{item.label}</legend>
              <div className="grid gap-3 lg:grid-cols-[1fr_1fr_0.45fr]">
                <label className="text-sm font-bold">Vùng OCR
                  <select className={field} value={item.candidateId} onChange={(event) => assignRegion(item, event.target.value)}>
                    <option value="">Nhập từ ảnh bài làm</option>
                    {regions.map((region) => <option key={region.id} value={region.id}>{region.label}</option>)}
                  </select>
                </label>
                <label className="text-sm font-bold">Dạng câu
                  <select className={field} value={item.kind} onChange={(event) => {
                    const kind = event.target.value as Kind;
                    patch(item.id, { kind, criteria: kind === "written" || kind === "rewrite" ? item.criteria : undefined });
                  }}>
                    {Object.entries(kinds).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
                  </select>
                </label>
                <label className="text-sm font-bold">Điểm tối đa
                  <input className={field} type="number" min="0.001" max="100" step="0.001" required
                    value={item.maxPoints} readOnly={!!item.rubric || !!item.criteria}
                    onChange={(event) => patch(item.id, { maxPoints: event.target.value })} />
                </label>
              </div>
              {item.question && <p className="my-2 whitespace-pre-wrap text-sm">{item.question}</p>}
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                <label className="text-sm font-bold">Bài làm đã đọc
                  <textarea className={field} rows={item.kind === "written" ? 4 : 2} maxLength={12000} value={item.answer}
                    onChange={(event) => patch(item.id, { answer: event.target.value, reviewed: false })} />
                </label>
                <label className="text-sm font-bold">Đáp án mẫu
                  <textarea className={field} rows={item.kind === "written" ? 4 : 2}
                    placeholder={item.kind === "true_false" ? "Đúng hoặc Sai" : item.kind === "written"
                      ? "Bài mẫu đầy đủ, nếu có" : "Mỗi đáp án hợp lệ một dòng"}
                    value={item.reference} onChange={(event) => patch(item.id, { reference: event.target.value })} />
                </label>
              </div>
              {item.rubric && (
                <details className="text-sm">
                  <summary className="cursor-pointer font-bold">Tiêu chí chấm</summary>
                  <ul className="mt-1 list-disc pl-5">
                    {item.rubric.criteria.map((criterion) => (
                      <li key={criterion.id}>{criterion.description} ({format.format(criterion.max_points)} điểm)</li>
                    ))}
                  </ul>
                </details>
              )}
              {!examId && (item.kind === "written" || item.kind === "rewrite") && (
                <div className="mt-3 space-y-2">
                  {item.criteria?.map((criterion, index, criteria) => (
                    <div key={criterion.id} className="grid grid-cols-[minmax(0,1fr)_6rem_auto] items-end gap-2">
                      <label className="text-sm font-bold">Tiêu chí {index+1}
                        <input className={field} maxLength={1000} required value={criterion.description}
                          onChange={(event) => setCriteria(item, criteria.map((row) => row.id === criterion.id
                            ? { ...row, description: event.target.value } : row))} />
                      </label>
                      <label className="text-sm font-bold">Điểm tối đa
                        <input className={field} type="number" min="0.001" max="100" step="0.001" required value={criterion.limit}
                          onChange={(event) => setCriteria(item, criteria.map((row) => row.id === criterion.id
                            ? { ...row, limit: event.target.value } : row))} />
                      </label>
                      <Button type="button" variant="soft" aria-label={`Xóa tiêu chí ${index+1}`}
                        onClick={() => setCriteria(item, criteria.length === 1 ? undefined : criteria.filter((row) => row.id !== criterion.id))}>×</Button>
                    </div>
                  ))}
                  {(item.criteria?.length ?? 0) < 20 && <Button type="button" variant="outline" className="text-sm"
                    onClick={() => {
                      const criteria = item.criteria ?? [];
                      setCriteria(item, [...criteria, { id: (criteria.at(-1)?.id ?? 0)+1,
                        description: "", limit: criteria.length ? "1" : item.maxPoints }]);
                    }}>Thêm tiêu chí chấm</Button>}
                </div>
              )}
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <label className="flex items-center gap-2 text-sm font-bold">
                  <input type="checkbox" checked={item.reviewed} onChange={(event) => patch(item.id, { reviewed: event.target.checked })} />
                  {item.answer.trim() ? "Đã đối chiếu bài làm" : "Đã xác nhận học sinh bỏ trống"}
                </label>
                {!examId && items.length > 1 && (
                  <button type="button" aria-label={`Xóa ${item.label}`} className="text-sm font-bold text-pen-deep"
                    onClick={() => revise(items.filter((row) => row.id !== item.id))}>Xóa câu</button>
                )}
              </div>
            </fieldset>
          ))}
          <div className="flex flex-wrap justify-end gap-2">
            {!examId && items.length < limit && (
              <Button type="button" variant="outline" onClick={() => {
                revise([...items, fromRegion(String(nextId), `Câu thêm ${nextId}`)]);
                setNextId(nextId+1);
              }}>Thêm câu</Button>
            )}
            <Button type="submit" variant="primary" disabled={pending || !items.length}>{pending ? "Đang chấm…" : "Chấm nháp"}</Button>
          </div>
        </fieldset>
      </form>
      {error && <p role="alert" className="mt-3 rounded-lg bg-tint-2 p-3 text-sm text-pen-deep">{error}</p>}
      {draft && (
        <div className="mt-5 rounded-xl border border-line p-3" aria-live="polite">
          <h3 className="font-extrabold">Duyệt điểm</h3>
          <p className="text-sm text-muted">
            Đề xuất {format.format(draft.suggested_points)}/{format.format(draft.scored_max_points)} điểm trên phần đã chấm.
            {" "}{draft.review_count} câu cần kiểm tra.
          </p>
          <ul className="my-3 grid list-none gap-2 p-0">
            {draft.rows.map((row) => {
              const item = items.find((value) => value.id === row.id);
              const criteria = item && (item.kind === "written" || item.kind === "rewrite") ? rubricFor(item)?.criteria ?? [] : [];
              return <li key={row.id} className="grid items-start gap-3 rounded-lg bg-canvas px-3 py-2 text-sm sm:grid-cols-[1fr_auto]">
                <div className="min-w-0">
                  <strong>{row.label}</strong>
                  <p className="m-0 text-muted">{reasons[row.reason] ?? row.reason}
                    {row.suggested_points !== null && ` · Đề xuất ${format.format(row.suggested_points)}`}
                  </p>
                  {!criteria.length && (item?.rubric?.criteria ?? []).map((criterion) => {
                    const score = row.criterion_scores.find((entry) => entry.criterion_id === criterion.id);
                    return score && <p key={criterion.id} className="m-0 text-xs text-muted">
                      {criterion.description} · {format.format(score.suggested_points)}/{format.format(criterion.max_points)}
                    </p>;
                  })}
                  {!!criteria.length && <div className="mt-2 grid gap-2">
                    {criteria.map((criterion) => (
                      <label key={criterion.id} className="grid grid-cols-[1fr_auto_auto] items-center gap-2">
                        <span>{criterion.description}</span>
                        <input type="number" className={`${field} w-20`} min="0" max={criterion.max_points} step="0.001"
                          aria-label={`Điểm ${criterion.description} · ${row.label}`}
                          value={criterionPoints[row.id]?.[criterion.id] ?? ""}
                          onChange={(event) => scoreCriterion(row.id, criteria, criterion.id, event.target.value)} />
                        <span>/ {format.format(criterion.max_points)}</span>
                      </label>
                    ))}
                  </div>}
                </div>
                {criteria.length ? <output className="pt-1 font-bold">{points[row.id] || "—"} / {format.format(row.max_points)} điểm</output>
                  : <label className="flex shrink-0 flex-wrap items-center gap-1.5">
                  <span className="sr-only">Điểm xác nhận {row.label}</span>
                  <input type="number" className={`${field} w-20`} min="0" max={row.max_points} step="0.001"
                    value={points[row.id] ?? ""} onChange={(event) => {
                      setPoints((current) => ({ ...current, [row.id]: event.target.value }));
                      setConfirmed(false);
                    }} /> / {format.format(row.max_points)}
                </label>}
              </li>;
            })}
          </ul>
          <div className="flex flex-wrap items-center justify-between gap-2">
            {confirmed ? <strong>Điểm đã xác nhận {format.format(total)}/{format.format(draft.max_points)}</strong>
              : <span className="text-sm text-muted">Đối chiếu bài làm và nhập điểm cho tất cả các câu trước khi xác nhận.</span>}
            {confirmed ? <Button variant="outline" onClick={exportScores}>Tải bảng điểm CSV</Button>
              : <Button variant="primary" onClick={() => setConfirmed(true)} disabled={!complete}>Xác nhận điểm</Button>}
          </div>
        </div>
      )}
    </section>
  );
}
