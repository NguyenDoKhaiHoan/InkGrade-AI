/**
 * Màu riêng của từng trang sau đăng nhập: banner đậm và thanh bên nhạt cùng tông.
 * Tên lớp Tailwind phải viết đầy đủ ở đây để Tailwind sinh được CSS.
 */
export type PageThemeName = "exams" | "classes" | "grading" | "results";

export type PageTheme = {
  /** Nền banner. */
  banner: string;
  /** Hai vòng tròn trang trí trong banner. */
  light: string;
  dark: string;
  /** Rãnh thanh tiến độ trên banner. */
  track: string;
  /** Chữ phụ trên banner. */
  soft: string;
  /** Chữ màu trang trên nền trắng (nút trắng trong banner, mục đang chọn). */
  text: string;
  /** Nền thanh bên. */
  pale: string;
  /** Chữ đậm cùng tông trên thanh bên. */
  deep: string;
  /** Bóng nhẹ của mục đang chọn trên thanh bên. */
  glow: string;
};

export const PAGE_THEMES: Record<PageThemeName, PageTheme> = {
  exams: {
    banner: "bg-exams",
    light: "bg-exams-light",
    dark: "bg-exams-dark",
    track: "bg-exams-track",
    soft: "text-exams-soft",
    text: "text-exams",
    pale: "bg-exams-pale",
    deep: "text-exams-deep",
    glow: "shadow-[0_10px_22px_-16px_rgba(61,79,181,0.8)]",
  },
  classes: {
    banner: "bg-classes",
    light: "bg-classes-light",
    dark: "bg-classes-dark",
    track: "bg-classes-track",
    soft: "text-classes-soft",
    text: "text-classes",
    pale: "bg-classes-pale",
    deep: "text-classes-deep",
    glow: "shadow-[0_10px_22px_-16px_rgba(23,112,90,0.8)]",
  },
  grading: {
    banner: "bg-grading",
    light: "bg-grading-light",
    dark: "bg-grading-dark",
    track: "bg-grading-track",
    soft: "text-grading-soft",
    text: "text-grading",
    pale: "bg-grading-pale",
    deep: "text-grading-deep",
    glow: "shadow-[0_10px_22px_-16px_rgba(194,87,26,0.8)]",
  },
  results: {
    banner: "bg-results",
    light: "bg-results-light",
    dark: "bg-results-dark",
    track: "bg-results-track",
    soft: "text-results-soft",
    text: "text-results",
    pale: "bg-results-pale",
    deep: "text-results-deep",
    glow: "shadow-[0_10px_22px_-16px_rgba(179,20,43,0.8)]",
  },
};

/** Trang đang mở thuộc mục nào trên thanh bên. */
export function themeForPath(pathname: string): PageThemeName {
  if (pathname.startsWith("/classes")) return "classes";
  if (pathname.startsWith("/grading")) return "grading";
  if (pathname.startsWith("/results")) return "results";
  return "exams";
}

/** Khung nội dung chung của các trang sau đăng nhập, nằm bên phải thanh bên. */
export const PAGE_CONTAINER = "mx-auto box-border flex w-full max-w-[1140px] flex-col gap-6 px-5 py-7 sm:px-10";
