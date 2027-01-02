import { useState } from "react";
import type { Proposal } from "./types";

export function ProposalCard({ proposal, students, needsStudent, linked, busy, onSelect, onApprove }: {
  proposal: Proposal;
  students: { id: string; name: string }[];
  needsStudent: boolean;
  linked: boolean;
  busy: boolean;
  onSelect: (id: string) => void;
  onApprove: (checkedRows: string[], studentId?: string) => void;
}) {
  const [checked, setChecked] = useState<string[]>([]);
  const [student, setStudent] = useState("");
  const ready = proposal.suggested_points !== null && proposal.rows.every(row => !row.check_ocr || checked.includes(row.id));
  return <section className="ws-card ws-proposal" aria-label="Bảng điểm đề xuất">
    <h2>Bảng điểm đề xuất</h2>
    <p>{proposal.label}</p>
    {proposal.suggested_points === null ? <p>{proposal.feedback}</p>
      : <p><strong>{proposal.suggested_points} / {proposal.maximum} điểm</strong></p>}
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
    {proposal.teacher_review ? <p className="ws-official">
      <strong>Đã xác nhận {proposal.teacher_review.points} / {proposal.maximum} điểm</strong>
      {proposal.teacher_review.saved_to_class && " · Đã lưu vào kết quả lớp"}
    </p> : <>
      {needsStudent && <label>Học viên <select value={student} onChange={event => setStudent(event.target.value)}>
        <option value="">Chọn học viên</option>
        {students.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
      </select></label>}
      <button type="button" className="ws-primary" disabled={busy || !ready || (needsStudent && !student)}
        onClick={() => onApprove(checked, student || undefined)}>
        {linked ? "Xác nhận và lưu điểm lớp" : "Xác nhận điểm đề xuất"}
      </button>
      {!linked && <small>Điểm xác nhận sẽ được lưu trong hội thoại này.</small>}
    </>}
  </section>;
}
