import { expect, test } from "@playwright/test";

test("đăng nhập giao diện giáo viên và xem kết quả nhận diện", async ({ page }) => {
  await page.route("**/api/cv/recognize", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postData()).toContain("free_form_handwritten_answers");
    expect(route.request().postData()).toContain("scan.png");
    expect(route.request().postData()).not.toMatch(/name="(?:original|metadata)"/);
    await route.fulfill({
      json: {
        result: {
          document_id: "test-document",
          status: "review_required",
          processing_errors: [],
          pages: [{
            page_id: "test-document:p1",
            page_number: 1,
            processing_errors: [],
            review_reasons: [],
            ocr_lines: [],
            questions: [{
              candidate_id: "test-document:p1:q1",
              question_id: "1",
              question_text: null,
              raw_recognized_answer: "The student answer",
              resolved_prediction: { answer_state: "answered", selected_options: [], canceled_options: [], ambiguous_options: [] },
              review_reasons: [],
            }],
          }],
        },
        previews: [],
      },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Dùng tài khoản thử" }).click();
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await page.getByRole("link", { name: "Nhận diện", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Nhận diện bài làm" })).toBeVisible();
  await page.getByLabel("Mã đề").fill("test-exam");
  await page.getByLabel("Tệp bài làm").setInputFiles({ name: "scan.png", mimeType: "image/png", buffer: Buffer.from("test") });
  await page.getByRole("button", { name: "Chạy nhận diện" }).click();
  await expect(page.getByRole("heading", { name: "Kết quả OCR cần kiểm tra" })).toBeVisible();
  await expect(page.getByText("The student answer", { exact: true })).toBeVisible();
});
