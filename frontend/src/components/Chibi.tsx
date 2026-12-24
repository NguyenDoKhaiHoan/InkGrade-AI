/*
 * Nhân vật chibi minh họa của InkGrade AI, vẽ bằng SVG để không cần file ảnh.
 * Chỉ để trang trí: luôn aria-hidden, nội dung chính phải có chữ riêng.
 */

const INK = "#2b1519";
const SKIN = "#ffe3d6";
const CHEEK = "#f4a1ad";

const outline = {
  stroke: INK,
  strokeWidth: 4,
  strokeLinejoin: "round",
  strokeLinecap: "round",
} as const;

type ChibiProps = { className?: string };

/** Đổi màu áo cô giáo và giọt mực của Inky khi đặt trên nền cùng màu (ví dụ banner đỏ). */
type ColorProps = { accent?: string };

/** Cô giáo đeo kính, cầm bút đỏ. */
export function TeacherChibi({ className, accent = "#b3142b" }: ChibiProps & ColorProps) {
  return (
    <svg viewBox="0 0 220 260" className={className} aria-hidden="true" focusable="false">
      <g {...outline}>
        <path d="M56 256 C56 200 78 168 110 168 C142 168 164 200 164 256 Z" fill={accent} />
        <path d="M90 170 L110 198 L130 170 Z" fill="#fff" />
        <circle cx="110" cy="34" r="22" fill="#4a2a22" />
        <ellipse cx="110" cy="106" rx="78" ry="72" fill="#4a2a22" />
        <ellipse cx="110" cy="114" rx="64" ry="60" fill={SKIN} />
        <path
          d="M46 108 C46 64 76 42 112 42 C148 42 174 66 174 106 C148 100 128 86 116 64 C104 88 78 102 46 108 Z"
          fill="#4a2a22"
        />
        <circle cx="86" cy="122" r="17" fill="none" strokeWidth={3.5} />
        <circle cx="134" cy="122" r="17" fill="none" strokeWidth={3.5} />
        <path d="M103 121 L117 121" fill="none" strokeWidth={3.5} />
        <path d="M100 150 Q110 159 120 150" fill="none" strokeWidth={3.5} />
        <rect x="160" y="148" width="12" height="58" rx="4" fill="#b3142b" transform="rotate(28 166 177)" />
        <circle cx="155" cy="203" r="13" fill={SKIN} />
      </g>
      <ellipse cx="86" cy="123" rx="6" ry="8" fill={INK} />
      <circle cx="88" cy="120" r="2.2" fill="#fff" />
      <ellipse cx="134" cy="123" rx="6" ry="8" fill={INK} />
      <circle cx="136" cy="120" r="2.2" fill="#fff" />
      <ellipse cx="70" cy="146" rx="9" ry="5" fill={CHEEK} />
      <ellipse cx="150" cy="146" rx="9" ry="5" fill={CHEEK} />
    </svg>
  );
}

/** Robot AI "Inky": màn hình mặt cười, ăng-ten giọt mực đỏ. */
export function RobotChibi({ className, accent = "#b3142b" }: ChibiProps & ColorProps) {
  return (
    <svg viewBox="0 0 200 220" className={className} aria-hidden="true" focusable="false">
      <g {...outline}>
        <path d="M58 216 C58 180 76 158 100 158 C124 158 142 180 142 216 Z" fill="#fff" />
        <circle cx="100" cy="188" r="10" fill="#f0b3bc" />
        <path d="M100 42 L100 22" fill="none" />
        <path d="M100 4 C110 16 112 24 100 26 C88 24 90 16 100 4 Z" fill={accent} />
        <rect x="16" y="84" width="18" height="34" rx="9" fill="#f0b3bc" />
        <rect x="166" y="84" width="18" height="34" rx="9" fill="#f0b3bc" />
        <rect x="28" y="42" width="144" height="118" rx="42" fill="#fff" />
        <rect x="48" y="62" width="104" height="70" rx="26" fill={INK} />
      </g>
      <path
        d="M68 100 Q79 86 90 100 M110 100 Q121 86 132 100"
        fill="none"
        stroke="#f7c9cf"
        strokeWidth={5}
        strokeLinecap="round"
      />
      <path d="M92 114 Q100 121 108 114" fill="none" stroke="#f7c9cf" strokeWidth={4} strokeLinecap="round" />
      <ellipse cx="62" cy="144" rx="9" ry="4.5" fill={CHEEK} />
      <ellipse cx="138" cy="144" rx="9" ry="4.5" fill={CHEEK} />
    </svg>
  );
}

/** Chỉ phần đầu của Inky, dùng làm huy hiệu nhỏ (ví dụ trên ô đăng nhập). */
export function RobotFace({ className }: ChibiProps) {
  return (
    <svg viewBox="20 30 160 140" className={className} aria-hidden="true" focusable="false">
      <g stroke={INK} strokeWidth={5} strokeLinejoin="round">
        <rect x="28" y="42" width="144" height="118" rx="42" fill="#fff" />
        <rect x="48" y="62" width="104" height="70" rx="26" fill={INK} />
      </g>
      <path
        d="M68 100 Q79 86 90 100 M110 100 Q121 86 132 100"
        fill="none"
        stroke="#f7c9cf"
        strokeWidth={6}
        strokeLinecap="round"
      />
      <ellipse cx="62" cy="146" rx="9" ry="5" fill={CHEEK} />
      <ellipse cx="138" cy="146" rx="9" ry="5" fill={CHEEK} />
    </svg>
  );
}
