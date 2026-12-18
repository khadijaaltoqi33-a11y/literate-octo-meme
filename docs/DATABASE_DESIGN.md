# دَفْتَر AI — تصميم قاعدة البيانات (DATABASE_DESIGN)

PostgreSQL 16 · SQLAlchemy 2 · Alembic

## 1. المبادئ
1. **المال = `BIGINT` بالبيسة** (1 ر.ع = 1000 بيسة). الأعمدة تنتهي بـ `_baisa`. لا `FLOAT`/`REAL` لأي مبلغ.
2. **المعرّفات**: `UUID` (v7 مرتبة زمنياً عند توفرها، وإلا v4) — لا معرّفات متسلسلة قابلة للتخمين.
3. **العزل**: كل جدول خاص بمستأجر يحمل `business_id NOT NULL` + RLS.
4. **عدم قابلية التعديل المالي**: المعاملات المؤكدة لا تُحذف ولا تُعدّل مبالغها؛ التصحيح بقيد عكسي. `journal_lines` للإضافة فقط (append-only عبر Trigger).
5. **التوقيت**: `TIMESTAMPTZ` (UTC تخزيناً)، و`DATE` للتاريخ المحاسبي بتوقيت مسقط.
6. **الحذف الناعم** لغير المالي (`deleted_at`) — للمنتجات والعملاء.
7. **الطوابع**: `created_at`, `updated_at`, `created_by`.
8. **البيانات التجريبية**: `businesses.is_demo BOOLEAN` يُورّث منطقياً لكل البيانات التابعة.

## 2. مخطط الكيانات (ER)

> أُعيد رسمه في المرحلة 7 **من قاعدة البيانات الفعلية** (المفاتيح الأجنبية في `information_schema` بعد الترحيل `0007`)،
> وليس من تصميم المرحلة 0. 38 جدولاً + `alembic_version`. لا يوجد جدول توقعات (FORECASTS): التوقعات تُحسب عند الطلب
> من دفتر القيود ولا تُخزَّن. الأسهم تمثّل مفاتيح أجنبية حقيقية؛ معظم المفاتيح داخل المشروع **مركّبة** مع `business_id`.

```mermaid
erDiagram
    %% الهوية والمشاريع
    ORGANIZATIONS ||--o{ USERS : "موظفو جهة تمويل"
    USERS ||--o{ REFRESH_TOKENS : ""
    USERS ||--o{ BUSINESS_MEMBERS : ""
    BUSINESSES ||--o{ BUSINESS_MEMBERS : ""
    USERS ||--o{ BUSINESSES : "created_by"
    BUSINESSES ||--|| BUSINESS_PROFILES : ""
    BUSINESSES ||--o{ CONSENT_RECORDS : ""
    USERS ||--o{ CONSENT_RECORDS : ""

    %% الدفتر المالي
    BUSINESSES ||--o{ ACCOUNTS : "دليل الحسابات"
    BUSINESSES ||--o{ CATEGORIES : ""
    BUSINESSES ||--o{ PARTIES : "عملاء/موردون"
    BUSINESSES ||--o{ PRODUCTS : ""
    PRODUCTS ||--o{ PRODUCT_ALIASES : ""
    BUSINESSES ||--o{ TRANSACTIONS : ""
    TRANSACTIONS ||--o{ TRANSACTIONS : "related_id / supersedes_id"
    PARTIES ||--o{ TRANSACTIONS : ""
    CATEGORIES ||--o{ TRANSACTIONS : ""
    TRANSACTIONS ||--o{ TRANSACTION_ITEMS : ""
    PRODUCTS ||--o{ TRANSACTION_ITEMS : ""
    TRANSACTIONS ||--|{ JOURNAL_ENTRIES : "أصلي + عكسي"
    JOURNAL_ENTRIES ||--|{ JOURNAL_LINES : "append-only"
    ACCOUNTS ||--o{ JOURNAL_LINES : ""
    PARTIES ||--o{ JOURNAL_LINES : ""
    TRANSACTIONS ||--o{ OPEN_ITEMS : "ذمة مدينة/دائنة"
    PARTIES ||--o{ OPEN_ITEMS : ""
    OPEN_ITEMS ||--o{ PAYMENT_ALLOCATIONS : ""
    TRANSACTIONS ||--o{ PAYMENT_ALLOCATIONS : "source_transaction_id"
    TRANSACTIONS ||--o{ PAYMENTS : ""
    PARTIES ||--o{ PAYMENTS : ""

    %% المساعد الذكي
    BUSINESSES ||--o{ AI_CONVERSATIONS : ""
    USERS ||--o{ AI_CONVERSATIONS : ""
    AI_CONVERSATIONS ||--o{ AI_MESSAGES : ""
    AI_MESSAGES ||--o{ AI_TOOL_EXECUTIONS : ""
    AI_CONVERSATIONS ||--o{ AI_PENDING_ACTIONS : "معاينة"
    AI_MESSAGES ||--o{ AI_PENDING_ACTIONS : ""
    AI_PENDING_ACTIONS |o--o| TRANSACTIONS : "بعد تأكيد المستخدم فقط"

    %% الذكاء المالي
    BUSINESSES ||--o{ RECOMMENDATIONS : ""
    RECOMMENDATIONS ||--o{ FEEDBACK_REVIEWS : ""
    BUSINESSES ||--o{ NOTIFICATIONS : ""
    USERS ||--o{ NOTIFICATIONS : ""
    RECOMMENDATIONS ||--o{ NOTIFICATIONS : ""
    BUSINESSES ||--|| MONITOR_SETTINGS : ""

    %% الجواز والمشاركة
    BUSINESSES ||--o{ PASSPORTS : "لقطة موقّعة"
    PASSPORTS ||--o{ SHARE_GRANTS : ""
    CONSENT_RECORDS ||--o{ SHARE_GRANTS : ""
    ORGANIZATIONS ||--o{ SHARE_GRANTS : "مستلم"
    SHARE_GRANTS ||--o{ SHARE_ACCESS_LOG : ""
    SHARE_GRANTS ||--o{ INFO_REQUESTS : ""
    ORGANIZATIONS ||--o{ INFO_REQUESTS : ""

    %% الاشتراكات والمنصة
    PLANS ||--o{ SUBSCRIPTIONS : ""
    BUSINESSES ||--o{ SUBSCRIPTIONS : ""
    ORGANIZATIONS ||--o{ SUBSCRIPTIONS : ""
    BUSINESSES ||--o{ AUDIT_LOGS : ""
    USERS ||--o{ AUDIT_LOGS : "actor (SET NULL بعد الحذف)"
    USERS ||--o{ FEATURE_FLAGS : "updated_by"
    USERS ||--o{ APP_SETTINGS : "updated_by"
    ECON_PANEL_BUSINESSES ||--o{ ECON_PANEL_MONTHLY : "لوحة تركيبية"
```

