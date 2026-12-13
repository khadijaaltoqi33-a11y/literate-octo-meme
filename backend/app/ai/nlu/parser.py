"""Omani Arabic Understanding Agent — deterministic intent recognition and financial slot extraction.

Input: one user message (Omani/Gulf dialect or MSA, Arabic or ASCII digits).
Output: `Extraction` — intent, transaction fields (as Decimals), party, category, period, what is missing,
and which values were *assumed* (so the preview can say so). It never touches the database and never
computes business figures; the tools do that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from app.ai.nlu.normalize import normalize
from app.ai.nlu.numbers import BAISA, RIYAL, RIYAL_DUAL, NumberSpan, find_numbers, is_number_word
from app.core.text import normalize_name

D = Decimal
from app.core.text import _DIACRITICS  # noqa: E402

# ------------------------------------------------------------------------------------------ lexicon
SALE_VERBS = {"بعت", "بعنا", "بعته", "بعتها", "بيعت", "بعتله", "بعتلها", "بعتلهم", "بعناه", "بعتهم", "بيع", "مبيعه"}
PURCHASE_VERBS = {"شريت", "اشتريت", "خذيت", "اخذت", "جبت", "شرينا", "اشترينا", "خذينا", "شراء", "شريته"}
PAY_1P = {"دفعت", "صرفت", "دفعته", "دفعتها", "دفعناه", "دفعنا", "صرفنا", "مصروف", "سددت", "حولت", "سلمت"}
PAID_VERBS = {"دفع", "دفعت", "دفعو", "دفعوا", "عطاني", "عطتني", "عطوني", "سلم", "سلمت", "سلمني", "سلمتني",
              "استلمت", "قبضت", "وصلني", "دفعلي", "دفعتلي", "نزل", "حول", "حولت"}
CUSTOMER_PAY_PHRASES = ("حولولي", "حول لي", "حولت لي", "حولتلي", "حوللي", "سدد", "سددت اللي", "دفع اللي عليه",
                        "دفعت اللي عليها", "من اللي عليه", "من اللي عليها", "اللي عليه", "اللي عليها", "وصلني من",
                        "استلمت من", "قبضت من", "رجع اللي عليه", "رجعت اللي عليها")
INTERROGATIVES = {"كم", "منو", "مين", "شو", "وش", "ايش", "هل", "كيف", "وين", "ليش", "شنو", "اي"}
REQUEST_WORDS = ("طلع لي", "طلعلي", "عطني", "ابغي", "ابا", "اريد", "وريني", "ورني", "ابي")
GENERIC_CUSTOMER = {"الزبون", "الزبونه", "الزبائن", "العميل", "العميله", "زبون", "زبونه", "الزباين", "واحد", "وحده"}
GENERIC_SUPPLIER = {"المورد", "الموردين", "للمورد", "للموردين", "مورد"}
PARTY_TITLES = {"ام", "ابو", "بيت", "محل", "موسسه", "مؤسسه", "شركه", "مدرسه", "قاعه", "سوق", "مطعم", "مقهي",
                "فندق", "دكان", "بقاله", "خالتي", "عمتي", "خالي", "عمي", "بنت", "ولد", "جارتي", "جاري", "الشيخ",
                "مركز", "مكتب", "صالون", "مخبز"}
COUNT_NOUNS = {"علب", "علبه", "علبات", "حبه", "حبات", "حب", "كيلو", "كيلوات", "قطعه", "قطع", "صحن", "صحون",
               "درزن", "باكيت", "باكيتات", "كرتون", "كراتين", "كيس", "قنينه", "قناني", "زجاجه", "توله", "تولات",
               "لتر", "متر", "طلب", "طلبات", "وحده", "وحدات", "صندوق", "صناديق", "طبق", "اطباق", "سله", "كوب",
               "اكواب", "شنطه"}
UNIT_PRICE_AFTER = {"الوحده", "للوحده", "للعلبه", "العلبه", "الحبه", "للحبه", "الكيلو", "للكيلو", "للقطعه",
                    "القطعه", "للواحده", "الواحده", "الواحد", "للواحد", "للصحن", "الصحن", "للطلب", "الطلب",
                    "للتوله", "التوله", "للدرزن", "الدرزن", "للكيس", "الكيس", "للشيله", "الشيله"}
DISCOUNT_WORDS = {"خصم", "خصمت", "خصمتله", "خصمتلها", "خصمنا", "نزلت", "نزلتله", "نزلتلها", "تخفيض"}
CASH_WORDS = {"كاش", "نقد", "نقدا", "نقدي", "كاشي"}
BANK_WORDS = {"تحويل", "حول", "حولت", "حولولي", "حوللي", "حولتلي", "البنك", "بنك", "مصرف", "حواله", "بالتحويل",
              "ترانسفير", "بنكي", "تحويله"}
CREDIT_PHRASES = ("ما دفع", "ما دفعت", "ما دفعو", "ما دفعوا", "ما عطاني", "ما عطتني", "على الحساب", "بالدين",
                  "بالحساب", "دين", "اجل", "بالاجل", "على الدفتر", "يدفع بعدين", "تدفع بعدين", "بيدفع بعدين",
                  "بتدفع بعدين", "للحين ما")
PARTIAL_UNKNOWN = ("دفع جزء", "دفعت جزء", "دفعو جزء", "جزء من المبلغ", "دفع شوي", "دفعت شوي", "عربون",
                   "دفع بعض", "دفعت بعض")
REMAINDER_LATER = ("والباقي", "الباقي بعدين", "والباقي عليه", "والباقي عليها", "الباقي")
STOP = {"اليوم", "امس", "البارحه", "انا", "و", "في", "من", "الي", "علي", "على", "عن", "مع", "كل", "بس", "يا",
        "هذا", "هذي", "هاذي", "ذي", "اللي", "حق", "مال", "شي", "شوي", "كذا", "لين", "عشان", "بعدين",
        "للحين", "لحين", "الحين", "توه", "تو", "ولا", "او", "لو", "عاد", "ترا", "ترى", "يعني", "سجل", "سجلي",
        "لي", "له", "لها", "لهم", "وبعدين", "المبلغ", "مبلغ", "فلوس", "الفلوس", "كامل", "كاملا", "بالكامل",
        "ريال", "ريالات", "بيسه", "الوحده", "قيمه", "بقيمه", "بسعر", "سعر", "السعر", "ثمن", "مجموع", "المجموع",
        "بالمجموع", "اجمالي", "الكل", "كلها", "كله", "خلاص", "تمام", "زين", "اوكي", "عيل"}
DATE_WORDS = {"اليوم": "today", "هاليوم": "today", "امس": "yesterday", "البارحه": "yesterday"}

EXPENSE_CATS: dict[str, tuple[str, ...]] = {
    "transport": ("توصيل", "مواصلات", "بترول", "بنزين", "ديزل", "تاكسي", "نقل", "شحن", "مشوار", "ديلفري", "دليفري"),
    "rent": ("ايجار", "اجار", "ايجاره"),
    "utilities": ("كهرباء", "كهربا", "الكهرباء", "ماء", "مويه", "ماي", "غاز"),
    "telecom": ("نت", "انترنت", "رصيد", "اتصالات", "تلفون", "جوال", "عمانتل", "اوريدو", "فايبر", "واي فاي"),
    "packaging": ("تغليف", "اكياس", "كياس", "شرايط", "كراتين", "ورق تغليف"),
    "marketing": ("اعلان", "اعلانات", "انستقرام", "انستغرام", "تسويق", "سناب", "دعايه", "تيك توك", "بوست", "موثر"),
    "wages": ("راتب", "رواتب", "اجره", "اجر", "عامله", "عامل", "معاش", "خادمه", "سايق"),
    "maintenance": ("صيانه", "تصليح", "اصلاح", "صلحت", "تصليحه"),
    "fees": ("رسوم", "ترخيص", "رخصه", "بلديه", "تجديد"),
    "supplies": ("ادوات", "مستلزمات", "معدات", "اواني"),
}
RAW_MATERIALS = ("طحين", "دقيق", "سكر", "زيت", "بيض", "حليب", "زبده", "تمر", "تمور", "هيل", "زعفران", "سمن",
                 "عسل", "رز", "بهارات", "قماش", "خيوط", "خيط", "خوص", "سعف", "دهن", "عود", "صندل", "مسك", "شمع",
                 "خشب", "فواكه", "خضار", "لحم", "دجاج", "قهوه", "بن", "شاي", "مواد", "خام", "نشا", "كاكاو",
                 "شوكولاته", "كريمه", "ورد", "جبن", "حبوب", "مكسرات", "لوز", "فستق", "زعتر", "ماء ورد")
GOODS_WORDS = ("بضاعه", "بضايع", "سلع", "ستوك")

PERIOD_PHRASES = [  # longest first
    ("الشهر اللي طاف", "last_month"), ("الشهر الماضي", "last_month"), ("الشهر اللي فات", "last_month"),
    ("الشهر السابق", "last_month"), ("الاسبوع اللي طاف", "last_week"), ("الاسبوع الماضي", "last_week"),
    ("الاسبوع اللي فات", "last_week"), ("هالشهر", "month"), ("هذا الشهر", "month"), ("الشهر هذا", "month"),
    ("الشهر", "month"), ("هالاسبوع", "week"), ("الاسبوع", "week"), ("اسبوع", "week"), ("هالسنه", "year"),
    ("السنه", "year"), ("اليوم", "today"), ("امس", "yesterday"), ("البارحه", "yesterday"),
]
QUERY_RULES: list[tuple[str, tuple[str, ...]]] = [
    # Phase 4 insight questions (checked first: they contain generic words such as "الأرباح" or "المصاريف")
    ("profit_drivers", ("ليش الارباح", "ليش الربح", "ليش ربحي", "ليش ارباحي", "ليش نزل الربح", "ليش قل الربح",
                        "سبب انخفاض الربح", "سبب انخفاض الارباح", "سبب نزول الربح", "ليش خسرت", "لماذا انخفض الربح",
                        "لماذا انخفضت الارباح", "ليش انخفض", "ليش انخفضت", "ليش نزلت الارباح", "ليش قلت الارباح")),
    ("reduce_expenses", ("اقلل المصاريف", "اقلل مصاريفي", "اقلل المصروفات", "اقلل التكاليف", "اخفض المصاريف",
                         "اخفف المصاريف", "تقليل المصاريف", "تخفيض المصاريف", "اقلل مصروفاتي", "اوفر", "توفير")),
    ("price_review", ("ارفع سعر", "ارفع السعر", "ارفع الاسعار", "ارفع اسعاري", "ازيد سعر", "ازيد السعر",
                      "زياده السعر", "رفع السعر", "سعري قليل", "سعري رخيص", "انزل السعر", "اخفض السعر", "اغير السعر")),
    ("liquidity", ("مشكله في السيوله", "مشكله سيوله", "نقص في السيوله", "نقص السيوله", "ازمه سيوله", "وضع السيوله",
                   "السيوله عندي", "عندي سيوله", "السيوله كيف", "كيف السيوله", "مشكله في الكاش", "مشكله نقد")),
    ("business_status", ("وضع مشروعي", "وضع المشروع", "حال مشروعي", "حاله المشروع", "حاله مشروعي", "صحه المشروع",
                         "صحه مشروعي", "مؤشر الصحه", "كيف مشروعي", "كيف المشروع")),
    ("report", ("تقرير", "تقارير", "كشف حساب", "ملخص شهري")),
    ("financing", ("تمويل", "قرض", "سلفه", "بنك التنميه", "رفد", "جاهزيه", "جاهزيتي")),
    ("forecast", ("يكفيني", "بيكفيني", "يكفي", "توقع", "توقعات", "الشهر الجاي", "الجاي", "المستقبل", "القادم",
                  "بيصير", "بتصير", "السيوله الجايه")),
    ("risks", ("انتبه", "مخاطر", "خطر", "مشاكل", "مشكله", "تحذير", "تحذيرات", "مخاوف", "اخاف")),
    ("query_products", ("اكثر منتج", "افضل منتج", "اي منتج", "انهو منتج", "منتج يبيع", "اكثر شي يبيع",
                        "اكثر شي ربح", "المنتجات", "منتجاتي", "اكثر صنف")),
    ("opportunities", ("فرص", "فرصه", "استفيد", "اطور", "ازيد ربحي", "ازيد مبيعاتي", "انمي", "اكبر مشروعي",
                       "نصيحه", "نصايح", "اقتراح", "اقتراحات")),
    ("selling_price", ("بكم ابيع", "بكم اسعر", "كم اسعر", "سعر مناسب", "اسعر", "التسعير", "كم احط سعر",
                       "كم سعر البيع", "بكم لازم ابيع")),
    ("product_cost", ("تكلفه", "تكلف", "كم يكلفني", "كم تكلفني", "يكلف")),
    ("query_payables", ("علي للموردين", "علي للمورد", "اللي علي", "ديوني", "للموردين", "مستحق علي", "علي فلوس")),
    ("query_receivables", ("باقي على", "باقي عليه", "باقي عليها", "باقي عليهم", "عليه فلوس", "عليها فلوس", "عليهم فلوس",
                           "ديون", "مديون", "مديونين", "ما دفع", "ما دفعت", "ما دفعو", "ما دفعوا", "ما سدد",
                           "لي عند", "عندهم فلوس", "الذمم")),
    ("forecast", ("بيكفي",)),
    ("query_expenses", ("وين اصرف", "وين تروح فلوسي", "وين تروح الفلوس", "على ايش اصرف", "ايش اصرف")),
    ("query_cash", ("الكاش", "كاش", "الرصيد", "رصيدي", "فلوسي", "الصندوق", "عندي فلوس", "الفلوس اللي عندي",
                    "كم عندي", "السيوله")),
    ("query_profit", ("ربح", "ربحت", "ارباح", "الارباح", "ربحي", "صافي", "مكسب", "كسبت", "خسرت", "خساره")),
    ("query_sales", ("كم بعت", "مبيعات", "المبيعات", "مبيعاتي", "دخلي", "الدخل", "الايرادات", "ايرادات")),
    ("query_expenses", ("صرفت", "مصاريف", "مصاريفي", "المصاريف", "المصروفات", "مصروفات", "مصروفاتي")),
    ("trends", ("ماشي", "الاتجاه", "اداء", "ادائي", "تطور", "وضعي", "وضع المشروع", "الوضع", "حالي")),
]




def _n(x: str) -> str:
    return normalize_name(x)


SALE_VERBS, PURCHASE_VERBS, PAY_1P, PAID_VERBS = ({_n(w) for w in S} for S in (SALE_VERBS, PURCHASE_VERBS, PAY_1P,
                                                                                 PAID_VERBS))
INTERROGATIVES, GENERIC_CUSTOMER, GENERIC_SUPPLIER, PARTY_TITLES = (
    {_n(w) for w in S} for S in (INTERROGATIVES, GENERIC_CUSTOMER, GENERIC_SUPPLIER, PARTY_TITLES))
COUNT_NOUNS, UNIT_PRICE_AFTER, DISCOUNT_WORDS, CASH_WORDS, BANK_WORDS, STOP = (
    {_n(w) for w in S} for S in (COUNT_NOUNS, UNIT_PRICE_AFTER, DISCOUNT_WORDS, CASH_WORDS, BANK_WORDS, STOP))
CUSTOMER_PAY_PHRASES, REQUEST_WORDS, CREDIT_PHRASES, PARTIAL_UNKNOWN, REMAINDER_LATER, RAW_MATERIALS, GOODS_WORDS = (
    tuple(_n(w) for w in T) for T in (CUSTOMER_PAY_PHRASES, REQUEST_WORDS, CREDIT_PHRASES, PARTIAL_UNKNOWN,
                                      REMAINDER_LATER, RAW_MATERIALS, GOODS_WORDS))
DATE_WORDS = {_n(k): v for k, v in DATE_WORDS.items()}
EXPENSE_CATS = {k: tuple(_n(w) for w in v) for k, v in EXPENSE_CATS.items()}
PERIOD_PHRASES = [(_n(p), k) for p, k in PERIOD_PHRASES]
QUERY_RULES = [(i, tuple(_n(w) for w in ws)) for i, ws in QUERY_RULES]


# ------------------------------------------------------------------------------------------ result
@dataclass
class Extraction:
    intent: str = "unknown"
    type: str | None = None
    product: str | None = None        # mention as written (display form)
    product_norm: str | None = None   # normalized, for catalog matching
    quantity: Decimal | None = None
    unit_word: str | None = None
    unit_price: Decimal | None = None
    total: Decimal | None = None      # after discount
    discount: Decimal | None = None
    paid: Decimal | None = None
    payment_method: str | None = None
    party: str | None = None
    party_generic: bool = False
    category: str | None = None       # expense category key, or raw_materials / goods for purchases
    date_ref: str | None = None
    period: str | None = None
    amount_ref: str | None = None     # "all_outstanding" for "المبلغ اللي عليها"
    description: str | None = None
    missing: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    ambiguities: list[str] = field(default_factory=list)
    engine: str = "rules"
    confidence: float = 0.0

    @property
    def outstanding(self) -> Decimal | None:
        if self.total is None or self.paid is None:
            return None
        return self.total - self.paid

    def as_dict(self) -> dict:
        def s(v):
            return None if v is None else (f"{v:.3f}" if isinstance(v, Decimal) else v)
        q = None if self.quantity is None else format(self.quantity.normalize(), "f")
        return {"intent": self.intent, "type": self.type, "product": self.product, "quantity": q,
                "unit_word": self.unit_word, "unit_price": s(self.unit_price), "total": s(self.total),
                "discount": s(self.discount), "paid": s(self.paid), "outstanding": s(self.outstanding),
                "payment_method": self.payment_method, "party": self.party, "category": self.category,
                "date_ref": self.date_ref, "period": self.period, "amount_ref": self.amount_ref,
                "description": self.description, "missing": self.missing, "assumptions": self.assumptions,
                "ambiguities": self.ambiguities, "engine": self.engine, "confidence": self.confidence}


INTENT_TO_TYPE = {"record_sale": "sale", "record_purchase": "purchase", "record_expense": "expense",
                  "record_customer_payment": "customer_payment", "record_supplier_payment": "supplier_payment",
                  "record_sale_return": "sale_return", "record_owner_contribution": "owner_contribution",
                  "record_owner_withdrawal": "owner_withdrawal", "record_other_income": "other_income"}
TXN_INTENTS = set(INTENT_TO_TYPE)


# ------------------------------------------------------------------------------------------ helpers
def _light_tokens(text: str) -> list[str]:
    """Display tokens aligned 1:1 with normalized tokens (same splitting, no letter folding)."""
    raw = _DIACRITICS.sub("", text or "")
    norm_tokens = normalize(text).split()
    # Re-split the light text with the same rules: normalize() only folds letters/digits 1:1 after the
    # diacritics strip, so splitting the light text with normalize's punctuation rules yields aligned tokens.
    from app.ai.nlu.normalize import _DIGIT_WORD, _DOT_NOT_DECIMAL, _PUNCT

    s = raw.replace("٫", ".").replace("٬", "")
    s = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    s = _PUNCT.sub(" ", s)
    s = _DOT_NOT_DECIMAL.sub(" ", s)
    s = _DIGIT_WORD.sub(lambda m: f"{m.group(1)} {m.group(2)}" if m.group(1) else f"{m.group(3)} {m.group(4)}", s)
    light = s.split()
    return light if len(light) == len(norm_tokens) else norm_tokens


def _base(tok: str) -> str:
    """Strip one attached conjunction/preposition/article for lexicon lookups."""
    for p in ("وال", "بال", "لل", "فال", "ال", "و", "ب", "ل", "ف"):
        if tok.startswith(p) and len(tok) - len(p) >= 2:
            return tok[len(p):]
    return tok


def _forms(tok: str) -> set[str]:
    out = {tok, _base(tok)}
    for p in ("و", "ب", "ل"):
        if tok.startswith(p) and len(tok) > 3:
            out.add(tok[1:])
            out.add(_base(tok[1:]))
    if tok.startswith("ال") and len(tok) > 4:
        out.add(tok[2:])
    return out


def _has(norm: str, phrase: str) -> bool:
    if re.search(rf"(?:^| ){re.escape(phrase)}(?: |$)", norm):
        return True
    return re.search(rf"(?:^| )و{re.escape(phrase)}(?: |$)", norm) is not None


def _has_any(norm: str, phrases) -> bool:
    return any(_has(norm, p) for p in phrases)


def _contains_word(tokens: list[str], words) -> int:
    ws = set(words)
    for i, t in enumerate(tokens):
        if _forms(t) & ws:
            return i
    return -1


def _category(tokens: list[str], norm: str) -> str | None:
    for key, words in EXPENSE_CATS.items():
        for w in words:
            if " " in w:
                if _has(norm, w):
                    return key
            elif _contains_word(tokens, [w]) >= 0:
                return key
    return None


def _is_raw(tokens: list[str], norm: str) -> bool:
    return any((" " in w and _has(norm, w)) or (" " not in w and _contains_word(tokens, [w]) >= 0) for w in RAW_MATERIALS)


def _period(norm: str) -> str | None:
    for phrase, key in PERIOD_PHRASES:
        if _has(norm, phrase):
            return key
    return None


def _date_ref(tokens: list[str], norm: str) -> str | None:
    if "اول امس" in norm or "قبل امس" in norm:
        return "day_before"
    for t in tokens:
        for f in _forms(t):
            if f in DATE_WORDS:
                return DATE_WORDS[f]
    return None


def _name_like(tok: str) -> bool:
    return (len(tok) >= 2 and not is_number_word(_base(tok)) and tok not in STOP and _base(tok) not in STOP
            and not (_forms(tok) & (SALE_VERBS | PURCHASE_VERBS | PAY_1P | PAID_VERBS | COUNT_NOUNS | RIYAL
                                    | BAISA | CASH_WORDS | INTERROGATIVES | GENERIC_CUSTOMER | GENERIC_SUPPLIER))
            and not tok.startswith(("حول", "سدد", "دفع", "باقي", "ما")))


# ------------------------------------------------------------------------------------------ main
def parse(text: str) -> Extraction:
    toks = normalize(text).split()
    light = _light_tokens(text)
    norm = " ".join(toks)
    ex = Extraction()
    if not toks:
        ex.intent = "unknown"
        return ex

    spans = [s for s in find_numbers(toks) if not _skip_span(toks, s)]
    money_spans = [s for s in spans if s.money or s.prefixed_b]
    question = ("?" in (text or "") or "؟" in (text or "") or toks[0] in INTERROGATIVES
                or any(_has(norm, w) for w in INTERROGATIVES) or _has_any(norm, REQUEST_WORDS))

    # -------------------------------------------------------------- greetings / help
    greet = _has_any(norm, ("السلام عليكم", "مرحبا", "هلا", "صباح الخير", "مساء الخير", "هلا والله", "اهلين"))
    helpq = (_has_any(norm, ("تقدر تسوي", "تسوي ايش", "شو تسوي", "كيف استخدم", "ساعدني", "مساعده", "شو اقدر اقول",
                             "كيف اسجل")) or norm in ("مساعده", "help"))
    # -------------------------------------------------------------- transaction verbs
    first_person_pay = _contains_word(toks, PAY_1P)
    sale_i = _contains_word(toks, SALE_VERBS)
    purchase_i = _contains_word(toks, PURCHASE_VERBS)
    has_return = (_has_any(norm, ("مرتجع", "استرجاع", "رد البضاعه")) or
                  (_contains_word(toks, ("رجعت", "رجع", "رجعولي", "رجعتلي", "ارجعت", "رجعت لي")) >= 0
                   and _contains_word(toks, ("فلوسها", "فلوسه", "فلوسهم", "المبلغ", "علبه", "البضاعه", "فلوس")) >= 0
                   and not _has_any(norm, ("اللي عليه", "اللي عليها"))))
    owner_in = _has_any(norm, ("من جيبي", "من فلوسي", "راس مال", "راس المال", "من حسابي الشخصي")) or (
        _contains_word(toks, ("ضيفت", "حطيت", "اضفت", "زودت")) >= 0 and _has(norm, "للمشروع"))
    owner_out = _contains_word(toks, ("سحبت", "خذيت", "اخذت")) >= 0 and _has_any(
        norm, ("لي شخصيا", "شخصيا", "لنفسي", "للبيت", "مصروف البيت", "لي شخصي", "لحاجتي"))
    customer_pay = _has_any(norm, CUSTOMER_PAY_PHRASES) or _subject_paid(toks)
    supplier_pay = (first_person_pay >= 0 or _contains_word(toks, ("حولت", "سددت")) >= 0) and (
        _contains_word(toks, GENERIC_SUPPLIER) >= 0 or _has_any(norm, ("حق المورد",)))

    is_query_verb = toks[0] in ("كم",) or _has_any(norm, ("كم بعت", "كم صرفت", "كم دفعت", "كم شريت", "كم ربحت"))
    txn_intent: str | None = None
    if has_return and not question:
        txn_intent = "record_sale_return"
    elif owner_in:
        txn_intent = "record_owner_contribution"
    elif owner_out:
        txn_intent = "record_owner_withdrawal"
    elif sale_i >= 0 and not is_query_verb:
        txn_intent = "record_sale"
    elif supplier_pay and not is_query_verb:
        txn_intent = "record_supplier_payment"
    elif customer_pay and not is_query_verb and not _has_any(norm, ("ما دفع", "ما دفعت", "ما سدد")):
        txn_intent = "record_customer_payment"
    elif purchase_i >= 0 and not is_query_verb:
        txn_intent = "record_purchase"
    elif first_person_pay >= 0 and not is_query_verb:
        txn_intent = "record_expense"
    elif not question and money_spans and _category(toks, norm):
        txn_intent = "record_expense"     # "حق الكهرباء ٢٢ ريال"

    if txn_intent and question and not money_spans and txn_intent not in ("record_customer_payment",):
        txn_intent = None                 # "بعت؟" style questions without amounts → treat as query

    if txn_intent is None:
        if greet and len(toks) <= 4:
            ex.intent = "greeting"
        elif helpq:
            ex.intent = "help"
        else:
            ex.intent = _query_intent(norm, toks)
            if ex.intent == "unknown" and greet:
                ex.intent = "greeting"
        if ex.intent.startswith("query_") or ex.intent in ("report", "trends", "forecast", "business_status",
                                                            "profit_drivers"):
            ex.period = _period(norm)
        if ex.intent in ("query_receivables", "query_payables"):
            ex.party = _party_subject(light, toks)
        if ex.intent in ("selling_price", "product_cost", "price_review"):
            ex.product, ex.product_norm = _product(light, toks, set(), set())
        ex.confidence = 0.8 if ex.intent != "unknown" else 0.0
        return ex

    # -------------------------------------------------------------- transaction slots
    ex.intent = txn_intent
    ex.type = INTENT_TO_TYPE[txn_intent]
    ex.date_ref = _date_ref(toks, norm)

    used: set[int] = set()
    for s in spans:
        used.update(range(s.start, s.end))

    # party first (its tokens are excluded from the product)
    party_idx: set[int] = set()
    ex.party, party_idx = _party(light, toks, ex.type)
    if ex.party is None:
        ex.party_generic = (_contains_word(toks, GENERIC_CUSTOMER | GENERIC_SUPPLIER) >= 0)

    # roles of numbers
    unit_price = total = paid = discount = None
    total_has_currency = True
    qty: Decimal | None = None
    qty_span: NumberSpan | None = None
    for s in spans:
        before = toks[max(0, s.start - 3):s.start]
        after = toks[s.end:s.end + 2]
        before_forms = set().union(*[_forms(t) for t in before]) if before else set()
        prev = toks[s.start - 1] if s.start > 0 else ""
        near = set().union(*[_forms(t) for t in toks[max(0, s.start - 2):s.start]
                             if t not in ("له", "لها", "لهم")][-1:]) if s.start else set()
        if near & DISCOUNT_WORDS:
            discount = s.value
        elif (ex.type in ("sale", "purchase", "sale_return")
              and (before_forms & PAID_VERBS) and s.start > min(i for i in (sale_i, purchase_i, 10**6) if i >= 0)):
            paid = s.value
        elif (after and (after[0] in UNIT_PRICE_AFTER or _forms(after[0]) & UNIT_PRICE_AFTER)) or (
                "كل" in before) or (prev in UNIT_PRICE_AFTER and s.prefixed_b) or (
                len(before) >= 2 and before[-2] in UNIT_PRICE_AFTER and s.prefixed_b):
            if s.money or s.prefixed_b:
                unit_price = s.value
            else:
                qty, qty_span = s.value, s
        elif not s.money and not s.prefixed_b and after and after[0] not in RIYAL and after[0] not in BAISA and (
                ex.type in ("sale", "purchase", "sale_return")) and not (before_forms & PAID_VERBS):
            if qty is None:
                qty, qty_span = s.value, s
        elif s.money or s.prefixed_b or ex.type not in ("sale", "purchase", "sale_return"):
            if total is None:
                total = s.value
                total_has_currency = s.money
            elif paid is None and ex.type in ("sale", "purchase"):
                paid = s.value
        elif ex.type in ("sale", "purchase") and before_forms & PAID_VERBS:
            paid = s.value

    # dual nouns: "علبتين", "شيلتين", "كيلوين"
    if qty is None and ex.type in ("sale", "purchase", "sale_return"):
        for i, t in enumerate(toks):
            if i in used or i in party_idx:
                continue
            b = _base(t)
            if b.endswith("تين") and len(b) >= 5 and not is_number_word(b) and b not in RIYAL_DUAL:
                qty = D(2)
                ex.unit_word = b[:-3] + "ه"
                if ex.unit_word not in COUNT_NOUNS:
                    ex.product = (light[i][:-3] + "ة") if light[i].endswith("تين") else light[i]
                    ex.product_norm = normalize_name(ex.product)
                used.add(i)
                break
            if b == "كيلوين":
                qty, ex.unit_word = D(2), "كيلو"
                used.add(i)
                break

    # unit word after the quantity
    if qty_span is not None and qty_span.end < len(toks):
        nxt = toks[qty_span.end]
        if _base(nxt) in COUNT_NOUNS or nxt in COUNT_NOUNS:
            ex.unit_word = _base(nxt) if _base(nxt) in COUNT_NOUNS else nxt
            used.add(qty_span.end)

    # product mention (sales, returns, purchases)
    if ex.type in ("sale", "sale_return", "purchase") and ex.product is None:
        ex.product, ex.product_norm = _product(light, toks, used, party_idx)
        if ex.product is None and qty is None and _contains_word(toks, ("كيلو",)) >= 0:
            qty, ex.unit_word = D(1), "كيلو"
    if ex.type == "purchase" and ex.product:
        ex.description = ex.product

    # categories
    cat = _category(toks, norm)
    if ex.type == "purchase":
        if cat and cat not in ("supplies",) and not _is_raw(toks, norm):
            ex.type, ex.intent, ex.category = "expense", "record_expense", cat
        elif _is_raw(toks, norm):
            ex.category = "raw_materials"
        elif _contains_word(toks, GOODS_WORDS) >= 0:
            ex.category = "goods"
    elif ex.type == "expense":
        if _is_raw(toks, norm) and not cat and first_person_pay < 0:
            ex.type, ex.intent, ex.category = "purchase", "record_purchase", "raw_materials"
        else:
            ex.category = cat or "other_expense"
            if not cat:
                ex.assumptions.append("category_other")

    # payment method & payment status
    credit = _has_any(norm, CREDIT_PHRASES)
    partial_unknown = _has_any(norm, PARTIAL_UNKNOWN)
    if _contains_word(toks, CASH_WORDS) >= 0:
        ex.payment_method = "cash"
    elif _contains_word(toks, BANK_WORDS) >= 0 or _has_any(norm, ("على البنك", "عالبنك")):
        ex.payment_method = "bank_transfer"

    # amounts → totals
    if discount is not None:
        ex.discount = discount
    if unit_price is not None and qty is None and ex.product:
        qty = D(1)
        ex.assumptions.append("quantity_one")
    if unit_price is not None and qty is not None:
        gross = (qty * unit_price).quantize(D("0.001"))
        ex.total = gross - (discount or 0)
        if total is not None and total != ex.total and total != gross:
            ex.ambiguities.append("total_mismatch")
    elif total is not None:
        ex.total = total - (discount or 0) if discount and ex.type == "sale" else total
        if qty is not None and qty > 1 and not total_has_currency and ex.type in ("sale", "purchase"):
            ex.ambiguities.append("price_scope")   # "٣ علب بـ ٢.٥": per box or in total? ask.
        if qty is not None and qty > 0 and ex.type in ("sale", "purchase", "sale_return"):
            up = (total / qty)
            if up == up.quantize(D("0.001")):
                unit_price = up.quantize(D("0.001"))
    if qty is None and ex.product and ex.type in ("sale", "sale_return") and ex.total is not None:
        qty = D(1)
        unit_price = ex.total + (discount or 0)
        ex.assumptions.append("quantity_one")
    ex.quantity, ex.unit_price = qty, unit_price

    if ex.type in ("customer_payment",) and ex.total is None and _has_any(norm, ("المبلغ اللي عليه", "المبلغ اللي عليها",
                                                                                 "اللي عليه", "اللي عليها", "المبلغ")):
        ex.amount_ref = "all_outstanding"

    # paid / outstanding (sales & purchases only; other types are settled immediately)
    if ex.type in ("sale", "purchase"):
        if paid is not None:
            ex.paid = paid
        elif credit and not _has_any(norm, REMAINDER_LATER[:1]):
            ex.paid = D(0)
            ex.payment_method = "credit"
        elif partial_unknown:
            ex.missing.append("paid")
        elif ex.total is not None:
            ex.paid = ex.total
            ex.assumptions.append("paid_full")
        if ex.paid is not None and ex.total is not None and ex.paid > ex.total:
            ex.ambiguities.append("paid_exceeds_total")
    elif ex.type == "sale_return":
        ex.paid = ex.total
    else:
        ex.paid = ex.total
    if ex.payment_method is None:
        if ex.paid is not None and ex.paid == 0:
            ex.payment_method = "credit"
        else:
            ex.payment_method = "cash"
            ex.assumptions.append("method_cash")

    # what is missing
    if ex.total is None and ex.amount_ref is None:
        ex.missing.insert(0, "amount")
    needs_party = ex.type in ("customer_payment", "supplier_payment") or (
        ex.type in ("sale", "purchase") and ((ex.outstanding or 0) > 0 or ex.payment_method == "credit"
                                             or "paid" in ex.missing))
    if needs_party and not ex.party:
        ex.missing.append("party")
    if ex.type in ("customer_payment",) and ex.amount_ref and not ex.party:
        pass
    for f in ("total", "unit_price", "paid", "discount"):
        v = getattr(ex, f)
        if v is not None:
            setattr(ex, f, D(v).quantize(D("0.001")))
    ex.confidence = 0.9 if not ex.missing and not ex.ambiguities else 0.6
    return ex


def _skip_span(toks: list[str], s: NumberSpan) -> bool:
    """'كل وحده' / 'الوحده' are 'each one', not the number 1; 'واحد' after a title is a name."""
    w = toks[s.start]
    return w in ("وحده", "واحده", "واحد") and not s.money and not s.prefixed_b


def _names_ok(toks: list[str], idx: list[int]) -> bool:
    if not idx or len(idx) > 3:
        return False
    for n, k in enumerate(idx):
        t = toks[k]
        if t in PARTY_TITLES or _name_like(t):
            continue
        if n > 0 and toks[idx[n - 1]] in PARTY_TITLES and _title_name_ok(t):
            continue
        return False
    return True


def _subject_paid(toks: list[str]) -> bool:
    """'سالم سدد', 'ام سالم دفعت', 'خالد حول' — third-person payer named before the verb."""
    for i, t in enumerate(toks[:5]):
        if t.startswith(("سدد", "دفع", "حول", "عطاني", "عطتني")) and i >= 1:
            names = toks[:i]
            if _names_ok(toks, list(range(i))) and names[0] not in ("انا",):
                return not (len(names) == 1 and names[0] in INTERROGATIVES)
    return False


def _party(light: list[str], toks: list[str], ttype: str | None) -> tuple[str | None, set[int]]:
    # 1) subject before a payment verb
    if ttype in ("customer_payment", "supplier_payment"):
        for i, t in enumerate(toks[:5]):
            if t.startswith(("سدد", "دفع", "حول", "عطاني", "عطتني")) and i >= 1:
                names = list(range(0, i))
                if _names_ok(toks, names):
                    return " ".join(light[k] for k in names), set(names)
                break
    # 2) after a preposition: ل / لـ / على / من / عند / مع / حق + title or name
    for i, t in enumerate(toks):
        head = None
        start = i
        if t in ("ل", "علي", "من", "عند", "مع", "حق") and i + 1 < len(toks):
            head, start = toks[i + 1], i + 1
            title_tok = head
        elif t.startswith("ل") and len(t) > 2 and t[1:] in PARTY_TITLES:
            title_tok = t[1:]
            head = title_tok
        else:
            continue
        if title_tok in PARTY_TITLES:
            idx = [start]
            k = start + 1
            if k < len(toks) and _title_name_ok(toks[k]):
                idx.append(k)
                k += 1
            # a third word only when it looks like a family name ("ام سالم البلوشي"); otherwise it is
            # usually the product ("لام سالم كيكه")
            while (k < len(toks) and len(idx) < 3 and _name_like(toks[k]) and not toks[k].startswith("ب")
                   and (toks[k].startswith("ال") or toks[idx[-1]] in PARTY_TITLES)):
                idx.append(k)
                k += 1
            if len(idx) >= 2:
                words = [light[j] for j in idx]
                if t.startswith("ل") and t not in ("ل",) and words[0].startswith("ل"):
                    words[0] = words[0][1:]
                return " ".join(words), set(idx)
    # 3) a bare name glued to ل after the item: "بعت كيكه لخالد" (only for sales/purchases/payments, never as
    #    the first word after the verb, and not common foods that start with ل)
    if ttype in ("sale", "purchase", "expense", "customer_payment", "supplier_payment"):
        for i, t in enumerate(toks):
            if (i >= 2 and t.startswith("ل") and not t.startswith(("ال", "لل")) and len(t) >= 4
                    and t[1:] not in _L_FOODS and t not in _L_FOODS and _name_like(t[1:])
                    and not is_number_word(_base(toks[i - 1]))):
                return light[i][1:], {i}
    return None, set()


_L_FOODS = {"لبن", "لحم", "ليمون", "لوز", "لقيمات", "لبنه", "لحوم", "لفايف", "لبان", "لوبيا", "لصق", "لعب", "لعبه"}


def _title_name_ok(tok: str) -> bool:
    """The word after 'ام/ابو/محل…' is a name even if it looks like a function word (e.g. 'علي')."""
    return (len(tok) >= 2 and not is_number_word(_base(tok)) and not tok.startswith(("ب", "حول", "سدد", "دفع"))
            and tok not in RIYAL and tok not in BAISA and not (_forms(tok) & (SALE_VERBS | PAID_VERBS | PAY_1P)))


def _party_subject(light: list[str], toks: list[str]) -> str | None:
    """'خالد باقي عليه فلوس؟', 'خالد ما دفع' → 'خالد'."""
    for i, t in enumerate(toks[:5]):
        if t in ("باقي", "ما", "عليه", "عليها", "كم", "وما") or t.startswith("باقي"):
            names = list(range(0, i))
            if names and _names_ok(toks, names) and toks[0] not in INTERROGATIVES:
                return " ".join(light[k] for k in names)
            break
    for i, t in enumerate(toks):
        if t in ("عند", "علي") and i + 1 < len(toks) and (_name_like(toks[i + 1]) or toks[i + 1] in PARTY_TITLES):
            j = i + 1
            words = [light[j]]
            if toks[j] in PARTY_TITLES and j + 1 < len(toks) and _title_name_ok(toks[j + 1]):
                words.append(light[j + 1])
            return " ".join(words)
    return None


_PRODUCT_STOP = STOP | SALE_VERBS | PURCHASE_VERBS | PAY_1P | PAID_VERBS | CASH_WORDS | BANK_WORDS | DISCOUNT_WORDS \
    | GENERIC_CUSTOMER | GENERIC_SUPPLIER | INTERROGATIVES | UNIT_PRICE_AFTER | {
        "بكم", "ابيع", "اسعر", "تكلفه", "تكلف", "يكلفني", "والباقي", "الباقي", "باقي", "عليه", "عليها", "جزء",
        "رجعت", "رجع", "فلوسها", "فلوسه", "لازم", "ممكن", "اقدر", "ودفع", "ودفعت", "دفعو", "بعد", "قبل",
        "الدفع", "والدفع", "الزبونه", "تحويل", "كاش", "منها", "منه", "حبيبي", "اول", "ثاني", "بس", "يوم",
        "الوحده", "كم", "سعر", "شي", "حقي", "عندي"}


def _product(light: list[str], toks: list[str], used: set[int], party_idx: set[int]) -> tuple[str | None, str | None]:
    runs: list[list[int]] = []
    cur: list[int] = []
    for i, t in enumerate(toks):
        bad = (i in used or i in party_idx or t in _PRODUCT_STOP or _base(t) in _PRODUCT_STOP
               or (_base(t) in COUNT_NOUNS and not cur) or t in COUNT_NOUNS
               or is_number_word(_base(t)) or t in RIYAL or t in BAISA or t in RIYAL_DUAL
               or (t.startswith("ب") and len(t) > 2 and is_number_word(t[1:]))
               or t in DATE_WORDS or _base(t) in DATE_WORDS or t.startswith(("حول", "سدد", "دفع"))
               or t in ("ما", "وما", "لا", "ولا", "للحين", "لين", "الحين", "الحساب", "حساب", "دين", "الدين",
                        "اجل", "بالدين", "بالاجل", "اجله")
               or bool(_forms(t) & (PAID_VERBS | PAY_1P | SALE_VERBS | PURCHASE_VERBS)))
        if t in PERIOD_WORDS:
            bad = True
        if bad:
            if cur:
                runs.append(cur)
                cur = []
            continue
        if cur and not (t.startswith("و") or _base(t) == t or True):
            runs.append(cur)
            cur = []
        cur.append(i)
    if cur:
        runs.append(cur)
    if not runs:
        return None, None
    best = max(runs, key=lambda r: (len(r), -r[0]))[:3]
    words = []
    for j in best:
        w = light[j]
        if toks[j].startswith("ب") and len(toks[j]) > 3 and toks[j][1:] in COUNT_NOUNS:
            w = w[1:]
        words.append(w)
    # drop a leading count noun ("علبة الحلوى" → "الحلوى") and the article for matching
    if len(words) > 1 and _base(toks[best[0]]) in COUNT_NOUNS:
        words = words[1:]
    text = " ".join(words).strip()
    if not text:
        return None, None
    return text, normalize_name(text)


PERIOD_WORDS = {"الشهر", "هالشهر", "الاسبوع", "هالاسبوع", "السنه", "هالسنه", "طاف", "الماضي", "الجاي", "شهر"}


def _query_intent(norm: str, toks: list[str]) -> str:
    for intent, words in QUERY_RULES:
        for w in words:
            if " " in w:
                if _has(norm, w):
                    return intent
            elif any(w in _forms(t) for t in toks):
                return intent
    return "unknown"
