// Phase 6 — guided judge demonstration strings.
import { useCallback } from "react";
import { useI18n } from "@/lib/i18n";
import type { OwnerAccount, StepKey } from "@/lib/demo";

type StepText = { title: string; body: string; action?: string };

const ar = {
  badge: "عرض توضيحي · بيانات اصطناعية",
  page: {
    title: "تجربة الحكام",
    lead: "جولة موجّهة من 11 خطوة في 3 إلى 5 دقائق: تسجيل معاملة بالعامية العُمانية، تحليل مالي مدعوم بالأرقام، تنبيه استباقي، التسعير، الجواز المالي، ثم لوحة التنمية لشمال الشرقية.",
    synthetic: "كل المشاريع والأرقام في هذا العرض اصطناعية ووهمية — لا تمثل أشخاصاً أو مشاريع حقيقية.",
    acts: [
      { t: "١. تكلّم مع دفترك", d: "سجّل بيعاً بصوتك أو بالكتابة، راجع ما فهمه دفتر، ثم أكّد — وتتحدث الأرقام فوراً." },
      { t: "٢. افهم مشروعك", d: "اسأل «كيف وضع مشروعي هذا الشهر؟» وشاهد تحليلاً من أرقامك، وتنبيهاً استباقياً بدليل." },
      { t: "٣. انمُ بثقة", d: "سعّر منتجك، أنشئ جوازك المالي الموقّع، وشاهد صورة الاقتصاد المحلي المجمّعة بلا هويات." },
    ],
    choose: "اختر مشروعاً للبدء", start: "ابدأ الجولة", starting: "جارٍ الدخول…", recommended: "مقترح للجولة",
    roles: "بوابات أخرى (حسابات وهمية)", financier: "جهة التمويل", analyst: "جهة التنمية", admin: "مدير النظام",
    adminNote: "بيانات دخول المدير في دليل العرض المحلي (docs/DEMO_GUIDE_AR.md) — لا دخول بنقرة واحدة للمدير.",
    open: "فتح", disabledTitle: "الدخول بنقرة واحدة غير مفعّل",
    disabledBody: "شغّل الخادم مع DEMO_MODE=true (بيئة محلية فقط) أو سجّل الدخول بالحسابات التجريبية الموضحة في docs/DEMO_GUIDE_AR.md.",
    login: "تسجيل الدخول", offline: "يعمل بدون واجهات مدفوعة: الحسابات المالية حتمية، والمساعد يعمل بمحرك قواعد محلي معلَن، والصوت عبر المتصفح أو الكتابة.",
    time: "٣–٥ دقائق", steps: "11 خطوة",
  },
  profiles: {
    umsalem: { kind: "حلوى بيتية", story: ["نمو المبيعات ومواسم رمضان والأعياد", "ارتفاع مصاريف التغليف الشهر الماضي", "طلب حفل زواج آجل لم يُحصّل منذ 48 يوماً", "كيك الزعفران الأعلى هامشاً"] },
    aisha: { kind: "بخور وعطور", story: ["مبيعات موسمية قوية قبل الأعياد", "شراء مخزون عود كبير اليوم", "السيولة أقل من الحد الذي حددته (خطر نقدي)", "البخور الفاخر الأعلى هامشاً"] },
    maryam: { kind: "حرف يدوية", story: ["موسم الشتاء والسياحة", "طلبية فندق آجلة منذ 40 يوماً", "ارتفاع رسوم المعارض", "السلة الكبيرة الأعلى هامشاً"] },
  } as Record<OwnerAccount, { kind: string; story: string[] }>,
  tour: {
    title: "جولة الحكام", stepOf: "الخطوة {n} من {total}", next: "التالي", prev: "السابق", go: "اذهب", finish: "إنهاء الجولة",
    minimize: "تصغير", expand: "عرض الجولة", all: "كل الخطوات", reset: "إعادة ضبط بيانات العرض", end: "إنهاء",
    say: "قل أو اكتب:", send: "أرسل هذه الجملة", orMic: "أو اضغط الميكروفون وقلها بصوتك.",
    waitingFor: "بانتظار: {e}", waiting: { preview: "ظهور المعاينة", saved: "تأكيد الحفظ", answered: "وصول الإجابة", passport: "إنشاء الجواز" },
    switchAs: "سيتم الدخول كحساب «جهة التنمية» الوهمي.", backOwner: "العودة لحساب صاحب المشروع",
    engine: "المحرك: {e}", rules: "وضع القواعد المحلي (بدون نموذج لغوي)", llm: "نموذج لغوي: {p}",
    doneTitle: "انتهت الجولة 🎉", doneBody: "شاهدت الرحلة كاملة. يمكنك فتح بوابة جهة التمويل، أو إعادة ضبط البيانات لجولة جديدة.",
    openFinancier: "بوابة جهة التمويل", restart: "ابدأ من جديد", switching: "جارٍ تبديل الحساب…",
  },
  steps: {
    dashboard: { title: "لوحة المشروع", body: "أرقام هذا الشهر محسوبة من سجلات المشروع (بيانات اصطناعية) — المبيعات، صافي الربح، النقد والديون. لا يحسب أي نموذج لغوي أي رقم.", action: "افتح لوحة التحكم" },
    record: { title: "سجّل معاملة بالعامية", body: "أرسل الجملة كما يقولها صاحب المشروع. يمكنك أيضاً استخدام الميكروفون: التحويل يتم عبر المتصفح أو مزوّد مهيأ فقط — وإن لم يتوفر تكتب النص.", action: "أرسل الجملة" },
    extracted: { title: "ما فهمه دفتر", body: "بطاقة المعاينة تعرض النوع والمنتج والكمية والسعر وطريقة الدفع. لم يُحفظ أي شيء بعد — ويمكن التعديل قبل الحفظ." },
    confirm: { title: "أكّد بنفسك", body: "اضغط «تأكيد وحفظ» في بطاقة المعاينة. لا تُحفظ أي معاملة استخرجها الذكاء الاصطناعي دون تأكيدك الصريح." },
    updated: { title: "الأرقام تتحدث فوراً", body: "لاحظ بطاقة «لوحة اللحظة» بجانب المحادثة: مبيعات الشهر وصافي الربح والنقد تحدثت من القيد المحاسبي مباشرة.", action: "افتح لوحة التحكم" },
    ask: { title: "اسأل عن وضع مشروعك", body: "سؤال طبيعي بالعامية؛ المساعد يستدعي أدوات حسابية حتمية ثم يشرح النتيجة.", action: "اسأل السؤال" },
    analysis: { title: "تحليل مدعوم بالأرقام", body: "كل رقم في الإجابة من أداة حسابية على سجلاتك، وتظهر خطوات العمل في لوحة النشاط. لا يُعرض أي تفكير داخلي للنموذج." },
    proactive: { title: "تنبيه استباقي", body: "دفتر يراقب السجلات تلقائياً: خطر أو فرصة مع الدليل، ولماذا يهم، والخطوة التالية ومستوى الثقة. لا يغيّر شيئاً تلقائياً.", action: "افتح التحليلات" },
    pricing: { title: "مساعد التسعير الذكي", body: "احسب تكلفة الوحدة وسعر التعادل والسعر المقترح وجرّب أثر تغيير السعر — جرّب «{p}».", action: "افتح التسعير" },
    passport: { title: "الجواز المالي", body: "اضغط «إنشاء جواز جديد»: ملف موقّع رقمياً بفترة محددة، يوضّح أن البيانات مُدخلة ذاتياً وغير مدققة، ويُشارك فقط بموافقتك.", action: "افتح الجواز المالي" },
    economy: { title: "اقتصاد شمال الشرقية", body: "لوحة جهة التنمية: مؤشرات مجمّعة ومجهولة الهوية للولايات السبع، لا تُنشر مجموعة أقل من 5 مشاريع. المؤشرات هنا اصطناعية وموسومة.", action: "افتح كجهة تنمية" },
  } as Record<StepKey, StepText>,
  reset: {
    title: "إعادة ضبط بيانات العرض", for: "المشروع: {b}",
    body: "سيُحذف كل ما أُضيف أثناء العرض لهذا المشروع التجريبي فقط، ثم يُعاد توليد السجلات الاصطناعية نفسها:",
    items: ["المعاملات والقيود والديون والمنتجات والعملاء", "محادثات المساعد", "التوصيات والإشعارات", "الجوازات والمشاركات وطلبات المعلومات"],
    keep: "لا يمس أي مشروع حقيقي أو أي حساب آخر. يُسجَّل الإجراء في سجل التدقيق.",
    ack: "أفهم أن بيانات هذا المشروع التجريبي ستُستبدل", confirm: "أعد الضبط", working: "جارٍ إعادة التوليد… (قد يستغرق حتى 20 ثانية)",
    done: "أُعيد ضبط البيانات: {n} معاملة اصطناعية، و{r} توصيات.", ownerOnly: "سجّل الدخول كصاحب المشروع التجريبي لإعادة الضبط.",
    cancel: "إلغاء",
  },
  pulse: { title: "لوحة اللحظة", sub: "هذا الشهر · من القيد مباشرة", sales: "مبيعات الشهر", net: "صافي الربح", cash: "النقد المتاح" },
};

