/**
 * Vẽ "ảnh chụp" tờ bài cho dữ liệu giả lập: chữ in của đề, chữ viết tay của học viên và
 * khung từng vùng chữ viết tay (bbox, tính bằng pixel của ảnh) như kết quả nhận diện thật.
 * Chỉ dùng trong bản giả lập. Ảnh thật do Backend cung cấp qua `pages[].image_url`.
 */
import type { BBox, Exam, ImageRegion } from "../../types";

export type PaperSpec = {
  /** Tên học viên viết ở đầu bài. */
  nameText: string;
  classCode: string;
  /** Chữ viết tay dưới từng câu, theo thứ tự câu in trên giấy. */
  answers: string[];
};

export type RenderedPaper = {
  url: string;
  /** Vùng chữ viết tay dưới từng câu, theo thứ tự câu in trên giấy. */
  answerRegions: ImageRegion[][];
  nameRegions: ImageRegion[];
};

const WIDTH = 1000;
const HEIGHT = 1414;
const LEFT = 92;
const RIGHT = WIDTH - 92;
const HAND_SIZE = 30;
const HAND_FONT = `${HAND_SIZE}px Mali, "Segoe Print", "Comic Sans MS", cursive`;
const PRINT_FONT = '600 24px Nunito, ui-sans-serif, system-ui, sans-serif';
const TITLE_FONT = '800 30px Nunito, ui-sans-serif, system-ui, sans-serif';
const INK = "rgba(29, 47, 128, 0.93)";

/** Số ngẫu nhiên có hạt giống, để cùng một bài luôn ra cùng một ảnh. */
function seededRandom(seed: string) {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i += 1) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), h | 1);
    h ^= h + Math.imul(h ^ (h >>> 7), h | 61);
    return ((h ^ (h >>> 14)) >>> 0) / 4294967296;
  };
}

async function fontsReady() {
  if (!document.fonts) return;
  const load = Promise.all([document.fonts.load(HAND_FONT), document.fonts.load(PRINT_FONT), document.fonts.load(TITLE_FONT)]).catch(() => undefined);
  await Promise.race([load, new Promise((resolve) => setTimeout(resolve, 1500))]);
}

type Cursor = { x: number; baseline: number };

/** Viết chữ in, tự xuống dòng. Trả về vị trí ngay sau chữ cuối. */
function writePrint(ctx: CanvasRenderingContext2D, text: string, start: Cursor, indent: number): Cursor {
  ctx.font = PRINT_FONT;
  ctx.fillStyle = "#1e1b19";
  let { x, baseline } = start;
  for (const token of text.split(/(\s+)/)) {
    if (!token) continue;
    const width = ctx.measureText(token).width;
    if (x + width > RIGHT && token.trim()) {
      x = indent;
      baseline += 36;
    }
    if (token.trim()) ctx.fillText(token, x, baseline);
    x += width;
  }
  return { x, baseline };
}

/** Viết tay từng từ, hơi lệch dòng như chữ thật. Mỗi dòng chữ là một vùng nhận diện. */
function writeHand(
  ctx: CanvasRenderingContext2D,
  text: string,
  start: Cursor,
  indent: number,
  random: () => number,
): { end: Cursor; boxes: BBox[] } {
  ctx.font = HAND_FONT;
  ctx.fillStyle = INK;
  const space = ctx.measureText(" ").width * 1.15;
  const boxes: BBox[] = [];
  let { x, baseline } = start;
  let lineStart = x;
  let lineEnd = x;

  const closeLine = () => {
    if (lineEnd > lineStart) {
      boxes.push({
        x: Math.round(lineStart - 10),
        y: Math.round(baseline - HAND_SIZE * 1.05),
        width: Math.round(lineEnd - lineStart + 20),
        height: Math.round(HAND_SIZE * 1.5),
      });
    }
  };

  for (const word of text.split(/\s+/).filter(Boolean)) {
    const width = ctx.measureText(word).width;
    if (x + width > RIGHT && lineEnd > lineStart) {
      closeLine();
      x = indent;
      baseline += 50;
      lineStart = x;
      lineEnd = x;
    }
    ctx.save();
    ctx.translate(x, baseline + (random() - 0.5) * 4);
    ctx.rotate((random() - 0.5) * 0.04);
    ctx.fillText(word, 0, 0);
    ctx.restore();
    lineEnd = x + width;
    x += width + space;
  }
  closeLine();
  return { end: { x: lineEnd, baseline }, boxes };
}

