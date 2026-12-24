import { useEffect, useId, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Button } from "../../components/Button";
import { ResultsSkeleton } from "../../components/Skeleton";
import { ErrorState } from "../../components/StatusViews";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import { useCatalog } from "../../stores/catalog";
import { useSession } from "../../stores/session";
import type { ClassResult, Classroom, Exam, Student } from "../../types";
import { downloadCsv } from "../../utils/csv";
import { formatPoints, formatScore, formatTime } from "../../utils/format";
import { nameKey } from "../classrooms/roster";
import { StatTile } from "../../components/Tiles";

type Props = {
  classroomId: string;
  onClassroomChange: (classroomId: string) => void;
};

type Row = {
  student: Student;
  /** Điểm chính thức theo bộ đề. */
  byExam: Map<string, ClassResult>;
  /** Trung bình tỉ lệ điểm trên các bộ đề đã có điểm, từ 0 tới 1. null khi chưa có bài nào. */
  ratio: number | null;
};

type Load = { status: "loading" } | { status: "error"; message: string } | { status: "ready"; results: ClassResult[] };

function percent(ratio: number | null): string {
  return ratio === null ? "–" : `${Math.round(ratio * 100)}%`;
}

function mean(values: number[]): number | null {
  return values.length ? values.reduce((sum, v) => sum + v, 0) / values.length : null;
}

function buildRows(roster: Student[], exams: Exam[], results: ClassResult[]): Row[] {
  return roster.map((student) => {
    const byExam = new Map<string, ClassResult>();
    for (const result of results) {
      if (result.studentId !== student.id) continue;
      const previous = byExam.get(result.examId);
      // Nếu có hai bài đã xác nhận cùng bộ đề, lấy bài xác nhận sau cùng.
      if (!previous || previous.confirmedAt < result.confirmedAt) byExam.set(result.examId, result);
    }
    const ratios = exams.flatMap((e) => {
      const r = byExam.get(e.id);
      return r && r.maxPoints > 0 ? [r.points / r.maxPoints] : [];
    });
    return { student, byExam, ratio: mean(ratios) };
  });
}

function downloadClassCsv(classroom: Classroom, exams: Exam[], rows: Row[], maxOf: (exam: Exam) => number) {
  const header = [
    "Học viên",
    ...exams.map((e) => `${e.title} (/${formatPoints(maxOf(e))})`),
    "Số bộ đề có điểm",
    "Tỉ lệ điểm trung bình (%)",
  ];
  const body = rows.map((row) => [
    row.student.name,
    ...exams.map((e) => {
      const r = row.byExam.get(e.id);
      return r ? formatPoints(r.points) : "";
    }),
    `${row.byExam.size}/${exams.length}`,
    row.ratio === null ? "" : String(Math.round(row.ratio * 100)),
  ]);
  downloadCsv(`Kết quả lớp ${classroom.code}.csv`, [header, ...body]);
}

