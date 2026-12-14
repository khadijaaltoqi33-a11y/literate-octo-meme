import { expect, test, type Page } from "@playwright/test";

const SHOTS = "../docs/screenshots/phase1";
const PW = "Nakhal-Sunset-2026";
const DEMO_PW = process.env.DEMO_ACCOUNT_PASSWORD ?? "";
const uniq = Date.now().toString(36);

async function shot(page: Page, name: string, fullPage = true) {
  await page.waitForTimeout(350); // let entrance animations settle
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage });
}

async function login(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني أو رقم الهاتف").fill(email);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
}

test.use({ deviceScaleFactor: 2 });

test("anonymous users are redirected away from protected routes", async ({ page }) => {
  for (const path of ["/app", "/onboarding", "/admin", "/financier", "/app/settings"]) {
    await page.goto(path);
    await expect(page).toHaveURL(new RegExp(`/login\\?next=${encodeURIComponent(path).replace(/%2F/g, "%2F")}`));
  }
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await shot(page, "01-login-ar");
});

test("client-side validation and generic login error", async ({ page }) => {
  await page.goto("/register");
  await page.getByRole("button", { name: "إنشاء الحساب" }).click();
  await expect(page.getByText("اكتب اسمك (حرفين على الأقل)")).toBeVisible();
  await expect(page.getByText("كلمة المرور 10 أحرف على الأقل")).toBeVisible();
  await expect(page.getByText("لازم توافق للمتابعة").first()).toBeVisible();
  await shot(page, "02-register-validation");
  await login(page, "nobody@example.com", "Wrong-password-1");
  await expect(page.locator("#login-error")).toContainText("البريد/الهاتف أو كلمة المرور غير صحيحة");
});

test("register → conversational onboarding → dashboard → logout → login", async ({ page }) => {
  const email = `e2e-${uniq}@example.com`;
  await page.goto("/register");
  await page.getByLabel("الاسم الكامل").fill("شيخة البلوشية");
  await page.getByLabel("البريد الإلكتروني", { exact: true }).fill(email);
  await page.locator("#password").fill(PW);
  await page.getByLabel("أوافق على شروط الاستخدام").check();
  await page.getByLabel(/أوافق على سياسة الخصوصية/).check();
  await page.getByRole("button", { name: "إنشاء الحساب" }).click();

  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByText("شو اسم مشروعك؟")).toBeVisible();
  await page.getByPlaceholder("مثال: حلويات أم سالم").fill("عطور شيخة");
  await page.getByRole("button", { name: "إرسال" }).click();
  await expect(page.getByText("شو نوع المنتجات أو الخدمات اللي تقدمها؟")).toBeVisible();
  await page.getByRole("button", { name: "العطور والبخور" }).click();
  await page.getByPlaceholder(/مثال: حلوى عُمانية/).fill("بخور، دخون، عطور زيتية");
  await page.getByRole("button", { name: "إرسال" }).click();
  await expect(page.getByText("في أي ولاية مشروعك؟")).toBeVisible();
  await page.getByRole("button", { name: "وادي بني خالد" }).click();
  await page.getByRole("button", { name: "رسائل واتساب" }).click();
  await expect(page.getByText(/هل عندك مصاريف ثابتة؟/)).toBeVisible();
  await page.getByTestId("step-fixed").getByRole("button", { name: "نعم" }).click();
  await page.getByLabel("البند").fill("إيجار مخزن");
  await page.getByLabel("المبلغ الشهري").fill("12.3456");
  await expect(page.getByText("مبلغ غير صحيح (حتى 3 خانات عشرية)")).toBeVisible();
  await page.getByLabel("المبلغ الشهري").fill("٤٥٫٥");
  await page.getByRole("button", { name: "أضف مصروف" }).click();
  await page.getByLabel("البند").nth(1).fill("إعلانات إنستغرام");
  await page.getByLabel("المبلغ الشهري").nth(1).fill("20");
  await expect(page.getByText("65.500 ر.ع")).toBeVisible();
  await shot(page, "03-onboarding-chat", false);
  await page.getByRole("button", { name: "تم" }).click();
  await page.getByRole("button", { name: "نقدًا" }).click();
  await page.getByRole("button", { name: "بالآجل (دين)" }).click();
  await page.getByRole("button", { name: "تم" }).click();
  await page.getByRole("button", { name: "لا، شكراً" }).click();
  await expect(page.getByTestId("onboarding-summary")).toContainText("عطور شيخة");
  await expect(page.getByTestId("onboarding-summary")).toContainText("وادي بني خالد");
  await shot(page, "04-onboarding-summary", false);
  await page.getByTestId("onboarding-submit").click();

  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByTestId("welcome")).toContainText("شيخة");
  const summary = page.getByTestId("business-summary");
  await expect(summary).toContainText("العطور والبخور");
  await expect(summary).toContainText("وادي بني خالد");
  await expect(summary).toContainText("65.500 ر.ع");
  // Phase 2: a brand-new business has no transactions yet, so the dashboard shows its empty state (no fake figures)
  await expect(page.getByTestId("dashboard-empty")).toBeVisible();
  await shot(page, "05-dashboard-desktop-ar");

  // persisted server-side (read back through the API with this session)
  const res = await page.request.get("/api/v1/businesses");
  const list = await res.json();
  expect(list).toHaveLength(1);
  expect(list[0].profile.fixed_expenses_total_baisa).toBe(65500);
  expect(list[0].profile.payment_methods).toEqual(["cash", "credit"]);
  expect(list[0].profile.aggregate_consent).toBe(false);
  expect(list[0].is_demo).toBe(false);

  // Phase 5: the financial passport is a live module (new businesses start on a Professional trial)
  await page.getByRole("link", { name: /الجواز المالي/ }).first().click();
  await expect(page.getByRole("heading", { name: "الجواز المالي الرقمي" })).toBeVisible();
  await expect(page.getByTestId("pp-generate")).toBeVisible();

  // logout
  await page.getByTestId("user-menu").click();
  await page.getByTestId("logout").click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/app");
  await expect(page).toHaveURL(/\/login\?next=/);
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);

  // login again
  await login(page, email, PW);
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByTestId("business-summary")).toContainText("وادي بني خالد");
});

