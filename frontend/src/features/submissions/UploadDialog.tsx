import { useEffect, useId, useRef, useState, type DragEvent } from "react";
import { Button } from "../../components/Button";
import { Spinner } from "../../components/StatusViews";
import * as api from "../../services/api";
import { errorMessage, isRetryable } from "../../services/errors";
import { useCatalog } from "../../stores/catalog";
import { useSubmissions } from "../../stores/submissions";
import type { Classroom, Exam } from "../../types";
import { formatBytes } from "../../utils/format";

type ItemState = "pending" | "sending" | "sent" | "error";

type Item = {
  key: number;
  file: File;
  state: ItemState;
  message?: string;
  retryable?: boolean;
  studentName?: string;
  /** Ảnh đã gửi với tùy chọn duyệt chữ trước khi chấm. */
  reviewFirst?: boolean;
};

type Props = {
  open: boolean;
  onClose: () => void;
  exam: Exam;
  classroom: Classroom;
};

let nextKey = 1;

const REVIEW_FIRST_KEY = "inkgrade.reviewBeforeGrading";

function readReviewFirst(): boolean {
  try {
    return localStorage.getItem(REVIEW_FIRST_KEY) === "true";
  } catch {
    return false;
  }
}

/** Hộp thoại tải ảnh bài làm. Mỗi ảnh là bài của một học viên. */
export function UploadDialog({ open, onClose, exam, classroom }: Props) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const submissions = useSubmissions();
  const { students } = useCatalog();
  const [items, setItems] = useState<Item[]>([]);
  const [dragging, setDragging] = useState(false);
  const [sending, setSending] = useState(false);
  // Nhớ lựa chọn của giáo viên giữa các lần tải.
  const [reviewFirst, setReviewFirst] = useState(readReviewFirst);
  const reviewId = useId();

  function changeReviewFirst(value: boolean) {
    setReviewFirst(value);
    try {
      localStorage.setItem(REVIEW_FIRST_KEY, String(value));
    } catch {
      // Trình duyệt chặn lưu trữ: lựa chọn chỉ giữ trong lần mở này.
    }
  }

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  function update(key: number, patch: Partial<Item>) {
    setItems((current) => current.map((item) => (item.key === key ? { ...item, ...patch } : item)));
  }

  function addFiles(files: FileList | null) {
    if (!files?.length) return;
    const added = Array.from(files).map((file) => ({ key: nextKey++, file, state: "pending" as const }));
    setItems((current) => [...current, ...added]);
  }

  async function send(item: Item) {
    update(item.key, { state: "sending", message: undefined });
    try {
      const submission = await api.uploadSubmission(exam.id, item.file, { autoGrade: !reviewFirst });
      submissions.apply(submission);
      const student = students.find((s) => s.id === submission.studentId);
      update(item.key, { state: "sent", studentName: student?.name ?? "", reviewFirst });
    } catch (e) {
      update(item.key, { state: "error", message: errorMessage(e), retryable: isRetryable(e) });
    }
  }

  async function sendAll() {
    setSending(true);
    for (const item of items.filter((i) => i.state === "pending")) {
      await send(item);
    }
    setSending(false);
  }

  function handleClose() {
    setItems((current) => current.filter((item) => item.state === "pending" || item.state === "error"));
    onClose();
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    addFiles(event.dataTransfer.files);
  }

  const pending = items.filter((i) => i.state === "pending").length;
  const sentCount = items.filter((i) => i.state === "sent").length;

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={handleClose}
      className="m-auto w-[min(640px,calc(100vw-32px))] rounded-[28px] border-0 bg-white p-0 text-ink shadow-[0_30px_60px_-24px_rgba(92,10,22,0.55)] backdrop:bg-ink/45"
    >
      <div className="flex flex-col gap-4 p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id={titleId} className="m-0 text-2xl font-extrabold">
              Tải ảnh bài làm
            </h2>
            <p className="m-0 text-muted">
              {exam.title}, lớp {classroom.code}
            </p>
          </div>
          <button
            type="button"
            aria-label="Đóng"
            onClick={handleClose}
            className="size-11 flex-none rounded-full bg-chip text-xl font-extrabold hover:bg-tint-2"
          >
            ×
          </button>
        </div>

        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`flex cursor-pointer flex-col items-center gap-1 rounded-xl border-2 border-dashed p-6 text-center focus-within:outline-3 focus-within:outline-hand ${
            dragging ? "border-pen bg-tint-2" : "border-edge bg-tint"
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            multiple
            accept="image/jpeg,image/png,image/webp"
            className="sr-only"
            onChange={(e) => {
              addFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <strong className="text-lg">Chọn ảnh hoặc kéo thả vào đây</strong>
          <span className="text-sm text-muted">JPG, PNG hoặc WebP, tối đa 15 MB mỗi ảnh. Mỗi ảnh là bài của một học viên.</span>
        </label>
        <p className="m-0 text-sm text-muted-rose">
          AI đọc tên ghi trên bài để ghép với danh sách lớp {classroom.code}. Bạn kiểm tra lại tên ở màn chấm bài.
        </p>

        <div className="flex items-start gap-3 rounded-xl border border-line bg-tint px-3 py-2.5">
          <input
            id={reviewId}
            type="checkbox"
            checked={reviewFirst}
            disabled={sending}
            onChange={(e) => changeReviewFirst(e.target.checked)}
            aria-describedby={`${reviewId}-hint`}
            className="mt-1 size-5 flex-none accent-pen"
          />
          <span className="flex flex-col">
            <label htmlFor={reviewId} className="font-bold">
              Duyệt chữ AI đọc trước khi chấm
            </label>
            <span id={`${reviewId}-hint`} className="text-sm text-muted">
              {reviewFirst
                ? "AI chỉ đọc chữ rồi dừng. Bạn sửa chữ đọc sai, sau đó bấm Yêu cầu AI chấm."
                : "AI đọc chữ rồi chấm ngay. Bạn vẫn sửa chữ và chấm lại từng câu được ở màn chấm."}
            </span>
          </span>
        </div>

        {items.length > 0 && (
          <ul aria-label="Ảnh đã chọn" className="m-0 flex list-none flex-col gap-2 p-0">
            {items.map((item) => (
              <li
                key={item.key}
                className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-[10px] border px-3 py-2 ${
                  item.state === "error" ? "border-pen bg-tint-2" : "border-line bg-white"
                }`}
              >
                <span className="min-w-0 flex-[1_1_200px] break-all">
                  <strong className="font-bold">{item.file.name}</strong>{" "}
                  <span className="text-sm text-muted">{formatBytes(item.file.size)}</span>
                </span>
                <span className="flex items-center gap-2 text-sm" aria-live="polite">
                  {item.state === "pending" && <span className="text-muted">Chờ gửi</span>}
                  {item.state === "sending" && (
                    <>
                      <Spinner className="size-4" />
                      Đang gửi…
                    </>
                  )}
                  {item.state === "sent" && (
                    <span className="font-bold text-ok">
                      Đã gửi
                      {item.studentName === ""
                        ? ", chưa ghép được học viên"
                        : item.studentName
                          ? `, ghép với ${item.studentName}`
                          : ""}
                      . {item.reviewFirst ? "AI đang đọc chữ, chưa chấm." : "AI đang nhận diện."}
                    </span>
                  )}
                  {item.state === "error" && <span className="font-bold text-pen">{item.message}</span>}
                </span>
                {item.state === "error" && item.retryable && (
                  <Button variant="soft" className="min-h-9 px-3" onClick={() => send(item)}>
                    Thử lại
                  </Button>
                )}
                {(item.state === "pending" || item.state === "error") && (
                  <Button
                    variant="ghost"
                    className="min-h-9"
                    aria-label={`Bỏ ${item.file.name}`}
                    onClick={() => setItems((current) => current.filter((i) => i.key !== item.key))}
                  >
                    Bỏ
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}

        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={handleClose}>{sentCount ? "Xong" : "Đóng"}</Button>
          <Button variant="primary" disabled={!pending || sending} onClick={sendAll}>
            {sending ? "Đang gửi…" : pending ? `Gửi ${pending} ảnh` : "Gửi ảnh"}
          </Button>
        </div>
      </div>
    </dialog>
  );
}