function paperBackground(ctx: CanvasRenderingContext2D, random: () => number) {
  // Mặt bàn, rồi tờ giấy hơi sáng ở giữa như ảnh chụp bằng điện thoại.
  ctx.fillStyle = "#5d4c45";
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  ctx.save();
  ctx.shadowColor = "rgba(0,0,0,.45)";
  ctx.shadowBlur = 24;
  ctx.shadowOffsetY = 6;
  const paper = ctx.createRadialGradient(WIDTH * 0.45, HEIGHT * 0.35, 80, WIDTH / 2, HEIGHT / 2, HEIGHT * 0.75);
  paper.addColorStop(0, "#fdfcf8");
  paper.addColorStop(1, "#e9e4d8");
  ctx.fillStyle = paper;
  ctx.fillRect(26, 22, WIDTH - 52, HEIGHT - 44);
  ctx.restore();
  for (let i = 0; i < 2600; i += 1) {
    ctx.fillStyle = `rgba(60,50,40,${0.02 + random() * 0.05})`;
    ctx.fillRect(30 + random() * (WIDTH - 60), 26 + random() * (HEIGHT - 52), 1.5, 1.5);
  }
}

function toRegions(boxes: BBox[]): ImageRegion[] {
  return boxes.map((bbox) => ({ pageNumber: 1, bbox }));
}

export async function renderPaper(exam: Exam, spec: PaperSpec, seed: string): Promise<RenderedPaper> {
  await fontsReady();
  const random = seededRandom(seed);
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas 2D is not available");
  ctx.textBaseline = "alphabetic";

  paperBackground(ctx, random);

  ctx.font = TITLE_FONT;
  ctx.fillStyle = "#1e1b19";
  ctx.fillText(exam.title.toUpperCase(), LEFT, 118);
  ctx.font = PRINT_FONT;
  const classLabel = `Class: ${spec.classCode}`;
  ctx.fillText(classLabel, RIGHT - ctx.measureText(classLabel).width, 118);

  const nameStart = writePrint(ctx, "Name:", { x: LEFT, baseline: 186 }, LEFT);
  ctx.strokeStyle = "rgba(40,35,30,.55)";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(nameStart.x + 8, 194);
  ctx.lineTo(560, 194);
  ctx.stroke();
  const name = writeHand(ctx, spec.nameText, { x: nameStart.x + 22, baseline: 184 }, nameStart.x + 22, random);

  ctx.strokeStyle = "#2a2522";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(LEFT, 226);
  ctx.lineTo(RIGHT, 226);
  ctx.stroke();

  const answerRegions: ImageRegion[][] = [];
  let baseline = 296;
  exam.questions.forEach((question, index) => {
    const answer = spec.answers[index] ?? "";
    const indent = LEFT + 30;
    const hint = question.hint ? ` ${question.hint}` : "";
    if (question.kind === "fill_blank") {
      const [before, after = ""] = question.prompt.split("___");
      const head = writePrint(ctx, `${question.number}. ${before}`, { x: LEFT, baseline }, indent);
      const written = writeHand(ctx, answer, { x: head.x + 14, baseline: head.baseline - 4 }, indent, random);
      const blankEnd = Math.max(head.x + 130, written.end.x + 14);
      ctx.strokeStyle = "rgba(40,35,30,.55)";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(head.x + 4, head.baseline + 6);
      ctx.lineTo(blankEnd, head.baseline + 6);
      ctx.stroke();
      const tail = writePrint(ctx, `${after.trimStart() ? " " : ""}${after.trimStart()}${hint}`, { x: blankEnd + 4, baseline: head.baseline }, indent);
      answerRegions.push(toRegions(written.boxes));
      baseline = tail.baseline + 82;
    } else {
      const head = writePrint(ctx, `${question.number}. ${question.prompt}${hint}`, { x: LEFT, baseline }, indent);
      const written = writeHand(ctx, answer, { x: indent, baseline: head.baseline + 58 }, indent, random);
      answerRegions.push(toRegions(written.boxes));
      baseline = Math.max(head.baseline + 58, written.end.baseline) + 86;
    }
  });

  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.86));
  if (!blob) throw new Error("Could not encode the sample page");
  return { url: URL.createObjectURL(blob), answerRegions, nameRegions: toRegions(name.boxes) };
}
