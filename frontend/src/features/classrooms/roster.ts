/**
 * Đọc danh sách học viên giáo viên dán vào hoặc chọn từ tệp: mỗi dòng một tên, hoặc tệp CSV
 * xuất từ bảng tính (lấy ô đầu tiên có chữ cái của mỗi dòng, bỏ cột số thứ tự).
 */

export const MAX_IMPORT = 200;
export const MAX_NAME_LENGTH = 100;

/** Gộp khoảng trắng và chuẩn hóa Unicode để tên gõ trên máy khác nhau vẫn so khớp được. */
export function cleanName(name: string): string {
  return name.normalize("NFC").replace(/\s+/g, " ").trim();
}

/** Khóa so trùng tên: không phân biệt hoa thường. */
export function nameKey(name: string): string {
  return cleanName(name).toLocaleLowerCase("vi");
}

const HAS_LETTER = /\p{L}/u;
/** Ô tiêu đề thường gặp ở dòng đầu bảng tính. */
const HEADER_CELL = /^(stt|tt|số thứ tự|no\.?|#|họ\s*(và|&)?\s*tên|tên|tên\s*học\s*viên|học\s*viên|full\s*name|name|student(\s*name)?)$/iu;
const NUMBERING = /^\s*\d+\s*[.)\-–:]\s*/;

function splitLine(line: string): string[] {
  const delimiter = line.includes("\t") ? "\t" : line.includes(";") && !line.includes(",") ? ";" : ",";
  const cells: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < line.length; i += 1) {
    const char = line[i];
    if (quoted) {
      if (char === '"' && line[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        cell += char;
      }
    } else if (char === '"') {
      quoted = true;
    } else if (char === delimiter) {
      cells.push(cell);
      cell = "";
    } else {
      cell += char;
    }
  }
  cells.push(cell);
  return cells;
}

/** Tên đọc được, theo thứ tự dòng. Dòng trống, dòng tiêu đề và dòng không có chữ bị bỏ. */
export function parseRoster(text: string): string[] {
  const names: string[] = [];
  text
    .replace(/^\uFEFF/, "")
    .split(/\r?\n/)
    .forEach((line, index) => {
      if (!line.trim()) return;
      const cells = splitLine(line);
      if (index === 0 && cells.some((c) => HEADER_CELL.test(cleanName(c)))) return;
      const cell = cells.find((c) => HAS_LETTER.test(c));
      if (!cell) return;
      const name = cleanName(cell.replace(NUMBERING, ""));
      if (name) names.push(name);
    });
  return names;
}

export type RosterPreview = {
  /** Tên sẽ thêm, theo thứ tự dán. */
  toAdd: string[];
  /** Tên đã có trong lớp, bị bỏ qua. */
  existing: string[];
  /** Tên lặp lại trong chính danh sách dán, chỉ giữ lần đầu. */
  repeated: string[];
  /** Tên dài quá giới hạn, bị bỏ qua. */
  tooLong: string[];
};

export function previewRoster(names: string[], currentNames: string[]): RosterPreview {
  const current = new Set(currentNames.map(nameKey));
  const seen = new Set<string>();
  const preview: RosterPreview = { toAdd: [], existing: [], repeated: [], tooLong: [] };
  for (const name of names) {
    const key = nameKey(name);
    if (name.length > MAX_NAME_LENGTH) preview.tooLong.push(name);
    else if (current.has(key)) preview.existing.push(name);
    else if (seen.has(key)) preview.repeated.push(name);
    else {
      seen.add(key);
      preview.toAdd.push(name);
    }
  }
  return preview;
}
