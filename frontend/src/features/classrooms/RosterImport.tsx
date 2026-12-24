import { useId, useMemo, useState } from "react";
import { Button } from "../../components/Button";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Classroom, Student } from "../../types";
import { MAX_IMPORT, parseRoster, previewRoster } from "./roster";

type Props = {
  classroom: Classroom;
  /** Học viên đang có trong lớp, để bỏ qua tên trùng. */
  current: Student[];
  onAdded: (students: Student[]) => void;
  onClose: () => void;
};

function quoteList(names: string[], limit = 5): string {
  const shown = names.slice(0, limit).map((n) => `“${n}”`).join(", ");
  return names.length > limit ? `${shown} và ${names.length - limit} tên khác` : shown;
}

/** Nhập nhiều học viên một lúc: dán danh sách hoặc chọn tệp CSV, TXT. */
export function RosterImport({ classroom, current, onAdded, onClose }: Props) {
  const id = useId();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fileNote, setFileNote] = useState<string | null>(null);

  const preview = useMemo(
    () => previewRoster(parseRoster(text), current.map((s) => s.name)),
    [text, current],
  );
  const tooMany = preview.toAdd.length > MAX_IMPORT;

  async function readFile(file: File | undefined) {
    if (!file) return;
    setError(null);
    if (/\.(xlsx?|ods)$/i.test(file.name)) {
      setFileNote("Tệp Excel chưa đọc được trực tiếp. Lưu thành CSV, hoặc sao chép cột tên rồi dán vào ô trên.");
      return;
    }
    if (file.size > 1024 * 1024) {
      setFileNote("Tệp lớn hơn 1 MB. Danh sách lớp thường nhỏ hơn nhiều, kiểm tra lại tệp.");
      return;
    }
    try {
      setText(await file.text());
      setFileNote(`Đã đọc tệp ${file.name}. Kiểm tra danh sách bên dưới trước khi thêm.`);
    } catch {
      setFileNote(`Không đọc được tệp ${file.name}.`);
    }
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onAdded(await api.addStudents(classroom.id, preview.toAdd));
      onClose();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  const skipped = [
    preview.existing.length ? `${preview.existing.length} tên đã có trong lớp (${quoteList(preview.existing)})` : "",
    preview.repeated.length ? `${preview.repeated.length} tên lặp lại trong danh sách` : "",
    preview.tooLong.length ? `${preview.tooLong.length} tên dài quá 100 ký tự` : "",
  ].filter(Boolean);

  return (
    <div
      role="group"
      aria-labelledby={`${id}-title`}
      className="flex flex-col gap-3 rounded-3xl bg-tint-2 p-5"
    >
      <strong id={`${id}-title`} className="text-lg">
        Nhập danh sách lớp {classroom.code}
      </strong>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-text`} className="font-bold">
          Dán danh sách, mỗi dòng một học viên
        </label>
        <textarea
          id={`${id}-text`}
          rows={7}
          value={text}
          disabled={busy}
          spellCheck={false}
          placeholder={"Nguyễn Minh Anh\nTrần Quốc Bảo\nLê Thu Hà"}
          aria-describedby={`${id}-hint`}
          onChange={(e) => setText(e.target.value)}
          className="box-border w-full resize-y rounded-2xl border-[1.5px] border-line bg-white px-4 py-3"
        />
        <span id={`${id}-hint`} className="text-sm text-muted-rose">
          Có thể dán cột tên từ bảng tính. Dòng tiêu đề và cột số thứ tự được bỏ qua.
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <label className="inline-flex min-h-11 cursor-pointer items-center rounded-[14px] border-[1.5px] border-line bg-white px-[18px] font-semibold hover:bg-tint focus-within:outline-3 focus-within:outline-hand">
          Chọn tệp CSV hoặc TXT
          <input
            type="file"
            accept=".csv,.txt,text/csv,text/plain,.xlsx,.xls"
            className="sr-only"
            disabled={busy}
            onChange={(e) => {
              void readFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
        {fileNote && (
          <span role="status" className="text-sm">
            {fileNote}
          </span>
        )}
      </div>

      {text.trim() && (
        <div role="status" className="flex flex-col gap-1 rounded-2xl bg-white px-4 py-3">
          <strong>
            {preview.toAdd.length
              ? `Sẽ thêm ${preview.toAdd.length} học viên vào lớp ${classroom.code}.`
              : "Không có tên mới để thêm."}
          </strong>
          {skipped.length > 0 && <span className="text-sm text-doubt-text">Bỏ qua {skipped.join("; ")}.</span>}
          {preview.existing.length > 0 && (
            <span className="text-sm text-muted">
              Nếu lớp thật sự có hai bạn trùng tên, thêm bạn thứ hai bằng ô Thêm học viên kèm chữ phân biệt, ví dụ “Nguyễn Minh Anh (B)”.
            </span>
          )}
          {tooMany && (
            <span className="text-sm font-bold text-pen">
              Mỗi lần nhập tối đa {MAX_IMPORT} học viên. Chia danh sách thành nhiều lần.
            </span>
          )}
          {preview.toAdd.length > 0 && (
            <details>
              <summary className="cursor-pointer py-1 text-sm font-bold underline underline-offset-4">
                Xem các tên sẽ thêm
              </summary>
              <ol className="m-0 columns-2 pl-6 text-sm sm:columns-3">
                {preview.toAdd.map((name, i) => (
                  <li key={`${i}-${name}`}>{name}</li>
                ))}
              </ol>
            </details>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="m-0 font-bold text-pen">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={busy || !preview.toAdd.length || tooMany} onClick={submit}>
          {busy ? "Đang thêm…" : preview.toAdd.length ? `Thêm ${preview.toAdd.length} học viên` : "Thêm học viên"}
        </Button>
        <Button variant="ghost" disabled={busy} onClick={onClose}>
          Hủy
        </Button>
      </div>
    </div>
  );
}
