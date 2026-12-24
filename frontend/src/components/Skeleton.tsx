/**
 * Khung xương (skeleton) hiện trong lúc tải dữ liệu, có cùng lề và bố cục với trang thật để trang
 * không nhảy khi dữ liệu về. Chỉ dùng cho lúc chờ tải. Việc đang chạy, như AI nhận diện hay đang
 * tải ảnh lên, vẫn dùng Spinner kèm câu mô tả.
 *
 * Trình đọc màn hình chỉ nghe nhãn "Đang tải…": các khối xương được ẩn bằng aria-hidden.
 */
import type { ReactNode } from "react";
import { PAGE_CONTAINER } from "../layouts/pageTheme";

/** Nền của chỗ đặt khối xương: trên giấy trắng, trên nền trang, hoặc trên khung tối. */
export type BoneTone = "paper" | "page" | "dark";

const TONES: Record<BoneTone, string> = {
  paper: "bg-line",
  page: "bg-line/70",
  dark: "bg-white/20",
};

/** Một khối xương. Truyền kích thước bằng className, ví dụ "h-4 w-40". */
export function Bone({ className = "", tone = "paper" }: { className?: string; tone?: BoneTone }) {
  return <span aria-hidden="true" className={`block rounded-md motion-safe:animate-pulse ${TONES[tone]} ${className}`} />;
}

/** Bọc các khối xương: báo "đang tải" cho trình đọc màn hình và ẩn phần hình. */
export function SkeletonRegion({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div role="status" aria-busy="true" className={className}>
      <span className="sr-only">{label}</span>
      {children}
    </div>
  );
}

/** Chỗ của banner màu đầu trang. */
function BannerBones({ compact = false }: { compact?: boolean }) {
  return <Bone tone="page" className={compact ? "h-[110px] w-full rounded-[28px]" : "h-[230px] w-full rounded-[32px]"} />;
}

function PageHeaderBones() {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex min-w-0 flex-[1_1_400px] flex-col gap-2">
        <Bone tone="page" className="h-8 w-40" />
        <Bone tone="page" className="h-4 w-full max-w-[460px]" />
      </div>
    </div>
  );
}

function CardBones() {
  return (
    <div className="flex flex-col gap-3 rounded-3xl border-[1.5px] border-card-edge bg-white p-5">
      <div className="flex items-center gap-3.5">
        <Bone className="size-16 flex-none rounded-full" />
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <Bone className="h-5 w-40 max-w-full" />
          <Bone className="h-4 w-24" />
        </div>
      </div>
      <Bone className="h-4 w-full" />
      <Bone className="h-3.5 w-4/5" />
      <div className="flex gap-2">
        <Bone className="h-11 w-24 rounded-[14px]" />
        <Bone className="h-11 flex-1 rounded-[14px]" />
      </div>
    </div>
  );
}

/** Trang Lớp học và Bộ đề: tiêu đề, rồi các nhóm thẻ. */
export function CardsPageSkeleton({ label }: { label: string }) {
  return (
    <main id="noi-dung" className={PAGE_CONTAINER}>
      <SkeletonRegion label={label} className="flex flex-col gap-6">
        <BannerBones />
        {[3, 2].map((cards, group) => (
          <div key={group} className="flex flex-col gap-3.5">
            <Bone tone="page" className="h-6 w-72 max-w-full" />
            <div className="grid grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-[18px]">
              {Array.from({ length: cards }, (_, i) => (
                <CardBones key={i} />
              ))}
            </div>
          </div>
        ))}
      </SkeletonRegion>
    </main>
  );
}

/** Trang soạn bộ đề: tiêu đề, rồi các thẻ câu hỏi có ô nhập. */
export function EditorPageSkeleton({ label }: { label: string }) {
  return (
    <main id="noi-dung" className="mx-auto box-border w-full max-w-[1080px] px-6 py-8">
      <SkeletonRegion label={label} className="flex flex-col gap-6">
        <PageHeaderBones />
        {Array.from({ length: 3 }, (_, i) => (
          <div key={i} className="flex flex-col gap-3 rounded-3xl border-[1.5px] border-card-edge bg-white p-5">
            <Bone className="h-5 w-24" />
            <Bone className="h-11 w-full rounded-[10px]" />
            <div className="flex flex-wrap gap-3">
              <Bone className="h-11 flex-[1_1_240px] rounded-[10px]" />
              <Bone className="h-11 w-28 rounded-[10px]" />
            </div>
          </div>
        ))}
      </SkeletonRegion>
    </main>
  );
}

