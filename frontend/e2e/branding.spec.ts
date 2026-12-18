import { expect, test, type Locator, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

/**
 * Branding: the DAFTER logo on public pages, the logos of the three fictional demo businesses, and the owner's
 * logo upload in Settings (the API validates and re-encodes it). Runs on the isolated e2e stack.
 */
const SHOTS = "../docs/screenshots/branding";
test.use({ deviceScaleFactor: 2 });
test.describe.configure({ mode: "serial" });

async function shot(page: Page, name: string) {
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

/** The image really decoded (not a broken icon). */
async function expectLoaded(img: Locator) {
  await expect(img).toBeVisible();
  await expect.poll(() => img.evaluate((el) => (el as HTMLImageElement).complete && (el as HTMLImageElement).naturalWidth), { timeout: 10_000 }).toBeGreaterThan(0);
}

const UPLOAD = readFileSync("public/demo-logos/aisha.webp");
const RESTORE = readFileSync("../backend/app/demo/logos/umsalem.webp");   // the seeded original

test("platform logo on the landing, sign-in and demo pages", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expectLoaded(page.getByAltText("دَفْتَر — مساعدك الذكي لإدارة مشروعك"));
  await shot(page, "01-landing");
  await page.goto("/login");
  await expectLoaded(page.getByAltText("دَفْتَر — مساعدك الذكي لإدارة مشروعك"));
  await shot(page, "02-login");
  await page.goto("/demo");
  for (const a of ["umsalem", "aisha", "maryam"]) {
    await expectLoaded(page.getByTestId(`demo-profile-${a}`).getByTestId("business-logo").locator("img"));
  }
  await shot(page, "03-demo-cards");
});

test("demo business logo on the dashboard, sidebar and topbar; owner replaces it in Settings", async ({ page }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/demo");
  await page.getByTestId("demo-start-umsalem").click();
  await expect(page).toHaveURL(/\/app$/, { timeout: 20_000 });
  await page.getByTestId("tour-end").click();
  const sidebarLogo = page.getByTestId("sidebar-business").locator("img");
  await expectLoaded(sidebarLogo);
  const src = await sidebarLogo.getAttribute("src");
  expect(src).toMatch(/^\/api\/v1\/businesses\/[0-9a-f-]+\/logo\?v=[0-9a-f]{16}$/);
  await expectLoaded(page.getByAltText("حلويات أم سالم").first());
  await shot(page, "04-dashboard");

  await page.goto("/app/settings");
  const card = page.getByTestId("logo-settings");
  await expectLoaded(card.locator("img"));
  await page.getByTestId("logo-input").setInputFiles({ name: "new.webp", mimeType: "image/webp", buffer: UPLOAD });
  await expect(page.getByText("تم حفظ الشعار")).toBeVisible();
  await expect.poll(() => card.locator("img").getAttribute("src")).not.toBe(src);
  await expectLoaded(card.locator("img"));
  await shot(page, "05-settings-uploaded");

  // a non-image is refused before upload; nothing changes
  await page.getByTestId("logo-input").setInputFiles({ name: "x.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByText("اختر صورة PNG أو JPEG أو WebP")).toBeVisible();

  await page.getByTestId("logo-remove").click();
  await expect(page.getByText("تمت إزالة الشعار")).toBeVisible();
  await expect(card.getByTestId("business-logo").locator("img")).toHaveCount(0);
  await expect(card.getByRole("img", { name: "حلويات أم سالم" })).toBeVisible();   // initials fallback

  // restore the demo logo so later runs see the seeded state
  await page.getByTestId("logo-input").setInputFiles({ name: "umsalem.webp", mimeType: "image/webp", buffer: RESTORE });
  await expect(page.getByText("تم حفظ الشعار")).toBeVisible();
  await expectLoaded(card.locator("img"));
});

test("logos stay legible in dark mode and on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/demo");
  await page.getByTestId("demo-start-aisha").click();
  await expect(page).toHaveURL(/\/app$/, { timeout: 20_000 });
  await page.getByTestId("tour-end").click();
  await page.evaluate(() => { localStorage.setItem("theme", "dark"); });
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expectLoaded(page.getByTestId("sidebar-business").locator("img"));
  await shot(page, "06-dashboard-dark");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expectLoaded(page.locator("header").getByTestId("business-logo").locator("img").first());
  await shot(page, "07-mobile-dark");
  await page.evaluate(() => { localStorage.setItem("theme", "light"); });
});
