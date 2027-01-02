import { useRef, useState } from "react";
import { errorMessage } from "../../services/errors";
import type { ImportedAnswerKey, Proposal, SuggestedKey } from "./types";

export function AnswerKeyForm({ answerKey, busy, onSaveKey, onImportKey, onSuggestKey }: {
  answerKey: Proposal["answer_key"];
  busy: boolean;
  onSaveKey: (entries: string, points: string) => void;
  onImportKey: (file: File) => Promise<ImportedAnswerKey>;
  onSuggestKey?: (originalText: string) => Promise<SuggestedKey>;
}) {
  const [entries, setEntries] = useState(() => Object.entries(answerKey?.answers ?? {})
    .map(([number, option]) => `${number}:${option}`).join(" "));
  const [points, setPoints] = useState(String(answerKey?.points_per_question ?? 1));
  const [originalText, setOriginalText] = useState("");
  const [suggestion, setSuggestion] = useState<SuggestedKey | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [suggestionError, setSuggestionError] = useState("");
  const answerFile = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);
  const [importNotice, setImportNotice] = useState("");
  const [importError, setImportError] = useState("");
  const disabled = busy || suggesting || importing;
  const hasEntries = Boolean(entries.trim());

  async function importKey(file?: File) {
    if (!file) return;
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

  return <form className="ws-card ws-key-form" aria-label="Đáp án trắc nghiệm"
    onSubmit={event => {
      event.preventDefault();
      if (hasEntries && !disabled) onSaveKey(entries.trim(), points);
    }}>
    <div className="ws-key-actions">
      <input ref={answerFile} hidden type="file" accept=".txt,.csv,.json,.pdf,.docx" aria-label="Tệp đáp án"
        onChange={event => { void importKey(event.currentTarget.files?.[0]); event.currentTarget.value = ""; }} />
      <button type="button" disabled={disabled} onClick={() => answerFile.current?.click()}>
        {importing ? "Đang đọc đáp án…" : "Tải tệp đáp án"}
      </button>
      {hasEntries && <button type="submit" className="ws-primary" disabled={disabled}>
        Dùng đáp án và chấm
      </button>}
    </div>
    {importNotice && <p role="status">{importNotice}</p>}
    {importError && <p role="alert" className="ws-warning">{importError}</p>}
    {hasEntries && <label>Điểm mỗi câu<input type="number" step="0.01" min="0.01" max="100" required
      value={points} disabled={disabled} onChange={event => setPoints(event.target.value)} /></label>}
    <details>
      <summary>{hasEntries ? "Xem hoặc sửa đáp án" : "Nhập đáp án thủ công"}</summary>
      <label>Đáp án theo số câu<textarea rows={3} placeholder="1:A 2:C 3:B" maxLength={16000}
        value={entries} disabled={disabled} onChange={event => setEntries(event.target.value)} /></label>
      {onSuggestKey && <details className="ws-key-suggestion">
        <summary>Đề xuất đáp án bằng GPT-4o</summary>
        <label>Nội dung đề gốc<textarea rows={4} maxLength={30000}
          placeholder="Dán đề gồm số câu, các phương án và đoạn đọc nếu có"
          value={originalText} onChange={event => setOriginalText(event.target.value)} /></label>
        <button type="button" disabled={disabled} onClick={async () => {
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
    </details>
  </form>;
}
