import { expect, test, type Page } from "@playwright/test";

/**
 * Phase 5 — financial passport, consent-based sharing and the institutional portals, through the real UI against
 * the isolated test stack (scripts/e2e.sh). Accounts and organizations are the fictional, clearly labelled demo
 * accounts created by the seed script; the regional economy data is the labelled synthetic panel.
 * Flow: owner generates a passport -> reviews exactly what will be shared -> consents -> financier opens the link,
 * sees only the shared sections, downloads the authorized PDF and requests information -> owner revokes ->
 * financier is blocked. Then the economy dashboard, the admin portal (admin + read-only support) and the plans page.
 */
const SHOTS = "../docs/screenshots/phase5";
const DEMO_PW = process.env.DEMO_ACCOUNT_PASSWORD ?? "";

test.use({ deviceScaleFactor: 2 });
test.describe.configure({ mode: "serial" });

async function shot(page: Page, name: string, fullPage = true) {
  await page.waitForTimeout(1200);
  const vp = page.viewportSize()!;
  if (fullPage) {
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    if (h > vp.height) { await page.setViewportSize({ width: vp.width, height: Math.min(h, 7000) }); await page.waitForTimeout(900); }
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.setViewportSize(vp);
}

async function login(page: Page, who: string, next?: RegExp) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني أو رقم الهاتف").fill(`${who}@demo.dafter.example`);
  await page.locator("#password").fill(DEMO_PW);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(next ?? /\/(app|financier|economy|admin)$/);
}

let shareLink = "";
let grantPath = "";
let passportCode = "";

test("owner: generate passport, preview the full report, consent and share", async ({ page }) => {
  await login(page, "umsalem", /\/app$/);
  await page.getByRole("link", { name: "الجواز المالي" }).first().click();
  await expect(page).toHaveURL(/\/app\/passport$/);
  await page.getByTestId("pp-period-12").click();
  await page.getByTestId("pp-generate").click();
  await expect(page.getByTestId("pp-preview")).toBeVisible();
  await expect(page.getByTestId("data-basis")).toContainText("غير مدققة");
  for (const s of ["profile", "revenue", "expenses", "profit", "cash_flow", "indicators", "completeness", "health"]) {
    await expect(page.getByTestId(`pp-section-${s}`)).toBeVisible();
  }
  passportCode = (await page.getByTestId("pp-code").innerText()).trim();
  const pdf = page.waitForEvent("download");
  await page.getByTestId("pp-pdf-ar").click();
  expect((await pdf).suggestedFilename()).toMatch(/\.pdf$/);
  await shot(page, "01-owner-passport");

  // consent wizard: choose sections and organization, then review exactly what will be shared
  await page.getByTestId("pp-tab-share").click();
  await expect(page.getByTestId("share-org")).toContainText("صندوق التمويل التجريبي");
  for (const s of ["expenses", "cash_flow", "indicators"]) await page.getByTestId(`share-sec-${s}`).uncheck();
  await page.getByTestId("share-sec-health").check();
  await page.getByTestId("share-days").fill("7");
  await page.getByTestId("share-review-btn").click();
  await expect(page.getByTestId("review-org")).toContainText("صندوق التمويل التجريبي");
  await expect(page.getByTestId("review-shared")).toContainText("الإيرادات التاريخية");
  await expect(page.getByTestId("review-not-shared")).toContainText("المصاريف التاريخية");
  await expect(page.getByTestId("consent-text")).toContainText("7");
  await expect(page.getByTestId("consent-confirm")).toBeDisabled();       // explicit consent required
  await shot(page, "02-consent-review");
  await page.getByTestId("consent-accept").check();
  await page.getByTestId("consent-confirm").click();
  await expect(page.getByTestId("share-created")).toBeVisible();
  shareLink = await page.getByTestId("share-link").inputValue();
  expect(shareLink).toMatch(/\/share\/[\w-]{30,}$/);
  await shot(page, "03-share-link", false);
  await page.getByRole("button", { name: "تم", exact: true }).click();
  await expect(page.getByTestId("grant-active")).toHaveCount(1);
});

