import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { errorMessage } from "../../services/errors";
import { http } from "../../services/http";
import { useCatalog } from "../../stores/catalog";
import { downloadCsv } from "../../utils/csv";
import { AnswerKeyForm } from "./AnswerKeyForm";
import { DocumentPanel } from "./DocumentPanel";
import { ProposalCard } from "./ProposalCard";
import { AssessmentCard, ReviewPanel, TeacherAssessment } from "./ReviewPanel";
import { activeStates, numberLabel, roles, states, type Attachment, type Candidate, type Conversation, type Detail, type ImportedAnswerKey, type Progress, type Proposal, type Role, type SuggestedKey } from "./types";
import "./workspace.css";

const root = "/conversations";
type PendingFile = { id: string; file: File; role: Role };
type Caps = { ocr_configured: boolean; openai: { configured: boolean; sdk_available: boolean; model: string } };

function downloadProposal(title: string, proposal: Proposal) {
  const header = ["Câu", "Bài làm đã đọc", "Đáp án", "Điểm đề xuất", "Điểm tối đa", "Trạng thái", "Nhận xét"];
  const rows = proposal.rows.map(row => [
    row.number, row.transcript, proposal.answer_key?.answers[row.number] ?? "",
    row.suggested_points ?? "", row.maximum ?? "",
    proposal.teacher_review ? "Đã xác nhận"
      : row.suggested_points === null || row.check_ocr ? "Cần đối chiếu" : "Đã chấm nháp",
    row.feedback,
  ]);
  downloadCsv(`Bảng kết quả - ${title}.csv`, [header, ...rows]);
}

function MessageText({ text }: { text: string }) {
  return <>{text.split(/\n\n/).map((paragraph, index) => <p key={index} className="ws-message-text">{
    paragraph.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((part, offset) => part.startsWith("**") && part.endsWith("**")
      ? <strong key={offset}>{part.slice(2,-2)}</strong> : part.startsWith("`") && part.endsWith("`")
        ? <code key={offset}>{part.slice(1,-1)}</code> : part)
  }</p>)}</>;
}

