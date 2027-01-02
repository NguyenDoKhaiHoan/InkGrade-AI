import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const credentials = process.env.INKGRADE_LIVE_CREDENTIALS;
const sample = process.env.INKGRADE_LIVE_SAMPLE;
const original = process.env.INKGRADE_LIVE_ORIGINAL;
const evidence = process.env.INKGRADE_LIVE_EVIDENCE;
const notebook = process.env.INKGRADE_LIVE_NOTEBOOK;
const mcq = process.env.INKGRADE_LIVE_MCQ;
const mcqOriginal = process.env.INKGRADE_LIVE_MCQ_ORIGINAL;

test.use({ trace: "retain-on-failure", screenshot: "only-on-failure" });

async function login(page: Page) {
  const [email, password] = readFileSync(credentials!, "utf-8").trim().split(/\r?\n/);
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Trợ lý chấm bài" })).toBeVisible({ timeout: 20000 });
}

async function attach(page: Page, submission: string, original?: string) {
  await page.getByLabel("Tệp đính kèm").setInputFiles(original ? [submission, original] : submission);
  if (!original) return;
  const fileName = original.split(/[\\/]/).pop()!;
  const role = page.getByLabel(`Vai trò ${fileName}`, { exact: true });
  await role.last().selectOption("original");
}

async function receiveOcr(page: Page) {
  await expect(page.getByRole("heading", { name: "Đối chiếu OCR" })).toBeVisible({ timeout: 300000 });
}

