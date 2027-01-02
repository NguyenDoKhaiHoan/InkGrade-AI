import { useState } from "react";
import type { Proposal } from "./types";

export function ProposalCard({ proposal, students, needsStudent, linked, busy, onSelect, onApprove, needsAnswerKey }: {
  proposal: Proposal;
  students: { id: string; name: string }[];
  needsStudent: boolean;
  linked: boolean;
  busy: boolean;
  onSelect: (id: string) => void;
  onApprove: (checkedRows: string[], studentId?: string) => void;
  needsAnswerKey: boolean;
}) {
  const [checked, setChecked] = useState<string[]>([]);
  const [student, setStudent] = useState("");
  const scored = proposal.rows.filter(row => row.suggested_points !== null);
  const subtotal = Number(scored.reduce((sum, row) => sum + (row.suggested_points ?? 0), 0).toFixed(2));
  const subtotalMaximum = Number(scored.reduce((sum, row) => sum + (row.maximum ?? 0), 0).toFixed(2));
  const pending = proposal.rows.length - scored.length;
  const unchecked = proposal.rows.filter(row => row.check_ocr && !checked.includes(row.id)).length;
  const ready = proposal.suggested_points !== null && unchecked === 0;

  return <section className="ws-card ws-proposal" aria-label="Bảng điểm đề xuất">
    <h2>Bảng điểm đề xuất</h2>
    <p>{proposal.label}</p>
    {proposal.suggested_points !== null ? <p><strong>{proposal.suggested_points} / {proposal.maximum} điểm</strong></p>
      : scored.length ? <p>Điểm phần đã chấm <strong>{subtotal} / {subtotalMaximum} điểm</strong> · {scored.length}/{proposal.rows.length} câu</p>
      : <p><strong>Chưa có điểm đề xuất.</strong> {proposal.feedback}</p>}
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
      {!ready && (needsAnswerKey && !proposal.answer_key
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
