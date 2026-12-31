import { useEffect, useRef, useState, type PointerEvent } from "react";
import { request } from "../../services/http";
import type { Attachment, Candidate, Page } from "./types";
import { numberLabel } from "./types";

export function useDocument(path: string | null) {
  const [file, setFile] = useState({ url: "", error: false, path: "" });
  useEffect(() => {
    if (!path) return;
    const abort = new AbortController();
    let url = "";
    request<Blob>("GET", path, { as: "blob", signal: abort.signal }).then((data) => {
      if (abort.signal.aborted) return;
      url = URL.createObjectURL(data);
      setFile({ path, url, error: false });
    }).catch(() => { if (!abort.signal.aborted) setFile({ path, url: "", error: true }); });
    return () => { abort.abort(); if (url) URL.revokeObjectURL(url); };
  }, [path]);
  return file.path === path ? file : { url: "", error: false };
}

export type Area = { left: number; top: number; right: number; bottom: number };

export function DocumentPanel({ base, pages, files, selected, onSelect, onRead, linked }: {
  base: string; pages: Page[]; files: Attachment[]; selected: string; onSelect: (candidate: Candidate) => void;
  linked?: string | null; onRead?: (page: number, area: Area) => Promise<void>;
}) {
  const [pageIndex, setPageIndex] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [layer, setLayer] = useState("answers");
  const [original, setOriginal] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [area, setArea] = useState<Area | null>(null);
  const start = useRef<{x: number; y: number} | null>(null);
  const target = pages.findIndex((page) => page.questions.some((question) => question.candidate_id === selected));
  const [lastSelected, setLastSelected] = useState(selected);
  if (lastSelected !== selected) {
    setLastSelected(selected);
    if (target >= 0) setPageIndex(target);
  }
  const page = pages[Math.min(pageIndex, Math.max(0, pages.length-1))];
  const native = files.find((file) => file.role === (original ? "original" : "submission"));
  const path = original || !page ? native ? `${base}/files/${native.id}` : !original && linked
    ? `/submissions/${encodeURIComponent(linked)}/image` : null : `${base}/pages/${page.page_number}?overlay=false`;
  const resource = useDocument(path);
  const shapes = page && layer === "printed" ? page.ocr_lines.filter((shape) => shape.role.includes("print") || shape.role === "question_region") : [];

  function position(coords: [number,number,number,number], current: Page) {
    const [x, y, right, bottom] = coords;
    return { left: `${100*x/current.image_width}%`, top: `${100*y/current.image_height}%`,
      width: `${100*(right-x)/current.image_width}%`, height: `${100*(bottom-y)/current.image_height}%` };
  }

  function point(event: PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const clamp = (value: number) => Math.max(0, Math.min(1, value));
    return { x: clamp((event.clientX-rect.left)/rect.width), y: clamp((event.clientY-rect.top)/rect.height) };
  }

  return <section className="ws-card ws-document" aria-label="Ảnh và vùng nhận diện">
    <div className="ws-card-head"><h3>Tài liệu</h3>
      {files.some((file) => file.role === "original") && <button type="button" onClick={() => setOriginal(!original)}>{original ? "Xem bài làm" : "Xem đề gốc"}</button>}
    </div>
    {page && !original && <div className="ws-toolbar">
      <label>Trang <select value={page.page_number} onChange={event => setPageIndex(pages.findIndex(item => item.page_number === Number(event.target.value)))}>
        {pages.map(item => <option key={item.page_number} value={item.page_number}>{item.page_number}</option>)}
      </select></label>
      <select aria-label="Lớp phủ OCR" value={layer} onChange={event=>setLayer(event.target.value)}>
        <option value="answers">Vùng trả lời</option><option value="printed">Chữ in</option><option value="none">Ảnh sạch</option>
      </select>
      <button type="button" aria-label="Thu nhỏ ảnh" disabled={zoom <= 1} onClick={() => setZoom(zoom-.25)}>−</button>
      <button type="button" aria-label="Phóng to ảnh" disabled={zoom >= 2.5} onClick={() => setZoom(zoom+.25)}>+</button>
      {onRead && <button type="button" aria-pressed={drawing} onClick={() => { setDrawing(!drawing); setArea(null); }}>Khoanh vùng chữ</button>}
      {drawing && onRead && <button type="button" disabled={!area || area.right-area.left < .006 || area.bottom-area.top < .005}
        onClick={() => { if (area) void onRead(page.page_number, area); }}>Đọc vùng đã chọn</button>}
    </div>}
    {!path ? <p className="ws-muted">Thêm bài làm để xem tài liệu.</p>
      : resource.error ? <p role="alert">Chưa tải được tài liệu.</p>
      : !resource.url ? <p role="status">Đang tải tài liệu…</p>
      : (!page || original) && native?.media_type === "application/pdf" ?
        <div><iframe className="ws-pdf" title="Xem PDF" src={resource.url} sandbox="" />
          <p><a href={resource.url} download={native.file_name}>Tải PDF</a></p></div>
      : <div className="ws-image-scroll"><div className={`ws-image ${drawing && !original ? "ws-drawing" : ""}`} style={{ width: `${page && !original ? zoom*100 : 100}%` }}
        tabIndex={drawing ? 0 : undefined} aria-label={drawing ? "Kéo để chọn vùng hoặc dùng phím mũi tên để dịch khung" : undefined}
        onKeyDown={event => {
          if (!drawing || !event.key.startsWith("Arrow")) return;
          event.preventDefault();
          const dx = event.key === "ArrowLeft" ? -.02 : event.key === "ArrowRight" ? .02 : 0;
          const dy = event.key === "ArrowUp" ? -.02 : event.key === "ArrowDown" ? .02 : 0;
          setArea(old => {
            const current = old ?? { left: .15, top: .25, right: .85, bottom: .45 };
            const width = current.right-current.left, height = current.bottom-current.top;
            const left = Math.max(0, Math.min(1-width, current.left+dx)), top = Math.max(0, Math.min(1-height, current.top+dy));
            return { left, top, right: left+width, bottom: top+height };
          });
        }}
        onPointerDown={event => {
          if (!drawing || !page || original || event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId); start.current = point(event); setArea(null);
        }} onPointerMove={event => {
          if (!start.current) return;
          const end = point(event), from = start.current;
          setArea({ left: Math.min(from.x,end.x), top: Math.min(from.y,end.y), right: Math.max(from.x,end.x), bottom: Math.max(from.y,end.y) });
        }} onPointerUp={() => { start.current = null; }} onPointerCancel={() => { start.current = null; }}>
        <img src={resource.url} alt={original ? "Đề gốc" : `Ảnh bài làm${page ? ` trang ${page.page_number}` : ""}`} />
        {!original && page && shapes.map((shape, index) => <span aria-hidden="true" key={index} className="ws-printed" style={position(shape.bbox_xyxy, page)} />)}
        {!original && !drawing && page && layer === "answers" && page.questions.flatMap((question, index) => question.bounding_boxes.map((shape, box) =>
          <button type="button" title={numberLabel(question, index)} aria-label={`Chọn ${numberLabel(question,index).toLowerCase()}`}
            aria-pressed={question.candidate_id === selected} key={`${question.candidate_id}-${box}`} className="ws-box"
            style={position(shape.bbox_xyxy, page)} onClick={() => onSelect(question)} />))}
        {!original && drawing && area && <span aria-hidden="true" className="ws-selection" style={{ left: `${100*area.left}%`, top: `${100*area.top}%`,
          width: `${100*(area.right-area.left)}%`, height: `${100*(area.bottom-area.top)}%` }} />}
      </div></div>}
  </section>;
}
