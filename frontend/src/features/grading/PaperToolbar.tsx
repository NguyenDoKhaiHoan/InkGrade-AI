export type PaperView = "paper" | "photo";

type Props = {
  view: PaperView;
  onViewChange: (view: PaperView) => void;
  /** Bài có ảnh gốc để xem. */
  hasPhoto: boolean;
  showBoxes: boolean;
  onToggleBoxes: () => void;
  canZoomOut: boolean;
  canZoomIn: boolean;
  onZoomOut: () => void;
  onZoomIn: () => void;
  onRotate: () => void;
};

const toolButton =
  "h-11 rounded-[14px] border-[1.5px] border-line bg-white text-lg font-extrabold hover:bg-tint-2 disabled:cursor-not-allowed disabled:opacity-45";

function toggleClass(active: boolean) {
  return `min-h-10 rounded-full px-[18px] disabled:cursor-not-allowed disabled:opacity-45 ${
    active ? "bg-white font-extrabold text-grading shadow-[0_4px_10px_-6px_rgba(43,21,25,0.5)]" : "font-bold text-ink hover:bg-white/60"
  }`;
}

/** Chuyển giữa tờ chấm và ảnh gốc, chú giải ký hiệu và công cụ xem. */
export function PaperToolbar(props: Props) {
  const { view, onViewChange, hasPhoto, showBoxes, onToggleBoxes, canZoomOut, canZoomIn, onZoomOut, onZoomIn, onRotate } = props;
  const photo = view === "photo";

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2.5">
        <div role="group" aria-label="Cách xem bài" className="flex gap-1 rounded-full bg-chip p-1">
          <button type="button" aria-pressed={!photo} onClick={() => onViewChange("paper")} className={toggleClass(!photo)}>
            Tờ chấm
          </button>
          <button
            type="button"
            aria-pressed={photo}
            disabled={!hasPhoto}
            title={hasPhoto ? undefined : "Backend chưa gửi ảnh gốc của bài này"}
            onClick={() => onViewChange("photo")}
            className={toggleClass(photo)}
          >
            Ảnh gốc
          </button>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            aria-pressed={showBoxes}
            onClick={onToggleBoxes}
            className={`min-h-11 rounded-full px-4 font-bold ${showBoxes ? "bg-ink text-white" : "border-[1.5px] border-line bg-white hover:bg-tint-2"}`}
          >
            Hiện khung nhận diện
          </button>
          <button type="button" aria-label="Thu nhỏ" className={`${toolButton} w-11`} disabled={!canZoomOut} onClick={onZoomOut}>
            −
          </button>
          <button type="button" aria-label="Phóng to" className={`${toolButton} w-11`} disabled={!canZoomIn} onClick={onZoomIn}>
            +
          </button>
          {photo && (
            <button type="button" className={`${toolButton} px-3.5 font-bold`} onClick={onRotate}>
              Xoay ảnh
            </button>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-muted">
        {photo ? (
          <>
            <span>
              <i aria-hidden="true" className="mr-1.5 inline-block h-3 w-[22px] border-2 border-box align-[-2px]" />
              Vùng chữ AI đọc được
            </span>
            <span>
              <i aria-hidden="true" className="mr-1.5 inline-block h-3 w-[22px] border-[3px] border-dotted border-doubt align-[-2px]" />
              AI chưa chắc chữ hoặc chưa chắc thuộc câu nào
            </span>
            <span>
              <i aria-hidden="true" className="mr-1.5 inline-block h-3 w-[22px] border-[3px] border-dashed border-pen align-[-2px]" />
              Cần bạn tự chấm
            </span>
          </>
        ) : (
          <>
            <span>
              <i aria-hidden="true" className="mr-1.5 inline-block h-3 w-[22px] border-[1.5px] border-box align-[-2px]" />
              Chữ viết tay AI đọc được
            </span>
            <span>
              <i aria-hidden="true" className="mr-1.5 inline-block w-[22px] border-b-[3px] border-dotted border-doubt align-[3px]" />
              AI đọc chưa chắc
            </span>
            <span>
              <i aria-hidden="true" className="mr-1.5 inline-block w-[22px] border-b-[3px] border-pen align-[3px]" />
              Nét chấm của AI
            </span>
          </>
        )}
      </div>
    </div>
  );
}
