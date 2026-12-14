// Phase 3 (AI assistant + voice) UI strings.
import { useI18n } from "@/lib/i18n";

const ar = {
  title: "المساعد الذكي",
  subtitle: "تكلّم أو اكتب بلهجتك. دفتر يفهم، يحسب بالكود، ولا يحفظ شيئاً قبل تأكيدك.",
  newChat: "محادثة جديدة", conversations: "المحادثات", noConversations: "لا توجد محادثات بعد",
  placeholder: "اكتب رسالتك… مثل: بعت ٥ علب حلوى بريالين", send: "إرسال",
  thinking: "دفتر يشتغل على طلبك…", error: "تعذّر إكمال الطلب",
  empty: "ابدأ بجملة عادية، مثلاً:",
  suggestions: [
    "اليوم بعت عشر علب حلوى، كل علبة بثلاثة ريالات.",
    "دفعت ريالين ونص للتوصيل.",
    "خذيت اليوم طحين وسكر بثمانية ريالات ونص.",
    "كم ربحت هالشهر؟",
    "منو باقي عليه فلوس؟",
    "في شي لازم أنتبه له؟",
    "بيكفيني الكاش الشهر الجاي؟",
    "طلع لي تقرير الشهر",
  ],
  mode: {
    rules: "الوضع الأساسي: محرك قواعد حتمي (بدون نموذج لغوي)",
    rulesShort: "قواعد حتمية", llm: "نموذج لغوي", llmVia: "نموذج لغوي عبر {p}",
  },
  upgrade: { body: "هذا التحليل المتقدم متاح في الخطة الاحترافية. تسجيل المعاملات والأسئلة الأساسية متاحة دائماً.", cta: "عرض الخطط" },
  notice: {
    llm_unavailable: "النموذج اللغوي غير متاح الآن؛ تم الرد بالوضع الأساسي (قواعد حتمية).",
    llm_rejected: "رفضت ضوابط الأمان مخرجات النموذج (أرقام غير موجودة في رسالتك)؛ تم الرد بالوضع الأساسي.",
  } as Record<string, string>,
  activity: {
    title: "نشاط المساعد",
    steps: {
      understand: "فهم طلبك", records: "مراجعة سجلات المشروع", compute: "حساب النتائج المالية",
      risks: "اكتشاف المخاطر والفرص", recommend: "إعداد التوصية",
    } as Record<string, string>,
    idle: "أرسل رسالة لترى خطوات العمل هنا.",
    status: { running: "جارٍ", done: "تم", skipped: "غير مطلوب", error: "خطأ" } as Record<string, string>,
    note: "الأرقام كلها محسوبة من دفترك بالكود، وليست تقديرات من نموذج لغوي.",
  },
  preview: {
    title: "مراجعة قبل الحفظ", type: "النوع", product: "المنتج", qty: "الكمية", unit: "سعر الوحدة", total: "الإجمالي",
    paid: "المدفوع", outstanding: "المتبقي (دين)", method: "طريقة الدفع", party: "العميل/المورد", category: "التصنيف",
    date: "التاريخ", newParty: "جديد — سيُضاف عند الحفظ", matched: "من قائمة منتجاتك", notMatched: "غير موجود في القائمة",
    confirm: "تأكيد وحفظ", edit: "تعديل", cancel: "إلغاء", save: "تحديث المعاينة", close: "إغلاق",
    pending: "بانتظار تأكيدك", confirmed: "تم الحفظ", cancelled: "أُلغي", expired: "انتهت الصلاحية",
    nothingSaved: "لم يُحفظ شيء بعد", saved: "تم حفظ المعاملة رقم {seq} وتحديث لوحة التحكم",
    view: "عرض المعاملة", engine: { rules: "استخراج بالقواعد", llm: "استخراج بنموذج لغوي + تحقق بالكود" } as Record<string, string>,
  },
  assumptions: {
    paid_full: "افترضت أن المبلغ مدفوع بالكامل", method_cash: "افترضت الدفع نقداً", quantity_one: "افترضت الكمية ١",
    category_other: "صنّفته كمصروفات أخرى", catalog_price: "استخدمت سعر المنتج المسجل", all_outstanding: "كامل المبلغ المستحق",
  } as Record<string, string>,
  warnings: {
    possible_duplicate: "معاملة مشابهة سُجلت قبل دقائق — تأكد أنها ليست مكررة",
    total_mismatch: "الإجمالي الذي ذكرته لا يساوي الكمية × السعر؛ اعتمدت الحساب",
    purchase_to_inventory: "المشتريات تُسجل كمخزون؛ إن كانت مصروفاً مباشراً غيّر النوع إلى «مصروف»",
  } as Record<string, string>,
  clarify: { title: "أحتاج توضيح", hint: "أجب في الأسفل، أو قل «إلغاء»." },
  cards: {
    summary: "الملخص", revenue: "المبيعات", expenses: "التكاليف والمصروفات", net: "صافي الربح", cash: "النقد",
    receivables: "لك عند الزبائن", payables: "عليك للموردين", grossSales: "إجمالي المبيعات", cogs: "تكلفة البضاعة",
    opex: "المصروفات التشغيلية", count: "عدد العمليات", oldest: "أقدم دين: {d} يوم", none: "لا شيء هنا",
    openDashboard: "فتح لوحة التحكم", pdf: "تنزيل PDF", forecast: "توقع النقد (تقدير مبسّط)",
    projected: "النقد المتوقع نهاية الشهر القادم", range: "النطاق", avgIn: "متوسط الداخل", avgOut: "متوسط الخارج",
    basedOn: "مبني على متوسط {n} أشهر مكتملة", insufficient: "بيانات غير كافية للتوقع",
    risks: "المخاطر", noRisks: "لا توجد مخاطر واضحة", opportunities: "فرص للتحسين",
    financing: "جاهزية التمويل (مؤشر أولي)", financingNote: "مؤشر تقريبي من سجلاتك فقط — ليس قراراً ائتمانياً.",
    pricing: "التسعير", unitCost: "تكلفة الوحدة", breakEven: "سعر التعادل", suggested: "السعر المقترح",
    current: "السعر الحالي", openPricing: "فتح حاسبة التسعير", trends: "الاتجاه الشهري", products: "المنتجات",
    best: "الأكثر مبيعاً", mostProfitable: "الأكثر ربحاً", productCost: "تكلفة المنتج", margin: "الربح للوحدة",
    sales: "المبيعات", report: "تقرير الفترة",
  },
  risk: {
    no_records: "لا توجد معاملات مسجلة في الفترة", loss: "المشروع في خسارة", thin_margin: "هامش ربح ضعيف ({margin_pct}٪)",
    high_receivables: "الديون على الزبائن مرتفعة ({share_pct}٪ من المبيعات)", old_receivables: "ديون متأخرة أكثر من ٦٠ يوماً",
    debtor_concentration: "أغلب الديون عند {name}", negative_cash: "الرصيد النقدي سالب",
    low_cash: "النقد أقل من نصف مصروف شهر", costs_rising_faster: "المصروفات تنمو أسرع من المبيعات",
    missing_costs: "{share_pct}٪ من المبيعات بدون تكلفة منتج — الربح قد يكون مبالغاً فيه",
    payables_exceed_cash: "ديون الموردين أكبر من النقد المتوفر",
  } as Record<string, string>,
  opp: {
    push_top_product: "ركّز على «{name}» — الأعلى ربحاً", low_margin_bestseller: "«{name}» يبيع كثيراً لكن هامشه {margin_pct}٪ فقط — راجع سعره",
    price_below_cost: "سعر «{name}» أقل من تكلفته", collect_receivables: "حصّل الديون المفتوحة",
    review_top_expense: "«{name}» يأخذ {share_pct}٪ من مصروفاتك", add_costs: "أضف تكلفة المنتجات: {names}",
  } as Record<string, string>,
  factors: {
    record_history: "انتظام التسجيل", profitability: "الربحية", receivables_control: "التحكم بالديون",
    cash_position: "وضع النقد", cost_records: "تسجيل التكاليف",
  } as Record<string, string>,
  levels: { good: "جيد", fair: "متوسط", early: "مبكر" } as Record<string, string>,
  voice: {
    start: "اضغط للتحدث", stop: "إيقاف التسجيل", recording: "جارٍ التسجيل…", processing: "جارٍ تحويل الصوت إلى نص…",
    listening: "أستمع… (تعرّف المتصفح)", transcript: "النص — راجعه وعدّله قبل الإرسال", send: "إرسال النص",
    discard: "تجاهل", play: "تشغيل التسجيل", noMic: "لا يمكن الوصول إلى الميكروفون. اكتب رسالتك بدلاً من ذلك.",
    unsupported: "هذا المتصفح لا يدعم التسجيل الصوتي. اكتب رسالتك.",
    noStt: "التعرّف الصوتي غير متاح هنا؛ استمع للتسجيل واكتب ما قلته.",
    serverStt: "تعرّف صوتي على الخادم", browserStt: "تعرّف صوتي من المتصفح (ar-OM)", typed: "إدخال يدوي",
    speak: "استمع للرد", stopSpeak: "إيقاف الصوت",
    sttNote: "دقة التعرّف على اللهجة العُمانية تعتمد على مزوّد التعرّف الصوتي؛ النص يظهر دائماً للتعديل قبل الإرسال.",
  },
  status: { title: "حالة التكامل", engine: "محرك الفهم", stt: "التعرّف الصوتي", tts: "النطق", none: "غير مفعّل",
    browser: "المتصفح", configured: "مفعّل" },
};

