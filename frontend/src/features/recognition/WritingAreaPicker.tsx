import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Button } from "../../components/Button";
import { API_BASE_URL } from "../../config";
import type { Candidate } from "./RecognitionPage";

type Point = { x: number; y: number };
type Area = { left: number; top: number; right: number; bottom: number };

function clamp(value: number, max = 1) {
  return Math.max(0, Math.min(max, value));
}

function point(event: PointerEvent<HTMLDivElement>): Point {
  const rect = event.currentTarget.getBoundingClientRect();
  return { x: clamp((event.clientX - rect.left) / rect.width), y: clamp((event.clientY - rect.top) / rect.height) };
}

function rectangle(start: Point, end: Point): Area {
  return { left: Math.min(start.x, end.x), top: Math.min(start.y, end.y),
    right: Math.max(start.x, end.x), bottom: Math.max(start.y, end.y) };
}

export function WritingAreaPicker({ jobId, page, preview, onRead }: {
  jobId: string;
  page: number;
  preview: string;
  onRead: (page: number, candidate: Candidate) => void;
}) {
  const [active, setActive] = useState(false);
  const [ready, setReady] = useState(false);
  const [area, setArea] = useState<Area | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const drag = useRef<{ pointerId: number; start: Point } | null>(null);
  const endpoint = `${API_BASE_URL}/cv/jobs/${encodeURIComponent(jobId)}/pages/${page}`;
  const canRead = active && ready && !pending && area && area.right-area.left >= .006 && area.bottom-area.top >= .005;
  const drawing = active && ready && !pending;

  function start(event: PointerEvent<HTMLDivElement>) {
    if (!drawing || event.button !== 0) return;
    const startPoint = point(event);
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointerId: event.pointerId, start: startPoint };
    setArea(rectangle(startPoint, startPoint));
    setError("");
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointerId === event.pointerId) setArea(rectangle(drag.current.start, point(event)));
  }

  function finish(event: PointerEvent<HTMLDivElement>) {
    move(event);
    drag.current = null;
  }

  function navigate(event: KeyboardEvent<HTMLDivElement>) {
    if (!drawing) return;
    if (event.key === "Enter") {
      event.preventDefault();
      void submit();
      return;
    }
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const horizontal = event.key === "ArrowLeft" ? -.02 : event.key === "ArrowRight" ? .02 : 0;
    const vertical = event.key === "ArrowUp" ? -.02 : event.key === "ArrowDown" ? .02 : 0;
    setArea((previous) => {
      const current = previous ?? { left: .15, top: .22, right: .8, bottom: .36 };
      if (event.shiftKey) return { ...current,
        right: Math.max(current.left+.02, clamp(current.right+horizontal)),
        bottom: Math.max(current.top+.02, clamp(current.bottom+vertical)) };
      const width = current.right-current.left, height = current.bottom-current.top;
      const left = clamp(current.left+horizontal, 1-width), top = clamp(current.top+vertical, 1-height);
      return { left, top, right: left+width, bottom: top+height };
    });
  }

  function toggle() {
    if (pending) return;
    setActive((value) => !value);
    setReady(false);
    setArea(null);
    setError("");
    drag.current = null;
  }

  async function submit() {
    if (!canRead || !area) return;
    setPending(true);
    setError("");
    try {
      const response = await fetch(`${endpoint}/writing-region`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(area),
      });
      const result = await response.json();
      if (!response.ok || !result.candidate) {
        throw new Error(typeof result.detail === "string" ? result.detail : "Chưa đọc được vùng đã chọn.");
      }
      onRead(page, result.candidate);
      setActive(false);
      setArea(null);
    } catch (cause) {
      setError(cause instanceof TypeError ? "Mất kết nối với Backend OCR." : (cause as Error).message);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="min-w-0">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Button type="button" variant="soft" className="min-h-9 text-sm" disabled={pending} onClick={toggle}>
          {active ? "Hủy khoanh" : "Khoanh vùng tự luận"}
        </Button>
        {active && (
          <Button type="button" variant="primary" className="min-h-9 text-sm" disabled={!canRead} onClick={() => void submit()}>
            {pending ? "Đang đọc chữ…" : "Đọc vùng chữ"}
          </Button>
        )}
      </div>
      {active && <p className="mb-2 text-sm text-muted">Kéo trên ảnh để khoanh phần trả lời của một câu tự luận.</p>}
      {error && <p role="alert" className="mb-2 rounded-lg bg-tint-2 p-2 text-sm text-pen-deep">{error}</p>}
      <div className={`relative overflow-hidden rounded-xl ring-1 ring-line ${drawing ? "touch-none cursor-crosshair select-none" : ""}`}
        tabIndex={drawing ? 0 : undefined}
        role={drawing ? "group" : undefined}
        aria-label={drawing ? "Vùng chọn. Dùng phím mũi tên để di chuyển, Shift và mũi tên để đổi kích thước." : undefined}
        onPointerDown={start} onPointerMove={move} onPointerUp={finish} onPointerCancel={() => { drag.current = null; }}
        onKeyDown={navigate}>
        <img key={active ? "clean" : "overlay"} src={active ? `${endpoint}/source` : `data:image/jpeg;base64,${preview}`}
          draggable={false} alt={active ? `Ảnh bài làm trang ${page}` : `Vùng nhận diện trên trang ${page}`}
          className="block h-auto w-full"
          onLoad={() => { if (active) setReady(true); }}
          onError={() => { if (active) setError("Không tải được ảnh gốc. Hãy nhận diện lại bài làm."); }} />
        {active && area && <span aria-hidden="true" className="pointer-events-none absolute border-2 border-exams-deep bg-exams/20"
          style={{ left: `${area.left*100}%`, top: `${area.top*100}%`, width: `${(area.right-area.left)*100}%`,
            height: `${(area.bottom-area.top)*100}%` }} />}
      </div>
    </div>
  );
}
