import { expect, test, type Browser, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import fs from "node:fs";

/**
 * Phase 7 — final QA through the real UI on the isolated test stack (scripts/e2e.sh):
 *  - automated accessibility scan (axe-core, WCAG 2.0/2.1 A + AA rules) of every main page of the four portals;
 *  - no horizontal overflow on a phone for every owner page; English LTR layout;
 *  - security headers (CSP) and no CSP violations in the console;
 *  - account rights end to end: change password, export data, delete account (with confirmation and grace period).
 * Axe is an automated subset of WCAG: it does not replace a manual audit with assistive technology.
 */
const OUT = "../docs/screenshots/phase7";
const DEMO_PW = process.env.DEMO_ACCOUNT_PASSWORD ?? "";
test.describe.configure({ mode: "serial" });

const OWNER_PAGES = ["/app", "/app/assistant", "/app/transactions", "/app/transactions/new", "/app/products",
  "/app/parties", "/app/cashflow", "/app/insights", "/app/pricing", "/app/reports", "/app/passport",
  "/app/subscription", "/app/settings"];
const PUBLIC_PAGES = ["/", "/login", "/register", "/demo", "/verify"];

type Finding = { page: string; id: string; impact: string; help: string; nodes: number; sample: string };
const findings: Finding[] = [];

async function login(page: Page, who: string) {
  await page.goto("/login");
  await page.getByLabel("البريد الإلكتروني أو رقم الهاتف").fill(`${who}@demo.dafter.example`);
  await page.locator("#password").fill(DEMO_PW);
  await page.getByRole("button", { name: "تسجيل الدخول" }).click();
  await expect(page).toHaveURL(/\/(app|financier|economy|admin)$/);
}

/** Pages poll in the background (notifications), so "networkidle" may never come: wait for content instead. */
async function settle(page: Page) {
  await page.waitForLoadState("load");
  await page.locator("main, h1").first().waitFor({ state: "visible", timeout: 15_000 }).catch(() => undefined);
  await page.waitForTimeout(1500);
}

async function scan(page: Page, path: string) {
  await page.goto(path);
  await settle(page);
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .exclude("[data-sonner-toaster]").analyze();
  for (const v of r.violations) {
    findings.push({ page: path, id: v.id, impact: v.impact ?? "unknown", help: v.help, nodes: v.nodes.length,
      sample: v.nodes[0]?.target.join(" ") ?? "" });
  }
}

async function withRole(browser: Browser, who: string | null, fn: (p: Page) => Promise<void>) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  if (who) await login(page, who);
  await fn(page);
  await ctx.close();
}

test("accessibility: axe scan of public, owner, financier, economy and admin pages", async ({ browser }) => {
  test.setTimeout(300_000);
  await withRole(browser, null, async (p) => { for (const path of PUBLIC_PAGES) await scan(p, path); });
  await withRole(browser, "umsalem", async (p) => { for (const path of OWNER_PAGES) await scan(p, path); });
  await withRole(browser, "financier", async (p) => scan(p, "/financier"));
  await withRole(browser, "analyst", async (p) => scan(p, "/economy"));
  await withRole(browser, "admin", async (p) => scan(p, "/admin"));
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(`${OUT}/a11y-report.json`, JSON.stringify(findings, null, 2));
  const blocking = findings.filter((f) => f.impact === "critical" || f.impact === "serious");
  expect(blocking, JSON.stringify(blocking, null, 2)).toEqual([]);
});

