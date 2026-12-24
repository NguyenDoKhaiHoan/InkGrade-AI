import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import * as api from "../services/api";
import { errorMessage } from "../services/errors";
import type { Classroom, Exam, Student } from "../types";

type CatalogValue = {
  status: "loading" | "ready" | "error";
  error: string | null;
  classrooms: Classroom[];
  exams: Exam[];
  students: Student[];
  retry: () => void;
  /** Thay hoặc thêm một bộ đề vừa lưu, không phải tải lại cả danh mục. */
  upsertExam: (exam: Exam) => void;
  removeExam: (examId: string) => void;
  upsertClassroom: (classroom: Classroom) => void;
  /** Bỏ lớp và học viên của lớp đó. */
  removeClassroom: (classroomId: string) => void;
  /** Thay hoặc thêm học viên, giữ thứ tự danh sách lớp. */
  upsertStudents: (students: Student[]) => void;
  removeStudent: (studentId: string) => void;
};

const CatalogContext = createContext<CatalogValue | null>(null);

/** Lớp, bộ đề và học viên của giáo viên. Tải một lần sau khi đăng nhập. */
export function CatalogProvider({ children }: { children: ReactNode }) {
  const [data, setData] = useState<api.Catalog>({ classrooms: [], exams: [], students: [] });
  const [status, setStatus] = useState<CatalogValue["status"]>("loading");
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setStatus("loading");
    api
      .getCatalog()
      .then((catalog) => {
        if (!active) return;
        setData(catalog);
        setStatus("ready");
      })
      .catch((e: unknown) => {
        if (!active) return;
        setError(errorMessage(e));
        setStatus("error");
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const upsertExam = useCallback(
    (exam: Exam) =>
      setData((current) => {
        const exists = current.exams.some((e) => e.id === exam.id);
        const exams = exists ? current.exams.map((e) => (e.id === exam.id ? exam : e)) : [...current.exams, exam];
        return { ...current, exams };
      }),
    [],
  );
  const removeExam = useCallback(
    (examId: string) => setData((current) => ({ ...current, exams: current.exams.filter((e) => e.id !== examId) })),
    [],
  );
  const upsertClassroom = useCallback(
    (classroom: Classroom) =>
      setData((current) => {
        const exists = current.classrooms.some((c) => c.id === classroom.id);
        const classrooms = exists
          ? current.classrooms.map((c) => (c.id === classroom.id ? classroom : c))
          : [...current.classrooms, classroom];
        return { ...current, classrooms };
      }),
    [],
  );
  const removeClassroom = useCallback(
    (classroomId: string) =>
      setData((current) => ({
        ...current,
        classrooms: current.classrooms.filter((c) => c.id !== classroomId),
        students: current.students.filter((s) => s.classroomId !== classroomId),
      })),
    [],
  );
  const upsertStudents = useCallback(
    (changed: Student[]) =>
      setData((current) => {
        const byId = new Map(changed.map((s) => [s.id, s]));
        const students = current.students.map((s) => byId.get(s.id) ?? s);
        const known = new Set(current.students.map((s) => s.id));
        return { ...current, students: [...students, ...changed.filter((s) => !known.has(s.id))] };
      }),
    [],
  );
  const removeStudent = useCallback(
    (studentId: string) =>
      setData((current) => ({ ...current, students: current.students.filter((s) => s.id !== studentId) })),
    [],
  );
  const value = useMemo(
    () => ({
      ...data,
      status,
      error,
      retry,
      upsertExam,
      removeExam,
      upsertClassroom,
      removeClassroom,
      upsertStudents,
      removeStudent,
    }),
    [data, status, error, retry, upsertExam, removeExam, upsertClassroom, removeClassroom, upsertStudents, removeStudent],
  );
  return <CatalogContext.Provider value={value}>{children}</CatalogContext.Provider>;
}

export function useCatalog(): CatalogValue {
  const value = useContext(CatalogContext);
  if (!value) throw new Error("useCatalog must be used inside CatalogProvider");
  return value;
}
