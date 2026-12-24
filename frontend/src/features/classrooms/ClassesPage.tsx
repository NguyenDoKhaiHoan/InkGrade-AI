import { useId, useState } from "react";
import { Link } from "react-router";
import { BannerSheet, bannerButtonClass, PageBanner } from "../../components/PageBanner";
import { PAGE_CONTAINER } from "../../layouts/pageTheme";
import * as api from "../../services/api";
import { useCatalog } from "../../stores/catalog";
import { ClassroomCard, ClassRoster } from "./ClassroomCard";
import { ClassroomForm } from "./ClassroomForm";

/** Trang Lớp học: tạo lớp, nhập danh sách học viên. AI dùng danh sách này để ghép bài làm. */
export function ClassesPage() {
  const catalog = useCatalog();
  const { classrooms, students, exams } = catalog;
  const rosterId = useId();
  const [creating, setCreating] = useState(false);
  /** Lớp đang mở danh sách học viên. undefined: tự chọn; null: giáo viên đã đóng hết. */
  const [openId, setOpenId] = useState<string | null | undefined>(undefined);
  const [notice, setNotice] = useState<string | null>(null);

  const studentsOf = (classroomId: string) => students.filter((s) => s.classroomId === classroomId);
  // Mặc định mở lớp chưa có học viên (cần nhập danh sách), không thì lớp đầu tiên.
  const autoId = (classrooms.find((c) => studentsOf(c.id).length === 0) ?? classrooms[0])?.id ?? null;
  const currentId = openId === undefined || (openId && !classrooms.some((c) => c.id === openId)) ? autoId : openId;
  const openClassroom = classrooms.find((c) => c.id === currentId) ?? null;

  return (
    <main id="noi-dung" className={PAGE_CONTAINER}>
      <PageBanner
        theme="classes"
        title="Lớp học"
        description="Tạo lớp và danh sách học viên. AI đọc tên trên bài làm rồi ghép với danh sách này."
        action={
          !creating && (
            <button
              type="button"
              className={bannerButtonClass("classes")}
              onClick={() => {
                setNotice(null);
                setCreating(true);
              }}
            >
              + Thêm lớp
            </button>
          )
        }
        bubble="Mình dùng danh sách này để nhận ra tên trên bài nha!"
      />

      <BannerSheet>

        {notice && (
          <p role="status" className="m-0 rounded-2xl bg-ok-bg px-5 py-3 font-bold text-ok-deep">
            {notice}
          </p>
        )}

        {creating && (
          <ClassroomForm
            classrooms={classrooms}
            onCancel={() => setCreating(false)}
            onSubmit={async (input) => {
              const classroom = await api.createClassroom(input);
              catalog.upsertClassroom(classroom);
              setOpenId(classroom.id);
              setCreating(false);
              setNotice(`Đã tạo lớp ${classroom.code}. Thêm học viên cho lớp ở bên dưới.`);
            }}
          />
        )}

        {classrooms.length === 0 && !creating && (
          <p className="m-0 rounded-3xl border-2 border-dashed border-pen-soft bg-white/70 p-7 text-center">
            Chưa có lớp nào. Bấm <strong>Thêm lớp</strong> để bắt đầu.
          </p>
        )}

        {classrooms.length > 0 && (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(340px,1fr))] gap-[18px]">
            {classrooms.map((classroom, index) => (
              <ClassroomCard
                key={classroom.id}
                index={index}
                classroom={classroom}
                classrooms={classrooms}
                students={studentsOf(classroom.id)}
                exams={exams.filter((e) => e.classroomId === classroom.id)}
                open={classroom.id === currentId}
                rosterId={rosterId}
                onToggle={() => setOpenId(classroom.id === currentId ? null : classroom.id)}
                onClassroomSaved={catalog.upsertClassroom}
                onClassroomDeleted={(id) => {
                  catalog.removeClassroom(id);
                  setNotice(`Đã xóa lớp ${classroom.code}.`);
                }}
              />
            ))}
          </div>
        )}

        {openClassroom && (
          <ClassRoster
            key={openClassroom.id}
            id={rosterId}
            classroom={openClassroom}
            students={studentsOf(openClassroom.id)}
            onStudentsChanged={catalog.upsertStudents}
            onStudentDeleted={catalog.removeStudent}
          />
        )}

        {classrooms.length > 0 && (
          <p className="m-0 text-muted">
            Lớp đã có học viên thì soạn bộ đề cho lớp ở trang{" "}
            <Link to="/exams" className="font-extrabold">
              Bộ đề
            </Link>
            .
          </p>
        )}
      </BannerSheet>
    </main>
  );
}