async function enterRubric(page: Page, description: string, reference = "") {
  await page.getByLabel("Tiêu chí 1", { exact: true }).fill(description);
  await page.getByLabel("Đáp án mẫu, mỗi dòng một phương án").fill(reference);
  await page.getByRole("button", { name: "Xác nhận rubric", exact: true }).click();
  await page.getByRole("button", { name: "Phân tích câu", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Nhận xét tham khảo" })).toBeVisible();
}

test("workspace gửi bằng Enter và xóa tin nhắn đã gửi", async ({ page }) => {
  test.skip(!credentials, "Requires a local backend and teacher account");
  await login(page);
  const editor = page.getByLabel("Tin nhắn cho InkGrade");
  await editor.fill("Dòng một kiểm tra phím tắt");
  await editor.dispatchEvent("keydown", { key: "Enter", isComposing: true });
  await editor.press("Shift+Enter");
  await page.keyboard.insertText("Dòng hai");
  await expect(editor).toHaveValue("Dòng một kiểm tra phím tắt\nDòng hai");
  await expect(page).toHaveURL(/\/workspace$/);
  await editor.press("Enter");

  const sent = page.locator("article.ws-teacher").filter({ hasText: "Dòng một kiểm tra phím tắt" });
  await expect(sent).toBeVisible();
  await expect(editor).toHaveValue("");
  await sent.getByRole("button", { name: "Xóa tin nhắn" }).click();
  await expect(sent).toHaveCount(0);
  await expect(page.getByText("Đã xóa tin nhắn.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Hội thoại mới", { exact: true }).first()).toBeVisible();
  await expect(sent).toHaveCount(0);

  await page.getByRole("button", { name: "Xóa hội thoại", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Xóa", exact: true }).click();
  await expect(page).toHaveURL(/\/workspace$/);
});

test("workspace xóa ngay nội dung ô nhập khi bấm Gửi", async ({ page }) => {
  test.skip(!credentials, "Requires a local backend and teacher account");
  await login(page);
  const editor = page.getByLabel("Tin nhắn cho InkGrade");
  const send = page.getByRole("button", { name: "Gửi", exact: true });
  const message = "Kiểm tra ô nhập khi bấm nút Gửi";
  let releaseRequest!: () => void;
  const pendingRequest = new Promise<void>(resolve => { releaseRequest = resolve; });
  await page.route("**/api/conversations/*/messages", async route => {
    await pendingRequest;
    await route.fulfill({ status: 503, json: { detail: "Gửi thất bại trong lượt thử" } });
  }, { times: 1 });

  await editor.fill(message);
  await send.click();
  try {
    await expect(editor).toHaveValue("");
    await expect(editor).toBeFocused();
  } finally {
    releaseRequest();
  }
  await expect(editor).toHaveValue(message);

  let releaseRetry!: () => void;
  const pendingRetry = new Promise<void>(resolve => { releaseRetry = resolve; });
  await page.route("**/api/conversations/*/messages", async route => {
    await pendingRetry;
    await route.continue();
  }, { times: 1 });
  await send.click();
  const nextDraft = "Tin nhắn đang soạn tiếp";
  try {
    await expect(editor).toHaveValue("");
    await editor.fill(nextDraft);
  } finally {
    releaseRetry();
  }
  await expect(page.locator("article.ws-teacher").getByText(message, { exact: true })).toBeVisible();
  await expect(editor).toHaveValue(nextDraft);

  await page.getByRole("button", { name: "Xóa hội thoại", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Xóa", exact: true }).click();
  await expect(page).toHaveURL(/\/workspace$/);
});

test("workspace nhận ảnh thật, lưu bản chép, rubric và đánh giá độc lập", async ({ page }) => {
  test.skip(!credentials || !sample, "Requires a local backend and permitted sample image");
  test.setTimeout(420000);
  await login(page);
  if (evidence) await page.screenshot({ path: `${evidence}/workspace-empty-1440.png`, fullPage: true });
  await attach(page, sample!, original);
  await page.getByLabel("Tin nhắn cho InkGrade").fill("Nhận dạng bài làm và phân tích theo rubric.");
  await page.getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(page.getByRole("button", { name: "Hủy xử lý", exact: true })).toBeVisible();
  await receiveOcr(page);
  await expect(page.getByLabel("Bản chép đã đối chiếu")).not.toHaveValue("");
  await page.getByLabel("Bản chép đã đối chiếu").fill("Every Wednesday");
  await page.getByRole("button", { name: "Xác nhận bản chép", exact: true }).click();
  await enterRubric(page, "Trả lời đúng thời gian", "Every Wednesday");
  await page.getByRole("button", { name: "Chỉnh rubric", exact: true }).click();
  await enterRubric(page, "Nêu rõ ngày trong tuần", "Every Wednesday");
  await expect(page.getByText(/Rubric phiên bản 2 · Xử lý cục bộ/i)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Đánh giá độc lập của giáo viên" })).toBeVisible();
  await page.getByLabel(/Điểm do giáo viên nhập/).fill("0.75");
  await page.getByLabel("Nhận xét của giáo viên", { exact: true }).fill("Giáo viên đã kiểm tra độc lập.");
  await page.getByRole("button", { name: "Lưu đánh giá trong hội thoại", exact: true }).click();
  await expect(page.getByText(/Đánh giá đã lưu trong hội thoại/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Đánh giá đã lưu trong hội thoại/)).toBeVisible();
  await expect(page.getByLabel("Bản chép đã đối chiếu")).toHaveValue("Every Wednesday");
  await page.getByLabel("Tin nhắn cho InkGrade").fill("Chỉ ra bằng chứng của câu này.");
  await page.getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(page.getByText(/Bằng chứng đã lưu/)).toBeVisible();
  for (const width of [1440, 1280, 768, 390]) {
    await page.setViewportSize({ width, height: 960 });
    await expect(page.getByRole("heading", { name: "Trợ lý chấm bài" })).toBeVisible();
    const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth+1);
    expect(fits, `No horizontal overflow at ${width}px`).toBeTruthy();
    if (evidence) await page.screenshot({ path: `${evidence}/workspace-review-${width}.png`, fullPage: true });
  }
  await page.getByRole("button", { name: "Giao diện tối", exact: true }).click();
  await expect(page.getByRole("main")).toHaveClass(/ws-dark/);
  if (evidence) await page.screenshot({ path: `${evidence}/workspace-dark-390.png`, fullPage: true });
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page.getByRole("button", { name: "Đăng nhập", exact: true })).toBeVisible();
});

test("workspace duyệt bài viết tự do không gửi đề gốc", async ({ page }) => {
  test.skip(!credentials || !notebook, "Requires a permitted handwritten sample");
  test.setTimeout(380000);
  await login(page);
  await attach(page, notebook!);
  await page.getByRole("button", { name: "Nhận diện", exact: true }).click();
  await receiveOcr(page);
  await expect(page.getByLabel("Bản chép đã đối chiếu")).not.toHaveValue("");
  await page.getByLabel("Số câu", { exact: true }).fill("7");
  await page.getByRole("button", { name: "Xác nhận bản chép", exact: true }).click();
  await enterRubric(page, "Nêu một lợi ích và giải thích bằng ví dụ");
  await page.reload();
  await expect(page.getByLabel("Số câu", { exact: true })).toHaveValue("7");
  await page.getByLabel("Tin nhắn cho InkGrade").fill("Chỉ ra bằng chứng của câu 7.");
  await page.getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(page.getByText(/Bằng chứng đã lưu/)).toBeVisible();
  if (evidence) await page.screenshot({ path: `${evidence}/workspace-notebook.png`, fullPage: true });
});

test("workspace đọc dấu trắc nghiệm và giữ câu mơ hồ để duyệt", async ({ page }) => {
  test.skip(!credentials || !mcq || !mcqOriginal, "Requires a permitted eight-question MCQ control pair");
  test.setTimeout(380000);
  await login(page);
  await attach(page, mcq!, mcqOriginal);
  await page.getByLabel("Chế độ OCR").selectOption("multiple_choice");
  await page.getByRole("button", { name: "Nhận diện", exact: true }).click();
  await receiveOcr(page);
  const candidates = page.getByRole("combobox", { name: "Vùng trả lời", exact: true });
  await expect(candidates.locator("option")).toHaveCount(8);
  const statuses = new Set<string>();
  const values = await candidates.locator("option").evaluateAll(options => options.map(option => (option as HTMLOptionElement).value));
  for (const value of values) {
    await candidates.selectOption(value);
    statuses.add(await page.getByRole("combobox", { name: "Trạng thái", exact: true }).inputValue());
  }
  expect(statuses).toEqual(new Set(["answered", "ambiguous", "multiple_selected", "blank"]));
  await candidates.selectOption(values[0]);
  const selected = page.getByRole("group", { name: "Đã chọn", exact: true });
  await expect(selected.getByRole("checkbox", { name: "C", exact: true })).toBeChecked();
  const canceled = page.getByRole("group", { name: "Đã gạch", exact: true });
  await expect(canceled.getByRole("checkbox")).toHaveCount(4);
  await canceled.getByRole("checkbox", { name: "D", exact: true }).check();
  await page.getByRole("button", { name: "Xác nhận bản chép", exact: true }).click();
  await enterRubric(page, "Đối chiếu một câu của bộ kiểm soát", "C");
  await expect(page.getByText("Điểm đối chiếu đáp án")).toContainText("1");
  await page.reload();
  await expect(canceled.getByRole("checkbox", { name: "D", exact: true })).toBeChecked();
  if (evidence) await page.screenshot({ path: `${evidence}/workspace-mcq.png`, fullPage: true });
});

test("workspace báo tệp sai định dạng và đọc thống kê từ backend", async ({ page }) => {
  test.skip(!credentials || !sample, "Requires a local backend and permitted sample image");
  test.setTimeout(60000);
  await login(page);
  const setup = page.locator("summary").filter({ hasText: /Cấu hình OpenAI|OpenAI đã cấu hình/ });
  await setup.click();
  await expect(page.getByText("backend/.env", { exact: true })).toBeVisible();
  if (process.env.INKGRADE_EXPECT_OPENAI === "true") {
    await expect(setup).toContainText("OpenAI đã cấu hình");
  }
  await setup.click();
  await page.getByLabel("Tệp đính kèm").setInputFiles({
    name: "unsupported.csv", mimeType: "text/csv", buffer: Buffer.from("answer,score"),
  });
  await expect(page.getByRole("alert")).toContainText("unsupported.csv");
  await attach(page, sample!);
  const name = sample!.split(/[\\/]/).pop()!;
  await page.getByRole("button", { name: `Bỏ ${name}`, exact: true }).click();
  await expect(page.getByRole("button", { name: "Nhận diện", exact: true })).toBeDisabled();
  await page.getByRole("link", { name: "Xem thống kê", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Thống kê chấm bài", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Phân bố điểm xác nhận", exact: true })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
