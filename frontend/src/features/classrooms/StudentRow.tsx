import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/Button";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Student } from "../../types";
import { cleanName, MAX_NAME_LENGTH } from "./roster";

type Mode = "view" | "rename" | "delete";

/** Màu nền và chữ của hình tròn chữ viết tắt, xoay vòng theo thứ tự trong lớp. */
export const AVATAR_TONES = [
  "bg-busy text-pen-dark",
  "bg-info-bg text-info",
  "bg-ok-bg text-ok-deep",
  "bg-doubt-bg text-doubt-ink",
];

/** Hai chữ cái đầu của tên gọi, ví dụ "Phạm Gia Huy" thành "GH". */
export function studentInitials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length > 1) return (parts[parts.length - 2][0] + parts[parts.length - 1][0]).toUpperCase();
  return (parts[0] ?? "").slice(0, 2).toUpperCase();
}

const iconProps = {
  viewBox: "0 0 24 24",
  width: 18,
  height: 18,
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
  focusable: false,
} as const;

const iconButton =
  "inline-flex size-10 flex-none items-center justify-center rounded-xl text-muted hover:bg-white hover:text-pen";

type Props = {
  index: number;
  student: Student;
  onRenamed: (student: Student) => void;
  onDeleted: (studentId: string) => void;
};

/** Một học viên trong danh sách lớp: đổi tên hoặc xóa ngay tại dòng. */
export function StudentRow({ index, student, onRenamed, onDeleted }: Props) {
  const id = useId();
  const [mode, setMode] = useState<Mode>("view");
  const [name, setName] = useState(student.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (mode === "rename") inputRef.current?.select();
    if (mode === "delete") confirmRef.current?.focus();
  }, [mode]);

  function open(next: Mode) {
    setName(student.name);
    setError(null);
    setMode(next);
  }

  async function rename(event: FormEvent) {
    event.preventDefault();
    const clean = cleanName(name);
    if (!clean) return setError("Tên học viên không được để trống.");
    if (clean.length > MAX_NAME_LENGTH) return setError(`Tên dài tối đa ${MAX_NAME_LENGTH} ký tự.`);
    if (clean === student.name) return setMode("view");
    setBusy(true);
    setError(null);
    try {
      onRenamed(await api.renameStudent(student.id, clean));
      setMode("view");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await api.deleteStudent(student.id);
      onDeleted(student.id);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <li
      className={`flex flex-wrap items-center gap-x-2.5 gap-y-1.5 rounded-2xl bg-canvas py-1.5 pr-1.5 pl-2.5 ${mode === "view" ? "" : "col-span-full"}`}
    >
      <span className="w-6 flex-none text-right text-[13px] font-bold text-muted tabular-nums">{index + 1}</span>
      <span
        aria-hidden="true"
        className={`flex size-9 flex-none items-center justify-center rounded-full text-[13px] font-extrabold ${AVATAR_TONES[index % AVATAR_TONES.length]}`}
      >
        {studentInitials(student.name)}
      </span>
      {mode === "rename" ? (
        <form
          onSubmit={rename}
          onKeyDown={(e) => {
            if (e.key === "Escape" && !busy) setMode("view");
          }}
          className="flex min-w-0 flex-[1_1_320px] flex-wrap items-center gap-2"
        >
          <label htmlFor={`${id}-name`} className="sr-only">
            Tên mới của {student.name}
          </label>
          <input
            ref={inputRef}
            id={`${id}-name`}
            value={name}
            disabled={busy}
            autoComplete="off"
            onChange={(e) => setName(e.target.value)}
            className="box-border h-10 min-w-0 flex-[1_1_220px] rounded-full border-[1.5px] border-line bg-white px-4"
          />
          <Button type="submit" variant="primary" className="min-h-10" disabled={busy}>
            {busy ? "Đang lưu…" : "Lưu"}
          </Button>
          <Button variant="ghost" className="min-h-10" disabled={busy} onClick={() => setMode("view")}>
            Hủy
          </Button>
        </form>
      ) : (
        <>
          <span className="min-w-0 flex-[1_1_120px] font-bold">{student.name}</span>
          {mode === "delete" ? (
            <span className="flex flex-wrap items-center gap-2">
              <span className="font-bold text-pen">Xóa {student.name} khỏi lớp?</span>
              <Button ref={confirmRef} variant="primary" className="min-h-10" disabled={busy} onClick={remove}>
                {busy ? "Đang xóa…" : "Xóa"}
              </Button>
              <Button variant="ghost" className="min-h-10" disabled={busy} onClick={() => setMode("view")}>
                Hủy
              </Button>
            </span>
          ) : (
            <span className="flex">
              <button type="button" className={iconButton} aria-label={`Đổi tên ${student.name}`} onClick={() => open("rename")}>
                <svg {...iconProps}>
                  <path d="M4 20l4-1 11-11-3-3L5 16z" />
                </svg>
              </button>
              <button type="button" className={iconButton} aria-label={`Xóa ${student.name}`} onClick={() => open("delete")}>
                <svg {...iconProps}>
                  <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
                </svg>
              </button>
            </span>
          )}
        </>
      )}
      {error && (
        <p role="alert" className="m-0 basis-full pl-[86px] text-sm font-bold text-pen">
          {error}
        </p>
      )}
    </li>
  );
}
