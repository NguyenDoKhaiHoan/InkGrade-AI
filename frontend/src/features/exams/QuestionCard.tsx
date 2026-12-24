import { useRef, type ReactNode } from "react";
import { Button } from "../../components/Button";
import type { QuestionKind } from "../../types";
import { formatPoints } from "../../utils/format";
import { KIND_LABEL } from "../grading/summary";
import {
  BLANK,
  blankCriterion,
  fieldId,
  parsePoints,
  questionPoints,
  type CriterionDraft,
  type QuestionDraft,
} from "./examDraft";

const INPUT =
  "box-border min-h-11 w-full rounded-[10px] border border-edge bg-white px-3 py-2 aria-[invalid=true]:border-2 aria-[invalid=true]:border-pen disabled:bg-tint";
const POINTS_INPUT = `${INPUT} w-24 text-right font-bold`;

const KIND_HELP: Record<QuestionKind, string> = {
  fill_blank: `Gõ ${BLANK} ở chỗ học viên viết.`,
  rewrite: "Câu gốc in trên đề. Ghi yêu cầu viết lại ở dòng in thêm.",
  open: "Câu hỏi in trên đề. Học viên trả lời bằng một hoặc vài câu.",
};

const HINT_EXAMPLE: Record<QuestionKind, string> = {
  fill_blank: "Ví dụ: (play)",
  rewrite: "Ví dụ: (Viết lại: My father is a …)",
  open: "Không bắt buộc",
};

type FieldProps = {
  id: string;
  label: string;
  help?: string;
  error?: string;
  children: ReactNode;
  className?: string;
};

