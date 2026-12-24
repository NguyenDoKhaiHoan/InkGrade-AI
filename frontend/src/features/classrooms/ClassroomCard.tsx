import { useId, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/Button";
import { Pill } from "../../components/Tiles";
import * as api from "../../services/api";
import { errorMessage } from "../../services/errors";
import type { Classroom, Exam, Student } from "../../types";
import { ClassroomForm } from "./ClassroomForm";
import { cleanName, MAX_NAME_LENGTH, nameKey } from "./roster";
import { RosterImport } from "./RosterImport";
import { AVATAR_TONES, StudentRow, studentInitials } from "./StudentRow";

/** Màu ô biểu tượng của từng lớp, xoay vòng theo thứ tự lớp. */
const CLASS_TONES = ["bg-busy text-pen-dark", "bg-ok-bg text-ok-deep", "bg-info-bg text-info", "bg-doubt-bg text-doubt-ink"];

type CardProps = {
  classroom: Classroom;
  classrooms: Classroom[];
  students: Student[];
  exams: Exam[];
  /** Vị trí của lớp trong danh sách, để chọn màu. */
  index: number;
  /** Danh sách học viên của lớp này đang mở ở khung bên dưới. */
  open: boolean;
  /** id của khung danh sách học viên, cho aria-controls. */
  rosterId: string;
  onToggle: () => void;
  onClassroomSaved: (classroom: Classroom) => void;
  onClassroomDeleted: (classroomId: string) => void;
};

const iconProps = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
  focusable: false,
} as const;

