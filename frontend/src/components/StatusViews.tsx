import type { ReactNode } from "react";
import { Button } from "./Button";

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block size-5 flex-none animate-spin rounded-full border-[3px] border-pen border-t-transparent ${className}`}
    />
  );
}

export function ErrorState({ title = "Không tải được dữ liệu", message, onRetry }: { title?: string; message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="m-6 flex max-w-xl flex-col gap-3 rounded-3xl border-[1.5px] border-pen-soft bg-white p-6 shadow-[0_18px_40px_-26px_rgba(179,20,43,0.5)]">
      <strong className="text-lg font-extrabold">{title}</strong>
      <p className="m-0">{message}</p>
      {onRetry && (
        <Button className="self-start" onClick={onRetry}>
          Thử lại
        </Button>
      )}
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mx-auto my-10 flex w-full max-w-xl flex-col items-start gap-3 rounded-3xl border-[1.5px] border-card-edge bg-white p-7 shadow-[0_18px_40px_-26px_rgba(179,20,43,0.5)]">
      <h1 className="m-0 font-display text-[28px] leading-tight font-extrabold">{title}</h1>
      {children && <div className="text-muted">{children}</div>}
      {action}
    </div>
  );
}
