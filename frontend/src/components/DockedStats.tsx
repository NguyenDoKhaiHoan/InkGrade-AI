import { useEffect, useRef, type ReactNode } from "react";

type Props = {
  /** Hàng thẻ số liệu lớn. Dính ở đầu trang khi cuộn, rồi bị phần chi tiết đè lên. */
  stats: ReactNode;
  /** Bản thu nhỏ của số liệu, hiện cạnh `head` khi phần chi tiết đã đè kín hàng thẻ. */
  summary: { label: string; value: ReactNode }[];
  /** Đầu phần chi tiết (ví dụ bộ lọc). Dính ở đầu trang cùng dòng số liệu thu nhỏ. Bỏ trống thì đầu chỉ có số liệu thu nhỏ. */
  head?: ReactNode;
  /** Nội dung chi tiết bên dưới. */
  children: ReactNode;
};

/**
 * Hàng số liệu kiểu bảng điều khiển (từ màn hình lg): cuộn xuống thì hàng thẻ dính ở đầu trang,
 * phần chi tiết trượt lên đè qua; hàng thẻ mờ dần còn số liệu thu thành một dòng nhỏ trên đầu
 * phần chi tiết. Trên điện thoại mọi thứ cuộn theo trang như bình thường.
 * Đặt trong một khung cột có gap-6 (như `BannerSheet`).
 */
export function DockedStats({ stats, summary, head, children }: Props) {
  const dock = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const mini = useRef<HTMLDListElement>(null);

  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      const d = dock.current;
      const s = sheet.current;
      const m = mini.current;
      if (!d || !s || !m) return;
      const box = d.getBoundingClientRect();
      // Phần chi tiết đã đè lên bao nhiêu phần hàng thẻ (0: chưa chạm, 1: kín).
      const covered = Math.min(1, Math.max(0, (box.bottom - s.getBoundingClientRect().top) / box.height));
      d.style.opacity = String(1 - covered);
      m.style.opacity = String(covered);
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, []);

  return (
    <>
      {/* Nền phủ cả khoảng trên và khe giữa các thẻ để nội dung cuộn qua không lộ ra. */}
      <div ref={dock} className="relative z-10 bg-canvas lg:sticky lg:top-0 lg:-mt-6 lg:pt-6">
        {stats}
      </div>
      <div
        ref={sheet}
        className={`relative z-20 flex flex-col ${head ? "-mt-3" : "lg:-mt-3"} gap-3 bg-canvas lg:shadow-[0_-14px_28px_-18px_rgba(43,21,25,0.35)]`}>
        <div
          className={`z-10 flex-wrap items-center justify-between gap-x-6 gap-y-2 bg-canvas py-3 lg:sticky lg:top-0 lg:flex ${head ? "flex" : "hidden"}`}
        >
          {head || <span />}
          {/* Trùng số liệu với hàng thẻ nên trình đọc màn hình bỏ qua. */}
          <dl ref={mini} aria-hidden="true" className="m-0 hidden items-center opacity-0 lg:flex">
            {summary.map((item, i) => (
              <div key={item.label} className={`flex items-baseline gap-1.5 px-4 text-sm whitespace-nowrap ${i ? "border-l border-line" : ""}`}>
                <dt className="text-muted">{item.label}</dt>
                <dd className="m-0 font-extrabold tabular-nums">{item.value}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div className="flex flex-col gap-6">{children}</div>
      </div>
    </>
  );
}
