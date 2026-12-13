import { expect, test, type Page } from "@playwright/test";

/**
 * Phase 3 — AI assistant & voice, through the real UI against the isolated test stack (scripts/e2e.sh).
 * The understanding engine in this stack is the deterministic rules engine (no LLM is configured); the UI
 * says so. Voice uses Chromium's fake microphone; there is no server STT, so the typed-transcript fallback is
 * what is exercised. Every expected figure is derived by hand from the sentences typed below.
 */
const SHOTS = "../docs/screenshots/phase3";
const PW = "Nakhal-Sunset-2026";
const uniq = Date.now().toString(36);

test.use({
  deviceScaleFactor: 2,
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

async function shot(page: Page, name: string, fullPage = true) {
  await page.waitForTimeout(700);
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
  return (await page.context().cookies()).find((x) => x.name === "dafter_csrf")?.value ?? "";
}

async function freshOwner(page: Page, name: string, locale: "ar" | "en" = "ar") {
  const email = `p3-${name}-${uniq}@example.com`;
  let r = await page.request.post("/api/v1/auth/register", {
    headers: { "x-csrf-token": await csrf(page) },
    data: { full_name: "مريم البلوشية", email, password: PW, locale, accept_terms: true, accept_privacy: true },
  });
  expect(r.status()).toBe(201);
  r = await page.request.post("/api/v1/businesses", {
    headers: { "x-csrf-token": await csrf(page) },
    data: { name: `حلويات مريم ${name}`, category: "sweets_bakery", products_description: "حلوى وكيك", wilayat: "ibra",
      recording_method: "paper_notebook", has_fixed_expenses: false, fixed_expenses: [], payment_methods: ["cash", "credit"] },
  });
  expect(r.status()).toBe(201);
  return (await r.json()).id as string;
}

async function say(page: Page, text: string) {
  const before = await page.getByTestId("msg-assistant").count();
  await page.getByTestId("chat-input").fill(text);
  await page.getByTestId("chat-send").click();
  await expect(page.getByTestId("msg-assistant")).toHaveCount(before + 1, { timeout: 20_000 });
  return page.getByTestId("msg-assistant").nth(before);
}

test("Arabic conversation records transactions only after confirmation and updates the dashboard", async ({ page }) => {
  test.setTimeout(120_000);
  await freshOwner(page, "conv");
  await page.goto("/app");
  await expect(page.getByTestId("dashboard-empty")).toBeVisible();

  await page.goto("/app/assistant");
  await expect(page.getByTestId("mode-badge")).toContainText("قواعد حتمية");
  await expect(page.getByTestId("suggestions")).toBeVisible();
  await shot(page, "01-assistant-empty", false);

  // 1) required example 1 — sale 10 × 3.000 = 30.000, nothing saved before confirmation
  let reply = await say(page, "اليوم بعت عشر علب حلوى، كل علبة بثلاثة ريالات.");
  const card = reply.getByTestId("txn-preview");
  await expect(card.getByTestId("pv-product")).toHaveText("حلوى");
  await expect(card.getByTestId("pv-qty")).toHaveText("10");
  await expect(card.getByTestId("pv-total")).toContainText("30.000");
  await expect(card.getByTestId("pv-paid")).toContainText("30.000");
  for (const k of ["understand", "records", "compute", "risks", "recommend"]) {
    await expect(page.getByTestId(`step-${k}`)).toHaveAttribute("data-status", "done");
  }
  expect((await (await page.request.get(`/api/v1/businesses/${await bid(page)}/transactions`)).json()).total).toBe(0);
  await shot(page, "02-sale-preview", false);
  await card.getByTestId("pv-confirm").click();
  await expect(page.getByTestId("card-saved")).toBeVisible();
  await expect(card).toContainText("تم الحفظ");

  // 2) required example 3 — partial payment: the assistant asks for the customer, then shows 25 / 10 / 15
  reply = await say(page, "بعت بخمسة وعشرين ريال، بس الزبونة دفعت عشرة والباقي بعدين.");
  await expect(reply.getByTestId("card-clarify")).toBeVisible();
  await expect(reply).toContainText("ما اسم العميل");
  reply = await say(page, "اسمها أم أحمد");
  const credit = reply.getByTestId("txn-preview");
  await expect(credit.getByTestId("pv-total")).toContainText("25.000");
  await expect(credit.getByTestId("pv-paid")).toContainText("10.000");
  await expect(credit.getByTestId("pv-outstanding")).toContainText("15.000");
  await expect(credit.getByTestId("pv-party")).toHaveText("أم أحمد");
  await shot(page, "03-partial-payment-preview", false);
  await credit.getByTestId("pv-confirm").click();
  await expect(page.getByTestId("card-saved")).toHaveCount(2);

  // 3) required example 4 — delivery expense 2.500, edited on the card to 3.000 before confirming
  reply = await say(page, "دفعت ريالين ونص للتوصيل.");
  const exp = reply.getByTestId("txn-preview");
  await expect(exp.getByTestId("pv-total")).toContainText("2.500");
  await exp.getByTestId("pv-cancel").click();
  await expect(exp).toContainText("أُلغي");
  reply = await say(page, "دفعت ريالين ونص للتوصيل.");
  await reply.getByTestId("pv-confirm").click();
  await expect(page.getByTestId("card-saved")).toHaveCount(3);

  // 4) questions answered from the ledger: net profit = 30 + 25 − 2.5 = 52.500; receivable from أم أحمد 15.000
  reply = await say(page, "كم ربحت هالشهر؟");
  await expect(reply.getByTestId("card-profit")).toContainText("52.500");
  reply = await say(page, "أم أحمد باقي عليها فلوس؟");
  await expect(reply).toContainText("15.000");
  await shot(page, "04-conversation", true);

  // 5) the dashboard reflects the confirmed transactions
  await page.goto("/app");
  await expect(page.getByTestId("kpi-sales")).toContainText("55.000");
  await expect(page.getByTestId("kpi-expenses")).toContainText("2.500");
  await expect(page.getByTestId("kpi-receivables")).toContainText("15.000");
  await expect(page.getByTestId("kpi-net")).toContainText("52.500");
  await shot(page, "05-dashboard-after", true);

  // 6) the transactions list shows the assistant as the source
  await page.goto("/app/transactions");
  await expect(page.getByText("المساعد").first()).toBeVisible();
});

test("voice: live waveform, editable transcript (typed fallback without server STT), voice source", async ({ page }) => {
  test.setTimeout(90_000);
  await freshOwner(page, "voice");
  await page.goto("/app/assistant");
  await page.getByTestId("mic-start").click();
  await expect(page.getByTestId("waveform")).toBeVisible();
  await page.waitForTimeout(1600);
  await expect(page.getByTestId("rec-timer")).not.toHaveText("0:00");
  await shot(page, "06-voice-recording", false);
  await page.getByTestId("mic-stop").click();
  const transcript = page.getByTestId("transcript");
  await expect(transcript).toBeVisible();
  await expect(page.getByTestId("play-recording")).toBeVisible();
  await transcript.fill("خذيت اليوم طحين وسكر بثمانية ريالات ونص.");
  await shot(page, "07-voice-transcript-review", false);
  await page.getByTestId("transcript-send").click();
  const reply = page.getByTestId("msg-assistant").first();
  await expect(reply.getByTestId("pv-total")).toContainText("8.500", { timeout: 20_000 });
  await expect(page.getByTestId("msg-user").last().locator("svg")).toBeVisible(); // mic icon = voice message
  await reply.getByTestId("pv-confirm").click();
  await expect(page.getByTestId("card-saved")).toBeVisible();
  const tx = await (await page.request.get(`/api/v1/businesses/${await bid(page)}/transactions`)).json();
  expect(tx.items[0].source).toBe("agent_voice");
  expect(tx.items[0].total_baisa).toBe(8500);
});

test("dashboard quick entry, analysis cards, English and mobile layouts", async ({ page }) => {
  test.setTimeout(120_000);
  await freshOwner(page, "cards");
  await page.goto("/app");
  await page.getByTestId("assistant-card-input").fill("بعت ٣ علب حلوى بـ ٢.٥");
  await page.getByTestId("assistant-card-send").click();
  await expect(page).toHaveURL(/\/app\/assistant/);
  let reply = page.getByTestId("msg-assistant").first();
  await expect(reply.getByTestId("card-clarify")).toBeVisible({ timeout: 20_000 }); // per box or in total?
  reply = await say(page, "للعلبة");
  await expect(reply.getByTestId("pv-total")).toContainText("7.500");
  await reply.getByTestId("pv-edit").click();
  await page.getByTestId("ed-qty").fill("4");
  await page.getByTestId("ed-paid").fill("5");
  await page.getByTestId("ed-party").fill("خالد");
  await page.getByTestId("ed-save").click();
  await expect(reply.getByTestId("pv-total")).toContainText("10.000");
  await expect(reply.getByTestId("pv-outstanding")).toContainText("5.000");
  await reply.getByTestId("pv-confirm").click();
  await expect(page.getByTestId("card-saved")).toBeVisible();

  reply = await say(page, "في شي لازم أنتبه له؟");
  await expect(reply.getByTestId("card-risks")).toBeVisible();
  reply = await say(page, "طلع لي تقرير الشهر");
  await expect(reply.getByTestId("card-report")).toContainText("10.000");
  reply = await say(page, "هل أقدر آخذ تمويل؟");
  await expect(reply.getByTestId("card-financing")).toBeVisible();
  await shot(page, "08-analysis-cards", true);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.getByTestId("chat-input")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/09-mobile.png` });
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.context().addCookies([{ name: "dafter_locale", value: "en", url: page.url() }]);
  await page.goto("/app/assistant");
  await expect(page.getByTestId("mode-badge")).toContainText("Deterministic rules");
  await say(page, "كم بعت هالشهر؟");
  await shot(page, "10-english", false);
});

async function bid(page: Page): Promise<string> {
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  return me.businesses[0].business_id;
}
