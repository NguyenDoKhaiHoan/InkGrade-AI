import type { ReactNode } from "react";
import { PAGE_THEMES, type PageThemeName } from "../layouts/pageTheme";
import { RobotChibi, RobotFace, TeacherChibi } from "./Chibi";

/** Màu áo cô giáo và giọt mực của Inky trên banner: hồng nhạt để nổi trên mọi nền đậm. */
const ACCENT = "#f7c9cf";

type Props = {
  theme: PageThemeName;
  title: string;
  /** Câu mô tả dưới tiêu đề. */
  description?: ReactNode;
  /** Nút chính, đặt dưới mô tả. Dùng `bannerButtonClass` cho nút trắng. */
  action?: ReactNode;
  /** Lời Inky nói trong bóng thoại. Bỏ trống thì không vẽ bóng thoại. */
  bubble?: ReactNode;
};

/** Nút trắng trên banner, chữ màu của trang. */
export function bannerButtonClass(theme: PageThemeName, extra = ""): string {
  return `inline-flex min-h-[52px] items-center justify-center rounded-full bg-white px-[26px] text-[17px] font-extrabold no-underline hover:bg-white/90 disabled:cursor-not-allowed disabled:opacity-70 ${PAGE_THEMES[theme].text} ${extra}`;
}

/** Banner lớn đầu trang: tiêu đề, mô tả, nút chính, cô giáo và Inky. */
export function PageBanner({ theme, title, description, action, bubble }: Props) {
  const t = PAGE_THEMES[theme];
  return (
    <section
      aria-labelledby="page-title"
      className={`relative flex min-h-[230px] flex-wrap items-center gap-6 overflow-hidden rounded-[32px] px-7 py-8 text-white sm:px-10 ${t.banner}`}
    >
      <div aria-hidden="true" className={`absolute -top-20 -right-16 size-[340px] rounded-full ${t.light}`} />
      <div aria-hidden="true" className={`absolute right-[200px] -bottom-[120px] size-[220px] rounded-full ${t.dark}`} />
      <div className="relative flex min-w-0 flex-[999_1_420px] flex-col gap-3">
        <h1 id="page-title" className="m-0 font-display text-[40px] leading-[1.02] font-extrabold sm:text-[50px]">
          {title}
        </h1>
        {description && <p className={`m-0 max-w-[540px] text-[17px] ${t.soft}`}>{description}</p>}
        {action && <div className="mt-1.5 flex flex-wrap gap-3">{action}</div>}
      </div>
      <div aria-hidden="true" className="relative hidden h-[200px] min-w-[320px] flex-[1_1_320px] md:block">
        <TeacherChibi accent={ACCENT} className="absolute -bottom-[34px] left-2.5 block w-[150px]" />
        <RobotChibi accent={ACCENT} className="absolute -bottom-[26px] left-[166px] block w-32" />
        {bubble && (
          <div className="absolute top-0 left-[150px] max-w-[180px] rounded-2xl bg-white px-3.5 py-2 font-pen text-[15px] font-medium text-ink">
            {bubble}
          </div>
        )}
      </div>
    </section>
  );
}

/** Banner gọn cho màn chấm bài: chừa chỗ cho tờ bài làm. */
export function CompactBanner({
  theme,
  title,
  subtitle,
  progress,
  action,
  bubble,
}: {
  theme: PageThemeName;
  title: string;
  subtitle?: ReactNode;
  /** Thanh tiến độ, ví dụ số bài đã xác nhận trên sĩ số. */
  progress?: { label: string; value: number; max: number };
  action?: ReactNode;
  bubble?: ReactNode;
}) {
  const t = PAGE_THEMES[theme];
  const percent = progress && progress.max ? Math.min(100, (progress.value / progress.max) * 100) : 0;
  return (
    <section
      aria-label={title}
      className={`relative flex flex-wrap items-center gap-x-7 gap-y-4 overflow-hidden rounded-[28px] px-7 py-5 text-white ${t.banner}`}
    >
      <div aria-hidden="true" className={`absolute -top-[90px] -right-10 size-[260px] rounded-full ${t.light}`} />
      <div className="relative min-w-0 flex-[1_1_260px]">
        <p className="m-0 font-display text-[34px] leading-[1.05] font-extrabold">{title}</p>
        {subtitle && <p className={`m-0 text-[17px] font-bold ${t.soft}`}>{subtitle}</p>}
      </div>
      {progress && (
        <div className="relative max-w-[300px] flex-[1_1_220px]">
          <div className="flex justify-between gap-2 text-[15px] font-extrabold">
            <span>{progress.label}</span>
            <span>
              {progress.value}/{progress.max}
            </span>
          </div>
          <div
            role="progressbar"
            aria-label={progress.label}
            aria-valuemin={0}
            aria-valuemax={progress.max}
            aria-valuenow={progress.value}
            className={`mt-1.5 h-3 rounded-full ${t.track}`}
          >
            <div className="h-full rounded-full bg-white transition-[width]" style={{ width: `${percent}%` }} />
          </div>
        </div>
      )}
      {action && <div className="relative">{action}</div>}
      {bubble && (
        <div className="relative hidden items-center gap-2.5 md:flex">
          <div className="max-w-[200px] rounded-[14px] bg-white px-3 py-1.5 font-pen text-sm font-medium text-ink">{bubble}</div>
          <RobotFace className="block w-16 flex-none" />
        </div>
      )}
    </section>
  );
}
