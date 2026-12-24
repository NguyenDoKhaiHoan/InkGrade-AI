import { useEffect, useState } from "react";
import * as api from "../services/api";
import type { ExamSummary } from "../types";

export type SummariesState =
  | { status: "loading" }
  | { status: "ready"; summaries: ExamSummary[] }
  | { status: "error" };

/**
 * Thống kê bài nộp của mọi bộ đề (GET /exams/summaries).
 * Tải lại khi `refreshKey` đổi, ví dụ khi trạng thái bài làm vừa thay đổi.
 * Lần tải lại không xóa số cũ, để khung đang hiện không nháy.
 */
export function useExamSummaries(refreshKey: string): SummariesState {
  const [state, setState] = useState<SummariesState>({ status: "loading" });

  useEffect(() => {
    let active = true;
    api
      .getExamSummaries()
      .then((summaries) => active && setState({ status: "ready", summaries }))
      .catch(() => active && setState((current) => (current.status === "ready" ? current : { status: "error" })));
    return () => {
      active = false;
    };
  }, [refreshKey]);

  return state;
}

export type SummaryTotals = {
  submitted: number;
  confirmed: number;
  /** null khi Backend chưa gửi trường `processing`. */
  processing: number | null;
};

export function sumSummaries(summaries: ExamSummary[]): SummaryTotals {
  let submitted = 0;
  let confirmed = 0;
  let processing: number | null = 0;
  for (const s of summaries) {
    submitted += s.submitted;
    confirmed += s.confirmed;
    processing = processing === null || s.processing === null ? null : processing + s.processing;
  }
  return { submitted, confirmed, processing };
}
