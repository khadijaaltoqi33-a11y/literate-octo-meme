"""Closed vocabularies. Stored as VARCHAR + CHECK constraints (simpler migrations than PG enums)."""

PLATFORM_ROLES = ("owner", "financier", "econ_analyst", "admin", "support")   # support = read-only administrator
MEMBER_ROLES = ("owner", "member")
USER_STATUSES = ("active", "suspended", "pending_deletion")
LOCALES = ("ar", "en")
ORG_TYPES = ("financier", "economic_dev")

BUSINESS_CATEGORIES = (
    "sweets_bakery",      # الحلويات والمخبوزات
    "home_food",          # الأكلات المنزلية
    "perfume_incense",    # العطور والبخور
    "clothing_fashion",   # الملابس والأزياء
    "handicrafts",        # الحرف اليدوية
    "cafe",               # المقاهي
    "small_store",        # المتاجر الصغيرة
    "agriculture",        # المنتجات الزراعية
    "services",           # الخدمات
    "other",              # أخرى
)
# North Al Sharqiyah wilayats + other
WILAYATS = ("ibra", "al_mudhaibi", "bidiyah", "al_qabil", "wadi_bani_khalid", "dima_wa_attaiyin", "sinaw", "other")
REGION_WILAYATS = WILAYATS[:-1]   # the seven wilayats of North Al Sharqiyah
RECORDING_METHODS = ("paper_notebook", "excel", "phone_notes", "whatsapp", "memory", "app", "none")
PAYMENT_METHODS = ("cash", "bank_transfer", "credit")
CONSENT_TYPES = ("terms", "privacy", "aggregate_analytics", "share_grant", "ai_processing", "voice_processing")
ACTOR_TYPES = ("user", "agent", "system")
