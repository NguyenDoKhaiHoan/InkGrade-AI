import { useRef, useState } from "react";
import { errorMessage } from "../../services/errors";
import type { ImportedAnswerKey, Proposal, SuggestedKey } from "./types";

export function ProposalCard({ proposal, students, needsStudent, linked, busy, onSelect, onApprove, onSaveKey, onImportKey, onSuggestKey }: {
  proposal: Proposal;
  students: { id: string; name: string }[];
  needsStudent: boolean;
  linked: boolean;
  busy: boolean;
  onSelect: (id: string) => void;
  onApprove: (checkedRows: string[], studentId?: string) => void;
  onSaveKey?: (entries: string, points: string) => void;
  onImportKey?: (file: File) => Promise<ImportedAnswerKey>;
  onSuggestKey?: (originalText: string) => Promise<SuggestedKey>;
}) {
  const [checked, setChecked] = useState<string[]>([]);
  const [student, setStudent] = useState("");
  const [entries, setEntries] = useState(() => Object.entries(proposal.answer_key?.answers ?? {})
    .map(([number, option]) => `${number}:${option}`).join(" "));
  const [points, setPoints] = useState(String(proposal.answer_key?.points_per_question ?? 1));
  const [originalText, setOriginalText] = useState("");
  const [suggestion, setSuggestion] = useState<SuggestedKey | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [suggestionError, setSuggestionError] = useState("");
  const answerFile = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);
  const [importNotice, setImportNotice] = useState("");
  const [importError, setImportError] = useState("");
  const scored = proposal.rows.filter(row => row.suggested_points !== null);
  const subtotal = Number(scored.reduce((sum, row) => sum + (row.suggested_points ?? 0), 0).toFixed(2));
  const subtotalMaximum = Number(scored.reduce((sum, row) => sum + (row.maximum ?? 0), 0).toFixed(2));
  const pending = proposal.rows.length - scored.length;
  const unchecked = proposal.rows.filter(row => row.check_ocr && !checked.includes(row.id)).length;
  const ready = proposal.suggested_points !== null && unchecked === 0;

  async function importKey(file?: File) {
    if (!file || !onImportKey) return;
    setImporting(true);
    setImportNotice("");
    setImportError("");
    try {
      const key = await onImportKey(file);
      setEntries(key.entries);
      if (key.points_per_question !== null) setPoints(String(key.points_per_question));
      setImportNotice(`Đã đọc ${key.count} đáp án từ ${key.filename}.`);
    } catch (cause) { setImportError(errorMessage(cause)); }
    finally { setImporting(false); }
  }

  return <section className="ws-card ws-proposal" aria-label="Bảng điểm đề xuất">
    <h2>Bảng điểm đề xuất</h2>
    <p>{proposal.label}</p>
    {proposal.suggested_points !== null ? <p><strong>{proposal.suggested_points} / {proposal.maximum} điểm</strong></p>
      : scored.length ? <p>Điểm phần đã chấm <strong>{subtotal} / {subtotalMaximum} điểm</strong> · {scored.length}/{proposal.rows.length} câu</p>
      : <p><strong>Chưa có điểm đề xuất.</strong> {proposal.feedback}</p>}
    {onSaveKey && <details className="ws-grade-settings" open={!proposal.answer_key}>
      <summary>{proposal.answer_key ? "Sửa đáp án trắc nghiệm" : "Nhập đáp án trắc nghiệm"}</summary>
      <form className="ws-key-form" onSubmit={event => { event.preventDefault(); onSaveKey(entries.trim(), points); }}>
        {onImportKey && <>
          <input ref={answerFile} hidden type="file" accept=".txt,.csv,.json,.pdf,.docx" aria-label="Tệp đáp án"
            onChange={event => { void importKey(event.currentTarget.files?.[0]); event.currentTarget.value = ""; }} />
          <button type="button" disabled={busy || suggesting || importing} onClick={() => answerFile.current?.click()}>
            {importing ? "Đang đọc đáp án…" : "Tải tệp đáp án"}
          </button>
          {importNotice && <p role="status">{importNotice}</p>}
          {importError && <p role="alert" className="ws-warning">{importError}</p>}
        </>}
        <label>Đáp án theo số câu<textarea rows={3} placeholder="1:A 2:C 3:B" required maxLength={16000}
          value={entries} onChange={event => setEntries(event.target.value)} /></label>
        <label>Điểm mỗi câu<input type="number" step="0.01" min="0.01" max="100" required value={points}
          onChange={event => setPoints(event.target.value)} /></label>
        <button type="submit" className="ws-primary" disabled={busy || suggesting || importing || !entries.trim()}>Dùng đáp án và chấm</button>
      </form>
      {onSuggestKey && <details className="ws-key-suggestion">
        <summary>Đề xuất đáp án bằng GPT-4o</summary>
        <label>Nội dung đề gốc<textarea rows={4} maxLength={30000}
          placeholder="Dán đề gồm số câu, các phương án và đoạn đọc nếu có"
          value={originalText} onChange={event => setOriginalText(event.target.value)} /></label>
        <button type="button" disabled={busy || suggesting || importing} onClick={async () => {
          setSuggesting(true);
          setSuggestionError("");
          try {
            const result = await onSuggestKey(originalText.trim());
            setSuggestion(result);
            const choices = result.questions.flatMap(item => item.option ? [`${item.number}:${item.option}`] : []);
            if (choices.length) setEntries(choices.join(" "));
          } catch (cause) { setSuggestionError(errorMessage(cause)); }
          finally { setSuggesting(false); }
        }}>{suggesting ? "Đang phân tích đề…" : "Đề xuất đáp án"}</button>
        {suggestionError && <p className="ws-warning" role="alert">{suggestionError}</p>}
        {suggestion && <details open><summary>Giải thích của GPT-4o</summary>
          <p>Đối chiếu đáp án với đề gốc và bổ sung các câu thiếu trước khi chấm.</p>
          <ul>{suggestion.questions.map(item => <li key={item.number}>Câu {item.number} · {item.option ?? "Chưa đủ dữ liệu"} · {item.explanation}</li>)}</ul>
        </details>}
      </details>}
    </details>}
    {proposal.rows.length > 0 && <details className="ws-proposal-rows" open={proposal.rows.length <= 8}>
      <summary>Chi tiết từng câu</summary>
      {proposal.rows.map(row => <article className="ws-card" key={row.id}>
        <div className="ws-card-head">
          <strong>Câu {row.number}</strong>
          <span>{row.suggested_points === null ? "Cần xử lý" : `${row.suggested_points} / ${row.maximum}`}</span>
        </div>
        <p>{row.feedback}</p>
        {row.check_ocr && <p className="ws-warning">Bản chép cần đối chiếu với ảnh. Sửa bản chép rồi chấm lại nếu chữ sai.</p>}
        {row.check_ocr && !proposal.teacher_review && <label className="ws-check">
          <input type="checkbox" checked={checked.includes(row.id)} onChange={event => setChecked(old =>
            event.target.checked ? [...old, row.id] : old.filter(id => id !== row.id))} /> Đã đối chiếu ảnh câu {row.number}
        </label>}
        {(row.transcript || row.criteria.length > 0) && <details><summary>Bản chép và căn cứ chấm</summary>
          {row.prompt && <p className="ws-question">{row.prompt}</p>}
          {row.transcript && <p className="ws-message-text">{row.transcript}</p>}
          {row.uncertainty && <p>{row.uncertainty}</p>}
          {Boolean(row.detected_errors?.length) && <><strong>Lỗi ngữ pháp và cách dùng từ</strong>
            <ul>{row.detected_errors?.map((item, index) => <li key={index}>{item}</li>)}</ul></>}
          {Boolean(row.suggested_improvements?.length) && <><strong>Gợi ý sửa</strong>
            <ul>{row.suggested_improvements?.map((item, index) => <li key={index}>{item}</li>)}</ul></>}
          {row.criteria.map(item => {
            const criterion = row.rubric_snapshot?.criteria.find(entry => entry.id === item.criterion_id);
            return <div key={item.criterion_id} className="ws-proposal-criterion">
              {criterion && <p>{criterion.description}</p>}
              <p><strong>{item.suggested_points ?? 0}{criterion ? ` / ${criterion.max_points}` : ""} điểm</strong> {item.feedback}</p>
              {item.evidence?.map((quote, index) => <blockquote key={index}>{quote}</blockquote>)}
            </div>;
          })}
        </details>}
        {row.candidate_id && <button type="button" onClick={() => onSelect(row.candidate_id!)}>Mở vùng OCR câu {row.number}</button>}
      </article>)}
    </details>}
    {proposal.teacher_review ? <p className="ws-official">
      <strong>Đã xác nhận {proposal.teacher_review.points} / {proposal.maximum} điểm</strong>
      {proposal.teacher_review.saved_to_class && " · Đã lưu vào kết quả lớp"}
    </p> : <>
      {needsStudent && <label>Học viên <select value={student} onChange={event => setStudent(event.target.value)}>
        <option value="">Chọn học viên</option>
        {students.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
      </select></label>}
      {!ready && (onSaveKey && !proposal.answer_key
        ? <p className="ws-warning">Nhập đáp án để chấm các phương án OCR đã đọc.</p>
        : pending > 0 ? <p className="ws-warning">Còn {pending} câu cần xử lý trước khi xác nhận điểm toàn bài.</p>
          : unchecked > 0 ? <p className="ws-warning">Đối chiếu {unchecked} câu được đánh dấu để xác nhận điểm.</p> : null)}
      <button type="button" className="ws-primary" disabled={busy || !ready || (needsStudent && !student)}
        onClick={() => onApprove(checked, student || undefined)}>
        {linked ? "Xác nhận và lưu điểm lớp" : "Xác nhận điểm đề xuất"}
      </button>
      {!linked && <small>Điểm xác nhận sẽ được lưu trong hội thoại này.</small>}
    </>}
  </section>;
}
