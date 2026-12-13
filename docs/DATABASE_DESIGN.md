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

```mermaid
erDiagram
    USERS ||--o{ BUSINESS_MEMBERS : "عضو"
    BUSINESSES ||--o{ BUSINESS_MEMBERS : ""
    BUSINESSES ||--|| BUSINESS_PROFILES : ""
    USERS ||--o{ REFRESH_TOKENS : ""
    USERS ||--o{ CONSENT_RECORDS : ""

    BUSINESSES ||--o{ ACCOUNTS : "دليل حسابات"
    BUSINESSES ||--o{ PRODUCTS : ""
    PRODUCTS ||--o{ PRODUCT_ALIASES : ""
    BUSINESSES ||--o{ PARTIES : "عملاء/موردون"
    BUSINESSES ||--o{ EXPENSE_CATEGORIES : ""

    BUSINESSES ||--o{ TRANSACTIONS : ""
    TRANSACTIONS ||--o{ TRANSACTION_ITEMS : ""
    PRODUCTS ||--o{ TRANSACTION_ITEMS : ""
    PARTIES ||--o{ TRANSACTIONS : ""
    EXPENSE_CATEGORIES ||--o{ TRANSACTIONS : ""
    TRANSACTIONS ||--o| JOURNAL_ENTRIES : "يولّد"
    JOURNAL_ENTRIES ||--|{ JOURNAL_LINES : ""
    ACCOUNTS ||--o{ JOURNAL_LINES : ""
    TRANSACTIONS ||--o| OPEN_ITEMS : "ذمة مدينة/دائنة"
    OPEN_ITEMS ||--o{ PAYMENT_ALLOCATIONS : ""
    PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : ""
    TRANSACTIONS ||--o| PAYMENTS : "تحصيل/سداد"
    TRANSACTIONS ||--o| TRANSACTIONS : "reverses"

    BUSINESSES ||--o{ AI_CONVERSATIONS : ""
    AI_CONVERSATIONS ||--o{ AI_MESSAGES : ""
    AI_MESSAGES ||--o{ AI_TOOL_EXECUTIONS : ""
    AI_TOOL_EXECUTIONS ||--o| PENDING_ACTIONS : "مقترح"
    PENDING_ACTIONS ||--o| TRANSACTIONS : "عند التأكيد"

    BUSINESSES ||--o{ RECOMMENDATIONS : ""
    BUSINESSES ||--o{ FORECASTS : ""
    BUSINESSES ||--o{ FINANCIAL_PASSPORTS : ""
    FINANCIAL_PASSPORTS ||--o{ SHARE_GRANTS : ""
    ORGANIZATIONS ||--o{ SHARE_GRANTS : "مستلم"
    ORGANIZATIONS ||--o{ USERS : "موظفو الجهة"
    SHARE_GRANTS ||--o{ INFO_REQUESTS : ""
    SHARE_GRANTS ||--o{ CONSENT_RECORDS : ""

    BUSINESSES ||--o{ SUBSCRIPTIONS : ""
    PLANS ||--o{ SUBSCRIPTIONS : ""
    USERS ||--o{ NOTIFICATIONS : ""
    USERS ||--o{ AUDIT_LOGS : "actor"
```

## 3. الجداول

### 3.1 الهوية والمشاريع
**users**: `id`, `email CITEXT UNIQUE NULL`, `phone VARCHAR(20) UNIQUE NULL` (صيغة E.164)، `password_hash`, `full_name`, `role` ENUM(`owner`,`financier`,`econ_analyst`,`admin`) — الدور على مستوى المنصة، `organization_id FK NULL`, `locale` (`ar`/`en`), `status` (`active`,`suspended`,`pending_deletion`), `failed_login_count`, `locked_until`, `last_login_at`, `deletion_requested_at`.
- CHECK: `email IS NOT NULL OR phone IS NOT NULL`.

**organizations**: جهات التمويل والتنمية — `id`, `name_ar`, `name_en`, `type` (`financier`,`economic_dev`), `is_demo`.

**refresh_tokens**: `id`, `user_id`, `token_hash` (SHA-256)، `family_id` (لكشف إعادة الاستخدام)، `expires_at`, `revoked_at`, `user_agent`, `ip_hash`.

