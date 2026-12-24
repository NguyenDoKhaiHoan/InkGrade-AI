import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Button } from "../../components/Button";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Student, Submission } from "../../types";
import { formatPercent, stripDiacritics } from "../../utils/format";
import { RegionCrop } from "../recognition/RegionCrop";
import { UNASSIGNED_NAME } from "./summary";

type Props = {
  submission: Submission;
  student: Student | null;
  roster: Student[];
  /** Mọi bài của bộ đề, để biết học viên nào đã có bài. */
  submissions: Submission[];
  onClose: () => void;
  onUpdated: (submissions: Submission[]) => void;
};

function tokens(text: string): string[] {
  return stripDiacritics(text).toLowerCase().split(/[^a-z]+/).filter(Boolean);
}

/** Học viên có tên gần với tên AI đọc được, để giáo viên khỏi tìm cả danh sách lớp. */
function suggest(nameText: string, roster: Student[]): Student[] {
  const read = tokens(nameText);
  if (!read.length) return [];
  return roster
    .map((student) => {
      const own = tokens(student.name);
      const score = read.reduce(
        (sum, t) => sum + (own.includes(t) ? 1 : t.length >= 2 && own.some((o) => o.startsWith(t)) ? 0.5 : 0),
        0,
      );
      return { student, score };
    })
    .filter((s) => s.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 3)
    .map((s) => s.student);
}

/** Khung chọn học viên cho bài làm, mở ngay trên đầu tờ bài. */
export function StudentEditor({ submission, student, roster, submissions, onClose, onUpdated }: Props) {
  const id = useId();
  const selectRef = useRef<HTMLSelectElement>(null);
  const [target, setTarget] = useState(student?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const match = submission.studentMatch;
  const needsReview = Boolean(match?.needsReview);

  useEffect(() => selectRef.current?.focus(), []);

  const owners = useMemo(() => {
    const map = new Map<string, Submission>();
    for (const other of submissions) {
      if (other.id !== submission.id && other.examId === submission.examId && other.studentId) {
        map.set(other.studentId, other);
      }
    }
    return map;
  }, [submissions, submission.id, submission.examId]);

  const suggestions = useMemo(() => suggest(match?.nameText ?? "", roster), [match?.nameText, roster]);
  const rest = roster.filter((s) => !suggestions.includes(s));
  const targetStudent = roster.find((s) => s.id === target);
  const owner = target ? owners.get(target) : undefined;
  const unchanged = target === (student?.id ?? "");
  const canSave = Boolean(target) && !busy && (!unchanged || needsReview) && owner?.status !== "confirmed";

  function optionLabel(s: Student) {
    const taken = owners.get(s.id);
    if (!taken) return s.name;
    return taken.status === "confirmed" ? `${s.name} (đã xác nhận bài khác)` : `${s.name} (đã có bài)`;
  }

  function option(s: Student) {
    return (
      <option key={s.id} value={s.id} disabled={owners.get(s.id)?.status === "confirmed"}>
        {optionLabel(s)}
      </option>
    );
  }

  async function save() {
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      onUpdated(await api.assignStudent(submission.id, target));
      onClose();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape" && !busy) {
      event.stopPropagation();
      onClose();
    }
  }

  const readLine = match?.nameText
    ? `AI đọc tên trên bài: “${match.nameText}”, ${
        student ? `ghép với ${student.name}, chắc ${formatPercent(match.confidence)}.` : "chưa ghép được với học viên nào."
      }`
    : "AI không đọc được tên trên bài.";

  return (
    <div
      role="group"
      aria-label="Chọn học viên cho bài làm"
      onKeyDown={onKeyDown}
      className="box-border flex min-w-0 flex-col gap-2.5 rounded-xl border-2 border-pen bg-tint-2 px-4 py-3.5"
    >
      <strong>Bài này của ai?</strong>
      {match && <RegionCrop regions={match.regions} caption="Tên trên ảnh gốc" label="Ảnh gốc phần tên học viên viết" maxHeight={90} />}
      <span className="text-sm text-muted-rose">{readLine}</span>

      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-student`} className="font-bold">
          Học viên
        </label>
        <select
          ref={selectRef}
          id={`${id}-student`}
          value={target}
          disabled={busy}
          aria-describedby={`${id}-hint`}
          onChange={(e) => setTarget(e.target.value)}
          className="box-border h-11 w-full max-w-md rounded-[10px] border border-edge bg-white px-3"
        >
          {!student && <option value="">Chọn học viên…</option>}
          {suggestions.length > 0 ? (
            <>
              <optgroup label="Gần với tên AI đọc">{suggestions.map(option)}</optgroup>
              <optgroup label="Cả lớp">{rest.map(option)}</optgroup>
            </>
          ) : (
            roster.map(option)
          )}
        </select>
        <span id={`${id}-hint`} className="text-sm text-muted-rose">
          {owner && targetStudent && owner.status !== "confirmed"
            ? `${targetStudent.name} đã có một bài. Hai bài sẽ đổi học viên cho nhau: bài kia chuyển sang ${
                student?.name ?? UNASSIGNED_NAME.toLowerCase()
              }. Kiểm tra lại bài đó sau.`
            : "Điểm và nhận xét của bài giữ nguyên, chỉ đổi học viên."}
        </span>
      </div>

      {error && (
        <p role="alert" className="m-0 font-bold text-pen">
          {error}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={!canSave} onClick={save}>
          {busy ? "Đang lưu…" : student && unchanged ? "Đúng học viên này" : "Lưu học viên"}
        </Button>
        <Button variant="ghost" disabled={busy} onClick={onClose}>
          Hủy
        </Button>
      </div>
    </div>
  );
}
