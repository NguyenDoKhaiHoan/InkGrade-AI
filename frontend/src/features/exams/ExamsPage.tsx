import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { Button, buttonClass } from "../../components/Button";
import { DockedStats } from "../../components/DockedStats";
import { BannerSheet, bannerButtonClass, PageBanner } from "../../components/PageBanner";
import { Pill, ProgressRing, StatTile } from "../../components/Tiles";
import { USE_MOCK } from "../../config";
import { PAGE_CONTAINER } from "../../layouts/pageTheme";
import * as api from "../../services/api";
import { useCatalog } from "../../stores/catalog";
import { useSession } from "../../stores/session";
import type { Exam, ExamSummary } from "../../types";
import { formatPoints } from "../../utils/format";
import { examMaxPoints, KIND_LABEL } from "../grading/summary";
import type { ExamsNotice } from "./ExamEditorPage";

function missingRubric(exam: Exam): number[] {
  return exam.questions.filter((q) => !q.rubric || !q.reference_answer).map((q) => q.number);
}

/** Lý do bộ đề chưa chấm được, hoặc null khi đã đủ. */
function notReadyReason(exam: Exam): string | null {
  if (!exam.questions.length) return "Bộ đề chưa có câu hỏi.";
  const missing = missingRubric(exam);
  if (missing.length) return `Câu ${missing.join(", ")} chưa có đáp án mẫu hoặc rubric. Bổ sung trước khi chấm.`;
  return null;
}

