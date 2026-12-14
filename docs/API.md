# دَفْتَر AI — توثيق واجهة البرمجة (API)

- المرجع التفاعلي الكامل (مولَّد من الكود، بكل المخططات): **`/api/docs`** (Swagger UI) و`/api/openapi.json`.
- هذه الصفحة ملخص منظَّم لما هو منفَّذ فعلاً حتى المرحلة 2. القائمة مولَّدة من `app.openapi()` وليست مكتوبة من الذاكرة.

## الاتفاقيات
| الموضوع | القاعدة |
|---|---|
| المصادقة | كوكيز HttpOnly (`dafter_access` قصير العمر + `dafter_refresh` مُدوَّر). لا رموز في `localStorage`. |
| CSRF | كل طلب يغيّر الحالة يرسل `X-CSRF-Token` مساوياً لكوكي `dafter_csrf` (يُجلب من `GET /api/v1/auth/csrf`) ويُفحص `Origin`. |
| المبالغ في الطلب | **نصوص** بالريال العُماني حتى 3 خانات (`"12.500"`، وتُقبل الأرقام العربية `"١٢٫٥"`). الأرقام العشرية من نوع JSON float **تُرفض** (422). |
| المبالغ في الاستجابة | أعداد صحيحة بالبيسة بحقول تنتهي بـ`_baisa` (`12500` = 12.500 ر.ع). النسب نصوص بخانة عشرية واحدة (`"55.1"`) أو `null` إذا لم تُعرَّف. |
| الكميات | نصوص حتى 3 خانات عشرية (`"1.5"`). |
| التواريخ | `YYYY-MM-DD` بتوقيت مسقط (UTC+4)؛ الأسبوع يبدأ الأحد. |
| عزل المستأجرين | كل مسار تحت `/businesses/{business_id}` يتحقق من العضوية ثم يضبط سياق RLS. مشروع لا تملكه = **404** (لا نكشف وجوده). |
| الأخطاء | `{"error": {"code", "message_ar", "message_en", "details"}}` — الواجهة تعرض الرسالة بلغة المستخدم. |
| منع التكرار | `idempotency_key` (8–80 حرفاً) في إنشاء المعاملة: نفس المفتاح ونفس المحتوى ⇒ **200** `replayed: true` بدون إنشاء جديد؛ نفس المفتاح بمحتوى مختلف ⇒ **409** `idempotency_conflict`. معاملة مطابقة (النوع، التاريخ، المبلغ، الطرف) خلال دقيقتين ⇒ **409** `possible_duplicate` إلا إذا أرسلت `allow_duplicate: true` بعد تأكيد المستخدم. |

## الصحة
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/health` | حيّ |
| GET | `/health/ready` | القاعدة متاحة + نسخة الترحيل (`0002`) |

## المصادقة والحساب (المرحلة 1)
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/api/v1/auth/csrf` | يضبط كوكي CSRF |
| POST | `/api/v1/auth/register` | تسجيل (موافقة الشروط والخصوصية إلزامية) |
| POST | `/api/v1/auth/login` | دخول (حد معدل + قفل بعد 5 محاولات) |
| POST | `/api/v1/auth/refresh` | تدوير رمز التحديث |
| POST | `/api/v1/auth/logout` | خروج وإلغاء الرمز |
| GET | `/api/v1/auth/me` | المستخدم الحالي |
| PATCH | `/api/v1/auth/me/locale` | تغيير اللغة |
| GET | `/api/v1/auth/me/activity` | آخر نشاط الحساب |
| GET | `/api/v1/portals/{owner,financier,economy,admin}/access` | تحقق الخادم من دور البوابة |

## المشاريع (المرحلة 1)
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/api/v1/businesses` | مشاريعي |
| POST | `/api/v1/businesses` | الإعداد (ينشئ المشروع؛ دليل الحسابات والتصنيفات تُنشأ عند أول استخدام مالي) |
| GET | `/api/v1/businesses/{id}` | مشروع واحد |

## النظام المالي (المرحلة 2) — البادئة `/api/v1/businesses/{business_id}`

### التصنيفات
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/categories?kind=expense\|income` | تصنيفات النظام + تصنيفات المستخدم |
| POST | `/categories` | `{kind, name_ar, name_en?}` — تصنيف جديد |

