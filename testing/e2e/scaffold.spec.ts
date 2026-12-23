import { expect, test } from "@playwright/test";

test("hiển thị trang khởi động InkGrade AI", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "InkGrade AI" })).toBeVisible();
});
