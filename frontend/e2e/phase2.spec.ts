import { expect, test, type Page } from "@playwright/test";

/**
 * Phase 2 — core financial system, driven through the real UI against the isolated test stack
 * (scripts/e2e.sh: API on the dafter_test database, Next.js production build).
 * Every figure asserted here was computed by hand from the inputs typed in the test.
 */
const SHOTS = "../docs/screenshots/phase2";
const PW = "Nakhal-Sunset-2026";
const DEMO_PW = process.env.DEMO_ACCOUNT_PASSWORD ?? "";
const uniq = Date.now().toString(36);

test.use({ deviceScaleFactor: 2 });

/** Full-page shots grow the viewport to the page height so sticky header/sidebar render as a user sees them. */
async function shot(page: Page, name: string, fullPage = true) {
  await page.waitForTimeout(700); // entrance + chart animations
  const vp = page.viewportSize()!;
  if (fullPage) {
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    if (h > vp.height) { await page.setViewportSize({ width: vp.width, height: Math.min(h, 6000) }); await page.waitForTimeout(700); }
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.setViewportSize(vp);
}

async function csrf(page: Page): Promise<string> {
  await page.request.get("/api/v1/auth/csrf");
  const c = (await page.context().cookies()).find((x) => x.name === "dafter_csrf");
  return c?.value ?? "";
}

/** Fresh owner + business through the public API (the onboarding UI itself is covered by phase1.spec). */
async function freshOwner(page: Page, name: string) {
  const email = `p2-${name}-${uniq}@example.com`;
  let tok = await csrf(page);
  let r = await page.request.post("/api/v1/auth/register", {
    headers: { "x-csrf-token": tok },
    data: { full_name: "نورة الحارثية", email, password: PW, locale: "ar", accept_terms: true, accept_privacy: true },
  });
  expect(r.status()).toBe(201);
  tok = await csrf(page);
  r = await page.request.post("/api/v1/businesses", {
    headers: { "x-csrf-token": tok },
    data: { name: `حلويات نورة ${name}`, category: "sweets_bakery", products_description: "كيك وحلوى", wilayat: "ibra",
      recording_method: "paper_notebook", has_fixed_expenses: false, fixed_expenses: [], payment_methods: ["cash", "credit"] },
  });
  expect(r.status()).toBe(201);
  return { email, businessId: (await r.json()).id as string };
}

async function login(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني أو رقم الهاتف").fill(email);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(/\/(app|financier|admin)/);
}

test("product → credit sale with partial payment → dashboard → collection → duplicate guard → void → ledger check", async ({ page }) => {
  test.setTimeout(120_000);
  await freshOwner(page, "a");
  await page.goto("/app");
  await expect(page.getByTestId("dashboard-empty")).toBeVisible();

  // 1) product with price and unit cost
  await page.goto("/app/products?new=1");
  await page.getByTestId("p-name").fill("كيك التمر");
  await page.getByTestId("p-price").fill("8");
  await page.getByTestId("p-cost").fill("3");
  await page.getByTestId("p-save").click();
  await expect(page.getByRole("link", { name: "كيك التمر" })).toBeVisible();

  // 2) sale: 3 × 8.000 − 1.000 discount = 23.000; paid 10.000 cash → 13.000 receivable from a new customer
  await page.goto("/app/transactions/new");
  await page.getByTestId("type-picker").locator('[data-type="sale"]').click();
  await page.getByTestId("item-product-0").selectOption({ label: "كيك التمر" });
  await page.getByTestId("item-qty-0").fill("3");
  await page.getByTestId("item-price-0").fill("8");
  await page.getByTestId("txn-discount").fill("1");
  await page.getByTestId("txn-paid").fill("10");
  await page.getByTestId("txn-party-name").fill("سالم الهنائي");
  const summary = page.getByTestId("txn-summary");
  await expect(summary).toContainText("23.000");
  await expect(summary).toContainText("13.000");
  await shot(page, "05-new-sale-form");
  await page.getByTestId("txn-review").click();
  await expect(page.getByTestId("review-summary")).toContainText("سالم الهنائي");
  await expect(page.getByRole("dialog")).toContainText("13.000");
  await shot(page, "06-review-before-save", false);
  await page.getByTestId("txn-confirm").click();
  await expect(page).toHaveURL(/\/app\/transactions\/[0-9a-f-]{36}$/);
  await expect(page.getByTestId("txn-facts")).toContainText("13.000");
  await expect(page.getByTestId("journal")).toBeVisible();
  await shot(page, "07-transaction-detail-journal");

  // 3) dashboard reflects DB records: revenue ≠ cash received ≠ receivable
  await page.goto("/app");
  await expect(page.getByTestId("kpi-sales")).toContainText("24.000");      // gross, before discount
  await expect(page.getByTestId("kpi-revenue")).toContainText("23.000");    // net of discount
  await expect(page.getByTestId("kpi-gross")).toContainText("14.000");      // 23 − COGS 3×3
  await expect(page.getByTestId("kpi-cash-in")).toContainText("10.000");
  await expect(page.getByTestId("kpi-receivables")).toContainText("13.000");
  await expect(page.getByTestId("kpi-cash")).toContainText("10.000");

  // 4) partial collection from the customer page: 5.000 of 13.000
  await page.goto("/app/parties");
  await page.getByRole("link", { name: "سالم الهنائي" }).click();
  await expect(page.getByTestId("party-receivable")).toContainText("13.000");
  await page.getByTestId("collect").click();
  await expect(page).toHaveURL(/type=customer_payment/);
  await page.getByTestId("txn-amount").fill("5");
  await page.getByTestId("txn-review").click();
  await page.getByTestId("txn-confirm").click();
  await expect(page).toHaveURL(/\/app\/transactions\/[0-9a-f-]{36}$/);
  await page.goto("/app/parties");
  await page.getByRole("link", { name: "سالم الهنائي" }).click();
  await expect(page.getByTestId("party-receivable")).toContainText("8.000");
  await expect(page.getByTestId("open-items")).toContainText("8.000");
  await shot(page, "08-customer-open-items");

  // 5) expense, then the same expense again → duplicate warning (not saved unless confirmed)
  const recordExpense = async () => {
    await page.goto("/app/transactions/new?type=expense");
    await page.getByTestId("txn-category").selectOption({ label: "إيجار" });
    await page.getByTestId("txn-amount").fill("4.500");
    await page.getByTestId("txn-review").click();
    await page.getByTestId("txn-confirm").click();
  };
  await recordExpense();
  await expect(page).toHaveURL(/\/app\/transactions\/[0-9a-f-]{36}$/);
  const expenseUrl = page.url();
  await recordExpense();
  await expect(page.getByTestId("dup-confirm")).toBeVisible();
  await shot(page, "09-duplicate-warning", false);
  await page.getByRole("button", { name: "إلغاء" }).click();
  await expect(page).toHaveURL(/\/app\/transactions$/);
  await expect(page.getByTestId("txn-count")).toContainText("3");

  await page.goto("/app");
  await expect(page.getByTestId("kpi-net")).toContainText("9.500");      // 23 − 9 − 4.5
  await expect(page.getByTestId("kpi-cash")).toContainText("10.500");    // 10 + 5 − 4.5

  // 6) void the expense: reversal entry, history kept, net profit back to 14.000
  await page.goto(expenseUrl);
  await page.getByTestId("void").click();
  await page.getByTestId("void-reason").fill("سُجّل بالخطأ");
  await page.getByTestId("void-confirm").click();
  await expect(page.getByTestId("txn-status")).toContainText("ملغاة");
  await expect(page.getByTestId("history")).toContainText("سُجّل بالخطأ");
  await page.goto("/app");
  await expect(page.getByTestId("kpi-net")).toContainText("14.000");
  await expect(page.getByTestId("kpi-cash")).toContainText("15.000");

  // 7) ledger integrity check from the reports page
  await page.goto("/app/reports");
  await page.getByTestId("ledger-check").click();
  await expect(page.getByTestId("ledger-result")).toContainText("سليم");
  await expect(page.getByTestId("ledger-result")).toContainText("ذمم العملاء متطابقة");
});

test("idempotent API retries, tenant isolation and CSV import preview → confirm", async ({ page, browser }) => {
  const { businessId } = await freshOwner(page, "b");
  const tok = await csrf(page);
  const body = { type: "other_income", txn_date: "2026-12-01", amount: "12.250", payment_method: "cash", idempotency_key: `e2e-${uniq}` };
  const first = await page.request.post(`/api/v1/businesses/${businessId}/transactions`, { headers: { "x-csrf-token": tok }, data: body });
  expect(first.status()).toBe(201);
  const again = await page.request.post(`/api/v1/businesses/${businessId}/transactions`, { headers: { "x-csrf-token": tok }, data: body });
  expect(again.status()).toBe(200);
  expect((await again.json()).replayed).toBe(true);
  const changed = await page.request.post(`/api/v1/businesses/${businessId}/transactions`, { headers: { "x-csrf-token": tok }, data: { ...body, amount: "13" } });
  expect(changed.status()).toBe(409);
  const txnId = (await first.json()).transaction.id as string;

  // Another owner cannot read this business or its transaction (404, not 403: existence is not revealed)
  const other = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  const p2 = await other.newPage();
  await freshOwner(p2, "c");
  expect((await p2.request.get(`/api/v1/businesses/${businessId}/transactions/${txnId}`)).status()).toBe(404);
  expect((await p2.request.get(`/api/v1/businesses/${businessId}/dashboard`)).status()).toBe(404);
  await other.close();

  // CSV import: preview saves nothing, commit saves all rows
  await page.goto("/app/transactions/import");
  const csv = "date,type,description,product,quantity,unit_price,amount,discount,paid,payment_method,party,category\n"
    + "2026-12-02,sale,طلب مناسبة,,,,25.000,,10.000,cash,أم أحمد,\n"
    + "2026-12-03,expense,فاتورة الكهرباء,,,,18.750,,,bank_transfer,,كهرباء وماء\n"
    + "2026-12-04,sale,خطأ,,,,abc,,,cash,,\n";
  await page.getByTestId("import-file").setInputFiles({ name: "dafter.csv", mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") });
  await page.getByTestId("import-preview").click();
  await expect(page.getByText("طلب مناسبة")).toBeVisible();
  await expect(page.getByText("قيمة غير صحيحة")).toBeVisible();
  await expect(page.getByTestId("import-commit")).toContainText("2");          // 2 valid rows, 1 invalid shown with its error
  await shot(page, "10-import-preview");
  const count = async () => (await (await page.request.get(`/api/v1/businesses/${businessId}/transactions`)).json()).total;
  expect(await count()).toBe(1);                                                // preview saved nothing
  await page.getByTestId("import-commit").click();
  await expect(page.getByTestId("import-result")).toBeVisible();
  expect(await count()).toBe(3);
});

test("smart pricing calculator: 20 boxes example and price simulation", async ({ page }) => {
  await freshOwner(page, "d");
  await page.goto("/app/pricing");
  await page.getByTestId("pricing-example").click();
  await expect(page.getByTestId("pr-total-cost")).toContainText("24.000");
  await expect(page.getByTestId("pr-unit-cost")).toContainText("1.200");
  await expect(page.getByTestId("pr-break-even")).toContainText("1.200");
  await expect(page.getByTestId("pr-suggested")).toContainText("1.715");   // ceil(1.200 ÷ 0.70)
  await expect(page.getByTestId("pr-profit-unit")).toContainText("0.515");
  await expect(page.getByTestId("pr-total-profit")).toContainText("10.300");
  await expect(page.getByTestId("scenarios")).toBeVisible();
  // simulate selling at 2.000: profit 0.800/unit, 16.000 for 20 boxes
  await page.getByTestId("sim-price").fill("2");
  await page.getByTestId("sim-price").press("Enter");
  await expect(page.getByTestId("sim-results")).toContainText("0.800");
  await expect(page.getByTestId("sim-results")).toContainText("16.000");
  await shot(page, "11-pricing-calculator");
});

test.describe("demo business screens", () => {
  test.skip(!DEMO_PW, "DEMO_ACCOUNT_PASSWORD not provided");

  test("dashboard, lists, product, parties, reports (ar/en/dark/mobile)", async ({ page, browser }) => {
    test.setTimeout(120_000);
    await login(page, "umsalem@demo.dafter.example", DEMO_PW);
    await expect(page.getByTestId("kpi-revenue")).toBeVisible();
    await expect(page.getByText("بيانات تجريبية").first()).toBeVisible();
    await page.getByTestId("period-filter").getByRole("button", { name: "هذه السنة" }).click();
    await expect(page.getByTestId("kpi-revenue")).toBeVisible();
    await shot(page, "01-dashboard-year-ar");

    await page.getByTestId("locale-toggle").click();
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
    await expect(page.getByTestId("kpi-revenue")).toContainText("OMR");
    await shot(page, "02-dashboard-en");
    await page.getByTestId("locale-toggle").click();
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).toHaveClass(/dark/);
    await shot(page, "03-dashboard-dark");
    await page.getByTestId("theme-toggle").click();

    await page.goto("/app/transactions");
    await expect(page.getByTestId("txn-table")).toBeVisible();
    await page.getByTestId("txn-search").fill("كيك");
    await expect(page.getByTestId("txn-table")).toContainText("كيك");
    await shot(page, "12-transactions-list", false);

    await page.goto("/app/products");
    await shot(page, "13-products");
    await page.getByRole("link").filter({ hasText: /كيك|حلوى/ }).first().click();
    await expect(page.getByTestId("product-stats")).toBeVisible();
    await shot(page, "14-product-detail");

    await page.goto("/app/parties");
    await expect(page.getByTestId("parties-table")).toBeVisible();
    await shot(page, "15-parties");

    await page.goto("/app/reports");
    await expect(page.getByTestId("report-summary")).toBeVisible();
    const dl = page.waitForEvent("download");
    await page.getByTestId("gen-pdf").click();
    const pdf = await dl;
    expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);
    await pdf.saveAs(`${SHOTS}/sample-report-ar.pdf`);
    const dlx = page.waitForEvent("download");
    await page.getByTestId("export-xlsx").click();
    expect((await dlx).suggestedFilename()).toMatch(/\.xlsx$/);
    await page.getByTestId("ledger-check").click();
    await expect(page.getByTestId("ledger-result")).toContainText("سليم");
    await shot(page, "16-reports");

    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "ar-OM", baseURL: test.info().project.use.baseURL });
    const m = await ctx.newPage();
    await login(m, "hamad@demo.dafter.example", DEMO_PW);
    await expect(m.getByTestId("kpi-revenue")).toBeVisible();
    await shot(m, "04-dashboard-mobile");
    await m.goto("/app/transactions");
    await shot(m, "17-transactions-mobile", false);
    await ctx.close();
  });
});
