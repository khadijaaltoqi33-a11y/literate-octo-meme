# دَفْتَر AI — معمارية النظام (ARCHITECTURE)

## 1. نظرة عامة
نظام من طبقتين رئيسيتين: **واجهة Next.js** (PWA، RTL) و**خادم FastAPI** يحتوي المنطق المالي والوكيل الذكي، مع **PostgreSQL** كمصدر وحيد للحقيقة. النموذج اللغوي مكوّن خارجي قابل للاستبدال ولا يملك أي صلاحية مباشرة على البيانات.

```mermaid
flowchart TB
    subgraph Client["المتصفح / PWA"]
        UI["Next.js App Router<br/>TypeScript + Tailwind + shadcn/ui"]
        MIC["MediaRecorder / Web Speech API"]
    end

    subgraph Web["خادم الواجهة (Next.js)"]
        SSR["Server Components + Route Handlers<br/>(BFF: تمرير الكوكيز)"]
    end

    subgraph API["FastAPI (Python 3.13)"]
        MW["Middleware: RequestID · Rate limit · CSRF · Security headers · Logging (redacted)"]
        AUTH["Auth & RBAC"]
        TEN["Tenant Context<br/>(business_id + RLS)"]
        FIN["Finance Domain<br/>Ledger · Transactions · AR/AP"]
        ANA["Analytics & Forecasting<br/>(deterministic)"]
        PSP["Passport & Sharing"]
        ECO["Aggregates (k≥5)"]
        ADM["Admin"]
        subgraph AGENT["AI Agent"]
            ORC["Orchestrator"]
            NLU["Arabic/Omani NLU<br/>normalizer + rules"]
            TOOLS["Tool Registry<br/>(allow-listed, typed)"]
            PROV["LLM Provider Adapter"]
        end
        STT["STT Adapter"]
        JOBS["Scheduler<br/>(APScheduler)"]
        FILES["Report Generator<br/>(HTML→PDF / XLSX)"]
    end

    DB[("PostgreSQL 16<br/>RLS · constraints")]
    LLM["Ollama | Gemini | OpenAI<br/>(اختياري)"]
    STTP["Whisper/Gemini STT<br/>(اختياري)"]

    UI --> SSR --> MW
    MIC --> UI
    MW --> AUTH --> TEN
    TEN --> FIN & ANA & PSP & ECO & ADM & ORC
    ORC --> NLU
    ORC --> TOOLS --> FIN & ANA
    ORC --> PROV --> LLM
    STT --> STTP
    FIN & ANA & PSP & ECO & ADM & ORC --> DB
    JOBS --> ANA
    FILES --> DB
```

## 2. معمارية الواجهة الأمامية
- **Next.js (App Router) + TypeScript + Tailwind + shadcn/ui + Framer Motion + Recharts + Lucide**.
- **مجموعات المسارات** حسب البوابة: `(auth)`, `app/` (صاحب المشروع), `financier/`, `economy/`, `admin/`, `share/[token]` (عرض عام محدود).
- **i18n**: `next-intl` مع `ar` افتراضي و`en`؛ `dir` يُضبط على `<html>`؛ خصائص CSS منطقية (`ms-`, `me-`, `ps-`) لضمان انعكاس صحيح.
- **جلب البيانات**: TanStack Query على العميل + عميل API مولّد من مخطط OpenAPI للخادم (أنواع متطابقة).
- **الحالة**: حالة الخادم في Query؛ حالة الواجهة البسيطة في Zustand (السمة، اللغة، الشريط الجانبي).
- **النماذج**: React Hook Form + Zod.
- **الخطوط**: مستضافة ذاتياً عبر `@fontsource` (لا اعتماد على شبكة خارجية وقت التشغيل).
- **PWA**: manifest + service worker لتخزين الهيكل مؤقتاً؛ لا تخزين لبيانات مالية في الكاش دون اتصال في MVP.
- **الأمان**: لا تخزين للرموز في `localStorage`؛ الاعتماد على كوكيز `HttpOnly`.

