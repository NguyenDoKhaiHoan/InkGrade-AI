import { useEffect, useState } from "react";
import { Link } from "react-router";
import { http } from "../../services/http";
import { errorMessage } from "../../services/errors";
import { useCatalog } from "../../stores/catalog";
import "./workspace.css";

export function TeachingLibrary() {
  const { exams } = useCatalog();
  const [view, setView] = useState("questions");
  const [search, setSearch] = useState("");
  const [kind, setKind] = useState("");
  const items = exams.flatMap(exam => exam.questions.map(question => ({ exam, question }))).filter(({ exam, question }) =>
    (!kind || question.kind === kind) && (view !== "rubrics" || question.rubric)
    && `${exam.title} ${question.prompt}`.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  return <main id="noi-dung" className="ws-shell"><header className="ws-header"><h1>Học liệu</h1><Link to="/exams">Quản lý bộ đề</Link></header>
    <div className="ws-toolbar"><button type="button" aria-pressed={view === "questions"} onClick={() => setView("questions")}>Ngân hàng câu hỏi</button>
      <button type="button" aria-pressed={view === "rubrics"} onClick={() => setView("rubrics")}>Rubric theo câu</button>
      <input aria-label="Tìm câu hỏi" value={search} onChange={event => setSearch(event.target.value)} placeholder="Tìm câu hỏi hoặc đề" />
      <select aria-label="Lọc dạng câu" value={kind} onChange={event => setKind(event.target.value)}>
        <option value="">Mọi dạng câu</option><option value="open">Tự luận</option><option value="fill_blank">Điền từ</option><option value="rewrite">Viết lại</option>
      </select>
    </div>
    <div className="ws-library">{items.map(({ exam, question }) => <article className="ws-card" key={`${exam.id}-${question.id}`}>
      <small>{exam.title} · Câu {question.number} · {question.max_points} điểm</small>
      <p>{question.prompt}</p>{question.reference_answer && <p className="ws-muted">Đáp án mẫu: {question.reference_answer}</p>}
      {question.rubric && <details open={view === "rubrics"}><summary>Phiên bản {question.rubric.version}</summary>
        <ul>{question.rubric.criteria.map(item => <li key={item.id}>{item.description} · {item.max_points} điểm</li>)}</ul>
      </details>}
      <Link to={`/exams/${encodeURIComponent(exam.id)}/edit`}>Mở đề</Link>
    </article>)}</div>
    {!items.length && <p className="ws-muted">Chưa có học liệu phù hợp.</p>}
  </main>;
}

type Stats = { exams: number; submissions: number; status_counts: Record<string,number>; score_distribution: Record<string,number> };
export function TeacherAnalytics() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    http.get<Stats>("/conversations/analytics", { signal: abort.signal }).then(setStats).catch(cause => {
      if (!abort.signal.aborted) setError(errorMessage(cause));
    });
    return () => abort.abort();
  }, [retry]);
  return <main id="noi-dung" className="ws-shell"><header className="ws-header"><h1>Thống kê chấm bài</h1><Link to="/results">Xem kết quả lớp</Link></header>
    {error ? <p role="alert">{error} <button type="button" onClick={() => { setError(""); setRetry(value=>value+1); }}>Thử lại</button></p> : !stats ? <p role="status">Đang tải thống kê…</p> : <>
      <div className="ws-library">{[["Bộ đề",stats.exams],["Bài nộp",stats.submissions], ["Chờ duyệt OCR",stats.status_counts.recognized ?? 0],
        ["Chờ xác nhận",stats.status_counts.in_review ?? 0],["Đã xác nhận",stats.status_counts.confirmed ?? 0],
        ["Nhận diện lỗi",stats.status_counts.recognition_failed ?? 0]].map(([label,count]) => <article className="ws-card" key={label}><span>{label}</span><h2>{count}</h2></article>)}</div>
      <section className="ws-card" aria-label="Phân bố điểm xác nhận"><h3>Phân bố điểm xác nhận</h3>
        {Object.values(stats.score_distribution).some(Boolean)
          ? <ul className="ws-distribution">{Object.entries(stats.score_distribution).map(([label,count]) => <li key={label}>
            <span>{label}</span><meter min={0} max={Math.max(1, ...Object.values(stats.score_distribution))} value={count} aria-label={`Số bài ${label}`} /><span>{count} bài</span>
          </li>)}</ul> : <p className="ws-muted">Chưa có bài nào được xác nhận điểm.</p>}
      </section>
    </>}
  </main>;
}
