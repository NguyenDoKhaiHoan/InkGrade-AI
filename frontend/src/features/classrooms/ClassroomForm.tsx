import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/Button";
import type { ClassroomInput } from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Classroom } from "../../types";

const MAX_CODE = 20;

type Props = {
  /** Lớp đang sửa. Không có là tạo mới. */
  classroom?: Classroom;
  /** Mọi lớp hiện có, để báo trùng mã trước khi gửi. */
  classrooms: Classroom[];
  onSubmit: (input: ClassroomInput) => Promise<void>;
  onCancel: () => void;
};

/** Khung tạo hoặc sửa lớp: mã lớp và tên lớp. */
export function ClassroomForm({ classroom, classrooms, onSubmit, onCancel }: Props) {
  const id = useId();
  const [code, setCode] = useState(classroom?.code ?? "");
  const [name, setName] = useState(classroom?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<{ code?: string; name?: string }>({});
  const codeRef = useRef<HTMLInputElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    codeRef.current?.focus();
  }, []);

  function validate(): { code?: string; name?: string } {
    const errors: { code?: string; name?: string } = {};
    const cleanCode = code.trim();
    if (!cleanCode) errors.code = "Nhập mã lớp, ví dụ ENG103.";
    else if (cleanCode.length > MAX_CODE) errors.code = `Mã lớp dài tối đa ${MAX_CODE} ký tự.`;
    else if (classrooms.some((c) => c.id !== classroom?.id && c.code.toLowerCase() === cleanCode.toLowerCase())) {
      errors.code = `Đã có lớp mã ${cleanCode}. Chọn mã khác.`;
    }
    if (!name.trim()) errors.name = "Nhập tên lớp.";
    return errors;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const errors = validate();
    setFieldErrors(errors);
    if (errors.code) return codeRef.current?.focus();
    if (errors.name) return nameRef.current?.focus();
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ code: code.trim(), name: name.trim() });
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  const inputClass = (invalid: boolean) =>
    `box-border h-12 w-full rounded-full border-[1.5px] bg-white px-[18px] ${invalid ? "border-pen" : "border-line"}`;

  return (
    <form
      noValidate
      onSubmit={submit}
      aria-label={classroom ? `Sửa lớp ${classroom.code}` : "Thêm lớp mới"}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !busy) onCancel();
      }}
      className="flex flex-col gap-3 rounded-3xl bg-tint-2 p-5"
    >
      <div className="flex flex-wrap gap-3">
        <div className="flex flex-[1_1_160px] flex-col gap-1">
          <label htmlFor={`${id}-code`} className="font-bold">
            Mã lớp
          </label>
          <input
            ref={codeRef}
            id={`${id}-code`}
            value={code}
            maxLength={MAX_CODE + 10}
            autoComplete="off"
            disabled={busy}
            aria-invalid={fieldErrors.code ? true : undefined}
            aria-describedby={fieldErrors.code ? `${id}-code-error` : undefined}
            onChange={(e) => setCode(e.target.value)}
            className={inputClass(Boolean(fieldErrors.code))}
          />
          {fieldErrors.code && (
            <span id={`${id}-code-error`} className="text-sm font-bold text-pen">
              {fieldErrors.code}
            </span>
          )}
        </div>
        <div className="flex flex-[3_1_280px] flex-col gap-1">
          <label htmlFor={`${id}-name`} className="font-bold">
            Tên lớp
          </label>
          <input
            ref={nameRef}
            id={`${id}-name`}
            value={name}
            autoComplete="off"
            disabled={busy}
            aria-invalid={fieldErrors.name ? true : undefined}
            aria-describedby={fieldErrors.name ? `${id}-name-error` : undefined}
            onChange={(e) => setName(e.target.value)}
            className={inputClass(Boolean(fieldErrors.name))}
          />
          {fieldErrors.name && (
            <span id={`${id}-name-error`} className="text-sm font-bold text-pen">
              {fieldErrors.name}
            </span>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="m-0 font-bold text-pen">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? "Đang lưu…" : classroom ? "Lưu lớp" : "Tạo lớp"}
        </Button>
        <Button variant="ghost" disabled={busy} onClick={onCancel}>
          Hủy
        </Button>
      </div>
    </form>
  );
}