جداول بلا مفاتيح أجنبية: `job_runs` (سجل تشغيل المهام المجدولة)، `plans`، `econ_panel_businesses`.
لوحة الاقتصاد (`econ_panel_*`) **بيانات تركيبية معلنة** ولا تُربط بمشاريع حقيقية.

## 3. الجداول

### 3.1 الهوية والمشاريع
**users**: `id`, `email CITEXT UNIQUE NULL`, `phone VARCHAR(20) UNIQUE NULL` (صيغة E.164)، `password_hash`, `full_name`, `role` ENUM(`owner`,`financier`,`econ_analyst`,`admin`) — الدور على مستوى المنصة، `organization_id FK NULL`, `locale` (`ar`/`en`), `status` (`active`,`suspended`,`pending_deletion`), `failed_login_count`, `locked_until`, `last_login_at`, `deletion_requested_at`.
- CHECK: `email IS NOT NULL OR phone IS NOT NULL`.

**organizations**: جهات التمويل والتنمية — `id`, `name_ar`, `name_en`, `type` (`financier`,`economic_dev`), `is_demo`.

**refresh_tokens**: `id`, `user_id`, `token_hash` (SHA-256)، `family_id` (لكشف إعادة الاستخدام)، `expires_at`, `revoked_at`, `user_agent`, `ip_hash`.

**businesses**: `id`, `name`, `sector` ENUM (أغذية منزلية، تجزئة، حرف يدوية، خدمات، تجميل، زراعة/ثروة سمكية، أزياء، أخرى)، `wilayat` ENUM (الولايات الست + `other`)، `governorate`, `currency CHAR(3) DEFAULT 'OMR'`, `vat_enabled`, `fiscal_year_start`, `is_demo`, `status`.

**business_profiles**: `business_id PK/FK`, `description`, `founded_on`, `employees_count`, `sales_channels TEXT[]` (منزل، إنستغرام، واتساب، معارض، محل)، `logo_path`, `aggregate_consent BOOLEAN` (الموافقة على الإدراج في المؤشرات المجمعة).

**business_members**: `business_id`, `user_id`, `member_role` (`owner`,`member`) — PK مركّب.

