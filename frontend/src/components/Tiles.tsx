import type { ReactNode } from "react";

/** Tông màu dùng chung cho ô số liệu và nhãn trạng thái. */
export type Tone = "rose" | "info" | "ok" | "doubt" | "neutral" | "alert";

const TILE: Record<Tone, { box: string; label: string; value: string; note: string }> = {
  rose: { box: "bg-tint-2", label: "text-muted-rose", value: "text-ink", note: "text-muted" },
  info: { box: "bg-info-bg", label: "text-info", value: "text-hand", note: "text-info" },
  ok: { box: "bg-ok-bg", label: "text-ok", value: "text-ok-deep", note: "text-ok-deep" },
  doubt: { box: "bg-doubt-bg", label: "text-doubt-ink", value: "text-doubt-ink", note: "text-doubt-text" },
  neutral: { box: "bg-chip", label: "text-muted-rose", value: "text-ink", note: "text-muted" },
  alert: { box: "bg-tint-2", label: "text-pen", value: "text-pen-dark", note: "text-pen" },
};

/** Ô số liệu tô màu nhạt: nhãn, con số lớn và một dòng ghi chú. */
export function StatTile({ label, value, note, tone = "rose" }: { label: string; value: ReactNode; note?: ReactNode; tone?: Tone }) {
  const t = TILE[tone];
  return (
    <div className={`flex min-w-[160px] flex-1 flex-col rounded-[22px] px-5 py-[18px] ${t.box}`}>
      <span className={`text-sm font-bold ${t.label}`}>{label}</span>
      <strong className={`font-display text-[36px] leading-[1.1] font-extrabold tabular-nums ${t.value}`}>{value}</strong>
      {note && <span className={`text-sm ${t.note}`}>{note}</span>}
    </div>
  );
}

const PILL: Record<Tone, string> = {
  rose: "bg-tint-2 text-muted-rose",
  info: "bg-info-bg text-info",
  ok: "bg-ok-bg text-ok",
  doubt: "bg-doubt-bg text-doubt-ink",
  neutral: "bg-chip text-muted-rose",
  alert: "bg-tint-2 text-pen",
};

/** Nhãn nhỏ bo tròn, ví dụ "Đã nộp 30/32". */
export function Pill({ tone = "neutral", children, className = "" }: { tone?: Tone; children: ReactNode; className?: string }) {
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-[13px] font-bold ${PILL[tone]} ${className}`}>{children}</span>;
}

/** Vòng tiến độ nhỏ có phần trăm ở giữa. */
export function ProgressRing({ value, max, label }: { value: number; max: number; label: string }) {
  const ratio = max > 0 ? Math.min(1, value / max) : 0;
  const circumference = 2 * Math.PI * 26;
  return (
    <svg viewBox="0 0 64 64" className="size-16 flex-none" role="img" aria-label={label}>
      <circle cx="32" cy="32" r="26" fill="none" stroke="var(--color-ok-bg)" strokeWidth="8" />
      <circle
        cx="32"
        cy="32"
        r="26"
        fill="none"
        stroke="var(--color-ok)"
        strokeWidth="8"
        strokeLinecap="round"
        strokeDasharray={`${ratio * circumference} ${circumference}`}
        transform="rotate(-90 32 32)"
      />
      <text x="32" y="37" textAnchor="middle" fontFamily="Nunito, sans-serif" fontWeight="800" fontSize="15" fill="var(--color-ok-deep)">
        {Math.round(ratio * 100)}%
      </text>
    </svg>
  );
}
