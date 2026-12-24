import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as api from "../services/api";
import { errorMessage } from "../services/errors";
import type { Submission } from "../types";

type SubmissionsValue = {
  examId: string | null;
  status: "idle" | "loading" | "ready" | "error";
  error: string | null;
  list: Submission[];
  refresh: () => void;
  /** Thay một bài làm bằng bản Backend vừa trả về, hoặc thêm nếu chưa có. */
  apply: (submission: Submission) => void;
  remove: (submissionId: string) => void;
};

const POLL_MS = 1500;
const SubmissionsContext = createContext<SubmissionsValue | null>(null);

function isProcessing(submission: Submission) {
  return submission.status === "recognizing" || submission.status === "grading";
}

/** Bài làm của bộ đề đang chọn. Tự hỏi lại trạng thái khi còn bài đang nhận diện hoặc chấm. */
export function SubmissionsProvider({ examId, children }: { examId: string | null; children: ReactNode }) {
  const [list, setList] = useState<Submission[]>([]);
  const [status, setStatus] = useState<SubmissionsValue["status"]>(examId ? "loading" : "idle");
  const [error, setError] = useState<string | null>(null);
  const request = useRef(0);

  const load = useCallback(
    async (silent: boolean) => {
      if (!examId) return;
      const id = ++request.current;
      if (!silent) setStatus("loading");
      try {
        const result = await api.listSubmissions(examId);
        if (id !== request.current) return;
        setList(result);
        setStatus("ready");
        setError(null);
      } catch (e) {
        if (id !== request.current) return;
        if (!silent) setStatus("error");
        setError(errorMessage(e));
      }
    },
    [examId],
  );

  useEffect(() => {
    setList([]);
    if (!examId) {
      setStatus("idle");
      return;
    }
    void load(false);
  }, [examId, load]);

  const processing = list.some(isProcessing);
  useEffect(() => {
    if (!processing) return;
    const timer = window.setInterval(() => void load(true), POLL_MS);
    return () => window.clearInterval(timer);
  }, [processing, load]);

  const apply = useCallback((submission: Submission) => {
    request.current += 1;
    setList((current) => {
      const index = current.findIndex((s) => s.id === submission.id);
      if (index === -1) return [...current, submission];
      const next = [...current];
      next[index] = submission;
      return next;
    });
  }, []);

  const remove = useCallback((submissionId: string) => {
    request.current += 1;
    setList((current) => current.filter((s) => s.id !== submissionId));
  }, []);

  const refresh = useCallback(() => void load(false), [load]);

  const value = useMemo(
    () => ({ examId, status, error, list, refresh, apply, remove }),
    [examId, status, error, list, refresh, apply, remove],
  );
  return <SubmissionsContext.Provider value={value}>{children}</SubmissionsContext.Provider>;
}

export function useSubmissions(): SubmissionsValue {
  const value = useContext(SubmissionsContext);
  if (!value) throw new Error("useSubmissions must be used inside SubmissionsProvider");
  return value;
}