test("financier: open the link, see only shared sections, download PDF, request information", async ({ page }) => {
  await login(page, "financier", /\/financier$/);
  await expect(page.getByTestId("fin-policy")).toContainText("لا موافقة ولا رفض آلي");
  await page.goto(new URL(shareLink).pathname);
  await expect(page).toHaveURL(/\/financier\/profiles\/[0-9a-f-]+$/);
  grantPath = new URL(page.url()).pathname;
  await expect(page.getByTestId("fin-integrity")).toContainText("التوقيع سليم");
  for (const s of ["profile", "revenue", "profit", "health"]) await expect(page.getByTestId(`pp-section-${s}`)).toBeVisible();
  for (const s of ["expenses", "cash_flow", "indicators", "completeness"]) {
    await expect(page.getByTestId(`pp-section-${s}`)).toHaveCount(0);
    await expect(page.getByTestId(`pp-notshared-${s}`)).toBeVisible();
  }
  await expect(page.getByRole("button", { name: /موافقة|رفض/ })).toHaveCount(0);   // no automatic decisions
  const pdf = page.waitForEvent("download");
  await page.getByTestId("fin-pdf").click();
  expect((await pdf).suggestedFilename()).toMatch(/\.pdf$/);
  await page.getByTestId("req-item-bank_statements").check();
  await page.getByTestId("req-send").click();
  await expect(page.getByTestId("fin-request")).toHaveCount(1);
  await shot(page, "04-financier-profile");
  await page.goto("/financier");
  await expect(page.getByTestId("fin-count-active_profiles")).toContainText("1");
  await expect(page.getByTestId("fin-count-open_requests")).toContainText("1");
  await shot(page, "05-financier-dashboard");
});

test("owner: sees access history and the request, then revokes access", async ({ page }) => {
  await login(page, "umsalem", /\/app$/);
  await page.goto("/app/passport");
  await page.getByTestId("pp-tab-access").click();
  for (const a of ["link_opened", "viewed", "pdf_downloaded", "info_requested"]) {
    await expect(page.getByTestId(`access-${a}`).first()).toBeVisible();
  }
  await shot(page, "06-access-history");
  await page.getByTestId("pp-tab-requests").click();
  await expect(page.getByTestId("info-request")).toContainText("كشوف حساب بنكية");
  await page.getByTestId("pp-tab-share").click();
  await page.getByTestId("grant-revoke").click();
  await page.getByTestId("grant-revoke-confirm").click();
  await expect(page.getByTestId("grant-revoked")).toHaveCount(1);
  await expect(page.getByTestId("consent-log")).toContainText("سحب الموافقة");
  await shot(page, "07-revoked-consent-log");
});

test("financier: revoked consent blocks access immediately", async ({ page }) => {
  await login(page, "financier", /\/financier$/);
  await page.goto(grantPath);
  await expect(page.getByTestId("fin-profile-denied")).toContainText("ألغى صاحب المشروع");
  expect((await page.request.get(`/api/v1${grantPath}`)).status()).toBe(410);
  await page.goto("/financier");
  await expect(page.getByTestId("fin-no-profiles")).toBeVisible();
  await shot(page, "08-financier-blocked", false);
  // the financier cannot use owner or economy APIs
  expect((await page.request.get("/api/v1/businesses")).status()).toBe(403);
  expect((await page.request.get("/api/v1/economy/overview")).status()).toBe(403);
});

test("public verification shows document metadata only", async ({ page }) => {
  await page.goto(`/verify?code=${passportCode}`);
  await expect(page.getByTestId("verify-result")).toContainText("سليم");
  await expect(page.getByTestId("verify-result")).not.toContainText("ر.ع");
  await shot(page, "09-verify", false);
});