test("RTL ⇄ LTR switching persists and flips layout", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.locator("html")).toHaveAttribute("lang", "ar");
  await page.getByTestId("locale-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("smart business ledger");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  await shot(page, "06-landing-en");
  await page.getByTestId("locale-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
});

test.describe("demo accounts and roles", () => {
  test.skip(!DEMO_PW, "DEMO_ACCOUNT_PASSWORD not provided");

  test("demo owner sees demo-labelled dashboard; sidebar on the start side in both directions", async ({ page }) => {
    await login(page, "umsalem@demo.dafter.example", DEMO_PW);
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.getByText("بيانات تجريبية").first()).toBeVisible();
    await expect(page.getByTestId("business-summary")).toContainText("21.500 ر.ع");
    const aside = page.locator("aside").first();
    const rtlBox = await aside.boundingBox();
    expect(rtlBox!.x).toBeGreaterThan(1000); // RTL: sidebar on the right
    await page.getByTestId("notifications").click();
    await expect(page.getByText("نشاط الحساب الأخير")).toBeVisible();
    await expect(page.getByText("تسجيل دخول").first()).toBeVisible();
    await shot(page, "07-notifications");
    await page.keyboard.press("Escape");
    await page.getByTestId("locale-toggle").click();
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
    await expect(page.getByTestId("business-summary")).toContainText("OMR 21.500");
    const ltrBox = await aside.boundingBox();
    expect(ltrBox!.x).toBeLessThan(10); // LTR: sidebar on the left
    await shot(page, "08-dashboard-desktop-en");
    await page.getByTestId("locale-toggle").click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).toHaveClass(/dark/);
    await shot(page, "09-dashboard-dark");
    await page.getByTestId("theme-toggle").click();
    // owner cannot open the admin portal
    await page.goto("/admin");
    await expect(page).toHaveURL(/\/app$/);
    expect((await page.request.get("/api/v1/portals/admin/access")).status()).toBe(403);
  });

  test("financier is routed to its portal with server-verified access", async ({ page }) => {
    await login(page, "financier@demo.dafter.example", DEMO_PW);
    await expect(page).toHaveURL(/\/financier$/);
    await expect(page.getByTestId("portal-verified")).toBeVisible();
    await page.goto("/app");
    await expect(page).toHaveURL(/\/financier$/);
    expect((await page.request.get("/api/v1/businesses")).status()).toBe(403);
    await shot(page, "10-financier-portal");
  });

  test("mobile layout: bottom navigation, no sidebar", async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "ar-OM" });
    const page = await ctx.newPage();
    await login(page, "khalid@demo.dafter.example", DEMO_PW);
    await expect(page).toHaveURL(/\/app$/);
    await expect(page.locator("aside").first()).toBeHidden();
    const bottom = page.getByRole("navigation", { name: "القائمة" }).last();
    await expect(bottom).toBeVisible();
    const tap = await page.getByTestId("more-menu").boundingBox();
    expect(tap!.height).toBeGreaterThanOrEqual(44); // touch target
    await shot(page, "11-dashboard-mobile", false);
    await page.getByTestId("more-menu").click();
    await expect(page.getByRole("dialog")).toContainText("الجواز المالي");
    await shot(page, "12-mobile-menu", false);
    await ctx.close();
  });
});

test("design system page renders", async ({ page }) => {
  await page.goto("/design-system");
  await expect(page.getByRole("heading", { name: "نظام التصميم" })).toBeVisible();
  await page.getByRole("button", { name: "افتح نافذة" }).click();
  await expect(page.getByRole("dialog")).toContainText("تأكيد العملية");
  await page.keyboard.press("Escape");
  await shot(page, "13-design-system");
});