export function WorkspacePage() {
  const [params, setParams] = useSearchParams();
  const cid = params.get("conversation");
  const examParam = params.get("exam");
  const submissionParam = params.get("submission");
  const { exams, students } = useCatalog();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [search, setSearch] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [caps, setCaps] = useState<Caps | null>(null);
  const [loading, setLoading] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [files, setFiles] = useState<PendingFile[]>([]);
  const [mode, setMode] = useState("auto");
  const [allowOpenAI, setAllowOpenAI] = useState(false);
  const [writingRubric, setWritingRubric] = useState(true);
  const [writingPrompt, setWritingPrompt] = useState("");
  const [selected, setSelected] = useState("");
  const [contextOpen, setContextOpen] = useState(true);
  const [historyOpen, setHistoryOpen] = useState(() => window.matchMedia("(min-width: 761px)").matches);
  const [dark, setDark] = useState(() => localStorage.getItem("inkgrade-workspace-theme") === "dark");
  const [examChoice, setExamChoice] = useState(examParam ?? "");
  const [renaming, setRenaming] = useState(false);
  const [title, setTitle] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const composer = useRef<HTMLTextAreaElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const originalInput = useRef<HTMLInputElement>(null);
  const base = `${root}/${encodeURIComponent(cid ?? "")}`;
  const current = detail?.id === cid ? detail : null;
  const state = current?.progress.state;
  const active = Boolean(state && activeStates.has(state));
  const exam = exams.find(item => item.id === (current?.exam_id ?? examChoice));
  const hasSubmission = Boolean(current?.submission_id || submissionParam || files.some(file => file.role === "submission")
    || current?.files.some(file => file.role === "submission"));
  const canUseOpenAI = Boolean(caps?.openai.configured && caps.openai.sdk_available);
  const proposalOptions = { allow_openai: allowOpenAI && canUseOpenAI,
    writing_rubric: !exam && writingRubric, writing_prompt: !exam ? writingPrompt : "" };
  const pages = current?.raw_result?.pages ?? [];
  const candidates = pages.flatMap(page => page.questions.map((candidate, index) => ({ candidate, index, page: page.page_number })));
  const canUseAnswerKey = !current?.exam_id && !current?.submission_id && candidates.length > 0 &&
    candidates.every(({ candidate }) => candidate.question_type === "multiple_choice");
  const chosen = candidates.find(({ candidate }) => candidate.candidate_id === selected) ?? candidates[0];
  const key = chosen?.candidate.candidate_id;
  const review = current?.reviews.find(item => item.candidate_id === key);

  const updateHistory = useCallback(async () => {
    setConversations(await http.get<Conversation[]>(root, { query: { search } }));
  }, [search]);

  const load = useCallback(async (id = cid, signal?: AbortSignal) => {
    if (id) setDetail(await http.get<Detail>(`${root}/${encodeURIComponent(id)}`, { signal }));
  }, [cid]);

  useEffect(() => {
    const abort = new AbortController();
    http.get<Caps>(`${root}/capabilities`, { signal: abort.signal }).then(setCaps).catch(cause => {
      if (!abort.signal.aborted) setError(errorMessage(cause));
    });
    return () => abort.abort();
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    const timeout = window.setTimeout(() => {
      http.get<Conversation[]>(root, { query: { search }, signal: abort.signal }).then(setConversations).catch(cause => {
        if (!abort.signal.aborted) setError(errorMessage(cause));
      });
    }, 220);
    return () => { window.clearTimeout(timeout); abort.abort(); };
  }, [search]);

  useEffect(() => {
    if (!cid) { setLoading(false); return; }
    const abort = new AbortController();
    setLoading(true);
    load(cid, abort.signal).catch(cause => { if (!abort.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [cid, load]);

  useEffect(() => {
    if (!cid || !active) return;
    const abort = new AbortController();
    let timer: number;
    const updateProgress = async (progress: Progress) => {
      if (abort.signal.aborted) return;
      if (activeStates.has(progress.state)) {
        setDetail(old => old?.id === cid ? { ...old, state: progress.state, progress } : old);
      } else {
        await load(cid, abort.signal);
        await updateHistory();
      }
    };
    const monitor = async () => {
      let terminal = false;
      try {
        const stream = await http.get<ReadableStream<Uint8Array> | null>(`${base}/events`, { as: "stream", signal: abort.signal });
        if (!stream) throw new Error("SSE unavailable");
        const reader = stream.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        try {
          while (!abort.signal.aborted) {
            const chunk = await reader.read();
            if (chunk.done) break;
            buffer += decoder.decode(chunk.value, { stream: true });
            const events = buffer.split("\n\n");
            buffer = events.pop() ?? "";
            for (const event of events) {
              if (!event.startsWith("data: ")) continue;
              const progress = JSON.parse(event.slice(6)) as Progress;
              await updateProgress(progress);
              terminal = !activeStates.has(progress.state);
            }
          }
        } finally {
          reader.releaseLock();
        }
      } catch (cause) {
        if (abort.signal.aborted) return;
        try {
          const progress = await http.get<Progress>(`${base}/status`, { signal: abort.signal });
          await updateProgress(progress);
          terminal = !activeStates.has(progress.state);
        } catch (failure) {
          if (!abort.signal.aborted) setError(errorMessage(failure ?? cause));
        }
      }
      if (!terminal && !abort.signal.aborted) timer = window.setTimeout(monitor, 1500);
    };
    timer = window.setTimeout(monitor, 300);
    return () => { window.clearTimeout(timer); abort.abort(); };
  }, [active, base, cid, load, updateHistory]);

  useEffect(() => { bottom.current?.scrollIntoView({ block: "nearest" }); }, [current?.messages.length]);

  async function perform(action: () => Promise<unknown>) {
    setWorking(true);
    setError("");
    try { await action(); } catch (cause) { setError(errorMessage(cause)); }
    finally { setWorking(false); }
  }

  function selectConversation(id?: string) {
    setParams(id ? { conversation: id } : {});
    setFiles([]);
    setMessage("");
    setSelected("");
    setError("");
    setNotice("");
    setRenaming(false);
    setExamChoice("");
    setAllowOpenAI(false);
    setWritingRubric(true);
    setWritingPrompt("");
    if (!id) setDetail(null);
  }

  async function ensureConversation(initial?: string) {
    if (cid) return cid;
    const sourceName = files.find(file => file.role === "submission")?.file.name;
    const created = await http.post<Conversation>(root, { json: {
      title: (initial || exam?.title || sourceName || "Hội thoại mới").slice(0,120),
      exam_id: examChoice || null, submission_id: submissionParam || null,
    } });
    setParams({ conversation: created.id });
    return created.id;
  }

  function addFiles(picked: FileList | null, role?: Role) {
    if (!picked?.length) return;
    setError("");
    const added: PendingFile[] = [];
    for (const file of picked) {
      if (file.size < 1 || file.size > 24*1024**2 || !/\.(pdf|png|jpe?g|txt|json|docx)$/i.test(file.name)) {
        setError(`Tệp “${file.name}” cần có định dạng hỗ trợ và dung lượng tối đa 24 MiB.`);
      } else added.push({ id: crypto.randomUUID(), file, role: role ?? (/\.(txt|json|docx)$/i.test(file.name) ? "rubric" : "submission") });
    }
    setFiles(old => [...old, ...added]);
  }

  async function flushFiles(id: string) {
    const path = `${root}/${encodeURIComponent(id)}`;
    for (const entry of files) {
      const form = new FormData();
      form.append("file", entry.file);
      await http.post<Attachment>(`${path}/files/${entry.role}`, { form });
      setFiles(pending => pending.filter(item => item.id !== entry.id));
    }
    return path;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const draft = message;
    const content = draft.trim();
    if (working || (!content && !files.length)) return;
    setMessage("");
    composer.current?.focus();
    void perform(async () => {
      let id: string;
      try {
        id = await ensureConversation(content);
        const target = await flushFiles(id);
        if (content) {
          await http.post(`${target}/messages`, { json: { content, candidate_id: selected || null, mode, ...proposalOptions } });
        }
      } catch (cause) {
        setMessage(currentDraft => currentDraft || draft);
        throw cause;
      }
      await load(id); await updateHistory();
    });
  }

  function removeMessage(id: string) {
    void perform(async () => {
      await http.delete(`${base}/messages/${encodeURIComponent(id)}`);
      await load();
      await updateHistory();
      setNotice("Đã xóa tin nhắn.");
      composer.current?.focus();
    });
  }

  function recognize() {
    void perform(async () => {
      const id = await ensureConversation();
      const target = await flushFiles(id);
      await http.post(`${target}/process`, { json: { mode, request_id: crypto.randomUUID() } });
      await load(id); await updateHistory();
    });
  }

  function propose() {
    void perform(async () => {
      const id = await ensureConversation();
      const target = await flushFiles(id);
      const request = { ...proposalOptions, request_id: crypto.randomUUID() };
      if (current?.raw_result) await http.post(`${target}/proposal`, { json: request });
      else await http.post(`${target}/process`, { json: { ...request, mode, grade_after_ocr: true } });
      await load(id); await updateHistory();
    });
  }

  function theme() {
    localStorage.setItem("inkgrade-workspace-theme", dark ? "light" : "dark");
    setDark(!dark);
  }

  return <main id="noi-dung" className={`ws-shell ${dark ? "ws-dark" : ""}`}>
    <header className="ws-header">
      <div><h1>Trợ lý chấm bài</h1>{current && <p>{current.title}</p>}</div>
      <div className="ws-header-actions">
        {state && <span className="ws-pill" role="status">{states[state] ?? state}</span>}
        <button type="button" aria-expanded={historyOpen} onClick={() => setHistoryOpen(!historyOpen)}>Lịch sử</button>
        <button type="button" aria-expanded={contextOpen} onClick={() => setContextOpen(!contextOpen)}>Đối chiếu</button>
        <button type="button" aria-pressed={dark} onClick={theme}>{dark ? "Giao diện sáng" : "Giao diện tối"}</button>
      </div>
    </header>
    {error && <div className="ws-error" role="alert">{error} <button type="button" onClick={() => void perform(async () => { await load(); await updateHistory(); })}>Tải lại</button></div>}
    {notice && <p className="ws-notice" role="status">{notice}</p>}
    <div className={`ws-layout ${historyOpen ? "ws-history-open" : ""} ${contextOpen ? "ws-context-open" : ""}`}>
      {historyOpen && <aside className="ws-history" aria-label="Lịch sử hội thoại">
        <button type="button" className="ws-primary" disabled={working} onClick={() => selectConversation()}>+ Hội thoại mới</button>
        <input aria-label="Tìm hội thoại" placeholder="Tìm hội thoại" value={search} onChange={event => setSearch(event.target.value)} />
        <ul>{conversations.map(item => <li key={item.id}>
          <button type="button" aria-current={item.id === cid ? "page" : undefined} disabled={working} onClick={() => selectConversation(item.id)}>{item.title}</button>
        </li>)}</ul>
        {!conversations.length && <p className="ws-muted">{search ? "Không tìm thấy hội thoại." : "Chưa có hội thoại."}</p>}
      </aside>}
      <section className="ws-chat" aria-label="Hội thoại">
        {current && <div className="ws-chat-management">
          {renaming ? <form onSubmit={event => { event.preventDefault(); void perform(async () => {
            await http.patch(base, { json: { title } }); setRenaming(false); await load(); await updateHistory();
          }); }}><input aria-label="Tên hội thoại" maxLength={120} value={title} onChange={event => setTitle(event.target.value)} required />
            <button type="submit" disabled={working}>Lưu tên</button></form>
            : <button type="button" onClick={() => { setTitle(current.title); setRenaming(true); }}>Đổi tên</button>}
          <button type="button" disabled={working || active} onClick={() => setDeleteConfirm(cid)}>Xóa hội thoại</button>
        </div>}
        {deleteConfirm && <div role="alertdialog" aria-label="Xác nhận xóa hội thoại" className="ws-card ws-delete">
          <p>Xóa hội thoại và các tài liệu đính kèm?</p><button type="button" autoFocus onClick={() => setDeleteConfirm(null)}>Giữ lại</button>
          <button type="button" className="ws-danger" disabled={working} onClick={() => void perform(async () => {
            await http.delete(`${root}/${encodeURIComponent(deleteConfirm)}`); setDeleteConfirm(null); selectConversation(); await updateHistory();
          })}>Xóa</button>
        </div>}
        <div className="ws-messages" aria-live="polite">
          {loading ? <p role="status">Đang tải hội thoại…</p> : !current?.messages.length && <div className="ws-welcome">
            <div className="ws-welcome-icon" aria-hidden="true">✦</div>
            <h2>Bạn muốn phân tích bài thi nào hôm nay?</h2>
            <div className="ws-quick">
              <button type="button" onClick={() => input.current?.click()}>Nhận dạng bài làm</button>
              <button type="button" onClick={() => { setMode("multiple_choice"); input.current?.click(); }}>Phân tích trắc nghiệm</button>
              <button type="button" onClick={() => { setMode("free_form"); input.current?.click(); }}>Đánh giá bài tự luận</button>
              <Link to="/library">Ngân hàng câu hỏi và rubric</Link>
              <Link to="/analytics">Xem thống kê</Link>
            </div>
          </div>}
          {current?.messages.map(item => <article key={item.id} className={`ws-message ws-${item.role}`}>
            <header><strong>{item.role === "teacher" ? "Giáo viên" : "InkGrade"}</strong>
              <div className="ws-message-actions">
                <button type="button" aria-label="Sao chép tin nhắn" onClick={() => void navigator.clipboard.writeText(item.content).then(() => setNotice("Đã sao chép tin nhắn.")).catch(() => setError("Không truy cập được bảng sao chép."))}>Sao chép</button>
                {item.role === "teacher" && item.kind === "chat" && <button type="button" className="ws-danger"
                  aria-label="Xóa tin nhắn" title="Xóa tin nhắn" disabled={working} onClick={() => removeMessage(item.id)}>×</button>}
              </div>
            </header><MessageText text={item.content} />
          </article>)}
          {current?.proposal && <ProposalCard key={current.proposal.assessment_id} proposal={current.proposal}
            students={students.filter(item => item.classroomId === exam?.classroomId)}
            needsStudent={Boolean(current.student_required)} linked={Boolean(current.submission_id)} busy={working || active}
            needsAnswerKey={canUseAnswerKey}
            onSelect={id => { setContextOpen(true); setSelected(id); }}
            onApprove={(checkedRows, studentId) => void perform(async () => {
              await http.post(`${base}/proposal/approve`, { json: { assessment_id: current.proposal?.assessment_id,
                checked_rows: checkedRows, student_id: studentId } });
              await load(); await updateHistory();
            })} />}
          {current?.assessment && <AssessmentCard result={current.assessment} />}
          {current?.assessment && state === "TEACHER_REVIEW_REQUIRED" && <TeacherAssessment key={current.assessment.assessment_id}
            result={current.assessment} busy={working} maximum={current.rubrics.find(item => item.candidate_id === current.assessment?.candidate_id
              && item.version === current.assessment?.rubric_version)?.rubric.criteria.reduce((sum, item) => sum+item.max_points, 0) ?? 0}
            onSave={(points, feedback) => void perform(async () => {
              await http.post(`${base}/assessment/review`, { json: { assessment_id: current.assessment?.assessment_id, points, feedback } });
              await load(); await updateHistory();
            })} />}
          {current?.official && <p className="ws-official">Điểm đã được giáo viên xác nhận: <strong>{current.official.points}</strong></p>}
          <div ref={bottom} />
        </div>
        {active && current && <div className="ws-job" role="status">{states[current.progress.state]}
          {current.progress.total !== null && ` · ${current.progress.processed ?? 0}/${current.progress.total} ${state === "ANALYZING" ? "câu" : "trang"}`}
          <button type="button" onClick={() => void perform(async () => { await http.post(`${base}/cancel`); await load(); })}>Hủy xử lý</button>
        </div>}
        {canUseAnswerKey && current && <AnswerKeyForm key={current.proposal?.assessment_id ?? current.id}
          answerKey={current.proposal?.answer_key} busy={working || active}
          onImportKey={file => {
            const form = new FormData();
            form.append("file", file);
            return http.post<ImportedAnswerKey>(`${base}/proposal/import-answer-key`, { form });
          }}
          onSaveKey={(entries, points) => void perform(async () => {
            await http.put(`${base}/proposal/answer-key`, { json: { entries, points_per_question: points,
              request_id: crypto.randomUUID(), ...proposalOptions } });
            await load(); await updateHistory();
          })}
          onSuggestKey={canUseOpenAI ? originalText => http.post<SuggestedKey>(
            `${base}/proposal/suggest-answer-key`, { json: { original_text: originalText } },
          ) : undefined} />}
        <form className="ws-composer" onSubmit={submit} onDragOver={event => event.preventDefault()} onDrop={event => {
          event.preventDefault(); addFiles(event.dataTransfer.files);
        }}>
          {!cid && <label>Bộ đề <select value={examChoice} onChange={event => setExamChoice(event.target.value)}>
            <option value="">Chọn nếu đã có</option>{exams.map(item => <option value={item.id} key={item.id}>{item.title}</option>)}
          </select></label>}
          {files.length > 0 && <ul className="ws-attachments">{files.map(entry => <li key={entry.id}>
            <span>{entry.file.name}</span><select aria-label={`Vai trò ${entry.file.name}`} value={entry.role} disabled={working} onChange={event => setFiles(old => old.map(file => file.id === entry.id ? { ...file, role: event.target.value as Role } : file))}>
              {Object.entries(roles).map(([role,label]) => <option key={role} value={role}>{label}</option>)}
            </select><button type="button" aria-label={`Bỏ ${entry.file.name}`} disabled={working} onClick={() => setFiles(old => old.filter(file => file.id !== entry.id))}>×</button>
          </li>)}</ul>}
          <textarea ref={composer} aria-label="Tin nhắn cho InkGrade"
            placeholder="Nhận diện và chấm bài này…" rows={2} maxLength={2000} value={message}
            onChange={event => setMessage(event.target.value)} onKeyDown={event => {
              if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
              event.preventDefault();
              if (!event.repeat) event.currentTarget.form?.requestSubmit();
            }} />
          {!canUseAnswerKey && <><details className="ws-grade-settings">
            <summary>Tùy chọn chấm{!exam && writingRubric ? " · Rubric viết tiếng Anh / 10" : ""}</summary>
            {!exam && <>
              <label className="ws-check"><input type="checkbox" checked={writingRubric} onChange={event => setWritingRubric(event.target.checked)} />
                Dùng rubric viết tiếng Anh 10 điểm cho một bài tự luận</label>
              {writingRubric && <small>Nội dung 4 · Mạch lạc 2 · Từ vựng 2 · Ngữ pháp và chính tả 2</small>}
              <label>Đề bài tự luận nếu ảnh không có đề<textarea rows={2} maxLength={2000} value={writingPrompt}
                onChange={event => setWritingPrompt(event.target.value)} /></label>
            </>}
          </details>
          {canUseOpenAI ? <label className="ws-check"><input type="checkbox" checked={allowOpenAI}
            onChange={event => setAllowOpenAI(event.target.checked)} disabled={active || working} />
            Chấm tự luận bằng OpenAI · gửi bản chép đã lọc thông tin định danh</label>
            : <small>Chấm tự luận theo rubric cần cấu hình OpenAI ở backend.</small>}</>}
          <div className="ws-compose-actions">
            <input ref={input} hidden type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.txt,.json,.docx" aria-label="Tệp đính kèm" onChange={event => { addFiles(event.target.files); event.target.value = ""; }} />
            <button type="button" disabled={working || active} onClick={() => input.current?.click()}>Đính kèm</button>
            <input ref={originalInput} hidden type="file" accept=".pdf,.png,.jpg,.jpeg" aria-label="Tệp đề gốc"
              onChange={event => { addFiles(event.target.files, "original"); event.target.value = ""; }} />
            <button type="button" onClick={() => originalInput.current?.click()}
              disabled={working || active || Boolean(current?.raw_result || current?.files.some(file => file.role === "original")
                || files.some(file => file.role === "original"))}>Thêm đề gốc</button>
            <select aria-label="Chế độ OCR" value={mode} onChange={event => setMode(event.target.value)}>
              <option value="auto">Tự động</option><option value="free_form">Bài viết tay</option><option value="multiple_choice">Trắc nghiệm có đề gốc</option>
            </select>
            <button type="button" onClick={recognize} disabled={working || active || !!current?.reviews.length || !hasSubmission}>
              {state === "FAILED" || state === "CANCELED" ? "Thử nhận diện lại" : "Nhận diện"}</button>
            <button type="button" className="ws-primary" onClick={propose} disabled={working || active || !hasSubmission}>
              {current?.raw_result ? "Chấm bài" : "Nhận diện và chấm"}</button>
            {current?.proposal?.rows.length ? <button type="button" onClick={() => {
              if (current.proposal) downloadProposal(current.title, current.proposal);
            }}>Tải bảng kết quả</button> : null}
            <button type="submit" disabled={working || !(files.length || message.trim())}>{working ? "Đang gửi…" : "Gửi"}</button>
          </div>
        </form>
      </section>
      {contextOpen && <aside className="ws-context" aria-label="Đối chiếu và rubric">
        <div className="ws-capabilities">
          <p>{caps?.ocr_configured ? "OCR sẵn sàng" : "OCR chưa xác nhận cấu hình"}</p>
          {caps && <details>
            <summary>{caps.openai.configured && caps.openai.sdk_available
              ? `OpenAI đã cấu hình · ${caps.openai.model}` : "Cấu hình OpenAI"}</summary>
            <p>{!caps.openai.sdk_available ? "Backend thiếu SDK OpenAI." : !caps.openai.configured ? "Backend chưa có API key." : "Backend đã nhận cấu hình."}</p>
            <p>Điền <code>OPENAI_API_KEY</code> trong <code>backend/.env</code>, rồi khởi động lại backend và tải lại trang.</p>
            <p>Bật tùy chọn chấm tự luận để cho phép phân tích bản chép. Giáo viên xác nhận điểm trong bảng điểm đề xuất.</p>
          </details>}
        </div>
        {current && <>
          {current.submission_id && <Link to={`/grading/${current.submission_id}`}>Mở hồ sơ bài nộp</Link>}
          {current.files.length > 0 && <ul className="ws-files">{current.files.map(file => <li key={file.id}>
            <span><small>{roles[file.role]}</small> {file.file_name}</span>
            <button type="button" aria-label={`Xóa tệp ${file.file_name}`} disabled={working || active || !!current.raw_result && (file.role === "submission" || file.role === "original")}
              onClick={() => void perform(async () => { await http.delete(`${base}/files/${file.id}`); await load(); })}>×</button>
          </li>)}</ul>}
          <DocumentPanel key={`${cid}-${current.reviews.length > 0}`} base={base} pages={pages} files={current.files} linked={current.submission_id}
            selected={key ?? ""} onSelect={item => setSelected(item.candidate_id)} onRead={current.reviews.length || working || active ? undefined :
              (number, area) => perform(async () => {
                const item = await http.post<Candidate>(`${base}/pages/${number}/writing-region`, { json: area });
                setSelected(item.candidate_id); await load();
              })} />
          {chosen && <>
            <label>Vùng trả lời<select value={key} onChange={event => setSelected(event.target.value)}>
              {candidates.map(({ candidate, page, index }) => <option key={candidate.candidate_id} value={candidate.candidate_id}>Trang {page} · {numberLabel(candidate,index)}</option>)}
            </select></label>
            <ReviewPanel key={`${key}-${review?.question_id ?? ""}-${cid}`} base={base} candidate={chosen.candidate} exam={exam} saved={review}
              rubrics={current.rubrics} files={current.files} working={working || active}
              allowRemote={!!caps?.openai.configured && caps.openai.sdk_available} onUpdate={load} onRequest={perform} />
          </>}
        </>}
      </aside>}
    </div>
  </main>;
}