const en: typeof ar = {
  badge: "Demo · synthetic data",
  page: {
    title: "Judge experience",
    lead: "An 11-step guided tour in 3–5 minutes: record a sale in Omani Arabic, get data-backed analysis, a proactive alert, pricing, the financial passport, then the North Al Sharqiyah development dashboard.",
    synthetic: "All businesses and figures in this demo are synthetic and fictional — they do not represent real people or businesses.",
    acts: [
      { t: "1. Talk to your ledger", d: "Record a sale by voice or text, review what Dafter understood, confirm — and the numbers update at once." },
      { t: "2. Understand your business", d: "Ask “how is my business this month?” and get analysis from your numbers plus a proactive alert with evidence." },
      { t: "3. Grow with confidence", d: "Price a product, create a signed financial passport, and see the aggregated, anonymous regional economy." },
    ],
    choose: "Choose a business to start", start: "Start the tour", starting: "Signing in…", recommended: "Suggested",
    roles: "Other portals (fictional accounts)", financier: "Financing partner", analyst: "Development organization", admin: "Administrator",
    adminNote: "Administrator credentials are in the local demo guide (docs/DEMO_GUIDE_AR.md) — no one-click sign-in for the administrator.",
    open: "Open", disabledTitle: "One-click sign-in is not enabled",
    disabledBody: "Run the API with DEMO_MODE=true (local only) or sign in with the demo accounts listed in docs/DEMO_GUIDE_AR.md.",
    login: "Sign in", offline: "No paid APIs needed: financial calculations are deterministic, the assistant runs a clearly labelled local rules engine, and voice uses the browser or typing.",
    time: "3–5 minutes", steps: "11 steps",
  },
  profiles: {
    umsalem: { kind: "Home-made sweets", story: ["Sales growth with Ramadan and Eid seasons", "Packaging costs rose last month", "Wedding order on credit, unpaid for 48 days", "Saffron cake has the highest margin"] },
    aisha: { kind: "Incense & perfume", story: ["Strong seasonal sales before Eid", "Large oud stock purchase today", "Cash below the owner's threshold (cash risk)", "Premium incense has the highest margin"] },
    maryam: { kind: "Handicrafts", story: ["Winter and tourism season", "Hotel order on credit for 40 days", "Exhibition fees increased", "Large basket has the highest margin"] },
  },
  tour: {
    title: "Judge tour", stepOf: "Step {n} of {total}", next: "Next", prev: "Back", go: "Go", finish: "Finish tour",
    minimize: "Minimize", expand: "Show tour", all: "All steps", reset: "Reset demo data", end: "End",
    say: "Say or type:", send: "Send this sentence", orMic: "Or tap the microphone and say it.",
    waitingFor: "Waiting for: {e}", waiting: { preview: "the preview", saved: "the confirmation", answered: "the answer", passport: "the passport" },
    switchAs: "You will be signed in as the fictional development organization.", backOwner: "Back to the business owner",
    engine: "Engine: {e}", rules: "Local rules mode (no language model)", llm: "Language model: {p}",
    doneTitle: "Tour complete 🎉", doneBody: "You saw the whole journey. Open the financing partner portal, or reset the data for a new tour.",
    openFinancier: "Financing partner portal", restart: "Start again", switching: "Switching account…",
  },
  steps: {
    dashboard: { title: "Business dashboard", body: "This month's figures are computed from the business records (synthetic data) — sales, net profit, cash and receivables. No language model computes any number.", action: "Open dashboard" },
    record: { title: "Record in Omani Arabic", body: "Send the sentence as the owner would say it. You can also use the microphone: transcription uses the browser or a configured provider only — otherwise you type.", action: "Send the sentence" },
    extracted: { title: "What Dafter understood", body: "The preview card shows type, product, quantity, price and payment method. Nothing is saved yet — you can edit before saving." },
    confirm: { title: "Confirm it yourself", body: "Press “Confirm & save” on the preview card. No AI-extracted transaction is ever saved without your explicit confirmation." },
    updated: { title: "Numbers update instantly", body: "See the “Live view” card next to the chat: month sales, net profit and cash were updated straight from the ledger.", action: "Open dashboard" },
    ask: { title: "Ask how the business is doing", body: "A natural question in dialect; the assistant calls deterministic calculation tools, then explains.", action: "Ask the question" },
    analysis: { title: "Data-backed analysis", body: "Every number comes from a calculation tool on your records; the activity panel shows the work steps. No hidden model reasoning is shown." },
    proactive: { title: "Proactive alert", body: "Dafter monitors records automatically: a risk or opportunity with evidence, why it matters, the next step and confidence. Nothing changes automatically.", action: "Open insights" },
    pricing: { title: "Smart pricing assistant", body: "Compute unit cost, break-even and a suggested price, and simulate a price change — try “{p}”.", action: "Open pricing" },
    passport: { title: "Financial passport", body: "Press “Create new passport”: a digitally signed file for a fixed period, clearly marked self-reported and unaudited, shared only with your consent.", action: "Open passport" },
    economy: { title: "North Al Sharqiyah economy", body: "The development organization view: aggregated, anonymous indicators for the seven wilayats; no group under 5 businesses is published. Indicators here are synthetic and labelled.", action: "Open as development org" },
  },
  reset: {
    title: "Reset demo data", for: "Business: {b}",
    body: "Everything added during the demo to THIS demonstration business is deleted, then the same synthetic records are generated again:",
    items: ["Transactions, journal, receivables, products and customers", "Assistant conversations", "Recommendations and notifications", "Passports, shares and information requests"],
    keep: "No real business or other account is touched. The action is recorded in the audit log.",
    ack: "I understand this demonstration business's data will be replaced", confirm: "Reset", working: "Regenerating… (may take up to 20 seconds)",
    done: "Data reset: {n} synthetic transactions and {r} recommendations.", ownerOnly: "Sign in as the demo business owner to reset.",
    cancel: "Cancel",
  },
  pulse: { title: "Live view", sub: "This month · straight from the ledger", sales: "Month sales", net: "Net profit", cash: "Available cash" },
};

export const demoMessages = { ar, en };

export function useDemoText() {
  const { locale } = useI18n();
  const d = demoMessages[locale];
  const fmt = useCallback((s: string, vars: Record<string, string | number | null | undefined>) =>
    s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? "")), []);
  return { d, fmt, locale };
}