test("economy: synthetic, aggregated dashboard with map and small-group suppression", async ({ page }) => {
  await login(page, "analyst", /\/economy$/);
  await expect(page.getByTestId("synthetic-banner")).toContainText("اصطناعية");
  await expect(page.getByTestId("privacy-note")).toContainText("5");
  await expect(page.getByTestId("region-map")).toBeVisible();
  for (const w of ["ibra", "al_mudhaibi", "bidiyah", "al_qabil", "wadi_bani_khalid", "dima_wa_attaiyin", "sinaw"]) {
    await expect(page.getByTestId(`map-${w}`)).toBeVisible();
  }
  await expect(page.getByTestId("econ-matrix")).toBeVisible();
  await expect(page.getByTestId("opportunities")).toBeVisible();
  await shot(page, "10-economy-dashboard");
  await page.getByTestId("map-dima_wa_attaiyin").click();
  await expect(page.getByTestId("f-wilayat")).toHaveValue("dima_wa_attaiyin");
  await expect(page.getByTestId("sector-table").getByTestId("suppressed").first()).toBeVisible();
  await page.getByTestId("f-sector").selectOption("services");
  await expect(page.getByTestId("econ-suppressed-all")).toBeVisible();
  await shot(page, "11-economy-suppressed", false);
  expect((await page.request.get("/api/v1/businesses")).status()).toBe(403);
});

test("admin: portal tabs, audited actions; support is read-only", async ({ page }) => {
  await login(page, "admin", /\/admin$/);
  await expect(page.getByTestId("adm-stats")).toBeVisible();
  await expect(page.getByTestId("adm-health")).toContainText("0006");
  await shot(page, "12-admin-overview");
  await page.getByTestId("adm-tab-businesses").click();
  await expect(page.getByTestId("adm-businesses")).toContainText("حلويات أم سالم");
  await page.getByTestId("adm-tab-security").click();
  await expect(page.getByTestId("adm-security")).toBeVisible();
  await shot(page, "13-admin-security", false);
  await page.getByTestId("adm-tab-flags").click();
  await page.getByTestId("flag-ai_voice").click();
  await expect(page.getByTestId("adm-flags")).toContainText("متوقف");
  await page.getByTestId("flag-ai_voice").click();           // restore
  await page.getByTestId("adm-tab-audit").click();
  await page.getByTestId("audit-filter").fill("admin.flag_changed");
  await page.getByRole("button", { name: "بحث" }).click();
  await expect(page.getByTestId("adm-audit")).toContainText("admin.flag_changed");
  await shot(page, "14-admin-audit", false);

  await page.getByTestId("user-menu").click();
  await page.getByTestId("logout").click();
  await login(page, "support", /\/admin$/);
  await expect(page.getByTestId("admin-readonly")).toBeVisible();
  await page.getByTestId("adm-tab-flags").click();
  await expect(page.getByTestId("flag-ai_voice")).toHaveCount(0);
  await page.getByTestId("adm-tab-users").click();
  await expect(page.getByTestId("adm-users")).toContainText("***");
  await shot(page, "15-admin-support-readonly", false);
  const csrf = (await page.context().cookies()).find((c) => c.name === "dafter_csrf")?.value ?? "";
  const r = await page.request.patch("/api/v1/admin/flags/ai_voice", { data: { enabled: false }, headers: { "x-csrf-token": csrf } });
  expect(r.status()).toBe(403);
});

test("subscription: illustrative plans, demo checkout and plan gating", async ({ page }) => {
  await login(page, "saeed", /\/app$/);
  await page.goto("/app/subscription");
  await expect(page.getByTestId("sub-demo-note")).toContainText("للتوضيح");
  await expect(page.getByTestId("plan-professional")).toContainText("4.900");
  await page.getByTestId("cycle-annual").click();
  await expect(page.getByTestId("plan-professional")).toContainText("49.000");
  await shot(page, "16-subscription-plans");
  await page.getByTestId("choose-free").click();
  await expect(page.getByTestId("sub-confirm")).toBeDisabled();
  await page.getByTestId("sub-ack").check();
  await page.getByTestId("sub-confirm").click();
  await expect(page.getByTestId("sub-current")).toContainText("مجاني");
  await page.goto("/app/cashflow");
  await expect(page.getByTestId("upgrade-card")).toBeVisible();
  await shot(page, "17-upgrade-card", false);
  await page.goto("/app/transactions");                      // free features keep working
  await expect(page.getByTestId("upgrade-card")).toHaveCount(0);
  await page.goto("/app/subscription");
  await page.getByTestId("choose-professional").click();
  await page.getByTestId("sub-ack").check();
  await page.getByTestId("sub-confirm").click();
  await expect(page.getByTestId("sub-current")).toContainText("احترافي");
});