**businesses**: `id`, `name`, `sector` ENUM (أغذية منزلية، تجزئة، حرف يدوية، خدمات، تجميل، زراعة/ثروة سمكية، أزياء، أخرى)، `wilayat` ENUM (الولايات الست + `other`)، `governorate`, `currency CHAR(3) DEFAULT 'OMR'`, `vat_enabled`, `fiscal_year_start`, `is_demo`, `status`.

**business_profiles**: `business_id PK/FK`, `description`, `founded_on`, `employees_count`, `sales_channels TEXT[]` (منزل، إنستغرام، واتساب، معارض، محل)، `logo_path`, `aggregate_consent BOOLEAN` (الموافقة على الإدراج في المؤشرات المجمعة).

**business_members**: `business_id`, `user_id`, `member_role` (`owner`,`member`) — PK مركّب.

### 3.2 النظام المالي
**accounts** (دليل حسابات مبسّط يُنشأ تلقائياً لكل مشروع): `id`, `business_id`, `code`, `name_ar`, `name_en`, `type` (`asset`,`liability`,`equity`,`revenue`,`expense`, `contra_revenue`)، `subtype` (`cash`,`bank`,`receivable`,`payable`,`sales`,`sales_returns`,`discounts`,`cogs`,`opex`,`other_income`,`owner_capital`,`owner_drawings`)، `is_system`.
- UNIQUE(`business_id`, `code`).

**products**: `id`, `business_id`, `name_ar`, `name_en`, `unit` (حبة، علبة، كيلو، طلب، ساعة…)، `price_baisa ≥ 0`, `unit_cost_baisa ≥ 0`, `stock_qty NUMERIC(12,3) NULL`, `is_active`, `deleted_at`.
- UNIQUE(`business_id`, lower(`name_ar`)) WHERE `deleted_at IS NULL`.

**product_cost_components**: `product_id`, `business_id`, `label`, `amount_baisa`, `kind` (`material`,`packaging`,`labor`,`overhead`).

**product_aliases**: `business_id`, `product_id`, `alias_normalized` — UNIQUE(`business_id`,`alias_normalized`). يُستخدم في فهم اللهجة.

**parties** (عملاء وموردون في جدول واحد): `id`, `business_id`, `kind` (`customer`,`supplier`,`both`)، `name`, `name_normalized`, `phone`, `notes`, `deleted_at`.

**expense_categories**: `id`, `business_id`, `name_ar`, `name_en`, `account_id`, `is_system`.

**transactions** (المستند التجاري الذي يراه المستخدم):
| العمود | ملاحظات |
|---|---|
| `id`, `business_id` | |
| `type` | ENUM: `sale`,`purchase`,`expense`,`other_income`,`sale_return`,`purchase_return`,`customer_payment`,`supplier_payment`,`transfer`,`owner_contribution`,`owner_withdrawal` |
| `status` | `confirmed`,`voided` (المقترحات غير المؤكدة لا تدخل هذا الجدول) |
| `txn_date DATE` | |
| `party_id FK NULL` | |
| `expense_category_id FK NULL` | |
| `subtotal_baisa`, `discount_baisa`, `vat_baisa`, `total_baisa` | CHECK `total = subtotal - discount + vat`، الكل ≥ 0 |
| `paid_now_baisa` | المدفوع/المستلم فوراً — CHECK `0 ≤ paid_now ≤ total` |
| `payment_method` | `cash`,`bank`,`card`,`mixed`,`none` |
| `description`, `source` | `manual`,`agent_text`,`agent_voice`,`import`,`demo` |
| `reverses_id FK NULL` | للإلغاء بقيد عكسي |
| `idempotency_key` | UNIQUE(`business_id`,`idempotency_key`) |
| `created_by`, `confirmed_via_action_id` | ربط بالمقترح الذي أكّده المستخدم |