## 3. معمارية الخادم
بنية **وحدات حسب المجال** (Modular monolith):

```
backend/app/
  core/        config, security, logging, db, errors, money.py
  auth/        router, service, schemas
  tenancy/     dependencies (current_business), RLS session setup
  finance/     ledger.py, transactions, payments, parties, accounts, products
  analytics/   kpis, profitability, cashflow, forecasting, risks, opportunities, readiness
  agent/       orchestrator, nlu/, tools/, providers/, prompts/, guardrails
  voice/       stt providers
  passport/    snapshot, signing, sharing, financier portal
  economy/     aggregates
  admin/       users, settings, ai_usage, audit
  notifications/
  reports/     pdf, xlsx
  jobs/        scheduler, daily insights
  demo/        synthetic data generator, reset
```
- **طبقات**: Router (HTTP) → Service (منطق الأعمال) → Repository (SQLAlchemy) — الخدمات لا تعرف HTTP، والموجّهات لا تحتوي منطقاً.
- **SQLAlchemy 2 (async) + asyncpg + Pydantic v2 + Alembic**.
- **المال**: نوع `Money` داخلي مبني على عدد صحيح بالبيسة؛ التحويل من/إلى نص `"12.500"` عبر `Decimal` مع رفض أكثر من 3 خانات.

## 4. التواصل عبر API
- REST/JSON تحت `/api/v1`، توثيق OpenAPI تلقائي.
- المبالغ في JSON: **سلسلة نصية بثلاث خانات** (`"12.500"`) + حقل `_baisa` اختياري — لتجنب أخطاء الفاصلة العائمة في JavaScript.
- التواريخ ISO-8601 بتوقيت `Asia/Muscat`.
- ترقيم الصفحات بالمؤشر (`cursor`) للقوائم الكبيرة.
- أخطاء موحّدة: `{ "error": { "code", "message_ar", "message_en", "details" } }`.
- **Idempotency-Key** على عمليات إنشاء المعاملات لمنع الحفظ المكرر عند إعادة الإرسال.
- **بث ردود الوكيل** عبر Server-Sent Events (`/agent/chat/stream`).

## 5. معمارية قاعدة البيانات
PostgreSQL 16 — التفاصيل في `DATABASE_DESIGN.md`. أعمدة `business_id` في كل جدول خاص بالمستأجر + **Row-Level Security** كخط دفاع ثانٍ + قيود CHECK للمبالغ والتوازن.

## 6. معمارية المصادقة
- كلمات المرور: **Argon2id** (`argon2-cffi`).
- رمز وصول JWT قصير (15 دقيقة) + رمز تحديث معتم (Opaque) يُخزَّن **مجزّأً** في قاعدة البيانات مع **تدوير** وكشف إعادة الاستخدام.
- كلاهما في كوكيز `HttpOnly; Secure; SameSite=Lax`.
- **CSRF**: نمط Double-Submit (كوكي `csrf_token` + ترويسة `X-CSRF-Token`) لكل طلب يغيّر الحالة.
- RBAC عبر تبعيات FastAPI: `require_role(...)`, `require_business_member(...)`.

## 7. معمارية الوكيل الذكي
راجع `AI_AGENT_DESIGN.md`. باختصار: منسّق (Orchestrator) → فهم النية → أدوات مسجّلة ذات مخططات Pydantic → تنفيذ حتمي → مقترح ينتظر التأكيد → حفظ.

