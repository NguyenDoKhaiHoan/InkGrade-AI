import { useCallback, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { RouteSkeleton } from "../components/Skeleton";
import { ErrorState } from "../components/StatusViews";
import { USE_MOCK } from "../config";
import { UploadDialog } from "../features/submissions/UploadDialog";
import { useCurrentExam } from "../hooks/useCurrentExam";
import { useCatalog } from "../stores/catalog";
import { useSession } from "../stores/session";
import { SubmissionsProvider, useSubmissions } from "../stores/submissions";
import { InkyCard } from "./InkyCard";
import { PAGE_THEMES, themeForPath, type PageTheme } from "./pageTheme";

export type LayoutContext = {
  openUpload: () => void;
};

const iconProps = {
  viewBox: "0 0 24 24",
  width: 22,
  height: 22,
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
  focusable: false,
} as const;

const NAV = [
  ...(!USE_MOCK ? [{ to: "/workspace", label: "Trợ lý", icon: (
    <svg {...iconProps}><path d="M4 4h16v12H9l-5 4zM8 8h8m-8 4h5" /></svg>
  ) }] : []),
  {
    to: "/classes",
    label: "Lớp học",
    icon: (
      <svg {...iconProps}>
        <circle cx="9" cy="8" r="3.5" />
        <path d="M2.5 20c.8-3.6 3.3-5.5 6.5-5.5s5.7 1.9 6.5 5.5" />
        <path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.8.7 3 2.4 3.5 5.2" />
      </svg>
    ),
  },
  {
    to: "/exams",
    label: "Bộ đề",
    icon: (
      <svg {...iconProps}>
        <rect x="5" y="3" width="14" height="18" rx="2" />
        <path d="M9 8h6M9 12h6M9 16h3" />
      </svg>
    ),
  },
  {
    to: "/grading",
    label: "Chấm bài",
    icon: (
      <svg {...iconProps}>
        <path d="M4 20l4-1 11-11-3-3L5 16z" />
        <path d="M14 7l3 3" />
      </svg>
    ),
  },
  {
    to: "/recognition",
    label: "Nhận diện",
    icon: (
      <svg {...iconProps}>
        <path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4M8 9h8m-8 3h8m-8 3h5" />
      </svg>
    ),
  },
  {
    to: "/results",
    label: "Kết quả",
    icon: (
      <svg {...iconProps}>
        <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
      </svg>
    ),
  },
];

function navClass(theme: PageTheme) {
  return ({ isActive }: { isActive: boolean }) =>
    `flex min-h-14 flex-col items-center justify-center gap-0.5 rounded-2xl px-0.5 text-[13px] whitespace-nowrap no-underline max-[359px]:text-[11px] lg:min-h-12 lg:flex-row lg:justify-start lg:gap-3 lg:px-3.5 lg:text-base ${
      isActive ? `bg-white font-extrabold ${theme.text} ${theme.glow}` : "font-bold text-ink hover:bg-white/60"
    }`;
}

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <svg viewBox="0 0 32 32" className="size-9" aria-hidden="true" focusable="false">
        <rect width="32" height="32" rx="9" fill="#2b1519" />
        <path d="M8 17 L14 23 L25 10" fill="none" stroke="#f7c9cf" strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <strong className="text-xl font-extrabold">InkGrade AI</strong>
    </div>
  );
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/);
  return (parts.length > 1 ? parts[parts.length - 2][0] + parts[parts.length - 1][0] : parts[0]?.slice(0, 2) || "GV").toUpperCase();
}

/**
 * Thanh bên: điều hướng, Inky, bộ đề đang chấm và tài khoản. Màu nhạt cùng tông với banner của trang.
 * Trên điện thoại thu thành đầu trang gọn: logo, một hàng tab, còn bộ đề đang chấm và tài khoản
 * nằm trong khung mở bằng nút ảnh đại diện.
 */