/** Thẻ một lớp: mã, tên, số học viên và bộ đề, sửa hoặc xóa lớp, mở danh sách học viên. */
export function ClassroomCard(props: CardProps) {
  const { classroom, classrooms, students, exams, index, open, rosterId, onToggle, onClassroomSaved, onClassroomDeleted } = props;
  const titleId = useId();
  const [mode, setMode] = useState<"view" | "edit" | "delete">("view");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inUse = exams.length > 0;
  const shown = students.slice(0, 4);

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await api.deleteClassroom(classroom.id);
      onClassroomDeleted(classroom.id);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby={titleId}
      className={`flex flex-col gap-4 rounded-[26px] border-[1.5px] bg-white p-[22px] ${
        mode === "edit" ? "col-span-full" : ""
      } ${open ? "border-classes shadow-[0_18px_36px_-24px_rgba(23,112,90,0.6)]" : "border-card-edge"}`}
    >
      {mode === "edit" ? (
        <ClassroomForm
          classroom={classroom}
          classrooms={classrooms}
          onCancel={() => setMode("view")}
          onSubmit={async (input) => {
            onClassroomSaved(await api.updateClassroom(classroom.id, input));
            setMode("view");
          }}
        />
      ) : (
        <>
          <div className="flex items-center gap-3.5">
            <span
              aria-hidden="true"
              className={`flex size-[52px] flex-none items-center justify-center rounded-2xl ${CLASS_TONES[index % CLASS_TONES.length]}`}
            >
              <svg {...iconProps} width={26} height={26}>
                <circle cx="9" cy="8" r="3.5" />
                <path d="M2.5 20c.8-3.6 3.3-5.5 6.5-5.5s5.7 1.9 6.5 5.5" />
                <path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.8.7 3 2.4 3.5 5.2" />
              </svg>
            </span>
            <div className="min-w-0 flex-1">
              <span className="block text-sm font-extrabold text-muted-rose">{classroom.code}</span>
              <h2 id={titleId} className="m-0 font-display text-2xl leading-tight font-extrabold">
                <span className="sr-only">Lớp {classroom.code}. </span>
                {classroom.name}
              </h2>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {shown.length > 0 && (
              <div aria-hidden="true" className="flex items-center">
                {shown.map((s, i) => (
                  <span
                    key={s.id}
                    className={`flex size-[34px] items-center justify-center rounded-full border-2 border-white text-xs font-extrabold ${i ? "-ml-2" : ""} ${AVATAR_TONES[i % AVATAR_TONES.length]}`}
                  >
                    {studentInitials(s.name)}
                  </span>
                ))}
                {students.length > shown.length && (
                  <span className="-ml-2 flex h-[34px] items-center rounded-full border-2 border-white bg-chip px-2.5 text-xs font-extrabold text-muted-rose">
                    +{students.length - shown.length}
                  </span>
                )}
              </div>
            )}
            <div className="flex flex-wrap gap-1.5">
              <Pill tone="rose">{students.length} học viên</Pill>
              <Pill tone="info">{exams.length ? `${exams.length} bộ đề` : "Chưa có bộ đề"}</Pill>
            </div>
          </div>

          {inUse && (
            <span id={`${titleId}-locked`} className="text-sm text-muted">
              Lớp đã có bộ đề nên không xóa được. Bạn vẫn thêm, đổi tên và xóa học viên chưa có bài nộp được.
            </span>
          )}

          {mode === "delete" && (
            <div
              role="alertdialog"
              aria-label={`Xóa lớp ${classroom.code}`}
              className="flex flex-wrap items-center gap-2 rounded-2xl bg-tint-2 px-4 py-3"
            >
              <span className="flex-[1_1_220px] font-bold text-pen">
                Xóa lớp {classroom.code} cùng {students.length} học viên? Không hoàn tác được.
              </span>
              <Button variant="primary" disabled={busy} onClick={remove}>
                {busy ? "Đang xóa…" : "Xóa lớp"}
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => setMode("view")}>
                Hủy
              </Button>
            </div>
          )}
          {error && (
            <p role="alert" className="m-0 font-bold text-pen">
              {error}
            </p>
          )}

          <div className="mt-auto flex flex-wrap items-center gap-2">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={rosterId}
              onClick={onToggle}
              className={`min-h-11 flex-[1_0_auto] whitespace-nowrap rounded-[14px] px-4 font-extrabold ${
                open ? "bg-classes text-white hover:bg-classes-dark" : "bg-tint-2 text-ink hover:bg-busy"
              }`}
            >
              Danh sách học viên ({students.length})
            </button>
            <Button variant="outline" onClick={() => setMode("edit")}>
              Sửa lớp<span className="sr-only"> {classroom.code}</span>
            </Button>
            <Button
              variant="ghost"
              disabled={inUse}
              aria-describedby={inUse ? `${titleId}-locked` : undefined}
              onClick={() => {
                setError(null);
                setMode("delete");
              }}
            >
              Xóa lớp<span className="sr-only"> {classroom.code}</span>
            </Button>
          </div>
        </>
      )}
    </section>
  );
}

