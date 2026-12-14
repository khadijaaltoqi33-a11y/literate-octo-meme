import { expect, test, type Page } from "@playwright/test";

/**
 * Phase 4 — advanced financial intelligence, through the real UI against the isolated test stack (scripts/e2e.sh).
 * - The forecasting dashboard and health indicator are shown on the fictional demo account (12 months of clearly
 *   labelled synthetic data created by the seed script).
 * - The recommendation flow uses a fresh owner whose only data is a product priced below its cost, so exactly one
 *   deterministic finding (price_below_cost) is expected; every figure asserted below is derived by hand from it.
 */
const SHOTS = "../docs/screenshots/phase4";
const PW = "Nakhal-Sunset-2026";
const DEMO_PW = process.env.DEMO_ACCOUNT_PASSWORD ?? "";
const uniq = Date.now().toString(36);

test.use({ deviceScaleFactor: 2 });

async function shot(page: Page, name: string, fullPage = true) {
  await page.waitForTimeout(1200); // let chart animations finish
  const vp = page.viewportSize()!;
  if (fullPage) {
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    if (h > vp.height) { await page.setViewportSize({ width: vp.width, height: Math.min(h, 6000) }); await page.waitForTimeout(900); }
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.setViewportSize(vp);
}

async function csrf(page: Page): Promise<string> {
  await page.request.get("/api/v1/auth/csrf");
  return (await page.context().cookies()).find((x) => x.name === "dafter_csrf")?.value ?? "";
}

async function login(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني أو رقم الهاتف").fill(email);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(/\/app/);
}

async function freshOwner(page: Page, name: string) {
  const email = `p4-${name}-${uniq}@example.com`;
  let r = await page.request.post("/api/v1/auth/register", {
    headers: { "x-csrf-token": await csrf(page) },
    data: { full_name: "سالم الحجري", email, password: PW, locale: "ar", accept_terms: true, accept_privacy: true },
  });
  expect(r.status()).toBe(201);
  r = await page.request.post("/api/v1/businesses", {
    headers: { "x-csrf-token": await csrf(page) },
    data: { name: `بخور سالم ${name}`, category: "perfume_incense", products_description: "بخور", wilayat: "ibra",
      recording_method: "paper_notebook", has_fixed_expenses: false, fixed_expenses: [], payment_methods: ["cash"] },
  });
  expect(r.status()).toBe(201);
  return (await r.json()).id as string;
}

test("forecasting dashboard: history vs forecast, horizons, intervals, accuracy and limitations (demo data)", async ({ page }) => {
  test.skip(!DEMO_PW, "DEMO_ACCOUNT_PASSWORD not provided");
  await login(page, "umsalem@demo.dafter.example", DEMO_PW);
  await page.goto("/app/cashflow");
  await expect(page.getByTestId("forecast-page")).toBeVisible();
  await expect(page.getByTestId("demo-label")).toContainText("بيانات تجريبية اصطناعية");
  await expect(page.getByTestId("forecast-kpis")).toBeVisible();
  await expect(page.getByTestId("forecast-chart")).toBeVisible();

  // Horizon: the seed has 11 or 12 complete months, so the cap is 5 or 6 months; 12 must be unavailable.
  const api = await page.request.get(`/api/v1/businesses/${await bizId(page)}/intel/forecast?horizon=6`);
  const fc = await api.json();
  expect(fc.sufficiency).toBe("adequate");
  expect(fc.max_horizon).toBeLessThan(12);
  await expect(page.getByTestId("horizon-12")).toBeDisabled();

  // Accuracy panel shows the server's backtest numbers verbatim (never invented in the UI).
  const panel = page.getByTestId("evaluation-panel");
  await expect(panel).toContainText(`${fc.revenue.evaluation.wape_pct}%`);
  await expect(panel).toContainText(`${fc.revenue.evaluation.skill_vs_naive_pct}%`);
  await expect(panel).toContainText("الدقة مقاسة على نفس الأشهر");
  await expect(page.getByTestId("seasonality-panel")).toContainText("12 شهراً");
  await expect(page.getByTestId("limitations")).toContainText("ليست نماذج ذكاء اصطناعي");
  await shot(page, "01-forecast-revenue");

  // Table view lists the exact forecast and interval for every month.
  await page.getByRole("button", { name: "عرض كجدول" }).click();
  await expect(page.getByTestId("forecast-table").locator("tbody tr")).toHaveCount(fc.history.length + fc.revenue.points.length);
  await page.getByRole("button", { name: "عرض كرسم" }).click();

  await page.getByTestId("horizon-3").click();
  await expect(page.getByTestId("horizon-3")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("metric-cash").click();
  await expect(page.getByTestId("cash-panel")).toBeVisible();
  await expect(page.getByTestId("cash-panel").locator("tbody tr")).toHaveCount(3);
  await shot(page, "02-forecast-cash-3m");
  await page.getByTestId("metric-profit").click();
  await expect(page.getByTestId("evaluation-panel")).toContainText("الإيرادات المتوقعة − المصاريف المتوقعة");
  await shot(page, "03-forecast-profit", false);
});

async function bizId(page: Page): Promise<string> {
  const r = await page.request.get("/api/v1/businesses");
  return (await r.json())[0].id;
}

test("health indicator with components, history and disclaimer; grounded insight questions (demo data)", async ({ page }) => {
  test.skip(!DEMO_PW, "DEMO_ACCOUNT_PASSWORD not provided");
  await login(page, "umsalem@demo.dafter.example", DEMO_PW);
  const id = await bizId(page);
  const h = await (await page.request.get(`/api/v1/businesses/${id}/intel/health`)).json();
  await page.goto("/app/insights");
  await expect(page.getByTestId("health-section")).toBeVisible();
  expect(h.status).toBe("ok");
  await expect(page.getByTestId("health-score")).toContainText(String(h.score));
  await expect(page.getByTestId("health-components").locator("li")).toHaveCount(6);
  await expect(page.getByTestId("health-disclaimer")).toContainText("ليس تصنيفاً ائتمانياً رسمياً");
  await expect(page.getByTestId("health-history")).toBeVisible();

  // Run the detectors now (same code path as the daily job); the run time is shown afterwards.
  await page.getByTestId("run-monitor").click();
  await expect(page.getByTestId("last-run")).toContainText("آخر تحليل");
  await shot(page, "04-insights-health-recs");

  // Ask chips route to approved tools and render their cards.
  const expectations: [number, string][] = [[0, "card-status"], [1, "card-profit-drivers"], [3, "card-expense-reduction"],
    [4, "card-price-review"], [5, "card-liquidity"], [2, "card-products"]];
  for (const [i, card] of expectations) {
    await page.getByTestId(`ask-q-${i}`).click();
    await expect(page.getByTestId("ask-answer").getByTestId(card)).toBeVisible({ timeout: 20_000 });
    if (card === "card-price-review") await expect(page.getByTestId("never-auto")).toContainText("لن يتغير أي سعر تلقائياً");
    if (card === "card-profit-drivers") {
      await shot(page, "05-ask-profit-drivers");
      await expect(page.getByTestId("ask-answer")).toContainText("مجموع الأسباب يساوي التغير بالضبط");
    }
  }
  await shot(page, "06-ask-products", false);
  await expect(page.getByTestId("ask-arabic-only")).toHaveCount(0);
  // One assistant conversation is reused per business per browser session (not one per visit).
  const conv = await page.evaluate((b) => sessionStorage.getItem(`dafter:insights-conv:/businesses/${b}`), id);
  expect(conv).toBeTruthy();
  await page.reload();
  await page.getByTestId("ask-q-0").click();
  await expect(page.getByTestId("ask-answer").getByTestId("card-status")).toBeVisible({ timeout: 20_000 });
  expect(await page.evaluate((b) => sessionStorage.getItem(`dafter:insights-conv:/businesses/${b}`), id)).toBe(conv);
});

test("new business: no forecast and no health score are invented from insufficient data", async ({ page }) => {
  await freshOwner(page, "empty");
  await page.goto("/app/cashflow");
  await expect(page.getByTestId("sufficiency-insufficient")).toContainText("نحتاج 3 أشهر مكتملة");
  await expect(page.getByTestId("forecast-chart")).toHaveCount(0);
  await shot(page, "07-forecast-insufficient");
  await page.goto("/app/insights");
  await expect(page.getByTestId("health-insufficient")).toContainText("لا نحسب مؤشراً مضللاً");
  await expect(page.getByTestId("health-score")).toHaveCount(0);
  await page.getByTestId("run-monitor").click();
  await expect(page.getByTestId("recs-empty")).toBeVisible();
  await shot(page, "08-insights-insufficient");
});

test("alert → notification → recommendation with evidence → feedback → dismiss; nothing is changed automatically", async ({ page }) => {
  const id = await freshOwner(page, "recs");
  // Price 1.000 OMR, recorded unit cost 1.200 OMR: loses 0.200 OMR on every unit.
  const pr = await page.request.post(`/api/v1/businesses/${id}/products`, {
    headers: { "x-csrf-token": await csrf(page) }, data: { name: "بخور ملكي", price: "1.000", unit_cost: "1.200" },
  });
  expect(pr.status()).toBe(201);
  const product = await pr.json();

  await page.goto("/app/insights");
  await expect(page.getByTestId("recs-empty")).toBeVisible();
  await page.getByTestId("run-monitor").click();
  const rec = page.getByTestId("rec-price_below_cost");
  await expect(rec).toBeVisible();
  await expect(rec).toContainText("بخور ملكي");
  await expect(rec.getByTestId("rec-evidence")).toContainText("1.000");
  await expect(rec.getByTestId("rec-evidence")).toContainText("1.200");
  await expect(rec.getByTestId("rec-impact")).toContainText("0.200");
  await expect(rec.getByTestId("rec-confidence")).toContainText("عالية");
  await expect(rec.getByRole("link", { name: "افتح" })).toHaveAttribute("href", `/app/pricing?product=${product.id}`);

  // Serious severity ≥ default notify level (warning) → an unread notification for the owner.
  await page.reload();
  await expect(page.getByTestId("notif-badge")).toHaveText("1");
  await page.getByTestId("notifications").click();
  await expect(page.getByTestId("notif-item")).toHaveCount(1);
  await shot(page, "09-notification-center", false);
  await page.getByTestId("notif-item").click();
  await expect(page).toHaveURL(/\/app\/insights\?rec=/);
  await expect(page.locator("[data-rec-id].ring-2")).toBeVisible();
  await expect(page.getByTestId("notif-badge")).toHaveCount(0);
  await shot(page, "10-recommendation-highlighted");

  // Feedback with a reason, then dismissal (the recommendation's own state only).
  await page.getByTestId("rec-not-useful").click();
  await page.getByTestId("rec-reason").selectOption("already_known");
  await page.getByTestId("rec-feedback-send").click();
  await expect(page.getByTestId("rec-feedback-saved")).toBeVisible();
  await page.getByTestId("rec-dismiss").click();
  await page.getByTestId("rec-tab-dismissed").click();
  await expect(page.getByTestId("rec-price_below_cost")).toContainText("متجاهل");
  await page.getByTestId("rec-tab-active").click();
  await expect(page.getByTestId("recs-empty")).toBeVisible();

  // Running again within 30 days does not re-raise a dismissed finding.
  await page.getByTestId("run-monitor").click();
  await expect(page.getByTestId("recs-empty")).toBeVisible();

  // Safety: the price was never changed and no transaction was created.
  const after = await (await page.request.get(`/api/v1/businesses/${id}/products/${product.id}`)).json();
  expect(after.price_baisa).toBe(1000);
  expect(after.unit_cost_baisa).toBe(1200);
  const txns = await (await page.request.get(`/api/v1/businesses/${id}/transactions`)).json();
  expect(txns.total).toBe(0);

  // Alert settings persist.
  await page.getByTestId("st-low").fill("50");
  await page.getByTestId("st-save").click();
  await expect(page.getByText("تم حفظ الإعدادات")).toBeVisible();
  const st = await (await page.request.get(`/api/v1/businesses/${id}/intel/settings`)).json();
  expect(st.low_cash_baisa).toBe(50000);
});

test("English and mobile layouts render without horizontal overflow (demo data)", async ({ page }) => {
  test.skip(!DEMO_PW, "DEMO_ACCOUNT_PASSWORD not provided");
  await login(page, "umsalem@demo.dafter.example", DEMO_PW);
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [path, name] of [["/app/cashflow", "11-mobile-forecast"], ["/app/insights", "12-mobile-insights"]] as const) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    await shot(page, name);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.context().addCookies([{ name: "dafter_locale", value: "en", url: page.url() }]);
  await page.goto("/app/cashflow");
  await expect(page.getByText("Cash flow & forecasts")).toBeVisible();
  await expect(page.getByTestId("limitations")).toContainText("not AI models");
  await shot(page, "13-forecast-en");

  // English chips send the canonical Arabic question, so every one reaches its approved tool.
  await page.goto("/app/insights");
  await expect(page.getByTestId("ask-arabic-only")).toBeVisible();
  for (const [i, card] of [[0, "card-status"], [1, "card-profit-drivers"], [2, "card-products"], [3, "card-expense-reduction"],
    [4, "card-price-review"], [5, "card-liquidity"]] as const) {
    await page.getByTestId(`ask-q-${i}`).click();
    await expect(page.getByTestId("ask-answer").getByTestId(card)).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("ask-answer")).not.toContainText("didn't fully understand");
  }
  await page.waitForTimeout(800);
  await page.addStyleTag({ content: "header{position:static !important}" }); // keep the sticky top bar off the element shot
  await page.getByTestId("ask-insights").screenshot({ path: `${SHOTS}/14-insights-ask-en.png` });
});