function Sidebar({ theme, onUpload }: { theme: PageTheme; onUpload: () => void }) {
  const { teacher, logout } = useSession();
  const { exam, classroom } = useCurrentExam();
  const submissions = useSubmissions();
  const location = useLocation();
  // Khung tài khoản trên điện thoại chỉ mở ở trang đã bấm mở, đổi trang là tự đóng.
  const [menuOpenAt, setMenuOpenAt] = useState<string | null>(null);
  const menuOpen = menuOpenAt === location.pathname;
  const menuButton = useRef<HTMLButtonElement>(null);
  // Đếm lại khi đổi trang hoặc khi trạng thái bài làm thay đổi, không phải mỗi lần hỏi lại danh sách.
  const refreshKey = `${location.pathname}|${submissions.examId}|${submissions.list.map((s) => s.status).join(",")}`;
  const avatar = initials(teacher?.name ?? "");

  function closeMenu() {
    setMenuOpenAt(null);
    menuButton.current?.focus();
  }

  return (
    <aside
      aria-label="Thanh bên"
      className={`box-border flex w-full flex-col gap-2.5 px-3 pt-3 pb-2.5 lg:sticky lg:top-0 lg:h-screen lg:w-[272px] lg:flex-none lg:gap-6 lg:overflow-y-auto lg:px-[18px] lg:py-[26px] ${theme.pale}`}
    >
      <div className="flex items-center justify-between gap-3">
        <Logo />
        <button
          ref={menuButton}
          type="button"
          aria-expanded={menuOpen}
          aria-controls="tai-khoan"
          aria-label="Tài khoản và bộ đề đang chấm"
          onClick={() => setMenuOpenAt(menuOpen ? null : location.pathname)}
          className={`flex min-h-11 items-center gap-1.5 rounded-full py-1 pr-2.5 pl-1 lg:hidden ${menuOpen ? "bg-white" : "bg-white/60 hover:bg-white"}`}
        >
          <span
            aria-hidden="true"
            className="flex size-9 items-center justify-center rounded-full bg-ink text-[13px] font-extrabold text-blush"
          >
            {avatar}
          </span>
          <svg viewBox="0 0 24 24" width={18} height={18} aria-hidden="true" focusable="false" className={menuOpen ? "rotate-180" : ""}>
            <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
      <nav aria-label="Chính" className={`grid ${USE_MOCK ? "grid-cols-5" : "grid-cols-6"} gap-1 lg:flex lg:flex-col`}>
        {NAV.map((item) => (
          <NavLink key={item.to} to={item.to} className={navClass(theme)}>
            {item.icon}
            {item.label}
          </NavLink>
        ))}
      </nav>
      <div className="hidden flex-1 lg:block" />
      <InkyCard refreshKey={refreshKey} />
      <div
        id="tai-khoan"
        onKeyDown={(e) => {
          if (e.key === "Escape" && menuOpen) closeMenu();
        }}
        className={`${menuOpen ? "flex" : "hidden"} flex-col gap-3 rounded-[20px] bg-white/70 p-2.5 lg:flex lg:rounded-none lg:bg-transparent lg:p-0`}
      >
        <div className="flex min-w-0 flex-col gap-2 rounded-[18px] bg-white/60 px-3.5 py-3">
          <div className="flex flex-col">
            <span className={`text-[13px] font-bold ${theme.deep}`}>Bộ đề đang chấm</span>
            <span className="font-extrabold">{exam && classroom ? `${exam.title}, lớp ${classroom.code}` : "Chưa chọn bộ đề"}</span>
          </div>
          {exam && (
            <button
              type="button"
              onClick={() => {
                setMenuOpenAt(null);
                onUpload();
              }}
              className="min-h-11 rounded-[14px] bg-white px-3 text-[15px] font-extrabold text-ink hover:bg-tint-2"
            >
              Tải ảnh bài làm
            </button>
          )}
        </div>
        {teacher && (
          <div className="flex items-center gap-2.5 px-1.5">
            <span
              aria-hidden="true"
              className="flex size-10 flex-none items-center justify-center rounded-full bg-ink text-sm font-extrabold text-blush"
            >
              {avatar}
            </span>
            <div className="flex min-w-0 flex-col items-start">
              <span className="text-[15px] font-bold">{teacher.name}</span>
              <button
                type="button"
                onClick={logout}
                className={`min-h-8 text-sm font-bold underline underline-offset-4 hover:text-pen ${theme.deep}`}
              >
                Đăng xuất
              </button>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

export function AppLayout() {
  const catalog = useCatalog();
  const { exam, classroom } = useCurrentExam();
  const location = useLocation();
  const [uploadOpen, setUploadOpen] = useState(false);
  const openUpload = useCallback(() => setUploadOpen(true), []);
  const outletContext = useMemo<LayoutContext>(() => ({ openUpload }), [openUpload]);
  const theme = PAGE_THEMES[themeForPath(location.pathname)];

  return (
    <SubmissionsProvider examId={exam?.id ?? null}>
      <div className="flex min-h-screen flex-col bg-canvas lg:flex-row">
        <a
          href="#noi-dung"
          className="sr-only rounded-[10px] bg-white px-4 py-2 font-bold focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50"
        >
          Bỏ qua đến nội dung chính
        </a>
        <Sidebar theme={theme} onUpload={openUpload} />

        <div className="flex min-w-0 flex-1 flex-col">
          {catalog.status === "loading" && <RouteSkeleton pathname={location.pathname} />}
          {catalog.status === "error" && <ErrorState message={catalog.error ?? ""} onRetry={catalog.retry} />}
          {catalog.status === "ready" && (
            <ErrorBoundary resetKey={`${location.pathname}${location.search}`}>
              <Outlet context={outletContext} />
            </ErrorBoundary>
          )}
        </div>

        {exam && classroom && (
          <UploadDialog open={uploadOpen} onClose={() => setUploadOpen(false)} exam={exam} classroom={classroom} />
        )}
      </div>
    </SubmissionsProvider>
  );
}