### المنتجات والخدمات
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/products?include_archived=` | القائمة مع هامش الوحدة |
| POST | `/products` | `{name, kind: product\|service, category?, unit, description, price, unit_cost, track_inventory, stock_qty?, aliases[]}` |
| GET | `/products/categories` | تصنيفات المنتجات المستخدمة |
| GET | `/products/{id}?period=&date_from=&date_to=` | التفاصيل + الربحية في الفترة + الربحية الكلية + سجل المبيعات |
| PUT | `/products/{id}` | تعديل (لا يغيّر معاملات سابقة: تكلفة البيع محفوظة كلقطة في البند) |
| POST | `/products/{id}/archive`, `/restore` | أرشفة/استعادة |
| DELETE | `/products/{id}` | حذف نهائي **فقط** إذا لم يُستخدم في أي معاملة، وإلا 409 `product_in_use` (أرشِفه بدلاً من ذلك) |

### العملاء والموردون والذمم
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/parties?kind=customer\|supplier` | مع الرصيد المستحق لك (`receivable_baisa`) وعليك (`payable_baisa`) |
| POST | `/parties` | `{name, kind, phone?, notes?}` |
| GET / PUT | `/parties/{id}` | قراءة/تعديل |
| POST | `/parties/{id}/archive` | يُرفض إذا بقي رصيد مفتوح (409 `party_has_balance`) |
| GET | `/open-items?direction=receivable\|payable&party_id=` | الديون المفتوحة مع عمرها بالأيام |

### المعاملات
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/transactions` | بحث وتصفية: `q` (وصف/طرف/منتج/رقم)، `type` (قائمة مفصولة بفاصلة)، `status`، `date_from`، `date_to`، `category_id`، `party_id`، `product_id`، `payment_method`، `open_only`، `limit` (≤200)، `offset`. يُرجع أيضاً مجموع المؤكدة. |
| POST | `/transactions` | إنشاء معاملة **مؤكدة** (201، أو 200 عند الإعادة) — انظر الحقول أدناه |
| GET | `/transactions/{id}` | التفاصيل + البنود + التخصيصات + القيود (الأصلي والعكسي) + سجل التدقيق |
| PATCH | `/transactions/{id}` | `{description?, category_id?}` فقط — المبالغ لا تُعدَّل أبداً (محمي بـTrigger في القاعدة) |
| POST | `/transactions/{id}/void` | `{reason}` — إلغاء بقيد عكسي؛ يُرفض إن وُجدت دفعات/مرتجعات مطبَّقة (`has_payments`/`has_returns`) |
| POST | `/transactions/{id}/correct` | `{reason, replacement: TxnIn}` — إلغاء + تسجيل النسخة المصححة مربوطة بـ`supersedes_id`، بشكل ذري |
| GET | `/transactions/export?format=csv\|xlsx&lang=ar\|en` + مرشحات القائمة | CSV (UTF-8 BOM، حماية من حقن الصيغ) أو Excel (ورقة RTL، وسم البيانات التجريبية) |
| GET | `/transactions/import/template` | قالب CSV |
| POST | `/transactions/import/preview` | `multipart/form-data` (`file`، ≤1MB، ≤2000 صف) — **لا يحفظ شيئاً**؛ يُرجع كل صف مع أخطائه |
| POST | `/transactions/import/commit` | `{confirm: true, transactions: [...]}` — كل شيء أو لا شيء؛ الصفوف المستوردة سابقاً تُتجاهل بمفتاح منع التكرار المشتق من محتوى الصف |

**حقول إنشاء المعاملة (`TxnIn`)**
| الحقل | ملاحظات |
|---|---|
| `type` | `sale`, `purchase`, `expense`, `other_income`, `sale_return`, `purchase_return`, `customer_payment`, `supplier_payment`, `transfer`, `owner_contribution`, `owner_withdrawal` |
| `txn_date` | لا يتجاوز الغد بتوقيت مسقط |
| `items[]` | للبيع/الشراء/المرتجعات: `{product_id?, description?, quantity, unit_price?}` (السعر الافتراضي من المنتج؛ إجمالي البند = round_half_up(الكمية × السعر)) |
| `amount` | لباقي الأنواع |
| `discount` | للبيع فقط |
| `payment_method` | `cash` / `bank_transfer` / `credit` (آجل = مدفوع 0) |
| `paid` | المدفوع الآن (افتراضياً كامل المبلغ)؛ الباقي يصبح ذمة ويتطلب طرفاً |
| `party_id` أو `party_name` | الاسم الجديد يُنشئ الطرف تلقائياً |
| `category_id` | للمصروف/الإيراد الآخر |
| `transfer_to` | للتحويل |
| `related_id`, `restock` | للمرتجع: المعاملة الأصلية، وإعادة الكمية للمخزون |
| `allocations[]` | للدفعات: `{open_item_id, amount}`؛ بدونها يُخصَّص للأقدم أولاً (FIFO) |
| `due_date`, `description` | اختياريان |
| `idempotency_key`, `allow_duplicate` | انظر "منع التكرار" |

### التقارير ولوحة المؤشرات
| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/dashboard?period=today\|week\|month\|quarter\|year\|all\|custom&date_from=&date_to=` | الأرباح والخسائر للفترة والفترة السابقة المماثلة، المركز (نقد، بنك، ذمم، مخزون)، التدفق النقدي، النمو، آخر 12 شهراً، اتجاه الرصيد، الأكثر مبيعاً/ربحاً، أكبر فئات المصروفات، أعمار الديون، أكبر المدينين/الدائنين، جودة البيانات |
| GET | `/reports/pdf?period=…&lang=ar\|en` | تقرير PDF من السجلات الفعلية (خط IBM Plex Sans Arabic مضمَّن) |
| GET | `/ledger/check` | فحص سلامة: مجموع المدين = الدائن، لا قيود غير متوازنة، ذمم العملاء في الدفتر = مجموع الديون المفتوحة |

