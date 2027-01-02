import { useState } from "react";
import { http } from "../../services/http";
import type { Exam } from "../../types";
import type { Assessment, Attachment, Candidate, Correction, Kind, Mark, Rubric, RubricVersion } from "./types";

const kinds: Record<Kind, string> = { written: "Tự luận", fill_blank: "Điền từ", rewrite: "Viết lại", multiple_choice: "Trắc nghiệm", true_false: "Đúng/Sai" };
const stateOptions = { answered: "Có câu trả lời", blank: "Bỏ trống", ambiguous: "Mơ hồ", multiple_selected: "Chọn nhiều", unknown: "Chưa xác định" };
const marks: Mark[] = ["A", "B", "C", "D"];

function start(candidate: Candidate, exam?: Exam): Correction {
  const raw = candidate.raw_prediction;
  const stored = exam?.questions.find(q => q.id === candidate.question_id);
  const kind = stored ? stored.kind === "open" ? "written" : stored.kind
    : candidate.question_type === "multiple_choice" ? "multiple_choice" : candidate.question_type === "true_false" ? "true_false"
    : raw && !Array.isArray(raw) && raw.kind === "inline_fill" ? "fill_blank" : "written";
  const detected = raw && !Array.isArray(raw) && /^\d{1,3}$/.test(raw.detected_question_number ?? "")
    ? Number(raw.detected_question_number) : /^\d{1,3}$/.test(candidate.question_id ?? "") ? Number(candidate.question_id) : null;
  return { candidate_id: candidate.candidate_id, question_id: stored?.id ?? null, question_number: stored?.number ?? (detected || null), kind,
    text: kind === "multiple_choice" ? "" : candidate.raw_recognized_answer ?? "",
    state: candidate.resolved_prediction.answer_state, selected: candidate.resolved_prediction.selected_options,
    canceled: candidate.resolved_prediction.canceled_options };
}

const defaultRubric: Rubric = { criteria: [{ id: "content", description: "", max_points: 1, levels: [], required_evidence: "" }],
  reference_answers: [], teacher_instructions: "" };

export function AssessmentCard({ result }: { result: Assessment }) {
  return <section className="ws-card ws-assessment" aria-label="Kết quả phân tích">
    <h3>Nhận xét tham khảo</h3>
    <p>{result.feedback}</p>
    {result.suggested_points !== null && <p>{result.provider === "openai" ? "Điểm đề xuất theo rubric" : "Điểm đối chiếu đáp án"} <strong>{result.suggested_points}</strong></p>}
    {result.provider_error && <p className="ws-warning" role="status">OpenAI chưa trả được phân tích ({result.provider_error}).</p>}
    {result.evidence && <blockquote>{result.evidence}</blockquote>}
    {result.criteria.length > 0 && <ul className="ws-findings">{result.criteria.map(item => <li key={item.criterion_id}>
      <strong>{item.criterion_id}{item.suggested_points !== undefined ? ` · ${item.suggested_points} điểm` : ""}</strong>
      <p>{item.feedback}</p>{item.evidence?.map((quote, index) => <blockquote key={index}>{quote}</blockquote>)}
    </li>)}</ul>}
    {result.detected_errors.length > 0 && <p><strong>Lỗi quan sát được</strong> {result.detected_errors.join(" · ")}</p>}
    {result.uncertainty && <p><strong>Điểm cần đối chiếu</strong> {result.uncertainty}</p>}
    {result.suggested_improvements.length > 0 && <p><strong>Gợi ý cải thiện</strong> {result.suggested_improvements.join(" · ")}</p>}
    <small>Rubric phiên bản {result.rubric_version} · {result.model ?? "Xử lý cục bộ"}</small>
    {result.teacher_review && <p className="ws-official"><strong>Đánh giá đã lưu trong hội thoại · {result.teacher_review.points} điểm</strong><br />{result.teacher_review.feedback}</p>}
  </section>;
}