function QuestionTable({ exam }: { exam: Exam }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse text-left text-[15px]">
        <caption className="sr-only">Câu hỏi, đáp án mẫu và rubric của {exam.title}</caption>
        <thead>
          <tr className="border-b-2 border-line">
            <th scope="col" className="py-2 pr-3">Câu</th>
            <th scope="col" className="py-2 pr-3">Đề</th>
            <th scope="col" className="py-2 pr-3">Đáp án mẫu</th>
            <th scope="col" className="py-2 pr-3">Rubric</th>
            <th scope="col" className="py-2 text-right">Điểm</th>
          </tr>
        </thead>
        <tbody>
          {exam.questions.map((q) => (
            <tr key={q.id} className="border-b border-line align-top">
              <td className="py-2.5 pr-3 font-bold">
                {q.number}
                <span className="block text-sm font-normal text-muted">{KIND_LABEL[q.kind]}</span>
              </td>
              <td className="py-2.5 pr-3 font-print text-[17px]">
                {q.prompt.replace("___", "______")} {q.hint}
              </td>
              <td className="py-2.5 pr-3">{q.reference_answer}</td>
              <td className="py-2.5 pr-3">
                {q.rubric ? (
                  q.rubric.criteria.map((c) => <span key={c.id} className="block">{c.description}</span>)
                ) : (
                  <strong className="text-pen">Chưa có rubric</strong>
                )}
              </td>
              <td className="py-2.5 text-right font-bold">{formatPoints(q.max_points)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ExamsPage() {
  const { classrooms, exams } = useCatalog();
  const { examId, selectExam } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const [summaries, setSummaries] = useState<ExamSummary[] | null>(null);
  const [notice] = useState(() => (location.state as ExamsNotice | null)?.notice ?? null);
  const [classFilter, setClassFilter] = useState<string>("all");

  // Xóa thông báo khỏi lịch sử để tải lại trang không hiện lại.
  useEffect(() => {
    if (location.state) navigate(".", { replace: true, state: null });
  }, [location.state, navigate]);

  useEffect(() => {
    let active = true;
    api
      .getExamSummaries()
      .then((result) => active && setSummaries(result))
      .catch(() => active && setSummaries([]));
    return () => {
      active = false;
    };
  }, []);

  function start(exam: Exam) {
    selectExam(exam.id);
    navigate("/grading");
  }

  const notReadyCount = exams.filter((e) => notReadyReason(e) !== null).length;
  const totals = summaries
    ? summaries.reduce(
        (sum, s) => ({ submitted: sum.submitted + s.submitted, confirmed: sum.confirmed + s.confirmed, roster: sum.roster + s.rosterSize }),
        { submitted: 0, confirmed: 0, roster: 0 },
      )
    : null;
  // Lớp đang lọc có thể vừa bị xóa: khi đó hiện tất cả.
  const activeFilter = classrooms.some((c) => c.id === classFilter) ? classFilter : "all";
  const shownClassrooms = activeFilter === "all" ? classrooms : classrooms.filter((c) => c.id === activeFilter);
  const bubble = exams.length
    ? notReadyCount
      ? `${exams.length} bộ đề, ${notReadyCount} bộ cần bổ sung!`
      : `${exams.length} bộ đề, bộ nào cũng sẵn sàng chấm!`
    : "Soạn bộ đề đầu tiên cùng mình nha!";

  return (
    <main id="noi-dung" className={PAGE_CONTAINER}>
      <PageBanner
        theme="exams"
        title="Bộ đề"
        description="Chọn lớp và bộ đề để chấm. Bộ đề cần có câu hỏi, đáp án mẫu và rubric cho mọi câu."
        action={
          <Link to="/exams/new" className={bannerButtonClass("exams")}>
            + Soạn bộ đề mới
          </Link>
        }
        bubble={bubble}
      />

      <BannerSheet>
        {notice && (
          <p role="status" className="m-0 rounded-2xl bg-ok-bg px-5 py-3 font-bold text-ok-deep">
            {notice}
          </p>
        )}

        {classrooms.length === 0 ? (
          <div className="flex flex-col items-start gap-3 rounded-3xl border-2 border-dashed border-pen-soft bg-white/70 p-7">
            <strong className="font-display text-xl font-extrabold">Chưa có lớp nào</strong>
            <span className="text-muted">Tạo lớp và nhập danh sách học viên trước, rồi soạn bộ đề cho lớp đó.</span>
            <Link to="/classes" className={buttonClass("primary")}>
              Tạo lớp
            </Link>
          </div>
        ) : (
          <DockedStats
            stats={
              <div className="flex flex-wrap gap-4">
                <StatTile label="Bộ đề" value={exams.length} note={`ở ${classrooms.length} lớp`} />
                <StatTile
                  label="Bài đã nộp"
                  tone="info"
                  value={totals ? totals.submitted : "–"}
                  note={totals ? `trên ${totals.roster} bài` : "Đang đếm…"}
                />
                <StatTile
                  label="Đã xác nhận"
                  tone="ok"
                  value={totals ? totals.confirmed : "–"}
                  note={totals ? `còn ${totals.submitted - totals.confirmed} bài chưa xác nhận` : "Đang đếm…"}
                />
                <StatTile
                  label="Cần bổ sung"
                  tone="doubt"
                  value={notReadyCount}
                  note={notReadyCount ? "bộ đề thiếu đáp án mẫu hoặc rubric" : "bộ đề nào cũng đủ"}
                />
              </div>
            }
            summary={[
              { label: "Bộ đề", value: exams.length },
              { label: "Đã nộp", value: totals ? `${totals.submitted}/${totals.roster}` : "–" },
              { label: "Đã xác nhận", value: totals ? totals.confirmed : "–" },
              { label: "Cần bổ sung", value: notReadyCount },
            ]}
            head={classrooms.length > 1 && (
                <div role="group" aria-label="Lọc theo lớp" className="flex flex-wrap gap-2">
                  {[{ id: "all", label: "Tất cả" }, ...classrooms.map((c) => ({ id: c.id, label: `${c.code} · ${exams.filter((e) => e.classroomId === c.id).length}` }))].map(
                    (option) => (
                      <button
                        key={option.id}
                        type="button"
                        aria-pressed={activeFilter === option.id}
                        onClick={() => setClassFilter(option.id)}
                        className={`min-h-11 rounded-full px-[18px] font-bold ${
                          activeFilter === option.id ? "bg-ink font-extrabold text-white" : "border-[1.5px] border-line bg-white text-ink hover:bg-tint-2"
                        }`}
                      >
                        {option.label}
                      </button>
                    ),
                )}
              </div>
            )}
          >
          {shownClassrooms.map((classroom) => {
            const classExams = exams.filter((e) => e.classroomId === classroom.id);
            return (
              <section key={classroom.id} aria-labelledby={`class-${classroom.id}`} className="flex flex-col gap-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 id={`class-${classroom.id}`} className="m-0 font-display text-2xl font-extrabold">
                    {classroom.code} · {classroom.name}
                  </h2>
                  <Link
                    to={`/exams/new?classroom=${encodeURIComponent(classroom.id)}`}
                    className={buttonClass("ghost", "font-extrabold!")}
                    aria-label={`Thêm bộ đề cho lớp ${classroom.code}`}
                  >
                    + Thêm bộ đề
                  </Link>
                </div>
                {classExams.length === 0 && (
                  <div className="flex flex-wrap items-center gap-4 rounded-3xl bg-tint-2 px-7 py-6">
                    <div className="flex-[1_1_260px]">
                      <strong className="block font-display text-xl font-extrabold">Lớp này chưa có bộ đề</strong>
                      <span className="text-muted">Soạn bộ đề đầu tiên để bắt đầu chấm.</span>
                    </div>
                    <Link to={`/exams/new?classroom=${encodeURIComponent(classroom.id)}`} className={buttonClass("outline", "border-pen! text-pen!")}>
                      + Soạn bộ đề<span className="sr-only"> cho lớp {classroom.code}</span>
                    </Link>
                  </div>
                )}
                <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-[18px] p-0">
                  {classExams.map((exam) => {
                    const summary = summaries?.find((s) => s.examId === exam.id);
                    const notReady = notReadyReason(exam);
                    const selected = exam.id === examId;
                    // Bộ đề đã có bài nộp thì khóa sửa, chỉ nhân bản được.
                    const locked = summary ? summary.submitted > 0 : false;
                    const finished = summary ? summary.rosterSize > 0 && summary.confirmed >= summary.rosterSize : false;
                    return (
                      <li
                        key={exam.id}
                        className={`flex flex-col gap-3.5 rounded-3xl border-[1.5px] p-5 has-[details[open]]:col-span-full ${
                          notReady ? "border-[#f2d6ae] bg-[#fffaf3]" : selected ? "border-exams bg-white shadow-[0_18px_36px_-24px_rgba(61,79,181,0.6)]" : "border-card-edge bg-white"
                        }`}
                      >
                        <div className="flex items-center gap-3.5">
                          {notReady ? (
                            <span
                              aria-hidden="true"
                              className="flex size-16 flex-none items-center justify-center rounded-full border-[3px] border-doubt bg-doubt-bg font-display text-3xl font-extrabold text-doubt-ink"
                            >
                              !
                            </span>
                          ) : summary && summary.rosterSize > 0 ? (
                            <ProgressRing
                              value={summary.confirmed}
                              max={summary.rosterSize}
                              label={`Đã xác nhận ${summary.confirmed} trên ${summary.rosterSize}`}
                            />
                          ) : null}
                          <div className="min-w-0">
                            <h3 className="m-0 font-display text-[22px] leading-tight font-extrabold">{exam.title}</h3>
                            <span className="text-[15px] font-semibold text-muted">
                              {exam.questions.length} câu · {formatPoints(examMaxPoints(exam))} điểm
                            </span>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {notReady ? (
                            <Pill tone="doubt">Cần bổ sung</Pill>
                          ) : selected ? (
                            <Pill tone="info">Đang chấm</Pill>
                          ) : finished ? (
                            <Pill tone="ok">Chấm xong</Pill>
                          ) : (
                            <Pill tone="ok">Sẵn sàng chấm</Pill>
                          )}
                          {summary && (
                            <>
                              <Pill tone="info">
                                Đã nộp {summary.submitted}/{summary.rosterSize}
                              </Pill>
                              <Pill tone="ok">
                                Đã xác nhận {summary.confirmed}/{summary.rosterSize}
                              </Pill>
                            </>
                          )}
                          {locked && <Pill>Đã khoá câu hỏi</Pill>}
                        </div>
                        {notReady && <p className="m-0 font-bold text-doubt-ink">{notReady}</p>}
                        {locked && (
                          <p className="m-0 text-sm text-muted">
                            Đã có bài nộp nên không sửa được câu hỏi và rubric. Nhân bản để soạn bản mới.
                          </p>
                        )}
                        <details className="group">
                          <summary className="min-h-11 cursor-pointer py-2.5 text-[15px] font-bold underline underline-offset-4">
                            Xem câu hỏi, đáp án mẫu và rubric
                          </summary>
                          <QuestionTable exam={exam} />
                        </details>
                        <div className="mt-auto flex flex-wrap gap-2">
                          {locked ? (
                            <Link
                              to={`/exams/new?from=${encodeURIComponent(exam.id)}`}
                              className={buttonClass("outline")}
                              aria-label={`Nhân bản ${exam.title}`}
                            >
                              Nhân bản
                            </Link>
                          ) : (
                            <Link
                              to={`/exams/${encodeURIComponent(exam.id)}/edit`}
                              className={buttonClass(notReady ? "primary" : "outline", notReady ? "flex-1 whitespace-nowrap" : "whitespace-nowrap")}
                              aria-label={`${notReady ? "Bổ sung" : "Sửa"} ${exam.title}`}
                            >
                              {notReady ? "Bổ sung bộ đề" : "Sửa"}
                            </Link>
                          )}
                          <Button
                            variant={selected ? "outline" : "primary"}
                            className={notReady ? "whitespace-nowrap" : "flex-1 whitespace-nowrap"}
                            disabled={notReady !== null}
                            onClick={() => start(exam)}
                          >
                            {selected ? "Mở màn chấm bài" : "Chấm bộ đề này"}
                          </Button>
                          {!USE_MOCK && <Link to={`/workspace?exam=${encodeURIComponent(exam.id)}`} className={buttonClass("outline")}>Mở hội thoại</Link>}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}
          </DockedStats>
        )}
      </BannerSheet>
    </main>
  );
}