**تعريفات المؤشرات** (كلها حساب حتمي بالبيسة في `app/finance/calc.py` و`reports.py` — لا ذكاء اصطناعي):
- إجمالي المبيعات = مبيعات قبل الخصم. صافي المبيعات = الإجمالي − الخصومات − المرتجعات.
- إجمالي الإيرادات = صافي المبيعات + الإيرادات الأخرى (**يشمل البيع الآجل غير المحصَّل**).
- تكلفة البضاعة المباعة = من لقطة تكلفة الوحدة في بنود البيع (ناقص المرتجعات المعادة للمخزون). مجمل الربح = صافي المبيعات − تكلفة البضاعة.
- المصروفات = المصروفات التشغيلية. صافي الربح = مجمل الربح + الإيرادات الأخرى − المصروفات. الهامش = صافي الربح ÷ الإيرادات.
- الرصيد النقدي = الصندوق + البنك. النقد المستلم/المدفوع = حركة النقد والبنك فعلياً (بدون التحويلات الداخلية والمعاملات الملغاة) — **منفصل عن الإيراد وعن الذمم**.
- النمو = (الحالي − السابق) ÷ السابق؛ `null` إذا كانت الفترة السابقة صفراً أو سالبة.

### حاسبة التسعير
| الطريقة | المسار | الوصف |
|---|---|---|
| POST | `/api/v1/pricing/calculate` | `{raw_materials, packaging, labor, delivery, operating, overhead, quantity, margin_pct, price?, rounding_step?}` ⇒ إجمالي التكلفة، تكلفة الوحدة، سعر التعادل، السعر المقترح (سقف بالبيسة)، الربح للوحدة وللدفعة، الهامش، نسبة الإضافة، كمية التعادل، سيناريوهات 10–50%، ونتيجة `price` التجريبي إن أُرسل. لأصحاب المشاريع فقط. |