export function ReviewPanel({ base, candidate, exam, saved, rubrics, files, working, allowRemote, onUpdate, onRequest }: {
  base: string; candidate: Candidate; exam?: Exam; saved?: Correction; rubrics: RubricVersion[]; files: Attachment[];
  working: boolean; allowRemote: boolean; onUpdate: () => Promise<void>;
  onRequest: (action: () => Promise<unknown>) => Promise<void>;
}) {
  const [draft, setDraft] = useState(() => saved ?? start(candidate, exam));
  const current = [...rubrics].reverse().find(item => item.candidate_id === candidate.candidate_id && saved
    && item.question_id === saved.question_id && item.kind === saved.kind);
  const [rubric, setRubric] = useState(current?.rubric ? { criteria: current.rubric.criteria,
    reference_answers: current.rubric.reference_answers, teacher_instructions: current.rubric.teacher_instructions } : defaultRubric);
  const [editing, setEditing] = useState(!current);
  const [remote, setRemote] = useState(false);
  const [notes, setNotes] = useState("");
  const [localError, setLocalError] = useState("");
  const isDirty = !saved || Object.keys(draft).some(key => JSON.stringify(draft[key as keyof Correction]) !== JSON.stringify(saved[key as keyof Correction]));

  function update(change: Partial<Correction>) { setDraft(previous => ({ ...previous, ...change })); }

  function option(value: Mark, side: "selected" | "canceled") {
    setDraft(previous => {
      const other = side === "selected" ? "canceled" : "selected";
      const primary = previous[side].includes(value) ? previous[side].filter(item => item !== value) : [...previous[side], value];
      const selected = side === "selected" ? primary : previous.selected.filter(item => item !== value);
      return { ...previous, [side]: primary, [other]: previous[other].filter(item => item !== value),
        state: selected.length === 1 ? "answered" : selected.length > 1 ? "multiple_selected" : "unknown" };
    });
  }

  async function importNotes(file: Attachment) {
    setLocalError("");
    await onRequest(async () => {
      const value = await http.get<{ text: string }>(`${base}/files/${file.id}/notes`);
      setNotes(value.text);
      if (file.file_name.toLowerCase().endsWith(".json")) {
        try {
          const data = JSON.parse(value.text);
          if (file.role === "rubric" && Array.isArray(data.criteria)) {
            setRubric({ criteria: data.criteria.map((item: Partial<import("./types").Criterion>, index: number) => ({
              id: String(item.id ?? `criterion-${index+1}`), description: String(item.description ?? ""),
              max_points: Number(item.max_points ?? 1), levels: Array.isArray(item.levels) ? item.levels.map(String) : [],
              required_evidence: String(item.required_evidence ?? ""),
            })), reference_answers: Array.isArray(data.reference_answers) ? data.reference_answers.map(String) : [],
              teacher_instructions: String(data.teacher_instructions ?? "") });
          } else if (file.role === "answer_key" && Array.isArray(data.reference_answers)) {
            setRubric(old => ({ ...old, reference_answers: data.reference_answers.map(String) }));
          }
        } catch {
          setLocalError("Không đọc được JSON. Bạn có thể nhập tiêu chí từ nội dung hiển thị bên dưới.");
        }
      }
    });
  }

  function saveReview() {
    void onRequest(async () => {
      const { candidate_id, question_id, question_number, text, kind, state, selected, canceled } = draft;
      await http.post(`${base}/reviews`, { json: { corrections: [{ candidate_id, question_id, question_number, text, kind, state, selected, canceled }] } });
      if (draft.question_id) {
        const number = exam?.questions.find(item => item.id === draft.question_id)?.number;
        update({ question_number: number ?? null });
      }
      await onUpdate();
    });
  }

  return <>
    <section className="ws-card ws-review" aria-label="Đối chiếu OCR">
      <div className="ws-card-head"><h3>Đối chiếu OCR</h3>{saved && <span className="ws-pill">Đã đối chiếu</span>}</div>
      {candidate.question_text && <p className="ws-question">{candidate.question_text}</p>}
      {!saved && candidate.review_reasons.includes("worksheet_guide_answer_needs_review") &&
        <p className="ws-muted">Kiểm tra chữ và số câu của vùng tìm được trên dòng kẻ.</p>}
      {candidate.confidence.recognition != null && <small>Tín hiệu OCR {Math.round(candidate.confidence.recognition*100)}%</small>}
      <details><summary>Bản OCR gốc</summary><pre>{candidate.raw_recognized_answer || candidate.resolved_prediction.selected_options.join(", ") || "Chưa có bản chép"}</pre></details>
      <div className="ws-form-grid">
        {exam && <label>Câu trong bộ đề<select value={draft.question_id ?? ""} onChange={event => {
          const q = exam.questions.find(item => item.id === event.target.value);
          update({ question_id: q?.id ?? null, question_number: q?.number ?? null, kind: q ? q.kind === "open" ? "written" : q.kind : draft.kind,
            ...(q ? { selected: [], canceled: [] } : {}) });
        }}><option value="">Chưa ghép</option>{exam.questions.map(q => <option value={q.id} key={q.id}>Câu {q.number}</option>)}</select></label>}
        {!draft.question_id && <label>Số câu<input type="number" min="1" max="999" step="1" value={draft.question_number ?? ""}
          onChange={event => update({ question_number: event.target.value ? Number(event.target.value) : null })} /></label>}
        <label>Dạng câu<select value={draft.kind} disabled={Boolean(draft.question_id)} onChange={event => {
          const kind = event.target.value as Kind;
          update({ kind, state: "unknown", selected: [], canceled: [], ...(kind === "multiple_choice" ? { text: "" } : {}) });
        }}>{Object.entries(kinds).map(([key,label]) => <option value={key} key={key}>{label}</option>)}</select></label>
        <label>Trạng thái<select value={draft.state} onChange={event => {
          const state = event.target.value as Correction["state"];
          update({ state, ...(state === "blank" ? { text: "", selected: [] } : {}) });
        }}>{Object.entries(stateOptions).map(([key,label]) => <option value={key} key={key}>{label}</option>)}</select></label>
      </div>
      {draft.kind === "multiple_choice" ? <div className="ws-form-grid">{(["selected","canceled"] as const).map(side =>
        <fieldset key={side}><legend>{side === "selected" ? "Đã chọn" : "Đã gạch"}</legend>{marks.map(mark =>
          <label key={mark} className="ws-check"><input type="checkbox" checked={draft[side].includes(mark)} onChange={() => option(mark,side)}/>{mark}</label>)}</fieldset>)}</div>
        : <label>Bản chép đã đối chiếu<textarea rows={4} maxLength={12000} value={draft.text} onChange={event => update({ text: event.target.value,
          ...(event.target.value.trim() && draft.state === "blank" ? { state: "answered" } : {}) })} /></label>}
      <button type="button" className="ws-primary" onClick={saveReview} disabled={working}>Xác nhận bản chép</button>
    </section>
    {saved && !isDirty && <section className="ws-card ws-rubric" aria-label="Rubric">
      <div className="ws-card-head"><h3>Rubric</h3>{current && <button type="button" onClick={() => setEditing(!editing)}>{editing ? "Thu gọn" : "Chỉnh rubric"}</button>}</div>
      {current && <p className="ws-muted">Phiên bản {current.version} · {current.rubric.criteria.length} tiêu chí</p>}
      {editing && <>
        {exam && saved.question_id && <button type="button" disabled={working} onClick={() => void onRequest(async () => {
          await http.post(`${base}/rubrics/${encodeURIComponent(candidate.candidate_id)}/from-exam`);
          setEditing(false); await onUpdate();
        })}>Xác nhận rubric từ bộ đề</button>}
        <div className="ws-file-actions">{files.filter(file => file.role === "rubric" || file.role === "answer_key").map(file => (
          <button type="button" key={file.id} disabled={working} onClick={() => void importNotes(file)}>Đọc {file.file_name}</button>
        ))}</div>
        {notes && <details open><summary>Nội dung tệp</summary><pre>{notes}</pre></details>}
        {localError && <p role="alert">{localError}</p>}
        {rubric.criteria.map((criterion, index) => <div className="ws-criterion" key={criterion.id}>
          <label>Tiêu chí {index+1}<input value={criterion.description} maxLength={1000} onChange={event => setRubric(old => ({ ...old,
            criteria: old.criteria.map(item => item.id === criterion.id ? { ...item, description: event.target.value } : item) }))} /></label>
          <label>Điểm tối đa<input type="number" min="0.01" max="100" step="any" value={criterion.max_points || ""} onChange={event => setRubric(old => ({ ...old,
    criteria: old.criteria.map(item => item.id === criterion.id ? { ...item, max_points: Number(event.target.value) } : item) }))} /></label>
          {rubric.criteria.length > 1 && <button type="button" aria-label={`Xóa tiêu chí ${index+1}`} onClick={() => setRubric(old => ({ ...old,
            criteria: old.criteria.filter(item => item.id !== criterion.id) }))}>×</button>}
        </div>)}
        <details><summary>Mức đạt và bằng chứng cần tìm</summary>{rubric.criteria.map((criterion, index) => <div key={criterion.id}>
          <label>Mức đạt tiêu chí {index+1}<textarea rows={2} value={criterion.levels.join("\n")} onChange={event => setRubric(old => ({ ...old,
            criteria: old.criteria.map(item => item.id === criterion.id ? { ...item, levels: event.target.value.split("\n").slice(0, 8) } : item) }))} /></label>
          <label>Bằng chứng cho tiêu chí {index+1}<input maxLength={500} value={criterion.required_evidence} onChange={event => setRubric(old => ({ ...old,
            criteria: old.criteria.map(item => item.id === criterion.id ? { ...item, required_evidence: event.target.value } : item) }))} /></label>
        </div>)}</details>
        <button type="button" disabled={rubric.criteria.length >= 20} onClick={() => setRubric(old => ({ ...old,
          criteria: [...old.criteria, { id: crypto.randomUUID(), description: "", max_points: 1, levels: [], required_evidence: "" }] }))}>Thêm tiêu chí</button>
        <label>Đáp án mẫu, mỗi dòng một phương án<textarea rows={2} value={rubric.reference_answers.join("\n")} onChange={event => setRubric(old => ({ ...old,
          reference_answers: event.target.value.split("\n") }))} /></label>
        <label>Hướng dẫn cho tiêu chí<textarea rows={2} maxLength={1500} value={rubric.teacher_instructions} onChange={event => setRubric(old => ({ ...old,
          teacher_instructions: event.target.value }))} /></label>
        <button type="button" className="ws-primary" disabled={working || !rubric.criteria.length || rubric.criteria.some(item => !item.description.trim() || item.max_points <= 0)}
          onClick={() => void onRequest(async () => {
            await http.post(`${base}/rubrics`, { json: { candidate_id: candidate.candidate_id, rubric: { ...rubric,
              reference_answers: rubric.reference_answers.filter(text => text.trim()) } } });
            setEditing(false); await onUpdate();
          })}>Xác nhận rubric</button>
      </>}
      {current && <>
        {allowRemote && (draft.kind === "written" || draft.kind === "rewrite") && <label className="ws-check">
          <input type="checkbox" checked={remote} onChange={event => setRemote(event.target.checked)} />Gửi bản chép đã duyệt đã ẩn thông tin định danh cho OpenAI
        </label>}
        <button type="button" className="ws-primary" disabled={working} onClick={() => void onRequest(async () => {
          await http.post(`${base}/assessment`, { json: { candidate_id: candidate.candidate_id, allow_openai: remote,
            request_id: crypto.randomUUID() } }); await onUpdate();
        })}>Phân tích câu</button>
      </>}
    </section>}
  </>;
}

