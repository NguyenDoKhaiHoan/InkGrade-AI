import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button } from "./Button";

type Props = {
  children: ReactNode;
  /**
   * "page": lỗi trong một trang, header vẫn còn, có nút thử vẽ lại trang.
   * "app": lỗi ở tầng ngoài cùng, chỉ còn cách tải lại cả ứng dụng.
   */
  scope?: "page" | "app";
  /** Đổi giá trị này (ví dụ đường dẫn hiện tại) thì bỏ lỗi và vẽ lại, để giáo viên chuyển trang được. */
  resetKey?: unknown;
};

type State = { error: Error | null };

/**
 * Bắt lỗi khi vẽ giao diện, ví dụ Backend trả dữ liệu lệch dạng làm mappers hoặc màn hình ném lỗi,
 * để không bị trắng cả trang. Lỗi trong sự kiện và lời gọi API không đi qua đây: các màn hình
 * đã tự bắt và hiện bằng ErrorState.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: unknown): State {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error("[InkGrade] Lỗi khi hiển thị giao diện", error, info.componentStack);
  }

  componentDidUpdate(prevProps: Props) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  private reset = () => this.setState({ error: null });

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return <CrashView error={error} scope={this.props.scope ?? "page"} onReset={this.reset} />;
  }
}

function CrashView({ error, scope, onReset }: { error: Error; scope: "page" | "app"; onReset: () => void }) {
  const box = (
    <div role="alert" className="m-6 flex max-w-xl flex-col gap-3 rounded-xl border-2 border-pen bg-white p-5">
      <h1 className="m-0 text-lg font-extrabold">
        {scope === "app" ? "InkGrade AI gặp lỗi" : "Trang này gặp lỗi khi hiển thị"}
      </h1>
      <p className="m-0">
        {scope === "app"
          ? "Tải lại trang để tiếp tục. Điểm và nhận xét đã lưu không bị mất."
          : "Thử hiển thị lại, hoặc chọn trang khác ở thanh trên. Điểm và nhận xét đã lưu không bị mất."}
      </p>
      {import.meta.env.DEV && (
        <details className="text-sm text-muted">
          <summary className="cursor-pointer font-semibold">Chi tiết lỗi (chỉ hiện khi chạy dev)</summary>
          <pre className="mt-2 overflow-auto whitespace-pre-wrap">{error.stack ?? error.message}</pre>
        </details>
      )}
      <div className="flex flex-wrap gap-3">
        {scope === "page" && <Button onClick={onReset}>Thử lại</Button>}
        <Button variant={scope === "app" ? "primary" : "ghost"} onClick={() => window.location.reload()}>
          Tải lại trang
        </Button>
      </div>
    </div>
  );
  // Màn hình lỗi thay chỗ <main> của trang, nên giữ id để link "Bỏ qua đến nội dung chính" vẫn tới được.
  return (
    <main id="noi-dung" className={scope === "app" ? "flex min-h-screen items-start justify-center" : undefined}>
      {box}
    </main>
  );
}