> المتغيرة = المواد + التغليف + التوصيل؛ الثابتة = العمالة + التشغيل + الأخرى. كمية التعادل = ⌈الثابتة ÷ (السعر − المتغيرة للوحدة)⌉.
> مثال: 20 علبة، مواد 12 + تغليف 4 + عمالة 6 + أخرى 2 = **24.000** ⇒ تكلفة العلبة **1.200**؛ بهامش 30% ⇒ **1.715** (ربح 0.515 للعلبة، 10.300 للدفعة).

## المساعد الذكي (المرحلة 3) — البادئة `/api/v1/businesses/{business_id}/ai`
كل المسارات تمر عبر `business_ctx` (عضوية + تبديل المستأجر لـ RLS). المحادثات والمقترحات خاصة بالمستخدم الذي أنشأها (سياسة RLS على `user_id` أيضاً).

| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/api/v1/ai/status` (`?check=true` لفحص صحة المزوّدين) | الوضع الحالي `llm`/`rules`، المزوّد والنموذج النشط، المزوّدون المهيؤون، حالة STT/TTS، قائمة الأدوات. لا يعيد أي مفتاح. |
| GET | `/ai/conversations` | آخر 50 محادثة للمستخدم |
| POST | `/ai/conversations` | محادثة فارغة |
| GET | `/ai/conversations/{id}` | الرسائل مع البطاقات؛ بطاقات المقترحات تعكس حالتها الحالية (`pending/confirmed/cancelled/expired`) و`transaction_id` |
| DELETE | `/ai/conversations/{id}` | حذف المحادثة ورسائلها (لا يمس المعاملات المحفوظة) |
| POST | `/ai/chat` | `{message (1–1000), conversation_id?, channel: text\|voice, lang: ar\|en}` ⇒ **NDJSON**: أحداث `{"type":"step","key":understand\|records\|compute\|risks\|recommend,"status"}` ثم `{"type":"result","conversation_id","message","engine":{mode,provider,model,notice}}` أو `{"type":"error",...}`. مع `?stream=false` يعيد `{"steps":[...],"result":{...}}`. حد المعدل `AI_CHAT_RATE_LIMIT` (30/دقيقة). |
| POST | `/ai/extract` | `{text}` ⇒ ناتج محرك القواعد فقط (للفحص؛ لا كتابة ولا نموذج لغوي) |
| POST | `/ai/actions/{id}/confirm` | `{payload_hash?}` — **المسار الوحيد من مقترح إلى الدفتر**: نفس المستخدم والمشروع، غير منتهٍ (15 دقيقة)، الحمولة لم تتغير منذ العرض (hash)، idempotent بمفتاح `ai-action:{id}`. يعيد `{status, transaction_id, seq, total_baisa, replayed}`. المصدر `agent_text` أو `agent_voice`. |
| POST | `/ai/actions/{id}/cancel` | إلغاء المقترح (لا شيء يُحفظ) |
| PATCH | `/ai/actions/{id}` | تعديل `{type, product, quantity, unit_price, total, paid, payment_method, party, category}` — يمر بنفس التحقق والمحاكاة الجافة، ويعيد المعاينة الجديدة و`payload_hash` |
| POST | `/ai/voice/transcribe` | multipart `audio` (webm/ogg/wav/mp3/m4a/aac، ≤ 10MB) ⇒ `{text, provider, model}`. **503 `stt_not_configured`** عندما `STT_PROVIDER=none` (الواجهة تستخدم تعرّف المتصفح أو الكتابة). حد `AI_VOICE_RATE_LIMIT`. |
| POST | `/ai/voice/speak` | `{text}` ⇒ `audio/mpeg` عند `TTS_PROVIDER=openai` مع مفتاح؛ وإلا **503 `tts_not_configured`** (الواجهة تستخدم صوت المتصفح). |

**المعاينة (`txn_preview.preview`)** تُحسب بتشغيل `create_transaction` الحقيقي داخل savepoint يُلغى دائماً: `type, txn_date, subtotal_baisa, discount_baisa, total_baisa, paid_baisa, outstanding_baisa, payment_method, quantity, unit_price_baisa, party_name, party_new, product_name, product_matched, category_name_ar/en, assumptions[], notes[]` (`possible_duplicate`, `purchase_to_inventory`).

**أنواع البطاقات**: `txn_preview`, `clarify` (`ask`: amount\|unit_price\|paid\|party\|price_scope), `saved`, `summary`, `profit`, `list` (sales\|receivables\|payables), `expenses`, `products`, `report` (+ `pdf_url`), `trends`, `forecast`, `risks`, `opportunities`, `financing`, `pricing`, `product_cost`, `notice` (llm_unavailable\|llm_rejected), `suggestions`.

**رموز أخطاء المساعد**: 404 `conversation_not_found`, `action_not_found` · 409 `action_already_confirmed` (مع `transaction_id`), `action_cancelled`, `action_expired`, `action_changed` · 410 `action_expired` · 422 `invalid_amount`, `invalid_values`, `invalid_quantity`, `unsupported_audio`, `empty_audio`, `audio_too_large`, `empty_transcript` · 502 `stt_failed`, `stt_unreachable`, `tts_failed` · 503 `stt_not_configured`, `tts_not_configured` · 429 `rate_limited`.

## الذكاء المالي (المرحلة 4) — البادئة `/api/v1/businesses/{business_id}/intel`
كل المسارات عبر `business_ctx` (عضوية + RLS). كل الأرقام بالبيسة (أعداد صحيحة)، والنسب نصوص بخانة عشرية واحدة.

| الطريقة | المسار | الوصف |
|---|---|---|
| GET | `/forecast?horizon=3\|6\|12` | توقع الإيرادات والمصاريف والداخل والخارج النقدي وصافي الربح ومسار الرصيد، مع `sufficiency` (`insufficient` <3 أشهر، `limited` 3–5، `adequate` 6–23، `seasonal` ≥24)، و`max_horizon` = min(12, n÷2)، و`evaluation` للاختبار الرجعي (`mae_baisa`, `rmse_baisa`, `wape_pct`, `naive_mae_baisa`, `skill_vs_naive_pct`, `selection_bias_note`)، و`candidates`، و`interval_basis`، و`points[{month,value,low,high}]` (نطاق 80٪). يضم أيضاً `cash{path[{month,balance,pessimistic,optimistic,inflow,outflow}], shortfall: none\|possible\|likely, shortfall_month, funding_need_baisa, funding_need_pessimistic_baisa}`، و`seasonality`، و`products` (الطلب بالكميات؛ تقييمها بالوحدات لا بالمال: `mae_qty`, `rmse_qty`, `naive_mae_qty` كنصوص عشرية، مع `backtest_points` و`wape_pct` و`skill_vs_naive_pct`)، و`ml_evaluation{eligible,used:false}`، و`limitations[]`، و`history[]`، و`current_month` (جزئي). أي مدى خارج القائمة ⇒ 422 `invalid_horizon`. حد 30/دقيقة ⇒ 429. |
| GET | `/health` | `status: ok\|insufficient`، و`reasons[]` (`need_3_complete_months`, `need_10_transactions`, `need_4_components`, `missing_*`)، و`score` (null عند النقص)، و`band` (`strong` ≥75، `fair` ≥50، `attention`)، و`components[{code,weight,available,score,inputs,reason}]`، و`strengths`، و`risks`، و`improvements`، و`history[]` (آخر 6 نهايات أشهر)، و`disclaimer: internal_indicator_not_credit_score`. حد 30/دقيقة ⇒ 429. |
| GET | `/recommendations?status=active\|done\|dismissed\|resolved\|all&kind=&limit=` | مرتبة بالخطورة. كل عنصر: `code`, `kind` (risk/opportunity/anomaly/summary/report/info)، `severity` (info/warning/serious/critical)، `text{ar,en}{title,detected,why,action}`, `evidence`, `impact{amount_baisa,basis}\|null`, `confidence` + `confidence_reason`, `action{code,link}`, `status`, `feedback`. يضاف `counts` و`last_run_at`. |
| POST | `/recommendations/{id}/status` | `{status: seen\|done\|dismissed\|new}`. يعلّم إشعارات المستخدم المرتبطة كمقروءة. 409 `recommendation_resolved` إن انتهت. مُدقَّق. **لا ينفّذ أي إجراء على المشروع.** |
| POST | `/recommendations/{id}/feedback` | `{useful, reason?: wrong_data\|not_relevant\|already_known\|unclear\|other, note? ≤300}` |
| POST | `/monitor/run` | تشغيل الكواشف الآن (نفس كود المهمة اليومية). يعيد `{created, updated, resolved, notified}`. حد 6/دقيقة، مُدقَّق. |
| GET | `/feedback/summary` | عدد التقييمات لكل رمز |
| GET/PUT | `/settings` | `{low_cash_baisa ≥0, expense_increase_pct 5–500, receivable_days 7–365, weekly_summary, monthly_report, notify_min_severity}` |
| GET | `/notifications?limit=` | `{unread, items[{id,type,severity,title{ar,en},link,recommendation_id,read,created_at}]}`. إشعارات المستخدم الحالي فقط (RLS). |
| POST | `/notifications/{id}/read` · `/notifications/read-all` | تعليم كمقروء |

**الروابط** في التوصيات والإشعارات محصورة بالنمط `^/app(/[a-z]+)*(/uuid)?(?query)?$` على الخادم، وتُفحص مرة أخرى في الواجهة.

**المهام المجدولة** (`app/intel/jobs.py`):
- المهام: `daily_monitor`؛ و`weekly_summary` (الأحد، للأسبوع السابق الأحد–السبت)؛ و`monthly_health` (يوم 1، للشهر السابق).
- كل مهمة تعمل مرة واحدة لكل `run_key` (قيد فريد في `job_runs`)، وكل مشروع في جلسة مستقلة. خطأ مشروع واحد لا يوقف البقية. حالة التشغيل: `ok` (بلا أخطاء)، و`partial` (نجح بعض المشاريع وفشل بعضها)، و`error` (فشلت كلها)، و`skipped`. التشغيل `partial` أو `error` يُعاد في الدورة التالية؛ المشاريع التي نجحت لا تتكرر توصياتها لأن الكواشف تحدّث التوصية القائمة.
- سطر الأوامر: `python -m app.intel.jobs daily|weekly|monthly|due [--date] [--force]`.
- داخل الخادم عند `SCHEDULER_ENABLED=true`.

**أدوات المساعد الجديدة** (كلها `side_effect: none`): `business_status`, `explain_profit_change`, `expense_reduction`, `price_review`, `liquidity_check`. و`forecast_cash_flow` صار يعيد بطاقة التوقع الجديدة. أنواع البطاقات الجديدة: `status`, `profit_drivers`, `expense_reduction`, `price_review`, `liquidity`.

## رموز الأخطاء المالية
| الحالة | الرموز |
|---|---|
| 404 | `business_not_found`, `transaction_not_found`, `product_not_found`, `party_not_found`, `category_not_found`, `open_item_not_found` |
| 409 | `idempotency_conflict`, `possible_duplicate`, `already_voided`, `has_payments`, `has_returns`, `insufficient_stock`, `product_exists`, `product_in_use`, `alias_exists`, `category_exists`, `party_has_balance`, `kind_locked` |
| 413 | `file_too_large` |
| 422 | تحقق المدخلات: `paid_exceeds_total`, `credit_paid_mismatch`, `party_required_for_credit`, `payment_exceeds_balance`, `allocation_mismatch`, `allocation_exceeds_item`, `return_exceeds_original`, `return_needs_original`, `return_credit_exceeds_balance`, `discount_too_large`, `discount_not_allowed`, `future_date`, `date_too_old`, `transfer_invalid`, `category_not_allowed`, `product_archived`, `missing_columns`, `too_many_rows`, `bad_encoding`, `invalid_range`, `range_too_long`، وغيرها — كلها برسالة عربية وإنجليزية |