### 3.2 النظام المالي (منفَّذ في المرحلة 2 — ترحيل `0002_finance`)
> هذا القسم يصف ما هو موجود فعلاً في قاعدة البيانات. كل المبالغ `BIGINT` بالبيسة (1 ر.ع = 1000 بيسة)، والكميات `NUMERIC(12,3)`. كل جدول فيه `business_id` وسياسة RLS، وكل علاقة داخل المشروع **مفتاح أجنبي مركّب** `(business_id, id)` يمنع ربط سجل من مشروع بسجل من مشروع آخر حتى لو أخطأ التطبيق.

| الجدول | الغرض | أهم القيود |
|---|---|---|
| **accounts** | دليل حسابات مبسّط يُنشأ تلقائياً لكل مشروع (13 حساب نظام) | UNIQUE(`business_id`,`code`) و(`business_id`,`subtype`)؛ `type` ∈ asset/liability/equity/revenue/contra_revenue/expense |
| **categories** | تصنيفات المصروفات والإيرادات الأخرى (14 تصنيف نظام + تصنيفات المستخدم) | `kind` ∈ expense/income؛ UNIQUE(`business_id`,`kind`,lower(`name_ar`)) للنشطة |
| **products** | المنتجات والخدمات: السعر، تكلفة الوحدة، التصنيف، المخزون | `price_baisa ≥ 0`، `unit_cost_baisa ≥ 0`، `stock_qty ≥ 0`، الخدمة لا تتبع مخزوناً، المخزون مطلوب إذا فُعّل التتبع؛ UNIQUE(`business_id`,`name_normalized`) للنشطة؛ أرشفة بـ`archived_at` |
| **product_aliases** | أسماء بديلة/لهجية للمنتج (للوكيل في المرحلة 3) | UNIQUE(`business_id`,`alias_normalized`) |
| **parties** | العملاء والموردون (`customer`/`supplier`/`both`) | فهرس trigram على الاسم المطبَّع للبحث التقريبي؛ لا تُؤرشف وعليها رصيد مفتوح |
| **transactions** | المستند الذي يراه المستخدم (11 نوعاً) | انظر أدناه |
| **transaction_items** | بنود البيع/الشراء/المرتجع | `quantity > 0`؛ `unit_cost_baisa` = لقطة تكلفة الوحدة وقت البيع (مصدر تكلفة البضاعة المباعة) |
| **journal_entries** | قيد يومية لكل معاملة مؤكدة (`original`) وقيد عكسي عند الإلغاء (`reversal`) | UNIQUE(`transaction_id`,`kind`) |
| **journal_lines** | أسطر القيد (مدين/دائن) | جانب واحد فقط لكل سطر؛ **Trigger مؤجل يفرض توازن القيد**؛ إلحاق فقط |
| **open_items** | الذمم: مدينة (`receivable`) لكل بيع/إيراد آجل، ودائنة (`payable`) لكل شراء/مصروف آجل | `0 ≤ outstanding ≤ original`؛ الحالة متسقة مع الرصيد (`settled` ⇔ 0) |
| **payments** | دفعة عميل أو سداد مورد | `amount > 0`، الطريقة نقد أو تحويل |
| **payment_allocations** | ربط الدفعة/المرتجع بالذمة التي سدّدها (FIFO افتراضياً أو تخصيص صريح) | `amount > 0`؛ `reversed_at` عند إلغاء المصدر |