export function TeacherAssessment({ result, maximum, onSave, busy }: {
  result: Assessment; maximum: number; onSave: (points: number, feedback: string) => void; busy: boolean;
}) {
  const [points, setPoints] = useState("");
  const [feedback, setFeedback] = useState("");
  return <form className="ws-card ws-rubric" onSubmit={event => { event.preventDefault(); onSave(Number(points), feedback.trim()); }}>
    <h3>Đánh giá độc lập của giáo viên</h3>
    {result.suggested_points !== null && <button type="button" className="ws-primary" disabled={busy}
      onClick={() => onSave(result.suggested_points!, "Đã xác nhận điểm đề xuất.")}>Xác nhận điểm đề xuất</button>}
    <label>Điểm do giáo viên nhập / {maximum}<input type="number" step="0.01" min="0" max={maximum}
      value={points} required onChange={event => setPoints(event.target.value)} /></label>
    <label>Nhận xét của giáo viên<textarea value={feedback} rows={2} maxLength={5000} required onChange={event => setFeedback(event.target.value)} /></label>
    <button className="ws-primary" type="submit" disabled={busy || !points || !feedback.trim()}>Lưu đánh giá trong hội thoại</button>
    <small>Để ghi điểm chính thức cho học viên, xác nhận điểm trong màn Chấm bài.</small>
    <input type="hidden" name="assessment" value={result.assessment_id} />
  </form>;
}