## 8. معمارية الصوت
```mermaid
sequenceDiagram
    participant U as المستخدم
    participant B as المتصفح
    participant A as FastAPI /voice
    participant S as STT Provider
    participant O as Orchestrator
    U->>B: ضغط مطوّل على الميكروفون
    alt Web Speech API متاح (ar-OM)
        B->>B: تحويل فوري داخل المتصفح
    else تسجيل صوتي
        B->>A: رفع webm/ogg (≤ 60 ث، ≤ 2MB)
        A->>A: تحقق النوع والحجم، ffmpeg → wav 16kHz
        A->>S: تحويل (Whisper/Gemini)
        S-->>A: نص
        A->>A: حذف الملف الصوتي فوراً (لا تخزين افتراضياً)
    end
    B->>U: عرض النص قابلاً للتعديل
    U->>B: إرسال
    B->>O: نص المستخدم → مسار المحادثة العادي
```
- **قرار**: النص دائماً يُعرض للمستخدم قبل الاستخراج — يعالج أخطاء التعرف على اللهجة.
- مزوّدو STT: `browser` (افتراضي للعرض، يعمل في Chrome على جهاز المستخدم)، `whisper_local` (faster-whisper — يحتاج تنزيل نموذج؛ موقع huggingface غير مسموح في الشبكة الحالية)، `gemini`، `openai`. أي مزوّد غير مهيّأ يُعطّل بوضوح في الواجهة.

## 9. معمارية التنبؤ
- **حتمي وقابل للتفسير** (لا نماذج صندوق أسود):
  - سلاسل يومية للمقبوضات والمدفوعات النقدية.
  - **Holt-Winters** (تمهيد أسي ثلاثي بموسمية أسبوعية) عند توفر ≥ 8 أسابيع؛ وإلا متوسط متحرك مرجّح.
  - تعديل موسمي اختياري بتقويم عُماني (رمضان، العيدان، العيد الوطني، الخريف) بمعاملات تُشتق من بيانات المشروع نفسه إن توفرت.
  - **الذمم المعروفة** (مستحقات ومدفوعات مجدولة) تُضاف بتواريخ استحقاقها.
  - نطاق ثقة من أخطاء التحقق التاريخي (backtesting) — يُعرض كنطاق لا كرقم واحد.
  - إذا كانت البيانات غير كافية، يقول النظام ذلك صراحةً بدل اختلاق توقع.
- التنفيذ: `numpy` + `statsmodels` (أو تنفيذ مختصر داخلي مختبر)؛ الحسابات بالفاصلة العائمة **للتنبؤ الإحصائي فقط**، ثم تقريب النتيجة إلى بيسة صحيحة؛ لا تُستخدم أبداً لأرصدة أو قيود.

## 10. المهام الخلفية
- **APScheduler** داخل عملية الخادم (كافٍ للهاكثون): رؤى يومية، كشف المخاطر، انتهاء روابط المشاركة، تنظيف الجلسات، نسخ احتياطي.
- FastAPI `BackgroundTasks` للمهام القصيرة (توليد تقرير، تسجيل استخدام).
- جدول `job_runs` لتتبع التنفيذ وأقفال PostgreSQL الاستشارية (`pg_try_advisory_lock`) لمنع التكرار.
- **مؤجل**: Redis + ARQ/Celery عند التوسع الأفقي.

## 11. توليد الملفات
- **PDF**: قالب HTML عربي (Jinja2) → Chromium عبر Playwright (`page.pdf`) — تشكيل عربي صحيح دون مكتبات إعادة تشكيل. بديل: WeasyPrint.
- **Excel**: `openpyxl` مع اتجاه ورقة RTL وتنسيق `#,##0.000`.
- **CSV**: UTF-8 مع BOM لفتح صحيح في Excel.
- الملفات تُولّد عند الطلب وتُبث مباشرة؛ لا تُخزّن على القرص إلا مؤقتاً.
- الجواز المالي PDF يحمل رمز QR لصفحة التحقق.