**transaction_items**: `id`, `transaction_id`, `business_id`, `product_id NULL`, `description`, `quantity NUMERIC(12,3) > 0`, `unit_price_baisa ≥ 0`, `discount_baisa ≥ 0`, `line_total_baisa`, `unit_cost_baisa` (لقطة التكلفة وقت البيع لحساب الهامش).
- CHECK `line_total_baisa = round(quantity * unit_price_baisa) - discount_baisa` (يُتحقق في التطبيق بـ`Decimal` مع ROUND_HALF_UP ويُخزن النتيجة؛ قيد قاعدة البيانات يمنع السالب).

**journal_entries**: `id`, `business_id`, `transaction_id`, `entry_date`, `memo`.
**journal_lines**: `id`, `entry_id`, `business_id`, `account_id`, `debit_baisa ≥ 0`, `credit_baisa ≥ 0`, CHECK (`debit = 0` XOR `credit = 0`)، `party_id NULL`.
- **قيد التوازن**: Constraint Trigger مؤجل (`DEFERRABLE INITIALLY DEFERRED`) يتحقق أن `SUM(debit) = SUM(credit)` لكل `entry_id` عند الالتزام.
- Trigger يمنع `UPDATE`/`DELETE` على `journal_lines`.

**open_items** (الذمم المدينة والدائنة): `id`, `business_id`, `transaction_id UNIQUE`, `party_id`, `direction` (`receivable`,`payable`)، `original_baisa`, `outstanding_baisa` CHECK `0 ≤ outstanding ≤ original`، `due_date`, `status` (`open`,`partial`,`settled`,`written_off`).

**payments**: `id`, `business_id`, `transaction_id` (معاملة `customer_payment`/`supplier_payment`)، `party_id`, `amount_baisa > 0`, `method`.
**payment_allocations**: `payment_id`, `open_item_id`, `business_id`, `amount_baisa > 0` — مجموع التخصيصات ≤ مبلغ الدفعة (يُفرض في الخدمة + اختبار).

> **ملاحظة**: "Expenses" و"Receivables" و"Payables" المطلوبة في المهمة مُمثّلة كأنواع في `transactions` + `open_items` بدلاً من جداول منفصلة متكررة — مصدر حقيقة واحد يمنع التناقض.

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

### 3.7 المؤشرات المجمّعة
**Materialized View `mv_econ_monthly`**: (`month`, `wilayat`, `sector`, `business_count`, `sales_baisa_sum`, `expense_baisa_sum`, `median_sales_baisa`) — فقط للمشاريع ذات `aggregate_consent = true`؛ يُحدّث ليلياً. الواجهة البرمجية تحجب أي صف `business_count < 5`، والقيم تُقرّب (لأقرب 10 ر.ع) للحد من الاستنتاج العكسي. البيانات التجريبية والحقيقية لا تُخلطان.

## 4. الفهارس الرئيسية
| الجدول | الفهرس |
|---|---|
| transactions | (`business_id`, `txn_date` DESC), (`business_id`, `type`, `txn_date`), (`business_id`, `party_id`) |
| transaction_items | (`business_id`, `product_id`) |
| journal_lines | (`business_id`, `account_id`), (`entry_id`) |
| open_items | (`business_id`, `direction`, `status`, `due_date`) |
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
   - دور منفصل `dafter_admin_ro` للتجميعات والمدير يقرأ عبر Views محددة فقط.
   - دور `dafter_migrator` للترحيلات فقط.
3. **المفاتيح الأجنبية المركّبة** حيث يلزم (مثلاً `transaction_items(business_id, transaction_id)` → `transactions(business_id, id)`) لمنع ربط سجل من مشروع بآخر.
4. **اختبارات آلية**: لكل نقطة API تُرجع بيانات مستأجر، اختبار يحاول الوصول بمستخدم من مشروع آخر ويتوقع 404.
5. **جهات التمويل** لا تحصل على `app.business_id`؛ تقرأ عبر خدمة الجواز التي تتحقق من `share_grant` صالح، وتُرجع اللقطة المجمّدة فقط.

## 6. الترحيلات والنسخ الاحتياطي
- Alembic: ترحيل لكل تغيير، مع `downgrade` مختبر؛ قيود الأسماء موحّدة (`naming_convention`).
- `pg_dump -Fc` يومي مع احتفاظ 7 يومي/4 أسبوعي؛ سكربت استعادة مختبر في المرحلة 7.