function Field({ id, label, help, error, children, className = "" }: FieldProps) {
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${className}`}>
      <label htmlFor={id} className="font-bold">
        {label}
      </label>
      {help && (
        <span id={`${id}-help`} className="text-sm text-muted">
          {help}
        </span>
      )}
      {children}
      {error && (
        <span id={`${id}-error`} className="text-sm font-bold text-pen">
          {error}
        </span>
      )}
    </div>
  );
}

/** Thuộc tính trợ năng cho ô nhập có thể kèm dòng hướng dẫn và lỗi. */
function described(id: string, help: boolean, error: string | undefined) {
  const ids = [help ? `${id}-help` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ");
  return { id, "aria-invalid": error ? true : undefined, "aria-describedby": ids || undefined };
}

type Props = {
  question: QuestionDraft;
  index: number;
  count: number;
  /** Lỗi theo id ô nhập, chỉ hiện sau lần bấm lưu đầu tiên. */
  errors: Map<string, string>;
  disabled: boolean;
  onChange: (question: QuestionDraft) => void;
  onMove: (offset: -1 | 1) => void;
  onRemove: () => void;
};

/** Khung soạn một câu hỏi: loại câu, đề, đáp án mẫu và rubric. */
export function QuestionCard({ question: q, index, count, errors, disabled, onChange, onMove, onRemove }: Props) {
  const promptRef = useRef<HTMLInputElement>(null);
  const number = index + 1;
  const headingId = `${q.key}-heading`;
  const set = (patch: Partial<QuestionDraft>) => onChange({ ...q, ...patch });
  const points = questionPoints(q);

  function insertBlank() {
    const input = promptRef.current;
    const start = input?.selectionStart ?? q.prompt.length;
    const end = input?.selectionEnd ?? start;
    const before = q.prompt.slice(0, start);
    const after = q.prompt.slice(end);
    // Thêm khoảng trắng quanh chỗ trống khi cần, trừ trước dấu câu.
    const text = `${before}${before && !/\s$/.test(before) ? " " : ""}${BLANK}${after && !/^[\s.,!?]/.test(after) ? " " : ""}${after}`;
    set({ prompt: text });
    requestAnimationFrame(() => {
      const caret = text.indexOf(BLANK, before.length) + BLANK.length;
      input?.focus();
      input?.setSelectionRange(caret, caret);
    });
  }

  /** Đưa con trỏ vào ô vừa thêm, sau khi React đã vẽ ô đó. */
  function focusLater(id: string) {
    requestAnimationFrame(() => document.getElementById(id)?.focus());
  }

  function setCriterion(target: CriterionDraft, patch: Partial<CriterionDraft>) {
    set({ criteria: q.criteria?.map((c) => (c.key === target.key ? { ...c, ...patch } : c)) ?? null });
  }

  function removeCriterion(target: CriterionDraft) {
    const rest = q.criteria?.filter((c) => c.key !== target.key) ?? [];
    // Xóa tiêu chí cuối cùng thì câu thành chưa có rubric, giữ điểm của câu.
    if (rest.length) {
      set({ criteria: rest });
      focusLater(`${q.key}-add-criterion`);
    } else {
      set({ criteria: null, maxPoints: Number.isFinite(points) ? formatPoints(points) : q.maxPoints });
      focusLater(`${q.key}-rubric`);
    }
  }

  function addCriterion() {
    const criterion = blankCriterion();
    set({ criteria: [...(q.criteria ?? []), criterion] });
    focusLater(fieldId.criterionText(criterion));
  }

  function addRubric() {
    const current = parsePoints(q.maxPoints);
    const criterion = blankCriterion(Number.isFinite(current) ? formatPoints(current) : "1");
    set({ criteria: [criterion] });
    focusLater(fieldId.criterionText(criterion));
  }

  const preview = q.prompt.trim()
    ? `${q.prompt.trim().replaceAll(BLANK, "______")}${q.hint.trim() ? ` ${q.hint.trim()}` : ""}`
    : "";

  return (
    <section
      aria-labelledby={headingId}
      className="flex flex-col gap-4 rounded-3xl border-[1.5px] border-card-edge bg-white p-6"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 id={headingId} tabIndex={-1} className="m-0 font-display text-[22px] font-extrabold">
          Câu {number}
        </h2>
        <label className="flex items-center gap-2">
          <span className="sr-only">Loại câu {number}</span>
          <select
            value={q.kind}
            disabled={disabled}
            onChange={(e) => set({ kind: e.target.value as QuestionKind })}
            className="min-h-11 rounded-[10px] border border-edge bg-white px-3 font-semibold"
          >
            {(Object.keys(KIND_LABEL) as QuestionKind[]).map((kind) => (
              <option key={kind} value={kind}>
                {KIND_LABEL[kind]}
              </option>
            ))}
          </select>
        </label>
        <span className="font-bold">{Number.isFinite(points) ? `${formatPoints(points)} điểm` : "Điểm chưa hợp lệ"}</span>
        <div className="ml-auto flex flex-wrap gap-1">
          <Button
            variant="ghost"
            disabled={disabled || index === 0}
            aria-label={`Đưa câu ${number} lên trên`}
            onClick={() => onMove(-1)}
          >
            ↑ Lên
          </Button>
          <Button
            variant="ghost"
            disabled={disabled || index === count - 1}
            aria-label={`Đưa câu ${number} xuống dưới`}
            onClick={() => onMove(1)}
          >
            ↓ Xuống
          </Button>
          <Button variant="ghost" disabled={disabled} aria-label={`Xóa câu ${number}`} onClick={onRemove}>
            Xóa câu
          </Button>
        </div>
      </div>

      <Field id={fieldId.prompt(q)} label="Đề in trên giấy" help={KIND_HELP[q.kind]} error={errors.get(fieldId.prompt(q))}>
        <div className="flex flex-wrap gap-2">
          <input
            ref={promptRef}
            {...described(fieldId.prompt(q), true, errors.get(fieldId.prompt(q)))}
            value={q.prompt}
            disabled={disabled}
            onChange={(e) => set({ prompt: e.target.value })}
            className={`${INPUT} flex-[1_1_320px] font-print text-[17px]`}
          />
          {q.kind === "fill_blank" && (
            <Button variant="soft" disabled={disabled} onClick={insertBlank}>
              Chèn chỗ trống {BLANK}
            </Button>
          )}
        </div>
      </Field>

      <Field id={`${q.key}-hint`} label="Dòng in thêm sau đề" help={HINT_EXAMPLE[q.kind]}>
        <input
          {...described(`${q.key}-hint`, true, undefined)}
          value={q.hint}
          disabled={disabled}
          onChange={(e) => set({ hint: e.target.value })}
          className={`${INPUT} font-print text-[17px]`}
        />
      </Field>

      {preview && (
        <p className="m-0 rounded-[10px] bg-tint px-3 py-2">
          <span className="text-sm text-muted">Trên tờ đề: </span>
          <span className="font-print text-[17px]">
            {number}. {preview}
          </span>
        </p>
      )}

      <Field
        id={`${q.key}-reference`}
        label="Đáp án mẫu"
        help="AI so câu trả lời của học viên với đáp án này. Có thể lưu trống, nhưng bộ đề chưa chấm được."
      >
        {q.kind === "fill_blank" ? (
          <input
            {...described(`${q.key}-reference`, true, undefined)}
            value={q.reference}
            disabled={disabled}
            onChange={(e) => set({ reference: e.target.value })}
            className={INPUT}
          />
        ) : (
          <textarea
            {...described(`${q.key}-reference`, true, undefined)}
            value={q.reference}
            disabled={disabled}
            rows={2}
            onChange={(e) => set({ reference: e.target.value })}
            className={`${INPUT} resize-y`}
          />
        )}
      </Field>

      <fieldset className="m-0 flex min-w-0 flex-col gap-3 rounded-2xl border-[1.5px] border-line p-4">
        <legend className="px-1 font-extrabold">Rubric</legend>
        {q.criteria ? (
          <>
            <p className="m-0 text-sm text-muted">
              Mỗi tiêu chí là một ý AI chấm và giải thích riêng. Điểm câu bằng tổng điểm các tiêu chí.
            </p>
            <ol className="m-0 flex list-none flex-col gap-3 p-0">
              {q.criteria.map((c, ci) => {
                const textError = errors.get(fieldId.criterionText(c));
                const pointsError = errors.get(fieldId.criterionPoints(c));
                return (
                  <li key={c.key} className="flex flex-wrap items-start gap-x-3 gap-y-2">
                    <Field
                      id={fieldId.criterionText(c)}
                      label={`Tiêu chí ${ci + 1}`}
                      error={textError}
                      className="flex-[1_1_300px]"
                    >
                      <textarea
                        {...described(fieldId.criterionText(c), false, textError)}
                        value={c.description}
                        disabled={disabled}
                        rows={2}
                        placeholder="Ví dụ: Chia động từ đúng với chủ ngữ ngôi thứ ba số ít."
                        onChange={(e) => setCriterion(c, { description: e.target.value })}
                        className={`${INPUT} resize-y`}
                      />
                    </Field>
                    <Field id={fieldId.criterionPoints(c)} label="Điểm" error={pointsError}>
                      <input
                        {...described(fieldId.criterionPoints(c), false, pointsError)}
                        value={c.points}
                        disabled={disabled}
                        inputMode="decimal"
                        onChange={(e) => setCriterion(c, { points: e.target.value })}
                        className={POINTS_INPUT}
                      />
                    </Field>
                    <Button
                      variant="ghost"
                      className="mt-7"
                      disabled={disabled}
                      aria-label={`Xóa tiêu chí ${ci + 1} của câu ${number}`}
                      onClick={() => removeCriterion(c)}
                    >
                      Xóa
                    </Button>
                  </li>
                );
              })}
            </ol>
            <Button id={`${q.key}-add-criterion`} variant="soft" className="self-start" disabled={disabled} onClick={addCriterion}>
              + Thêm tiêu chí
            </Button>
          </>
        ) : (
          <>
            <p className="m-0 font-bold text-doubt-text">Câu chưa có rubric nên AI chưa chấm được.</p>
            <Field
              id={fieldId.maxPoints(q)}
              label="Điểm tối đa của câu"
              error={errors.get(fieldId.maxPoints(q))}
              className="self-start"
            >
              <input
                {...described(fieldId.maxPoints(q), false, errors.get(fieldId.maxPoints(q)))}
                value={q.maxPoints}
                disabled={disabled}
                inputMode="decimal"
                onChange={(e) => set({ maxPoints: e.target.value })}
                className={POINTS_INPUT}
              />
            </Field>
            <Button id={`${q.key}-rubric`} variant="outline" className="self-start" disabled={disabled} onClick={addRubric}>
              + Thêm rubric
            </Button>
          </>
        )}
      </fieldset>
    </section>
  );
}
