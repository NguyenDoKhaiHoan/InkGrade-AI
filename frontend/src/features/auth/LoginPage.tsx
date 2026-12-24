import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { Button } from "../../components/Button";
import { RobotChibi, RobotFace, TeacherChibi } from "../../components/Chibi";
import { errorMessage } from "../../services/errors";
import { demoAccount } from "../../services/api";
import { useSession } from "../../stores/session";

const demo = demoAccount;

type FieldErrors = { email?: string; password?: string };

/** Ô nhập dạng viên thuốc: viền đỏ khi đang gõ hoặc khi có lỗi. */
const fieldClass = (invalid: boolean, hasButton = false) =>
  `flex h-[52px] items-center gap-2.5 rounded-full bg-tint-2 pl-[18px] ${hasButton ? "pr-1" : "pr-[18px]"} text-muted focus-within:ring-2 focus-within:ring-pen ${invalid ? "ring-2 ring-pen" : ""}`;

const inputClass =
  "h-full min-w-0 flex-1 border-0 bg-transparent text-base text-ink placeholder:text-[#7a6266] focus-visible:outline-none";

export function LoginPage() {
  const { teacher, login, expired } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (teacher) return <Navigate to={from} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const errors: FieldErrors = {};
    if (!email.trim()) errors.email = "Nhập email.";
    else if (!/^\S+@\S+\.\S+$/.test(email.trim())) errors.email = "Email chưa đúng định dạng.";
    if (!password) errors.password = "Nhập mật khẩu.";
    setFieldErrors(errors);
    setError(null);
    if (errors.email || errors.password) return;

    setBusy(true);
    try {
      await login(email, password);
      navigate(from, { replace: true });
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }


  return (
    <main id="noi-dung" className="relative flex min-h-screen flex-wrap overflow-hidden">
      {/* Mặt bàn chạy hết chiều ngang khi hai cột nằm cạnh nhau. */}
      <div aria-hidden="true" className="absolute inset-x-0 bottom-0 hidden h-14 border-t-4 border-ink bg-[#e9a9b3] min-[980px]:block" />
      <section className="flex min-w-0 flex-[1_1_560px] flex-col gap-5 px-6 pt-8 sm:px-14 sm:pt-11">
        <div className="flex items-center gap-2.5">
          <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden="true" focusable="false">
            <rect width="32" height="32" rx="9" fill="#2b1519" />
            <path
              d="M8 17 L14 23 L25 10"
              fill="none"
              stroke="#f7c9cf"
              strokeWidth={4}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className="text-[22px] font-extrabold">InkGrade AI</span>
        </div>
        <h1 className="mt-3 mb-0 max-w-[540px] font-display text-[36px] leading-[1.12] font-extrabold tracking-[-0.5px] sm:text-[50px]">
          Chấm bài viết tay,
          <br className="hidden sm:inline" /> nhẹ tay hơn mỗi ngày.
        </h1>
        <p className="m-0 max-w-[460px] text-lg text-muted">
          AI đọc bài và đề xuất điểm. Bạn xem lại, sửa và chốt điểm cuối cùng.
        </p>
        <DeskScene />
      </section>

      <section className="relative flex min-w-0 flex-[1_1_420px] items-center justify-center px-6 pt-16 pb-10 sm:px-14 sm:pb-12">
        <div className="relative w-full max-w-[420px]">
          <div className="absolute -top-10 left-1/2 z-10 flex h-[84px] w-[84px] -translate-x-1/2 items-center justify-center rounded-full border-[6px] border-blush bg-white">
            <RobotFace className="block w-[58px]" />
          </div>

          <div className="box-border rounded-[32px] bg-white px-6 pt-14 pb-7 shadow-[0_24px_50px_-24px_rgba(179,20,43,0.45)] sm:px-8">
            <div className="text-center">
              <h2 className="m-0 font-display text-[32px] leading-[1.1] font-extrabold">Đăng nhập</h2>
              <p className="mt-1 mb-0 text-muted">Inky đang chờ bạn chấm bài cùng.</p>
            </div>

            <form noValidate onSubmit={onSubmit} className="mt-5 flex flex-col gap-3.5">
              <div className="flex flex-col gap-1.5">
                <label htmlFor="email" className="pl-[18px] text-[15px] font-bold">
                  Email
                </label>
                <div className={fieldClass(Boolean(fieldErrors.email))}>
                  <MailIcon />
                  <input
                    id="email"
                    type="email"
                    autoComplete="username"
                    placeholder="ten@truong.edu.vn"
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      setFieldErrors((f) => ({ ...f, email: undefined }));
                    }}
                    aria-invalid={Boolean(fieldErrors.email)}
                    aria-describedby={fieldErrors.email ? "email-error" : undefined}
                    className={inputClass}
                  />
                </div>
                {fieldErrors.email && (
                  <span id="email-error" className="pl-[18px] text-sm font-bold text-pen">
                    {fieldErrors.email}
                  </span>
                )}
              </div>
              <div className="flex flex-col gap-1.5">
                <label htmlFor="password" className="pl-[18px] text-[15px] font-bold">
                  Mật khẩu
                </label>
                <div className={fieldClass(Boolean(fieldErrors.password), true)}>
                  <LockIcon />
                  <input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      setFieldErrors((f) => ({ ...f, password: undefined }));
                    }}
                    aria-invalid={Boolean(fieldErrors.password)}
                    aria-describedby={fieldErrors.password ? "password-error" : undefined}
                    className={inputClass}
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                    aria-controls="password"
                    aria-pressed={showPassword}
                    onClick={() => setShowPassword((v) => !v)}
                    className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted hover:bg-white hover:text-ink"
                  >
                    <EyeIcon off={showPassword} />
                  </button>
                </div>
                {fieldErrors.password && (
                  <span id="password-error" className="pl-[18px] text-sm font-bold text-pen">
                    {fieldErrors.password}
                  </span>
                )}
              </div>
              {expired && !error && (
                <p role="status" className="m-0 rounded-2xl bg-tint px-4 py-2.5 font-bold">
                  Phiên đăng nhập đã hết hạn. Đăng nhập lại để tiếp tục.
                </p>
              )}
              {error && (
                <p role="alert" className="m-0 rounded-2xl bg-tint-2 px-4 py-2.5 font-bold text-pen">
                  {error}
                </p>
              )}
              <Button
                type="submit"
                variant="primary"
                className="mt-2 min-h-[52px] rounded-full! text-[17px] font-extrabold"
                disabled={busy}
              >
                {busy ? "Đang đăng nhập…" : "Đăng nhập"}
              </Button>
            </form>

            {demo && (
              <div className="mt-4 flex flex-col items-center gap-1 text-center">
                <button
                  type="button"
                  onClick={() => {
                    setEmail(demo.email);
                    setPassword(demo.password);
                    setFieldErrors({});
                  }}
                  className="min-h-10 rounded-full border-[1.5px] border-dashed border-[#e3a9b3] px-4 text-sm font-bold text-muted-rose hover:border-pen hover:text-pen"
                >
                  Dùng tài khoản thử
                </button>
                <span className="text-xs text-muted">
                  {demo.email} / {demo.password}
                </span>
              </div>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}

/** Cảnh bàn chấm bài: cô giáo, robot Inky và chồng bài đã chấm. Chỉ để trang trí. */
function DeskScene() {
  return (
    <div aria-hidden="true" className="relative hidden min-h-[340px] flex-[1_0_340px] md:block">
      <div className="absolute -right-14 bottom-0 -left-14 h-14 border-t-4 border-ink bg-[#e9a9b3] min-[980px]:hidden" />
      <TeacherChibi className="absolute bottom-10 left-0 block w-[220px]" />
      <RobotChibi className="absolute bottom-11 left-[226px] block w-40" />
      <div className="absolute bottom-[266px] left-[290px] rounded-[14px] border-2 border-ink bg-white px-3 py-2 font-pen text-[15px] font-medium whitespace-nowrap">
        Bài 12 mình gợi ý 8,5 điểm nha!
      </div>
      <div className="absolute bottom-[52px] left-[410px] h-[190px] w-[150px]">
        <div className="absolute inset-0 rotate-[7deg] rounded-md border-2 border-ink bg-white" />
        <div className="absolute inset-0 -rotate-[4deg] rounded-md border-2 border-ink bg-tint" />
        <div className="absolute inset-0 box-border rounded-md border-2 border-ink bg-white bg-[repeating-linear-gradient(transparent_0_17px,#ecd3d7_17px_18px)] px-3 py-3.5">
          <svg viewBox="0 0 40 40" className="h-[34px] w-[34px]" focusable="false">
            <path
              d="M6 22 L16 32 L36 6"
              stroke="#b3142b"
              strokeWidth={5}
              fill="none"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <div className="absolute right-2.5 bottom-3 flex h-[58px] w-[58px] -rotate-[10deg] items-center justify-center rounded-full border-[3px] border-pen font-hand text-2xl text-pen">
            8,5
          </div>
        </div>
      </div>
    </div>
  );
}

const iconProps = {
  viewBox: "0 0 24 24",
  width: 20,
  height: 20,
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
  focusable: false,
} as const;

function MailIcon() {
  return (
    <svg {...iconProps} className="shrink-0">
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <path d="m3 7 9 6 9-6" />
    </svg>
  );
}

function LockIcon() {
  return (
    <svg {...iconProps} className="shrink-0">
      <rect x="4" y="11" width="16" height="10" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg {...iconProps}>
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
      <circle cx="12" cy="12" r="3" />
      {off && <path d="M4 4l16 16" />}
    </svg>
  );
}
