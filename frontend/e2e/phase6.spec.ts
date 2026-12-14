import { devices, expect, test, type Page } from "@playwright/test";

/**
 * Phase 6 — the guided judge demonstration, end to end through the real UI on the isolated test stack
 * (scripts/e2e.sh runs the API with DEMO_MODE=true). Every number shown comes from the seeded, clearly labelled
 * synthetic records; the tour advances only on real events (preview produced, transaction saved, answer received).
 */
const SHOTS = "../docs/screenshots/phase6";

test.use({ deviceScaleFactor: 2 });
test.describe.configure({ mode: "serial" });

async function shot(page: Page, name: string, fullPage = false) {
  await page.waitForTimeout(1000);
  const vp = page.viewportSize()!;
  if (fullPage) {
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    if (h > vp.height) { await page.setViewportSize({ width: vp.width, height: Math.min(h, 7000) }); await page.waitForTimeout(800); }
    await page.evaluate(() => window.scrollTo(0, 0));
  }
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  if (fullPage) await page.setViewportSize(vp);
}

const tourAt = (page: Page, key: string) => expect(page.getByTestId("demo-tour")).toHaveAttribute("data-step", key, { timeout: 20_000 });
const noOverflow = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);

test("judge journey: 11 guided steps from the dashboard to the regional economy (desktop)", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByTestId("landing-demo").click();
  await expect(page).toHaveURL(/\/demo$/);
  await expect(page.getByTestId("demo-synthetic")).toBeVisible();
  for (const a of ["umsalem", "aisha", "maryam"]) await expect(page.getByTestId(`demo-profile-${a}`)).toBeVisible();
  await expect(page.getByText("لا دخول بنقرة واحدة للمدير", { exact: false })).toBeVisible();
  await shot(page, "01-demo-start", true);

  // 1. dashboard
  await page.getByTestId("demo-start-umsalem").click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByTestId("kpis")).toBeVisible();
  await tourAt(page, "dashboard");
  await expect(page.getByTestId("tour-counter")).toHaveText("الخطوة 1 من 11");
  await expect(page.getByTestId("tour-engine")).toContainText("وضع القواعد المحلي");
  await shot(page, "02-step1-dashboard");

  // 2-3. record in Omani Arabic -> extracted preview (nothing saved yet)
  await page.getByTestId("tour-next").click();
  await tourAt(page, "record");
  await expect(page.getByTestId("tour-phrase")).toContainText("بعت ٤ علب حلوى عمانية");
  await page.getByTestId("tour-action").click();
  await expect(page).toHaveURL(/\/app\/assistant/);
  await tourAt(page, "extracted");
  const card = page.getByTestId("txn-preview").last();
  await expect(card).toContainText("حلوى عمانية");
  await expect(card).toContainText("18.000");
  await expect(page.getByTestId("pulse-sales")).toBeVisible();
  const salesBefore = await page.getByTestId("pulse-sales").innerText();
  await expect(page.getByTestId("pulse-sales-delta")).toHaveCount(0);           // not saved yet
  await shot(page, "03-step3-extracted");

  // 4-5. confirm -> the ledger figures update immediately, with the real difference
  await page.getByTestId("tour-next").click();
  await tourAt(page, "confirm");
  await card.getByTestId("pv-confirm").click();
  await tourAt(page, "updated");
  await expect(page.getByTestId("pulse-sales-delta")).toContainText("18.000");
  expect(await page.getByTestId("pulse-sales").innerText()).not.toEqual(salesBefore);
  await shot(page, "04-step5-updated");

  // 6-7. ask about the month -> data-backed analysis from deterministic tools
  await page.getByTestId("tour-next").click();
  await tourAt(page, "ask");
  await page.getByTestId("tour-action").click();
  await tourAt(page, "analysis");
  await expect(page.getByTestId("msg-assistant").last()).toContainText("وضع مشروعك هذا الشهر");
  await expect(page.getByTestId("step-compute")).toHaveAttribute("data-status", "done");
  await shot(page, "05-step7-analysis");

  // 8. proactive risk / opportunity with evidence
  await page.getByTestId("tour-next").click();
  await tourAt(page, "proactive");          // "Next" opens the step's page directly
  await expect(page).toHaveURL(/\/app\/insights$/);
  await expect(page.getByText("مصاريف التغليف", { exact: false }).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("قاعة الأفراح", { exact: false }).first()).toBeVisible();
  await page.getByTestId("rec-expense_category_rise").first().scrollIntoViewIfNeeded();
  await shot(page, "06-step8-proactive");

  // 9. smart pricing
  await page.getByTestId("tour-next").click();
  await expect(page).toHaveURL(/\/app\/pricing$/);
  await shot(page, "07-step9-pricing");

  // 10. passport
  await page.getByTestId("tour-next").click();
  await expect(page).toHaveURL(/\/app\/passport$/);
  await page.getByTestId("pp-generate").click();
  await expect(page.getByTestId("pp-section-revenue")).toBeVisible({ timeout: 20_000 });
  await shot(page, "08-step10-passport");

  // 11. anonymized regional economy, as the fictional development organization
  await page.getByTestId("tour-next").click();
  await expect(page).toHaveURL(/\/economy$/, { timeout: 20_000 });   // signed in as the fictional analyst
  await expect(page.getByTestId("synthetic-banner")).toBeVisible();
  await expect(page.getByTestId("region-map")).toBeVisible();
  await tourAt(page, "economy");
  await shot(page, "09-step11-economy");

  await page.getByTestId("tour-next").click();
  await expect(page.getByTestId("tour-done")).toBeVisible();
  await shot(page, "10-tour-done");
  // the development organization cannot open the owner's books
  await page.goto("/app");
  await expect(page).not.toHaveURL(/\/app$/);
});