/** Bảng điểm chính thức cả lớp: mỗi học viên một dòng, mỗi bộ đề một cột. */
export function ClassResults({ classroomId, onClassroomChange }: Props) {
  const id = useId();
  const navigate = useNavigate();
  const { selectExam } = useSession();
  const { classrooms, exams, students } = useCatalog();
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState("");
  const [onlyMissing, setOnlyMissing] = useState(false);

  const classroom = classrooms.find((c) => c.id === classroomId) ?? null;
  const classExams = useMemo(
    () => exams.filter((e) => e.classroomId === classroomId && e.questions.length > 0),
    [exams, classroomId],
  );
  const roster = useMemo(() => students.filter((s) => s.classroomId === classroomId), [students, classroomId]);

  useEffect(() => {
    if (!classroomId) return;
    let active = true;
    setLoad({ status: "loading" });
    api
      .getClassResults(classroomId)
      .then((results) => active && setLoad({ status: "ready", results }))
      .catch((e: unknown) => active && setLoad({ status: "error", message: errorMessage(e) }));
    return () => {
      active = false;
    };
  }, [classroomId, attempt]);

  const results = load.status === "ready" ? load.results : [];
  const rows = useMemo(() => buildRows(roster, classExams, results), [roster, classExams, results]);
  const maxOf = (exam: Exam) => exam.questions.reduce((sum, q) => sum + q.max_points, 0);

  function openSubmission(result: ClassResult) {
    selectExam(result.examId);
    navigate(`/grading/${encodeURIComponent(result.submissionId)}`);
  }

  const classPicker = (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-class`} className="font-bold">
        Lớp
      </label>
      <select
        id={`${id}-class`}
        value={classroomId}
        onChange={(e) => onClassroomChange(e.target.value)}
        className="box-border h-11 min-w-[240px] rounded-full border-[1.5px] border-line bg-white px-4 font-bold"
      >
        {!classroom && <option value="">Chọn lớp</option>}
        {classrooms.map((c) => (
          <option key={c.id} value={c.id}>
            Lớp {c.code}. {c.name}
          </option>
        ))}
      </select>
    </div>
  );

  if (!classroom) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-3xl border-[1.5px] border-card-edge bg-white p-7">
        {classrooms.length ? classPicker : <strong className="text-lg">Chưa có lớp nào.</strong>}
      </div>
    );
  }

  const key = nameKey(query);
  const visible = rows.filter(
    (row) => (!key || nameKey(row.student.name).includes(key)) && (!onlyMissing || row.byExam.size < classExams.length),
  );
  const filled = rows.reduce((sum, row) => sum + row.byExam.size, 0);
  const classRatio = mean(rows.flatMap((row) => (row.ratio === null ? [] : [row.ratio])));

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-4">
          {classPicker}
          <p className="m-0 max-w-[460px] pb-2.5 text-muted-rose">
            Điểm chính thức của mọi bộ đề trong lớp. Bài chưa xác nhận không có trong bảng này.
          </p>
        </div>
        <Button
          variant="primary"
          disabled={load.status !== "ready" || filled === 0}
          onClick={() => downloadClassCsv(classroom, classExams, rows, maxOf)}
        >
          Tải CSV cả lớp
        </Button>
      </div>

      {load.status === "loading" && (
        <ResultsSkeleton
          label="Đang tải điểm cả lớp…"
          columns={Math.max(classExams.length, 1) + 1}
          rows={Math.min(roster.length || 6, 10)}
        />
      )}
      {load.status === "error" && <ErrorState message={load.message} onRetry={() => setAttempt((n) => n + 1)} />}

      {load.status === "ready" && (
        <>
          <div className="flex flex-wrap gap-4">
            <StatTile tone="rose" label="Học viên" value={String(roster.length)} />
            <StatTile tone="info" label="Bộ đề" value={String(classExams.length)} />
            <StatTile tone="ok" label="Điểm chính thức đã có" value={`${filled}/${roster.length * classExams.length}`} />
            <StatTile tone="doubt" label="Tỉ lệ điểm trung bình" value={percent(classRatio)} />
          </div>

          {roster.length === 0 || classExams.length === 0 ? (
            <p className="m-0 rounded-3xl border-2 border-dashed border-pen-soft bg-white/70 p-7">
              {roster.length === 0
                ? `Lớp ${classroom.code} chưa có học viên. Thêm học viên ở trang Lớp học.`
                : `Lớp ${classroom.code} chưa có bộ đề nào. Soạn bộ đề ở trang Bộ đề.`}
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-end gap-4">
                <div className="flex flex-col gap-1">
                  <label htmlFor={`${id}-search`} className="font-bold">
                    Tìm học viên
                  </label>
                  <input
                    id={`${id}-search`}
                    type="search"
                    value={query}
                    autoComplete="off"
                    onChange={(e) => setQuery(e.target.value)}
                    className="box-border h-11 w-[260px] max-w-full rounded-full border-[1.5px] border-line bg-white px-4"
                  />
                </div>
                <label className="flex min-h-11 items-center gap-2 font-semibold">
                  <input
                    type="checkbox"
                    checked={onlyMissing}
                    onChange={(e) => setOnlyMissing(e.target.checked)}
                    className="size-5 accent-pen"
                  />
                  Chỉ học viên còn thiếu điểm
                </label>
              </div>

              <div className="overflow-x-auto rounded-3xl border-[1.5px] border-card-edge bg-white">
                <table className="w-full min-w-[640px] border-collapse text-left">
                  <caption className="sr-only">
                    Điểm chính thức lớp {classroom.code}, mỗi bộ đề một cột
                  </caption>
                  <thead>
                    <tr className="border-b border-line align-bottom text-[13px] font-extrabold text-muted-rose">
                      <th scope="col" className="px-4 py-3">Học viên</th>
                      {classExams.map((exam) => (
                        <th key={exam.id} scope="col" className="px-3 py-3 text-right">
                          {exam.title}
                          <span className="block text-sm font-normal text-muted">trên {formatPoints(maxOf(exam))} điểm</span>
                        </th>
                      ))}
                      <th scope="col" className="px-3 py-3 text-right">Số bộ đề có điểm</th>
                      <th scope="col" className="px-4 py-3 text-right">Tỉ lệ điểm TB</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((row) => (
                      <tr key={row.student.id} className="border-b border-card-edge hover:bg-canvas">
                        <th scope="row" className="px-4 py-2.5 font-bold">
                          {row.student.name}
                        </th>
                        {classExams.map((exam) => {
                          const result = row.byExam.get(exam.id);
                          return (
                            <td key={exam.id} className="px-3 py-1.5 text-right tabular-nums">
                              {result ? (
                                <button
                                  type="button"
                                  onClick={() => openSubmission(result)}
                                  title={`Xác nhận lúc ${formatTime(result.confirmedAt)}. Bấm để mở bài.`}
                                  className="min-h-10 rounded-lg px-2 font-bold underline underline-offset-4 hover:bg-tint-2 hover:text-pen"
                                >
                                  {formatScore(result.points, result.maxPoints)}
                                  <span className="sr-only">. Mở bài {exam.title} của {row.student.name}</span>
                                </button>
                              ) : (
                                <span className="px-2 text-muted">
                                  –<span className="sr-only">chưa có điểm chính thức</span>
                                </span>
                              )}
                            </td>
                          );
                        })}
                        <td
                          className={`px-3 py-2.5 text-right tabular-nums ${row.byExam.size < classExams.length ? "font-bold text-doubt-text" : ""}`}
                        >
                          {row.byExam.size}/{classExams.length}
                        </td>
                        <td className="px-4 py-2.5 text-right font-extrabold tabular-nums">{percent(row.ratio)}</td>
                      </tr>
                    ))}
                    {visible.length === 0 && (
                      <tr>
                        <td colSpan={classExams.length + 3} className="px-4 py-6 text-center text-muted">
                          Không có học viên nào khớp bộ lọc.
                        </td>
                      </tr>
                    )}
                  </tbody>
                  <tfoot>
                    <tr className="border-t-2 border-line bg-tint-2">
                      <th scope="row" className="px-4 py-3">
                        Trung bình lớp
                      </th>
                      {classExams.map((exam) => {
                        const scored = rows.flatMap((row) => {
                          const r = row.byExam.get(exam.id);
                          return r ? [r.points] : [];
                        });
                        const avg = mean(scored);
                        return (
                          <td key={exam.id} className="px-3 py-3 text-right tabular-nums">
                            <strong>{avg === null ? "–" : `${avg.toFixed(1)}/${formatPoints(maxOf(exam))}`}</strong>
                            <span className="block text-sm text-muted">
                              {scored.length}/{roster.length} có điểm
                            </span>
                          </td>
                        );
                      })}
                      <td className="px-3 py-3" />
                      <td className="px-4 py-3 text-right font-extrabold tabular-nums">{percent(classRatio)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