/** Ô thêm một học viên. Báo trước khi tên đã có trong lớp, nhưng vẫn cho thêm nếu giáo viên bấm lần nữa. */
function AddStudent({ classroom, students, onAdded }: { classroom: Classroom; students: Student[]; onAdded: (s: Student[]) => void }) {
  const id = useId();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDuplicate, setConfirmDuplicate] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const clean = cleanName(name);
    if (!clean) return setError("Nhập tên học viên.");
    if (clean.length > MAX_NAME_LENGTH) return setError(`Tên dài tối đa ${MAX_NAME_LENGTH} ký tự.`);
    const duplicate = students.some((s) => nameKey(s.name) === nameKey(clean));
    if (duplicate && confirmDuplicate !== nameKey(clean)) {
      setConfirmDuplicate(nameKey(clean));
      return setError(`Lớp đã có học viên tên “${clean}”. Bấm Thêm lần nữa nếu đây là một bạn khác trùng tên.`);
    }
    setBusy(true);
    setError(null);
    try {
      onAdded(await api.addStudents(classroom.id, [clean]));
      setName("");
      setConfirmDuplicate(null);
      inputRef.current?.focus();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-1">
      <label htmlFor={`${id}-name`} className="pl-4 text-[15px] font-extrabold">
        Thêm học viên
      </label>
      <div className="flex flex-wrap gap-2.5">
        <div
          className={`flex h-12 min-w-0 flex-[1_1_240px] items-center gap-2.5 rounded-full bg-white px-4 text-muted focus-within:ring-2 focus-within:ring-pen ${error ? "ring-2 ring-pen" : ""}`}
        >
          <svg {...iconProps} width={20} height={20} className="flex-none">
            <circle cx="12" cy="8" r="4" />
            <path d="M4 21c1-4.5 4-6.5 8-6.5s7 2 8 6.5" />
          </svg>
          <input
            ref={inputRef}
            id={`${id}-name`}
            value={name}
            disabled={busy}
            autoComplete="off"
            placeholder="Họ và tên"
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${id}-error` : undefined}
            onChange={(e) => {
              setName(e.target.value);
              setError(null);
            }}
            className="h-full min-w-0 flex-1 border-0 bg-transparent text-base text-ink placeholder:text-[#7a6266] focus-visible:outline-none"
          />
        </div>
        <Button type="submit" variant="primary" className="min-h-12 rounded-full! px-6" disabled={busy}>
          {busy ? "Đang thêm…" : "Thêm"}
        </Button>
      </div>
      {error && (
        <span id={`${id}-error`} role="alert" className="pl-4 text-sm font-bold text-pen">
          {error}
        </span>
      )}
    </form>
  );
}

type RosterProps = {
  id: string;
  classroom: Classroom;
  students: Student[];
  onStudentsChanged: (students: Student[]) => void;
  onStudentDeleted: (studentId: string) => void;
};

/** Khung danh sách học viên của lớp đang mở: thêm từng bạn, nhập cả danh sách, đổi tên, xóa. */
export function ClassRoster({ id, classroom, students, onStudentsChanged, onStudentDeleted }: RosterProps) {
  const [importing, setImporting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  function added(list: Student[]) {
    onStudentsChanged(list);
    setNotice(list.length === 1 ? `Đã thêm ${list[0].name}.` : `Đã thêm ${list.length} học viên.`);
  }

  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className="flex flex-col gap-[18px] rounded-[26px] border-[1.5px] border-card-edge bg-white p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-baseline gap-x-2.5">
        <h2 id={`${id}-title`} className="m-0 font-display text-2xl font-extrabold">
          Học viên lớp {classroom.code}
        </h2>
        <span className="font-bold text-muted">{students.length} học viên</span>
      </div>
      {notice && (
        <p role="status" className="m-0 font-bold text-ok">
          {notice}
        </p>
      )}
      <div className="flex flex-wrap items-end gap-2.5 rounded-[20px] bg-tint-2 px-4 py-3.5">
        <div className="min-w-0 flex-[1_1_360px]">
          <AddStudent classroom={classroom} students={students} onAdded={added} />
        </div>
        {!importing && (
          <Button variant="outline" className="min-h-12 rounded-full! px-5" onClick={() => setImporting(true)}>
            Nhập danh sách
          </Button>
        )}
      </div>
      {importing && <RosterImport classroom={classroom} current={students} onAdded={added} onClose={() => setImporting(false)} />}
      {students.length ? (
        <ol
          aria-label={`Học viên lớp ${classroom.code}`}
          className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-x-3.5 gap-y-2 p-0"
        >
          {students.map((student, index) => (
            <StudentRow
              key={student.id}
              index={index}
              student={student}
              onRenamed={(s) => onStudentsChanged([s])}
              onDeleted={(studentId) => {
                onStudentDeleted(studentId);
                setNotice(`Đã xóa ${student.name}.`);
              }}
            />
          ))}
        </ol>
      ) : (
        <p className="m-0 text-muted">
          Lớp chưa có học viên. Thêm từng bạn, hoặc dán cả danh sách. AI dùng danh sách này để ghép bài làm với học viên.
        </p>
      )}
    </section>
  );
}