test("mobile: every owner page fits a 360px phone without horizontal scrolling", async ({ browser }) => {
  test.setTimeout(180_000);
  const ctx = await browser.newContext({ viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await login(page, "maryam");
  const wide: string[] = [];
  for (const path of OWNER_PAGES) {
    await page.goto(path);
    await settle(page);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (over > 1) wide.push(`${path}: +${over}px`);
  }
  await page.goto("/app");
  await settle(page);
  await page.screenshot({ path: `${OUT}/01-mobile-360-dashboard.png` });
  await ctx.close();
  expect(wide).toEqual([]);
});

test("English LTR layout and security headers", async ({ page }) => {
  const csp: string[] = [];
  page.on("console", (m) => { if (/Content Security Policy|Refused to/.test(m.text())) csp.push(m.text()); });
  const res = await page.goto("/login");
  const h = res!.headers();
  expect(h["content-security-policy"]).toContain("default-src 'self'");
  expect(h["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(h["x-frame-options"]).toBe("DENY");
  await login(page, "aisha");
  await page.getByRole("button", { name: "English" }).first().click();
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await page.goto("/app/insights");
  await settle(page);
  await page.screenshot({ path: `${OUT}/02-english-ltr-insights.png` });
  // back to Arabic for the following tests
  await page.getByRole("button", { name: "العربية" }).first().click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  expect(csp).toEqual([]);
});

test("PWA: manifest, service worker registration and offline fallback", async ({ page, context }) => {
  await page.goto("/login");
  await settle(page);
  const manifest = await page.request.get("/manifest.webmanifest");
  expect(manifest.ok()).toBeTruthy();
  expect((await manifest.json()).dir).toBe("rtl");
  const scope = await page.evaluate(async () => {
    const reg = await navigator.serviceWorker.ready;
    return reg.scope;
  });
  expect(scope).toMatch(/\/$/);
  // the worker never stores API responses
  const cached = await page.evaluate(async () => {
    const urls: string[] = [];
    for (const k of await caches.keys()) for (const r of await (await caches.open(k)).keys()) urls.push(r.url);
    return urls;
  });
  expect(cached.some((u) => u.includes("/offline.html"))).toBeTruthy();
  expect(cached.some((u) => u.includes("/api/"))).toBeFalsy();
  // offline navigation shows the bilingual offline page instead of a browser error
  await page.reload();
  await settle(page);
  await context.setOffline(true);
  await page.goto("/app/transactions").catch(() => undefined);
  await expect(page.getByText("أنت غير متصل بالإنترنت")).toBeVisible();
  await page.screenshot({ path: `${OUT}/04-offline-fallback.png` });
  await context.setOffline(false);
});

test("account rights: change password, export, delete with confirmation (grace period)", async ({ page }) => {
  test.setTimeout(120_000);
  const email = `qa-${Date.now()}@example.com`;
  const pw = "Sinaw-Souq-Friday-2026";
  const pw2 = "Ibra-Old-Town-2027!";
  // a fresh, real (non-demo) owner created through the public API, with a completed onboarding
  await page.goto("/login");
  const status = await page.evaluate(async ({ email, pw }) => {
    const csrf = (await (await fetch("/api/v1/auth/csrf")).json()).csrf_token as string;
    const h = { "content-type": "application/json", "x-csrf-token": csrf };
    const reg = await fetch("/api/v1/auth/register", { method: "POST", headers: h, body: JSON.stringify({
      full_name: "مختبر الجودة", email, password: pw, accept_terms: true, accept_privacy: true }) });
    // signing in rotates the CSRF token: take the new one
    const csrf2 = (await (await fetch("/api/v1/auth/csrf")).json()).csrf_token as string;
    const biz = await fetch("/api/v1/businesses", { method: "POST", headers: { ...h, "x-csrf-token": csrf2 }, body: JSON.stringify({
      name: "مشروع اختبار الجودة", category: "sweets_bakery", products_description: "حلوى", wilayat: "ibra",
      recording_method: "paper_notebook", has_fixed_expenses: false, fixed_expenses: [], payment_methods: ["cash"],
      aggregate_consent: false }) });
    return [reg.status, biz.status];
  }, { email, pw });
  expect(status).toEqual([201, 201]);
  await page.goto("/app/settings");
  await expect(page.getByTestId("account-privacy")).toBeVisible();
  // change password
  await page.locator("#pw-current").fill(pw);
  await page.locator("#pw-new").fill(pw2);
  await page.getByTestId("pw-save").click();
  await expect(page.getByText("تم تغيير كلمة المرور")).toBeVisible();
  // export
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-data").click()]);
  expect(dl.suggestedFilename()).toMatch(/^dafter-export-.*\.zip$/);
  // delete: confirm disabled until password + DELETE
  await page.getByTestId("delete-account").click();
  const confirm = page.getByTestId("delete-confirm");
  await expect(confirm).toBeDisabled();
  await page.locator("#del-pw").fill(pw2);
  await page.getByTestId("delete-word").fill("delete");
  await expect(confirm).toBeDisabled();
  await page.getByTestId("delete-word").fill("DELETE");
  await expect(confirm).toBeEnabled();
  await page.waitForTimeout(800); // let the dialog's open animation finish before the screenshot
  await page.screenshot({ path: `${OUT}/03-delete-account-confirmation.png` });
  await confirm.click();
  await expect(page).toHaveURL(/\/login/);
  const me = await page.request.get("/api/v1/auth/me");
  expect(me.status()).toBe(401);
});
