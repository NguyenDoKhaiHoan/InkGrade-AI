import { useMemo } from "react";
import { useCatalog } from "../stores/catalog";
import { useSession } from "../stores/session";
import type { Classroom, Exam, Student } from "../types";

export type CurrentExam = {
  exam: Exam | null;
  classroom: Classroom | null;
  /** Học viên của lớp làm bộ đề này, theo thứ tự danh sách lớp. */
  roster: Student[];
};

export function useCurrentExam(): CurrentExam {
  const { examId } = useSession();
  const { exams, classrooms, students } = useCatalog();

  return useMemo(() => {
    const exam = exams.find((e) => e.id === examId) ?? null;
    const classroom = exam ? classrooms.find((c) => c.id === exam.classroomId) ?? null : null;
    const roster = exam ? students.filter((s) => s.classroomId === exam.classroomId) : [];
    return { exam, classroom, roster };
  }, [examId, exams, classrooms, students]);
}
