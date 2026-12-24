import { formatScore } from "../utils/format";

type Props = {
  value: number | null;
  max: number;
  /** Ví dụ "câu 3". Dùng cho nhãn đọc màn hình. */
  label: string;
  onChange: (value: number) => void;
  step?: number;
  tone?: "light" | "dark";
  disabled?: boolean;
};

export function ScoreStepper({ value, max, label, onChange, step = 0.5, tone = "light", disabled = false }: Props) {
  const buttonTone = tone === "dark" ? "bg-white text-ink" : "border border-edge bg-white";
  const buttonClass = `size-11 flex-none rounded-[10px] text-lg font-extrabold disabled:cursor-not-allowed disabled:opacity-45 ${buttonTone}`;

  return (
    <div className="flex items-center gap-2.5">
      <button
        type="button"
        aria-label={`Giảm điểm ${label}`}
        className={buttonClass}
        disabled={disabled || value === 0}
        onClick={() => onChange(value === null ? 0 : Math.max(0, value - step))}
      >
        −
      </button>
      <output aria-live="polite" className="min-w-[60px] text-center text-xl font-extrabold">
        <span className="sr-only">Điểm {label}: </span>
        {formatScore(value, max)}
      </output>
      <button
        type="button"
        aria-label={`Tăng điểm ${label}`}
        className={buttonClass}
        disabled={disabled || value === max}
        onClick={() => onChange(value === null ? Math.min(step, max) : Math.min(max, value + step))}
      >
        +
      </button>
    </div>
  );
}