const en: typeof ar = {
  title: "AI assistant",
  subtitle: "Speak or type naturally. Dafter understands, calculates with code, and saves nothing before you confirm.",
  newChat: "New chat", conversations: "Conversations", noConversations: "No conversations yet",
  placeholder: "Type a message… e.g. sold 5 boxes of halwa at 2 rials", send: "Send",
  thinking: "Dafter is working on it…", error: "Could not complete the request",
  empty: "Start with a normal sentence, for example:",
  suggestions: ar.suggestions,
  mode: { rules: "Basic mode: deterministic rules engine (no language model)", rulesShort: "Deterministic rules",
    llm: "Language model", llmVia: "Language model via {p}" },
  upgrade: { body: "This advanced analysis is available on the Professional plan. Recording and basic questions are always available.", cta: "See plans" },
  notice: {
    llm_unavailable: "The language model is unavailable; answered in basic (rules) mode.",
    llm_rejected: "Safety checks rejected the model output (amounts not in your message); answered in basic mode.",
  },
  activity: {
    title: "Assistant activity",
    steps: { understand: "Understanding your request", records: "Reviewing business records",
      compute: "Calculating financial results", risks: "Detecting risks and opportunities", recommend: "Preparing the answer" },
    idle: "Send a message to see the steps here.",
    status: { running: "Running", done: "Done", skipped: "Not needed", error: "Error" },
    note: "Every number is computed from your ledger by code, not estimated by a language model.",
  },
  preview: {
    title: "Review before saving", type: "Type", product: "Product", qty: "Quantity", unit: "Unit price", total: "Total",
    paid: "Paid", outstanding: "Outstanding (debt)", method: "Payment method", party: "Customer/supplier", category: "Category",
    date: "Date", newParty: "New — will be added on save", matched: "From your catalog", notMatched: "Not in your catalog",
    confirm: "Confirm & save", edit: "Edit", cancel: "Cancel", save: "Update preview", close: "Close",
    pending: "Waiting for your confirmation", confirmed: "Saved", cancelled: "Cancelled", expired: "Expired",
    nothingSaved: "Nothing saved yet", saved: "Transaction #{seq} saved and dashboard updated",
    view: "View transaction", engine: { rules: "Extracted by rules", llm: "Extracted by a language model + checked by code" },
  },
  assumptions: {
    paid_full: "Assumed fully paid", method_cash: "Assumed cash", quantity_one: "Assumed quantity 1",
    category_other: "Filed under other expenses", catalog_price: "Used the product's saved price", all_outstanding: "Full outstanding amount",
  },
  warnings: {
    possible_duplicate: "A similar transaction was recorded minutes ago — check it is not a duplicate",
    total_mismatch: "The total you said ≠ quantity × price; the computed value is used",
    purchase_to_inventory: "Purchases are recorded as inventory; switch the type to “Expense” if it was a direct cost",
  },
  clarify: { title: "I need a detail", hint: "Answer below, or say “cancel”." },
  cards: {
    summary: "Summary", revenue: "Revenue", expenses: "Costs & expenses", net: "Net profit", cash: "Cash",
    receivables: "Customers owe you", payables: "You owe suppliers", grossSales: "Gross sales", cogs: "Cost of goods",
    opex: "Operating expenses", count: "Transactions", oldest: "Oldest debt: {d} days", none: "Nothing here",
    openDashboard: "Open dashboard", pdf: "Download PDF", forecast: "Cash forecast (simple estimate)",
    projected: "Projected cash at end of next month", range: "Range", avgIn: "Avg cash in", avgOut: "Avg cash out",
    basedOn: "Based on the average of {n} complete months", insufficient: "Not enough data to forecast",
    risks: "Risks", noRisks: "No obvious risks", opportunities: "Opportunities",
    financing: "Financing readiness (preliminary)", financingNote: "A rough indicator from your records only — not a credit decision.",
    pricing: "Pricing", unitCost: "Unit cost", breakEven: "Break-even price", suggested: "Suggested price",
    current: "Current price", openPricing: "Open pricing calculator", trends: "Monthly trend", products: "Products",
    best: "Best sellers", mostProfitable: "Most profitable", productCost: "Product cost", margin: "Profit per unit",
    sales: "Sales", report: "Period report",
  },
  risk: {
    no_records: "No transactions recorded in the period", loss: "The business is at a loss", thin_margin: "Thin margin ({margin_pct}%)",
    high_receivables: "High receivables ({share_pct}% of revenue)", old_receivables: "Debts older than 60 days",
    debtor_concentration: "Most debt is with {name}", negative_cash: "Negative cash balance",
    low_cash: "Cash below half a month of spending", costs_rising_faster: "Costs growing faster than sales",
    missing_costs: "{share_pct}% of sales have no product cost — profit may be overstated",
    payables_exceed_cash: "Supplier debts exceed available cash",
  },
  opp: {
    push_top_product: "Focus on “{name}” — your most profitable", low_margin_bestseller: "“{name}” sells well but has only {margin_pct}% margin — review its price",
    price_below_cost: "“{name}” is priced below cost", collect_receivables: "Collect open receivables",
    review_top_expense: "“{name}” takes {share_pct}% of your expenses", add_costs: "Add product costs: {names}",
  },
  factors: { record_history: "Record keeping", profitability: "Profitability", receivables_control: "Receivables control",
    cash_position: "Cash position", cost_records: "Cost records" },
  levels: { good: "Good", fair: "Fair", early: "Early" },
  voice: {
    start: "Tap to speak", stop: "Stop recording", recording: "Recording…", processing: "Transcribing…",
    listening: "Listening… (browser recognition)", transcript: "Transcript — review and edit before sending", send: "Send text",
    discard: "Discard", play: "Play recording", noMic: "Microphone not available. Please type instead.",
    unsupported: "This browser cannot record audio. Please type.",
    noStt: "Speech recognition is not available here; play the recording and type what you said.",
    serverStt: "Server speech recognition", browserStt: "Browser speech recognition (ar-OM)", typed: "Typed",
    speak: "Listen to the answer", stopSpeak: "Stop audio",
    sttNote: "Omani dialect recognition quality depends on the speech provider; the transcript is always editable before sending.",
  },
  status: { title: "Integration status", engine: "Understanding engine", stt: "Speech recognition", tts: "Speech output",
    none: "Not enabled", browser: "Browser", configured: "Enabled" },
};

export const aiMessages = { ar, en };

export function useA() {
  const { locale } = useI18n();
  const a = aiMessages[locale];
  const fmt = (s: string, vars: Record<string, string | number | null | undefined>) =>
    s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
  return { a, fmt, locale };
}