test("demo reset needs explicit confirmation and only resets the demo business", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/demo");
  await page.getByTestId("demo-start-maryam").click();
  await expect(page).toHaveURL(/\/app$/);
  await page.getByTestId("tour-reset").click();
  const dlg = page.getByTestId("demo-reset-dialog");
  await expect(dlg).toContainText("سعفيات مريم");
  await expect(page.getByTestId("demo-reset-confirm")).toBeDisabled();
  await shot(page, "11-reset-confirmation");
  await dlg.getByRole("button", { name: "إلغاء" }).first().click();
  await expect(dlg).toHaveCount(0);

  await page.getByTestId("tour-reset").click();
  await page.getByTestId("demo-reset-ack").check();
  await page.getByTestId("demo-reset-confirm").click();
  await expect(page.getByText(/أُعيد ضبط البيانات: \d+ معاملة اصطناعية/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("kpis")).toBeVisible();
  await expect(page.getByTestId("tour-counter")).toHaveText("الخطوة 1 من 11");

  // the server refuses a reset without the confirmation, and one-click sign-in never reaches the administrator
  const status = await page.evaluate(async () => {
    const csrf = document.cookie.split("; ").find((c) => c.startsWith("dafter_csrf="))?.split("=")[1] ?? "";
    const me = await (await fetch("/api/v1/auth/me")).json();
    const id = me.businesses[0].business_id;
    const h = { "content-type": "application/json", "x-csrf-token": csrf };
    const noConfirm = await fetch(`/api/v1/businesses/${id}/demo/reset`, { method: "POST", headers: h, body: "{}" });
    const admin = await fetch("/api/v1/demo/start", { method: "POST", headers: h, body: JSON.stringify({ account: "admin" }) });
    return [noConfirm.status, admin.status];
  });
  expect(status).toEqual([422, 422]);
});

test.describe("mobile", () => {
  // `defaultBrowserType` cannot be set inside a describe block; the remaining fields emulate the phone.
  const iphone: Record<string, unknown> = { ...devices["iPhone 13"] };
  delete iphone.defaultBrowserType;
  test.use(iphone);
  test("judge journey on a phone: demo start, dashboard, recording preview, minimized guide", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/demo");
    await noOverflow(page);
    await shot(page, "12-mobile-demo-start");
    await page.getByTestId("demo-start-aisha").click();
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.getByTestId("kpis")).toBeVisible();
    await noOverflow(page);
    await shot(page, "13-mobile-dashboard-tour");
    await page.getByTestId("tour-next").click();
    await page.getByTestId("tour-action").click();
    await tourAt(page, "extracted");
    await expect(page.getByTestId("txn-preview").last()).toContainText("بخور فاخر");
    await page.getByTestId("tour-minimize").click();
    await expect(page.getByTestId("tour-expand")).toBeVisible();
    await noOverflow(page);
    await shot(page, "14-mobile-preview");
    // cash-flow risk story of this profile is visible to the owner
    await page.goto("/app/insights");
    await expect(page.getByText("أقل من الحد الأدنى", { exact: false }).first()).toBeVisible({ timeout: 15_000 });
    await page.waitForLoadState("networkidle");
    await noOverflow(page);
    await page.getByTestId("rec-low_cash").first().scrollIntoViewIfNeeded();
    await shot(page, "15-mobile-cash-risk");
  });
});