#### transactions
| العمود | ملاحظات |
|---|---|
| `id`, `business_id`, `seq` | `seq` رقم متسلسل لكل مشروع (#123) يُسند تحت قفل صف على `businesses` |
| `type` | `sale`, `purchase`, `expense`, `other_income`, `sale_return`, `purchase_return`, `customer_payment`, `supplier_payment`, `transfer`, `owner_contribution`, `owner_withdrawal` |
| `status` | `confirmed` / `voided` — المقترحات غير المؤكدة لا تدخل الجدول أبداً |
| `txn_date` | تاريخ مسقط (Asia/Muscat)؛ يُرفض ما بعد الغد |
| `subtotal_baisa`, `discount_baisa`, `total_baisa` | CHECK `total = subtotal − discount` و`total > 0` و`discount ≤ subtotal` |
| `paid_now_baisa` | المدفوع/المقبوض فوراً؛ CHECK `0 ≤ paid ≤ total`؛ الباقي = ذمة في `open_items` |
| `payment_method`, `transfer_to` | `cash` / `bank_transfer` / `credit`؛ CHECK `(method = credit) ⇔ (paid = 0)` |
| `party_id`, `category_id`, `description` | مفاتيح مركّبة |
| `source` | `manual`, `import`, `demo`, `agent_text`, `agent_voice` (مصدر التسجيل) |
| `idempotency_key`, `request_hash` | UNIQUE جزئي (`business_id`,`idempotency_key`)؛ إعادة نفس الطلب تُرجع الأصل، ونفس المفتاح بمحتوى مختلف = 409 |
| `related_id` | المرتجع → البيع/الشراء الأصلي |
| `supersedes_id` | التصحيح → المعاملة الملغاة التي حلّ محلها |
| `confirmed_at`, `created_by`, `voided_at`, `voided_by`, `void_reason` | سجل التأكيد والإلغاء (`status = voided ⇔ voided_at IS NOT NULL`) |

**أين "المبيعات/المشتريات/المصروفات/الإيرادات الأخرى/المرتجعات/الدفعات/الذمم"؟** كلها أنواع في `transactions` + `open_items` + `payments` بدلاً من جداول متكررة: مصدر حقيقة واحد يمنع التناقض بين الأرقام.

#### قواعد الترحيل المحاسبي (`app/finance/posting.py`)
S = قبل الخصم، D = الخصم، T = الإجمالي، P = المدفوع الآن، O = المتبقي، C = تكلفة البضاعة من لقطة البنود.
| النوع | مدين | دائن |
|---|---|---|
| بيع | نقد/بنك P، ذمم عملاء O، خصومات مبيعات D، تكلفة البضاعة C | مبيعات S، مخزون C |
| مرتجع بيع | مرتجعات مبيعات T، مخزون C (إذا أعيد للمخزون) | نقد/بنك P، ذمم عملاء O، تكلفة البضاعة C |
| شراء | مخزون T | نقد/بنك P، ذمم موردين O |
| مرتجع شراء | نقد/بنك P، ذمم موردين O | مخزون T |
| مصروف | مصروفات تشغيلية T | نقد/بنك P، ذمم موردين O |
| إيراد آخر | نقد/بنك P، ذمم عملاء O | إيرادات أخرى T |
| تحصيل من عميل / سداد مورد | نقد/بنك ← ذمم عملاء / ذمم موردين ← نقد/بنك | |
| تحويل | الحساب المحوَّل إليه | الحساب المحوَّل منه |
| إيداع / سحب المالك | نقد/بنك / مسحوبات المالك | رأس مال المالك / نقد/بنك |

**الإلغاء**: لا يُحذف شيء. يُضاف قيد `reversal` بنفس تاريخ الأصل (فتختفي المعاملة من أرقام فترتها)، وتُلغى الذمة والتخصيصات ويُعاد المخزون. يُمنع إلغاء بيع عليه دفعات أو مرتجعات مطبّقة قبل إلغائها أولاً. **التصحيح** = إلغاء + معاملة جديدة بـ`supersedes_id` في معاملة قاعدة بيانات واحدة.

#### حماية على مستوى قاعدة البيانات (ليست في التطبيق فقط)
| الآلية | الأثر |
|---|---|
| `journal_lines_balanced` (Constraint Trigger مؤجل) | يرفض أي قيد مجموع مدينه ≠ دائنه عند الالتزام |
| `journal_entry_has_lines` | يرفض قيداً بلا أسطر |
| `ledger_append_only` على `journal_entries`/`journal_lines` | يمنع UPDATE وDELETE (الحذف مسموح فقط لسكربت إعادة توليد البيانات التجريبية عبر `app.allow_purge` ودور الترحيل) |
| `transactions_immutable_amounts` | يمنع تغيير المبالغ والنوع والتاريخ والطرف بعد الحفظ — التعديل المسموح للوصف والتصنيف فقط |
| صلاحيات أعمدة لدور `dafter_app` | UPDATE على `transactions` محصور في أعمدة الحالة/الإلغاء/الوصف/التصنيف، وعلى `open_items` في الرصيد والحالة، وعلى `payment_allocations` في `reversed_at` |
| RLS (`ENABLE` + `FORCE`) على الجداول الـ12 | سياسة `business_id = app_business_id()` |

### 3.3 الذكاء الاصطناعي
**ai_conversations**: `id`, `business_id`, `user_id`, `title`, `channel` (`text`,`voice`), `created_at`.
**ai_messages**: `id`, `conversation_id`, `business_id`, `role` (`user`,`assistant`,`tool`)، `content` (نص منقّى)، `provider`, `model`, `mode` (`llm`,`rules`)، `tokens_in`, `tokens_out`, `latency_ms`. **لا يُخزن أي "تفكير خاص" للنموذج.**
**ai_tool_executions**: `id`, `message_id`, `business_id`, `tool_name`, `args_json JSONB` (مُتحقق منه)، `result_json JSONB`, `status` (`ok`,`rejected`,`error`,`denied`)، `duration_ms`.
**pending_actions**: `id`, `business_id`, `user_id`, `tool_execution_id`, `action_type`, `payload_json` (المعاملة المقترحة بعد التحقق الحتمي)، `payload_hash`, `status` (`pending`,`confirmed`,`edited_confirmed`,`cancelled`,`expired`)، `expires_at` (15 دقيقة)، `resolved_at`.
**ai_usage_daily**: تجميع لكل مشروع/مزوّد/يوم للوحة المدير وحدود الباقة.

### 3.4 الذكاء المالي
**recommendations**: `id`, `business_id`, `kind` (`risk`,`opportunity`,`tip`)، `code` (مثل `CASH_SHORTFALL_14D`)، `severity` (`info`,`warning`,`critical`)، `title_ar`, `body_ar`, `title_en`, `body_en`, `evidence_json` (الأرقام المحسوبة)، `action_json` (إجراء مقترح)، `status` (`new`,`seen`,`accepted`,`dismissed`)، `valid_until`.
- UNIQUE(`business_id`,`code`,`period_key`) لمنع التكرار.

**forecasts**: `id`, `business_id`, `generated_at`, `horizon_days`, `method`, `input_window`, `points_json` (`date`, `inflow`, `outflow`, `balance`, `low`, `high` بالبيسة)، `backtest_mape`, `data_sufficiency`.

### 3.5 الجواز المالي والمشاركة والموافقة
> التصميم المبدئي أدناه؛ المنفَّذ فعلياً موثّق في **§3.9** (المرحلة 5) ويحل محله.

**financial_passports**: `id`, `business_id`, `period_start`, `period_end`, `snapshot_json` (مؤشرات مجمّدة)، `readiness_score`, `readiness_breakdown_json`, `signature` (HMAC-SHA256)، `verification_code` (قصير)، `created_by`, `revoked_at`.
**share_grants** (روابط ومنح المشاركة): `id`, `business_id`, `passport_id`, `organization_id NULL`, `token_hash` (لا يُخزن الرمز الخام)، `scope` (`summary`,`detailed`,`detailed_with_transactions`)، `expires_at`, `revoked_at`, `view_count`, `last_viewed_at`.
**info_requests**: `id`, `share_grant_id`, `business_id`, `requested_by`, `message`, `status` (`open`,`approved`,`declined`)، `response`.
**consent_records** (سجل إلحاقي): `id`, `user_id`, `business_id NULL`, `consent_type` (`terms`,`privacy`,`aggregate_analytics`,`share_grant`,`ai_processing`,`voice_processing`)، `version`, `granted BOOLEAN`, `subject_id NULL` (مثلاً `share_grant_id`)، `ip_hash`, `created_at`. السحب = سجل جديد `granted=false`.

### 3.6 الاشتراكات والإشعارات والتدقيق
**plans**: `code`, `name_ar`, `name_en`, `price_baisa`, `interval`, `limits_json` (رسائل الوكيل، الجوازات، الأعضاء).
**subscriptions**: `id`, `business_id`, `plan_code`, `status` (`trialing`,`active`,`canceled`)، `current_period_end`, `is_simulated BOOLEAN DEFAULT true`.
**notifications**: `id`, `user_id`, `business_id NULL`, `type`, `title`, `body`, `link`, `read_at`.
**audit_logs** (إلحاقي): `id`, `occurred_at`, `actor_user_id NULL`, `actor_type` (`user`,`agent`,`system`)، `business_id NULL`, `action` (مثل `transaction.confirm`, `share.create`, `auth.login_failed`)، `target_type`, `target_id`, `metadata_json` (مُنقّح)، `ip_hash`, `request_id`.
**security_events**: `id`, `kind` (`brute_force`,`token_reuse`,`rls_violation_attempt`,`prompt_injection_detected`,`rate_limited`)، `severity`, `user_id`, `details_json`, `resolved_at`.
**system_settings**: `key`, `value_json`, `updated_by` — إعداد المزوّد والنموذج والحدود (بدون أسرار؛ الأسرار في متغيرات البيئة).
**job_runs**: `id`, `job_name`, `started_at`, `finished_at`, `status`, `stats_json`.

### 3.8 الذكاء المالي (المرحلة 4 — ترحيل `0004_intelligence`)
**recommendations**:
- الأعمدة: `id`, `business_id`, `code`, `kind`, `severity`, `subject_key`, `period_key`, `text JSONB` ({ar,en}{title,detected,why,action}), `evidence JSONB`, `impact JSONB NULL`, `confidence`, `confidence_reason`, `action JSONB`, `status` (`new`,`seen`,`done`,`dismissed`,`resolved`), `status_changed_at/by`, `feedback` (`useful`/`not_useful`), `feedback_reason`, `feedback_note`, `feedback_at`, `source` (`scheduled`/`manual`), `created_at`, `updated_at`.
- قيد فريد `uq_recommendations_dedupe (business_id, code, subject_key, period_key)`.

**notifications** (تحل محل التصميم المبدئي في 3.6):
- الأعمدة: `id`, `business_id`, `user_id`, `recommendation_id NULL`, `type`, `severity`, `title JSONB`, `link`, `read_at`, `created_at`.
- قيد فريد `uq_notifications_once (user_id, recommendation_id)`.

**monitor_settings** (المفتاح `business_id`): `low_cash_baisa`, `expense_increase_pct`, `receivable_days`, `weekly_summary`, `monthly_report`, `notify_min_severity`, `last_run_at`.

**job_runs** (عام، غير مرتبط بمستأجر):
- الأعمدة: `id`, `job_name`, `run_key`, `status`, `started_at`, `finished_at`, `businesses`, `stats JSONB`, `error`.
- قيد فريد `uq_job_runs_once (job_name, run_key)`.
- `status` ∈ `running`, `ok`, `partial`, `error`, `skipped` (قيد `ck_job_runs_status`؛ أُضيفت `partial` في الترحيل `0005_job_partial_status`، والتراجع عنه يحوّل `partial` إلى `ok`).

**الأمان:**
- `FORCE ROW LEVEL SECURITY` على `recommendations` و`monitor_settings`: `business_id = app_business_id()`.
- `notifications`:
  - الإدراج يشترط المشروع فقط (حتى تنشئ المهمة إشعارات كل الأعضاء).
  - القراءة والتعديل يشترطان المشروع **و** `user_id = app_user_id()`.
- الدالة `app_job_business_ids()` من نوع `SECURITY DEFINER`:
  - تعيد معرّفات المشاريع النشطة فقط، ولا تعيد أي بيانات مالية.
  - يستخدمها المجدول ليفتح جلسة لكل مشروع بسياقه.
  - صلاحية `EXECUTE` ممنوحة لـ `dafter_app` فقط.
- الصلاحيات محددة بالأعمدة. الترحيل العكسي (downgrade) يزيل كل ذلك، ومُختبر.

### 3.7 المؤشرات المجمّعة
> التصميم المبدئي؛ المنفَّذ فعلياً في **§3.9**.

**Materialized View `mv_econ_monthly`**: (`month`, `wilayat`, `sector`, `business_count`, `sales_baisa_sum`, `expense_baisa_sum`, `median_sales_baisa`) — فقط للمشاريع ذات `aggregate_consent = true`؛ يُحدّث ليلياً. الواجهة البرمجية تحجب أي صف `business_count < 5`، والقيم تُقرّب (لأقرب 10 ر.ع) للحد من الاستنتاج العكسي. البيانات التجريبية والحقيقية لا تُخلطان.

### 3.9 الجواز والمشاركة والاشتراكات والبوابات (المرحلة 5 — ترحيل `0006_passport_portals`)
**plans**: `code` (PK: `free`, `professional`, `institutional`), `tier`, `audience` (`business`/`organization`), `name_ar/en`, `monthly_price_baisa`, `annual_price_baisa` (**توضيحية**: `prices_illustrative = true`), `features JSONB`, `sort`.

**subscriptions**:
- `business_id` أو `organization_id` (واحد فقط، قيد XOR)، `plan_code`, `cycle` (`monthly`/`annual`), `status` (`trial`,`active`,`cancelled`,`expired`), `price_baisa`, `seats`, `started_at`, `current_period_end`, `trial_ends_at`, `demo_mode` (دائماً true: لا مدفوعات)، `license_features JSONB` (للمؤسسات: `org_access`, `econ_analytics`, `institutional_reports`...)، `updated_by`.
- فهرسان فريدان جزئيان: اشتراك واحد لكل مشروع ولكل مؤسسة.
- الخطة الفعلية: تجربة منتهية ⇒ مجاني؛ ملغى بعد نهاية الفترة ⇒ مجاني؛ ترخيص مؤسسي بعد نهاية فترته ⇒ منتهٍ.

**feature_flags** (`key`, `enabled`, الوصف، `updated_by`) و**app_settings** (`key`, `value JSONB {"v":…}`): القيم محصورة بمدى في الكود (`econ_min_group` من 5 إلى 50 — لا يمكن أبداً أن يقل k عن 5).

**passports**: `id`, `business_id`, `version`, `period_from/to`, `months`, `snapshot JSONB` (`dafter.passport.v1`، `data_basis = self_reported_unaudited`)، `snapshot_sha256`, `signature` (HMAC-SHA256)، `created_by`, `created_at`.

**share_grants**: `id`, `business_id`, `passport_id`, `organization_id`, `sections TEXT[]`, `purpose`, `snapshot` (المرشَّحة)، `snapshot_sha256`, `signature`, `pdf BYTEA`, `pdf_sha256`, `token_hash` (فريد؛ الرمز الخام لا يُخزَّن)، `consent_id` → `consent_records`, `created_at`, `expires_at` (قيد: بعد الإنشاء)، `revoked_at/by`.

**share_access_log**: `grant_id`, `business_id`, `organization_id`, `actor_user_id`, `action` (`link_opened`, `viewed`, `pdf_downloaded`, `info_requested`, `denied_revoked`, `denied_expired`, `denied_wrong_org`)، `ip_hash`, `occurred_at`.

**info_requests**: `grant_id`, `business_id`, `organization_id`, `requested_by`, `items TEXT[]`, `message`, `status` (`open`,`answered`,`declined`)، `response`, `responded_at/by`.

**econ_panel_businesses / econ_panel_monthly**: لوحة **اصطناعية** (424 مشروعاً وهمياً × 24 شهراً، بذرة ثابتة) للعرض فقط؛ لا يقرؤها دور التطبيق مباشرة.
**econ_live_monthly** (Materialized View): مجاميع شهرية للمشاريع غير التجريبية… بموافقة `aggregate_consent = true` فقط، مع فهرس فريد للتحديث المتزامن.
**feedback_reviews**: مراجعة الإدارة لملاحظات التوصيات (بدون هوية المشروع).

**الأمان (RLS ودوال SECURITY DEFINER):**
- دوال مساعدة: `app_platform_role()`, `app_is_staff()`, `app_is_admin()`, `app_financier_org_id()`.
- `share_grants`: المالك يرى منح مشروعه؛ الجهة ترى منحها **فقط ما دامت غير ملغاة وغير منتهية** (`revoked_at IS NULL AND expires_at > now()`). نفس المبدأ على `share_access_log` و`info_requests`.
- `businesses`: سياسة قراءة للطاقم (بيانات وصفية) وتعديل الحالة للمدير فقط؛ لا سياسات للطاقم على الجداول المالية.
- `econ_aggregate(...)`: تتحقق من الدور (`econ_analyst` أو الطاقم)، وتعيد فقط المجموعات التي فيها `count(DISTINCT unit) >= greatest(k, 5)`؛ `econ_challenges` بنفس الحد.
- `verify_document`: بيانات وصفية للتحقق فقط. `app_share_denial`: يسجّل محاولات الوصول المرفوضة للمالك. `app_notify_info_request`: إشعار المالكين بطلب معلومات.
- `admin_platform_stats`, `admin_business_counts`, `admin_ai_usage`, `admin_feedback`: أعداد ومجاميع فقط، للطاقم فقط.
- الترحيل العكسي يحوّل `support`→`admin` و`sinaw`→`other` ثم يحذف كل ما سبق؛ مُختبر (upgrade → downgrade → upgrade → `alembic check`).

## 4. الفهارس الرئيسية
| الجدول | الفهرس |
|---|---|
| transactions | (`business_id`, `txn_date`), (`business_id`, `type`, `txn_date`), (`business_id`, `party_id`), (`business_id`, `category_id`), UNIQUE جزئي (`business_id`, `idempotency_key`), UNIQUE (`business_id`, `seq`) |
| products | UNIQUE جزئي (`business_id`, `name_normalized`) للنشطة، (`business_id`, `category`) |
| payment_allocations | (`open_item_id`), (`source_transaction_id`) |
| transaction_items | (`business_id`, `product_id`) |
| journal_lines | (`business_id`, `account_id`), (`entry_id`) |
| open_items | (`business_id`, `direction`, `status`, `due_date`), (`business_id`, `party_id`) |
| parties | (`business_id`, `name_normalized`) + `pg_trgm` GIN للبحث التقريبي في الأسماء |
| product_aliases | (`business_id`, `alias_normalized`) + trigram |
| ai_messages | (`conversation_id`, `created_at`) |
| recommendations | (`business_id`, `status`, `created_at` DESC) |
| share_grants | UNIQUE(`token_hash`) |
| audit_logs | (`business_id`, `occurred_at` DESC), (`actor_user_id`, `occurred_at`) |
| notifications | (`user_id`, `read_at`, `created_at` DESC) |

## 5. استراتيجية عزل المستأجرين
1. **طبقة التطبيق**: تبعية `get_business_context()` تتحقق أن المستخدم عضو في `business_id` المطلوب؛ كل مستودع (Repository) يتطلب `business_id` معاملاً إلزامياً.
2. **طبقة قاعدة البيانات (RLS)**:
   ```sql
   ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
   ALTER TABLE transactions FORCE ROW LEVEL SECURITY;
   CREATE POLICY tenant_isolation ON transactions
     USING (business_id = current_setting('app.business_id', true)::uuid)
     WITH CHECK (business_id = current_setting('app.business_id', true)::uuid);
   ```
   - كل طلب يفتح معاملة ويضبط `SET LOCAL app.business_id = ...`.
   - التطبيق يتصل بدور `dafter_app` **غير المالك للجداول** وبدون `BYPASSRLS`.
   - لا يوجد دور قراءة إداري يتجاوز RLS: بوابة المدير ولوحة الاقتصاد تقرآن **أعداداً ومجاميع فقط** عبر دوال
     `SECURITY DEFINER` محددة (ترحيل `0006`)، ولا تعيدان صفوفاً مالية لمشروع.
   - دور `dafter_migrator` للترحيلات فقط.
3. **المفاتيح الأجنبية المركّبة** حيث يلزم (مثلاً `transaction_items(business_id, transaction_id)` → `transactions(business_id, id)`) لمنع ربط سجل من مشروع بآخر.
4. **اختبارات آلية**: لكل نقطة API تُرجع بيانات مستأجر، اختبار يحاول الوصول بمستخدم من مشروع آخر ويتوقع 404.
5. **جهات التمويل** لا تحصل على `app.business_id`؛ تقرأ عبر خدمة الجواز التي تتحقق من `share_grant` صالح، وتُرجع اللقطة المجمّدة فقط.

## 6. الترحيلات والنسخ الاحتياطي
- Alembic: ترحيل لكل تغيير، مع `downgrade` مختبر؛ قيود الأسماء موحّدة (`naming_convention`).
- الترحيلات: `0001_foundation` → `0002_finance` → `0003_ai_assistant` → `0004_intelligence` → `0005_job_partial_status`
  → `0006_passport_portals` → `0007_account_rights` (عمود `users.deletion_requested_at` + فهرس جزئي للحسابات بانتظار الحذف)
  → `0008_business_logos` (جدول `business_logos`: مفتاحه `business_id` مع `ON DELETE CASCADE`، المحتوى `bytea` بصيغة WebP فقط
  ≤ 512 KB و≤ 512×512 بقيود CHECK، `sha256` للتخزين المؤقت؛ RLS مُفعّل ومفروض بسياسة `business_logos_tenant`
  وصلاحيات SELECT/INSERT/UPDATE/DELETE لـ `dafter_app`). يُحذف الشعار تلقائياً مع مشروعه (وبالتالي مع حذف الحساب).
- الأوامر: `cd backend && alembic upgrade head` (بدور `dafter_migrator`)؛ مجموعة الاختبارات تنفّذ `downgrade base` ثم
  `upgrade head` على `dafter_test` في كل تشغيل، فالتراجع مختبَر فعلاً.
- **تمرين نسخ/استعادة نُفّذ فعلاً في المرحلة 7** (على بيانات العرض التركيبية): `pg_dump -Fc` (0.55 ث، 4.8 MB) ثم `pg_restore`
  في قاعدة جديدة (0.67 ث). تطابقت أعداد الصفوف (10,624 معاملة، 38,539 سطر قيد، فرق الدفتر = 0) وعدد سياسات RLS (47)
  والجداول المحمية (29) والصلاحيات (89) والـ Triggers (5). الإجراء موثّق في `SECURITY.md §12`.
- **لم يُنفَّذ**: جدولة نسخ يومي آلي وتخزين خارجي مشفّر — مسؤولية بيئة النشر.
- حذف الحساب (المرحلة 7): الحذف النهائي يتم فقط بجلسة `dafter_migrator` مع `app.allow_purge=on` بعد مهلة 7 أيام؛
  Trigger عدم التعديل على `journal_lines` يبقى فعالاً لكل الجلسات الأخرى.
