import { Bone, SkeletonRegion } from "../../components/Skeleton";
import type { BBox, ImageRegion } from "../../types";
import { usePageImagesContext } from "./pageImages";

type Props = {
  regions: ImageRegion[];
  /** Nhãn đọc màn hình của ảnh cắt, ví dụ "Ảnh gốc câu trả lời câu 3". */
  label: string;
  caption?: string;
  /** Chiều cao tối đa của ảnh cắt, tính bằng pixel màn hình. */
  maxHeight?: number;
  tone?: "light" | "dark";
};

/** Khung bao các vùng, nới thêm lề để thấy cả nét chữ tràn ra ngoài khung nhận diện. */
function cropBox(boxes: BBox[], width: number, height: number): BBox {
  const left = Math.min(...boxes.map((b) => b.x));
  const top = Math.min(...boxes.map((b) => b.y));
  const right = Math.max(...boxes.map((b) => b.x + b.width));
  const bottom = Math.max(...boxes.map((b) => b.y + b.height));
  const padX = Math.max(12, Math.min(40, (bottom - top) * 0.4));
  const padY = Math.max(4, Math.min(16, (bottom - top) * 0.12));
  const x = Math.max(0, left - padX);
  const y = Math.max(0, top - padY);
  return { x, y, width: Math.min(width, right + padX) - x, height: Math.min(height, bottom + padY) - y };
}

/** Ảnh gốc cắt đúng vùng chữ viết tay, để giáo viên so với chữ AI đọc được. */
export function RegionCrop({ regions, label, caption = "Ảnh gốc", maxHeight = 120, tone = "light" }: Props) {
  const { pages, retry } = usePageImagesContext();
  const pageNumber = regions[0]?.pageNumber;
  const image = pageNumber === undefined ? undefined : pages[pageNumber];
  const anyImage = Object.values(pages).some((p) => p.status !== "none");
  const muted = tone === "dark" ? "text-on-ink" : "text-muted-rose";

  if (pageNumber === undefined) {
    return anyImage ? (
      <span className={`text-sm ${muted}`}>Không có vùng ảnh cho phần này. Mở chế độ Ảnh gốc để xem cả tờ bài.</span>
    ) : null;
  }
  if (!image || image.status === "none") return null;

  const heading = <span className="text-sm font-bold">{caption}</span>;
  if (image.status === "loading") {
    return (
      <div className="flex flex-col gap-1">
        {heading}
        <SkeletonRegion label="Đang tải ảnh gốc…">
          <Bone tone={tone === "dark" ? "dark" : "paper"} className="h-16 w-full max-w-[360px]" />
        </SkeletonRegion>
      </div>
    );
  }
  if (image.status === "error") {
    return (
      <div className="flex flex-col items-start gap-1">
        {heading}
        <span className={`text-sm ${muted}`}>
          Không tải được ảnh gốc.{" "}
          <button type="button" onClick={retry} className="font-bold underline underline-offset-4">
            Thử lại
          </button>
        </span>
      </div>
    );
  }

  const boxes = regions.filter((r) => r.pageNumber === pageNumber).map((r) => r.bbox);
  const crop = cropBox(boxes, image.width, image.height);
  if (crop.width <= 0 || crop.height <= 0) return null;
  const displayWidth = Math.min(crop.width, (crop.width * maxHeight) / crop.height);

  return (
    <figure className="m-0 flex flex-col gap-1">
      <figcaption className="text-sm font-bold">{caption}</figcaption>
      <div
        role="img"
        aria-label={label}
        className="relative overflow-hidden rounded-lg border border-edge bg-white"
        style={{ aspectRatio: `${crop.width} / ${crop.height}`, width: `min(100%, ${Math.round(displayWidth)}px)` }}
      >
        <img
          src={image.src}
          alt=""
          draggable={false}
          className="absolute max-w-none select-none"
          style={{
            width: `${(image.width / crop.width) * 100}%`,
            left: `${(-crop.x / crop.width) * 100}%`,
            top: `${(-crop.y / crop.height) * 100}%`,
          }}
        />
      </div>
    </figure>
  );
}
