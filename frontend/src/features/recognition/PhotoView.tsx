import { useEffect, useRef, useState } from "react";
import { Bone, SkeletonRegion } from "../../components/Skeleton";
import type { BBox, Exam, Submission } from "../../types";
import { usePageImagesContext, type PageImage } from "./pageImages";

type BoxTone = "normal" | "doubt" | "flagged";

type Overlay = {
  key: string;
  pageNumber: number;
  bbox: BBox;
  label: string;
  /** Chỉ khung đầu tiên của một câu có nhãn và nhận focus bàn phím. */
  primary: boolean;
  tone: BoxTone;
  onPick?: () => void;
};

type Props = {
  exam: Exam;
  submission: Submission;
  showBoxes: boolean;
  zoom: number;
  rotation: number;
  /** Bấm vào khung của một câu. Không truyền thì khung chỉ để xem. */
  onPickQuestion?: (questionId: string) => void;
  onPickName?: () => void;
};

const BOX_TONE: Record<BoxTone, string> = {
  normal: "border-2 border-box bg-box/5 hover:bg-box/15",
  doubt: "border-[3px] border-dotted border-doubt bg-doubt/10 hover:bg-doubt/20",
  flagged: "border-[3px] border-dashed border-pen bg-pen/5 hover:bg-pen/15",
};

const LABEL_TONE: Record<BoxTone, string> = {
  normal: "bg-box",
  doubt: "bg-doubt",
  flagged: "bg-pen",
};

function useElementWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    setWidth(element.clientWidth);
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

function buildOverlays(exam: Exam, submission: Submission, onPickQuestion?: Props["onPickQuestion"], onPickName?: () => void) {
  const overlays: Overlay[] = [];
  const match = submission.studentMatch;
  match?.regions.forEach((region, i) =>
    overlays.push({
      key: `name-${i}`,
      ...region,
      label: "Tên",
      primary: i === 0,
      tone: match.needsReview || !submission.studentId ? "doubt" : "normal",
      onPick: onPickName,
    }),
  );
  for (const question of exam.questions) {
    const review = submission.questions.find((r) => r.questionId === question.id);
    if (!review) continue;
    const tone: BoxTone = review.securityWarnings.length
      ? "flagged"
      : review.matchNeedsReview || review.uncertainWords.length
        ? "doubt"
        : "normal";
    review.regions.forEach((region, i) =>
      overlays.push({
        key: `${question.id}-${i}`,
        ...region,
        label: `Câu ${question.number}`,
        primary: i === 0,
        tone,
        onPick: onPickQuestion && (() => onPickQuestion(question.id)),
      }),
    );
  }
  return overlays;
}

function OverlayBox({ overlay, image }: { overlay: Overlay; image: { width: number; height: number } }) {
  const { bbox } = overlay;
  const style = {
    left: `${(bbox.x / image.width) * 100}%`,
    top: `${(bbox.y / image.height) * 100}%`,
    width: `${(bbox.width / image.width) * 100}%`,
    height: `${(bbox.height / image.height) * 100}%`,
  };
  const label = overlay.primary && (
    <span
      aria-hidden="true"
      className={`absolute -top-0.5 left-0 -translate-y-full rounded-t px-1.5 text-xs leading-5 font-bold text-white ${LABEL_TONE[overlay.tone]}`}
    >
      {overlay.label}
    </span>
  );
  const className = `absolute box-border rounded-sm ${BOX_TONE[overlay.tone]}`;

  if (!overlay.onPick) {
    return (
      <div className={className} style={style}>
        {label}
      </div>
    );
  }
  return (
    <button
      type="button"
      className={className}
      style={style}
      onClick={overlay.onPick}
      tabIndex={overlay.primary ? undefined : -1}
      aria-hidden={overlay.primary ? undefined : true}
      aria-label={overlay.primary ? `${overlay.label}: mở để kiểm tra` : undefined}
    >
      {label}
    </button>
  );
}

function PageStatus({ image, retry }: { image: PageImage | undefined; retry: () => void }) {
  if (!image || image.status === "none") {
    return <p className="m-0 text-muted">Backend chưa gửi ảnh gốc của trang này.</p>;
  }
  if (image.status === "loading") {
    return (
      <SkeletonRegion label="Đang tải ảnh gốc…" className="w-full max-w-[720px]">
        <Bone className="aspect-[1/1.414] w-full rounded-none" />
      </SkeletonRegion>
    );
  }
  return (
    <p role="alert" className="m-0 font-bold text-pen">
      Không tải được ảnh gốc.{" "}
      <button type="button" onClick={retry} className="underline underline-offset-4">
        Thử lại
      </button>
    </p>
  );
}

/** Ảnh gốc học viên nộp, kèm khung các vùng chữ AI nhận diện. Bấm vào khung để sửa câu đó. */
export function PhotoView({ exam, submission, showBoxes, zoom, rotation, onPickQuestion, onPickName }: Props) {
  const { pages, retry } = usePageImagesContext();
  const [containerRef, containerWidth] = useElementWidth<HTMLDivElement>();
  const overlays = showBoxes ? buildOverlays(exam, submission, onPickQuestion, onPickName) : [];
  const sideways = rotation % 180 !== 0;
  const multiPage = submission.pages.length > 1;

  return (
    <div ref={containerRef} className="flex w-full flex-col gap-4">
      {submission.pages.map((page) => {
        const image = pages[page.page_number];
        const caption = multiPage ? `Trang ${page.page_number}` : null;
        if (image?.status !== "ready" || !containerWidth) {
          return (
            <div key={page.page_number} className="flex flex-col gap-1">
              {caption && <strong>{caption}</strong>}
              <PageStatus image={image} retry={retry} />
            </div>
          );
        }
        const visualWidth = containerWidth * zoom;
        const ratio = image.height / image.width;
        const imageWidth = sideways ? visualWidth / ratio : visualWidth;
        const imageHeight = imageWidth * ratio;
        return (
          <figure key={page.page_number} className="m-0 flex flex-col gap-1">
            {caption && <figcaption className="font-bold">{caption}</figcaption>}
            <div className="relative" style={{ width: visualWidth, height: sideways ? imageWidth : imageHeight }}>
              <div
                className="absolute top-1/2 left-1/2 transition-transform duration-300"
                style={{
                  width: imageWidth,
                  height: imageHeight,
                  transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
                }}
              >
                <img
                  src={image.src}
                  alt={`Ảnh gốc${caption ? ` ${caption.toLowerCase()}` : ""} bài làm`}
                  draggable={false}
                  className="block size-full max-w-none select-none"
                />
                {overlays
                  .filter((o) => o.pageNumber === page.page_number)
                  .map((overlay) => (
                    <OverlayBox key={overlay.key} overlay={overlay} image={image} />
                  ))}
              </div>
            </div>
          </figure>
        );
      })}
    </div>
  );
}