## 12. النشر
| البيئة | الطريقة |
|---|---|
| التطوير (هذه الحاوية) | PostgreSQL 16 أصلي + `uvicorn --reload` + `next dev`، عبر سكربت `scripts/dev.sh` |
| محلي/عرض | `docker compose up` (db, api, web, ollama اختياري عبر profile) — **يُكتب ويُتحقق منه على جهازك لأن Docker daemon غير متاح هنا** |
| مستقبلاً | حاويات على مزوّد سحابي في المنطقة (مع مراعاة توطين البيانات)، TLS، نسخ احتياطي مُدار |

## 13. سجل القرارات المعمارية (ADR)
| # | القرار | المبرر |
|---|---|---|
| ADR-01 | Modular monolith بدل خدمات مصغرة | فريق صغير ووقت محدود؛ حدود وحدات واضحة تسمح بالفصل لاحقاً. |
| ADR-02 | المبالغ أعداد صحيحة بالبيسة (`BIGINT`) | دقة مطلقة، جمع سريع، لا أخطاء تقريب. |
| ADR-03 | قيد مزدوج داخلي مخفي عن المستخدم | ضمان فصل المبيعات/النقد/الذمم وتوازن الدفاتر؛ المستخدم يرى لغة بسيطة. |
| ADR-04 | RLS في PostgreSQL + فلترة في التطبيق | دفاع متعدد الطبقات ضد تسرّب البيانات. |
| ADR-05 | الوكيل يقترح ولا ينفّذ الحفظ إلا بتأكيد | أمان مالي ومتطلب صريح. |
| ADR-06 | وضع احتياطي قائم على القواعد | العرض يعمل دون نموذج لغوي/إنترنت؛ لا مفاتيح متاحة حالياً. |
| ADR-07 | كوكيز HttpOnly + CSRF بدل رموز في التخزين المحلي | حماية من XSS لسرقة الجلسة. |
| ADR-08 | PDF عبر Chromium | أفضل دعم للعربية؛ Chromium متوفر في البيئة. |
| ADR-09 | خطوط مستضافة ذاتياً | تشغيل دون اتصال وخصوصية. |
| ADR-10 | APScheduler بدل Celery | تقليل البنية التحتية للهاكثون. |
| ADR-11 | pnpm للواجهة، `uv`/pip + `pyproject.toml` للخادم | أدوات متوفرة وسريعة. |

## 14. هيكل المستودع المقترح
```
dafter-ai/
  frontend/          Next.js
  backend/           FastAPI + Alembic + tests
  infra/             docker-compose.yml, Dockerfiles, backup scripts
  scripts/           dev.sh, seed, reset-demo
  docs/              هذه المستندات + brand/
  .env.example
```

## 15. قرارات المرحلة 1 (مُضافة بعد التنفيذ)
| # | القرار | المبرر |
|---|---|---|
| ADR-12 | تعطيل `cacheComponents` في Next.js 16 | كل الصفحات تقريباً خاصة بالمستخدم، والتخطيط الجذري يقرأ كوكي اللغة لضبط `<html dir>`؛ تفعيلها يفرض حدود Suspense حول `<html>`. |
| ADR-13 | i18n خفيف داخلي (قاموسان `ar`/`en` + كوكي `dafter_locale`) بدل `next-intl` | لا حاجة لمسارات لغوية في الرابط؛ أقل اعتماديات؛ تبديل فوري دون إعادة تحميل. |
| ADR-14 | مكونات بنمط shadcn/ui مكتوبة داخل `src/components/ui` (Radix + cva + tailwind-merge) | سجل shadcn (ui.shadcn.com) غير مسموح في شبكة بيئة التطوير؛ النتيجة مطابقة لأسلوب shadcn وقابلة للتعديل. |
| ADR-15 | دور `dafter_migrator` يملك `BYPASSRLS` | الترحيلات والبذر والصيانة فقط؛ الخادم لا يستخدمه أبداً. دور `dafter_app` بلا BYPASSRLS ومُختبر آلياً. |
| ADR-16 | إعادة توجيه `/api/*` عبر Next.js rewrites | الكوكيز من نفس الأصل (First-party)؛ **تُحسم وقت البناء** لذا يُمرَّر `API_INTERNAL_URL` عند `next build` (مُعالج في Dockerfile وسكربت E2E). |
| ADR-17 | طابع الوقت لسجلات التدقيق والموافقة يُولَّد في التطبيق | يتجنب `INSERT … RETURNING` الذي يتطلب صلاحية قراءة تمنعها سياسات RLS قبل ضبط سياق المستأجر. |