/** Tờ bài làm: tên học viên, rồi các dòng câu hỏi có ô điểm bên trái. */
export function PaperSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="box-border flex w-full max-w-[1080px] flex-col gap-5 rounded-xl bg-white px-5 pt-[30px] pb-[34px] shadow-[0_26px_50px_-30px_rgba(92,10,22,0.55)] sm:px-10">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b-2 border-line pb-[18px]">
        <div className="flex flex-col gap-2">
          <Bone className="h-7 w-56" />
          <Bone className="h-4 w-40" />
        </div>
        <Bone className="h-14 w-28 rounded-xl" />
      </div>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex gap-4">
          <Bone className="h-8 w-[70px] flex-none" />
          <div className="flex min-w-0 flex-1 flex-col gap-2">
            <Bone className="h-4 w-full max-w-[620px]" />
            <Bone className={`h-4 ${i % 2 ? "w-1/2" : "w-3/4"}`} />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Màn chấm: danh sách bài bên trái, tờ bài làm bên phải. */
export function GradingPageSkeleton({ label }: { label: string }) {
  return (
    <div className="mx-auto box-border flex w-full max-w-[1240px] flex-col gap-5 px-5 py-7 sm:px-8">
      <BannerBones compact />
      <div className="flex flex-wrap items-start gap-[22px]">
        <div
          aria-hidden="true"
          className="box-border flex max-w-full flex-[1_1_260px] flex-col gap-3 rounded-3xl border-[1.5px] border-card-edge bg-white px-4 py-5 lg:max-w-[320px]"
        >
          <Bone className="h-6 w-24" />
          <Bone className="h-16 w-full rounded-[18px]" />
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="flex flex-col gap-1.5 rounded-2xl bg-canvas px-3 py-2.5">
              <Bone className="h-4 w-36" />
              <Bone className="h-3.5 w-24" />
            </div>
          ))}
        </div>
        <main id="noi-dung" className="box-border flex min-w-0 flex-[999_1_520px] flex-col">
          <SkeletonRegion label={label} className="flex flex-col gap-3.5">
            <div className="flex flex-wrap gap-2">
              <Bone tone="page" className="h-11 w-48 rounded-full" />
              <Bone tone="page" className="h-11 w-28 rounded-[14px]" />
            </div>
            <PaperSkeleton />
          </SkeletonRegion>
        </main>
      </div>
    </div>
  );
}

/** Các ô số liệu và bảng điểm của trang Kết quả (theo bộ đề hoặc cả lớp). */
export function ResultsSkeleton({ label, columns = 6, rows = 8 }: { label: string; columns?: number; rows?: number }) {
  return (
    <SkeletonRegion label={label} className="flex flex-col gap-6">
      <div className="flex flex-wrap gap-3">
        {Array.from({ length: 4 }, (_, i) => (
          <div key={i} className="flex min-w-[160px] flex-1 flex-col gap-2 rounded-[22px] bg-white px-5 py-[18px]">
            <Bone className="h-3.5 w-28" />
            <Bone className="h-7 w-16" />
          </div>
        ))}
      </div>
      <div className="overflow-hidden rounded-3xl border-[1.5px] border-card-edge bg-white">
        <div className="flex gap-4 border-b border-line px-4 py-3">
          <Bone className="h-4 w-32 flex-none" />
          {Array.from({ length: columns }, (_, i) => (
            <Bone key={i} className="h-4 flex-1" />
          ))}
        </div>
        {Array.from({ length: rows }, (_, r) => (
          <div key={r} className="flex gap-4 border-b border-line px-4 py-3 last:border-b-0">
            <span className="w-32 flex-none">
              <Bone className={`h-4 ${r % 3 === 0 ? "w-full" : r % 3 === 1 ? "w-3/4" : "w-5/6"}`} />
            </span>
            {Array.from({ length: columns }, (_, c) => (
              <Bone key={c} className="h-4 flex-1" />
            ))}
          </div>
        ))}
      </div>
    </SkeletonRegion>
  );
}

/** Trang Kết quả lúc danh mục lớp và đề chưa tải xong. */
export function ResultsPageSkeleton({ label }: { label: string }) {
  return (
    <main id="noi-dung" className={PAGE_CONTAINER}>
      <div aria-hidden="true" className="flex flex-col gap-6">
        <BannerBones />
        <Bone tone="page" className="h-11 w-72 rounded-full" />
      </div>
      <ResultsSkeleton label={label} />
    </main>
  );
}

/** Chọn khung xương theo trang đang mở, dùng khi danh mục lớp và đề đang tải lần đầu. */
export function RouteSkeleton({ pathname }: { pathname: string }) {
  const label = "Đang tải lớp và bộ đề…";
  if (pathname.startsWith("/grading")) return <GradingPageSkeleton label={label} />;
  if (pathname.startsWith("/results")) return <ResultsPageSkeleton label={label} />;
  if (pathname === "/exams/new" || /^\/exams\/[^/]+\/edit/.test(pathname)) return <EditorPageSkeleton label={label} />;
  return <CardsPageSkeleton label={label} />;
}
