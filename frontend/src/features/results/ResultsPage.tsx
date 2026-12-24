import { useSearchParams } from "react-router";
import { BannerSheet, PageBanner } from "../../components/PageBanner";
import { useCurrentExam } from "../../hooks/useCurrentExam";
import { PAGE_CONTAINER } from "../../layouts/pageTheme";
import { useCatalog } from "../../stores/catalog";
import { ClassResults } from "./ClassResults";
import { ExamResults } from "./ExamResults";

type View = "exam" | "class";

const VIEWS: { id: View; label: string }[] = [
  { id: "exam", label: "Theo bộ đề" },
  { id: "class", label: "Cả lớp, mọi bộ đề" },
];

/** Trang Kết quả: điểm từng câu của bộ đề đang chọn, hoặc điểm cả lớp qua mọi bộ đề. */
export function ResultsPage() {
  const [params, setParams] = useSearchParams();
  const { classroom } = useCurrentExam();
  const { classrooms } = useCatalog();
  const view: View = params.get("view") === "class" ? "class" : "exam";
  // Mặc định là lớp của bộ đề đang chấm, hoặc lớp đầu tiên.
  const classroomId = params.get("classroom") ?? classroom?.id ?? classrooms[0]?.id ?? "";

  function show(next: View) {
    setParams(next === "class" ? { view: "class", ...(classroomId ? { classroom: classroomId } : {}) } : {}, { replace: true });
  }

  return (
    <main id="noi-dung" className={PAGE_CONTAINER}>
      <PageBanner
        theme="results"
        title="Kết quả"
        description="Xem điểm từng câu của một bộ đề, hoặc điểm cả lớp qua mọi bộ đề."
        bubble="Điểm chỉ thành chính thức khi bạn xác nhận nha!"
      />
      <BannerSheet>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div role="group" aria-label="Cách xem kết quả" className="flex gap-1 rounded-full bg-chip p-1">
            {VIEWS.map((v) => (
              <button
                key={v.id}
                type="button"
                aria-pressed={view === v.id}
                onClick={() => show(v.id)}
                className={`min-h-[42px] rounded-full px-5 ${
                  view === v.id ? "bg-white font-extrabold text-results shadow-[0_4px_10px_-6px_rgba(43,21,25,0.5)]" : "font-bold hover:bg-white/60"
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>
        </div>
        {view === "class" ? (
          <ClassResults
            key={classroomId}
            classroomId={classroomId}
            onClassroomChange={(id) => setParams({ view: "class", classroom: id }, { replace: true })}
          />
        ) : (
          <ExamResults />
        )}
      </BannerSheet>
    </main>
  );
}