## 16. الحالة الفعلية بعد المرحلة 7 (يحل محل التصميم المبدئي أعلاه حيث يختلف)
| البند في التصميم | المنفَّذ فعلاً |
|---|---|
| `next-intl` | i18n داخلي خفيف (ADR-13). |
| Zustand لحالة الواجهة | غير مستخدم: سياقات React (`ThemeProvider`, `I18nProvider`, `AuthProvider`) + TanStack Query. |
| عميل API مولّد من OpenAPI | دالة `api<T>()` مكتوبة يدوياً مع أنواع TypeScript يدوية؛ OpenAPI يبقى المرجع (`/api/docs` في غير الإنتاج). |
| PWA | **منفَّذ في المرحلة 7**: `app/manifest.ts` + `public/sw.js` يُسجَّل في بناء الإنتاج فقط. يخزّن `/_next/static` والأيقونات وصفحة `offline.html`؛ **لا يخزّن `/api/*` ولا أي طلب غير GET**؛ التنقل شبكة-أولاً مع صفحة «غير متصل». مختبر في `e2e/phase7.spec.ts`. |
| أمن الواجهة | ترويسات من `next.config.ts`: CSP (`default-src 'self'`، `connect-src 'self'`، `frame-ancestors 'none'`، `object-src 'none'`؛ `script-src` يسمح بـ `'unsafe-inline'` لأن Next.js يحقن سكربتات inline دون nonce)، `X-Frame-Options: DENY`، `nosniff`، `Referrer-Policy`، `Permissions-Policy`. |
| حماية الخادم | ترتيب الوسطاء (من الخارج): `BodySizeLimitMiddleware` (12 MiB → 413) ← `RequestContextMiddleware` (request_id + ترويسات أمنية) ← CORS ← CSRF/Origin ← slowapi. |
| المهام الخلفية | `app/intel/jobs.py`: `daily`/`weekly`/`monthly`/`due` بجدول `job_runs` لمنع التكرار؛ `due` يشغّل أيضاً الحذف النهائي للحسابات المنتهية مهلتها (`app/auth/account.py`). مجدول داخلي اختياري (`SCHEDULER_ENABLED`) أو cron. |
| الاستعلامات المالية | كل ربط `journal_lines` ↔ `journal_entries` يشمل `business_id` (`ENTRY_ON`) فيستخدم فهرس `(business_id, entry_date)`. |
| Docker Compose | مكتوب، `docker compose config` يمر، **لم يُشغَّل** (حُجب تنزيل الصور في شبكة بيئة التطوير). |

### 16.1 مخطط تدفق الطلب (كما هو منفَّذ)
```mermaid
flowchart LR
    B[المتصفح / PWA] -->|HTTPS, كوكيز HttpOnly| W[Next.js :3000<br/>صفحات + CSP]
    W -->|rewrite /api/*| A[FastAPI :8000]
    A --> M1[حد الحجم 12MiB] --> M2[request_id + ترويسات] --> M3[CORS + CSRF/Origin] --> M4[حد المعدل]
    M4 --> R[الموجّهات: auth · finance · ai · intel · passport · financier · econ · admin · demo]
    R --> D[(PostgreSQL 16<br/>دور dafter_app بلا BYPASSRLS<br/>RLS FORCE لكل مستأجر)]
    R --> AI[منسّق الوكيل<br/>قواعد حتمية / LLM اختياري] --> T[بوابة أدوات بقائمة سماح] --> R
    J[jobs: daily/weekly/monthly/due] --> D
```
