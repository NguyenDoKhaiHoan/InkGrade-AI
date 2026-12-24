import { useState } from "react";
import { Link } from "react-router";
import { Button } from "../../components/Button";
import { errorMessage } from "../../services/errors";
import type { Entry, EntryTone } from "./summary";

/** Màu chấm tròn và nhãn trạng thái của từng bài. */
const TONE: Record<EntryTone, { dot: string; pill: string }> = {
  alert: { dot: "bg-pen", pill: "bg-tint-2 text-pen" },
  doubt: { dot: "bg-doubt", pill: "bg-doubt-bg text-doubt-ink" },
  normal: { dot: "bg-muted", pill: "bg-chip text-muted-rose" },
  busy: { dot: "bg-muted", pill: "bg-chip text-muted" },
  done: { dot: "bg-ok", pill: "bg-ok-bg text-ok" },
  none: { dot: "bg-line", pill: "text-muted" },
};

const COLLAPSED_COUNT = 6;

function EntryItem({ entry, current }: { entry: Entry; current: boolean }) {
  const tone = TONE[entry.tone];
  const body = (
    <>
      <span aria-hidden="true" className={`mt-[7px] size-2.5 flex-none rounded-full ${tone.dot}`} />
      <span className="min-w-0">
        <strong className={`block ${current ? "font-extrabold" : "font-bold"} ${entry.student ? "" : "text-pen"}`}>{entry.name}</strong>
        <span className={`mt-0.5 inline-block rounded-full px-2 py-px text-[13px] font-bold ${tone.pill}`}>{entry.label}</span>
      </span>
    </>
  );

  if (entry.openable && entry.submission) {
    return (
      <Link
        to={`/grading/${entry.submission.id}`}
        aria-current={current ? "true" : undefined}
        className={`flex gap-2.5 rounded-2xl px-3 py-2.5 text-left text-ink no-underline hover:bg-tint-2 hover:text-ink ${
          current ? "bg-white shadow-[0_12px_24px_-16px_rgba(194,87,26,0.7)] ring-2 ring-grading" : "bg-canvas"
        }`}
      >
        {body}
      </Link>
    );
  }

  return (
    <div
      aria-disabled="true"
      className={`flex gap-2.5 rounded-2xl px-3 py-2.5 ${
        entry.tone === "busy" ? "bg-[repeating-linear-gradient(135deg,#fbf1f3_0_8px,#fff_8px_16px)]" : "bg-canvas/60"
      }`}
    >
      {body}
    </div>
  );
}

type Props = {
  entries: Entry[];
  currentId?: string;
  /** Số bài AI đã đọc xong, chờ giáo viên yêu cầu chấm. */
  waitingCount: number;
  onGradeAll: () => Promise<void>;
};

/** Yêu cầu AI chấm mọi bài đang chờ chấm, sau khi giáo viên đã duyệt chữ. */
function GradeAll({ count, onGradeAll }: { count: number; onGradeAll: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      await onGradeAll();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-[18px] bg-info-bg p-3.5">
      <span className="text-sm text-hand">
        <strong>{count} bài</strong> AI đã đọc xong, chờ bạn duyệt chữ rồi yêu cầu chấm.
      </span>
      <Button variant="ink" className="min-h-11 px-3 text-sm font-extrabold!" disabled={busy} onClick={run}>
        {busy ? "Đang gửi…" : `Yêu cầu AI chấm cả ${count} bài`}
      </Button>
      {error && (
        <span role="alert" className="text-sm font-bold text-pen">
          {error}
        </span>
      )}
    </div>
  );
}

/** Cột danh sách bài làm. Bài cần giáo viên xem nằm trên cùng. Tiến độ xác nhận nằm trên banner. */
export function SubmissionList({ entries, currentId, waitingCount, onGradeAll }: Props) {
  const [expanded, setExpanded] = useState(false);

  let visible = expanded ? entries : entries.filter((e) => e.submission).slice(0, COLLAPSED_COUNT);
  if (!expanded && currentId && !visible.some((e) => e.submission?.id === currentId)) {
    const current = entries.find((e) => e.submission?.id === currentId);
    if (current) visible = [...visible, current];
  }

  return (
    <aside
      aria-label="Danh sách bài làm"
      className="box-border flex max-w-full flex-[1_1_260px] flex-col gap-3 rounded-[26px] border-[1.5px] border-card-edge bg-white px-4 py-5 lg:max-w-[320px]"
    >
      <h2 className="mx-1 my-0 font-display text-[22px] font-extrabold">Bài làm</h2>
      {waitingCount > 0 && <GradeAll count={waitingCount} onGradeAll={onGradeAll} />}
      <span className="mx-1 text-[13px] text-muted-rose">Bài cần bạn xem được xếp lên đầu.</span>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {visible.map((entry) => (
          <li key={entry.key}>
            <EntryItem entry={entry} current={entry.submission?.id === currentId} />
          </li>
        ))}
      </ul>
      {entries.length > COLLAPSED_COUNT && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
          className="mx-1 min-h-11 self-start font-extrabold underline underline-offset-4 hover:text-pen"
        >
          {expanded ? "Thu gọn danh sách" : `Xem cả lớp (${entries.length})`}
        </button>
      )}
    </aside>
  );
}
