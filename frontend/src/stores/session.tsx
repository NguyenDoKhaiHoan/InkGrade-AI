import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import * as api from "../services/api";
import { onUnauthorized, setAuthToken } from "../services/http";
import type { Teacher } from "../types";

type SessionState = {
  teacher: Teacher | null;
  accessToken: string | null;
  examId: string | null;
  /** Phiên vừa bị Backend từ chối (401). Trang đăng nhập hiện thông báo. */
  expired: boolean;
};

type SessionValue = Omit<SessionState, "accessToken"> & {
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  /** null để bỏ chọn, ví dụ khi bộ đề đang chấm vừa bị xóa. */
  selectExam: (examId: string | null) => void;
};

const STORAGE_KEY = "inkgrade.session";
const EMPTY: SessionState = { teacher: null, accessToken: null, examId: null, expired: false };
const SessionContext = createContext<SessionValue | null>(null);

function readStored(): SessionState {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) {
      const stored = JSON.parse(raw) as Partial<SessionState>;
      if (stored.teacher && stored.accessToken) {
        // Gắn token ngay, trước khi các màn hình con gửi request đầu tiên.
        setAuthToken(stored.accessToken);
        return { ...EMPTY, teacher: stored.teacher, accessToken: stored.accessToken, examId: stored.examId ?? null };
      }
    }
  } catch {
    // Bỏ qua dữ liệu phiên hỏng và bắt đầu lại.
  }
  return EMPTY;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>(readStored);

  useEffect(() => {
    const { expired: _expired, ...persisted } = state;
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(persisted));
  }, [state]);

  useEffect(
    () =>
      onUnauthorized(() => {
        setAuthToken(null);
        setState((s) => (s.teacher ? { ...EMPTY, examId: s.examId, expired: true } : s));
      }),
    [],
  );

  const login = useCallback(async (email: string, password: string) => {
    const session = await api.login(email, password);
    setAuthToken(session.accessToken);
    setState((s) => ({ ...s, teacher: session.teacher, accessToken: session.accessToken, expired: false }));
  }, []);

  const logout = useCallback(() => {
    // Báo Backend thu hồi token nếu có route này; lỗi không chặn việc đăng xuất ở giao diện.
    // Header Authorization được tạo ngay khi gọi, nên xóa token ngay sau đó vẫn an toàn.
    void api.logout().catch(() => undefined);
    setAuthToken(null);
    setState(EMPTY);
  }, []);

  const selectExam = useCallback((examId: string | null) => setState((s) => ({ ...s, examId })), []);

  const value = useMemo(
    () => ({ teacher: state.teacher, examId: state.examId, expired: state.expired, login, logout, selectExam }),
    [state.teacher, state.examId, state.expired, login, logout, selectExam],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}
