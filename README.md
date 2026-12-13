# دَفْتَر AI | DAFTER AI

> مشروعك يتكلم... ودفتر يفهم.

وكيل مالي وتجاري ذكي للأسر المنتجة والمشاريع الصغيرة في عُمان، يبدأ بمحافظة شمال الشرقية.

**الحالة: المرحلة 1 (الأساس، نظام التصميم، المصادقة، الإعداد) مكتملة.** الميزات المالية تبدأ في المرحلة 2، وكل وحدة غير منفذة معلَّمة بوضوح في الواجهة.

## ما يعمل الآن
- تسجيل حساب، دخول، خروج، تجديد الجلسة (Argon2id، JWT قصير + رمز تحديث مُدوَّر، كوكيز HttpOnly، CSRF، حد معدل، قفل بعد محاولات فاشلة).
- صلاحيات الأدوار (صاحب مشروع / جهة تمويل / جهة تنمية / مدير) على الخادم والواجهة.
- عزل المستأجرين عبر Row-Level Security في PostgreSQL + فحص العضوية في التطبيق.
- إعداد المشروع بأسلوب محادثة عربية (6 أسئلة + متابعات) يُحفظ في قاعدة البيانات.
- واجهة عربية RTL مع الإنجليزية LTR، الوضع الفاتح والداكن، شريط جانبي للحاسوب وتنقّل سفلي للجوال، PWA manifest.
- لوحة تحكم بهيكلها النهائي: البيانات الحقيقية (ملخص المشروع) + عناصر نائبة واضحة للوحدات القادمة (بدون أرقام وهمية).
- حسابات تجريبية وهمية معزولة (`@demo.dafter.example` + `is_demo=true`).

## البنية
```
backend/    FastAPI · SQLAlchemy 2 (async) · Alembic · Pydantic v2 · pytest
frontend/   Next.js 16 · TypeScript · Tailwind v4 · مكونات بنمط shadcn/ui · Playwright
infra/      docker-compose.yml · db/01-roles.sh (أدوار قاعدة البيانات)
scripts/    db-setup.sh · dev.sh · seed-demo.sh · test.sh · e2e.sh
docs/       المتطلبات، المعمارية، قاعدة البيانات، الوكيل، الأمن، التصميم، الخطة، لقطات الشاشة
```

## التشغيل محلياً (بدون Docker)
المتطلبات: Python 3.12+ مع `uv`، Node 22 مع `pnpm`، PostgreSQL 16 (الخادم).

```bash
cp .env.example .env   # ثم ضع أسراراً قوية (انظر التعليق أعلى الملف)
```

```bash
bash scripts/dev.sh    # ينشئ قاعدة البيانات والأدوار، يرحّل، ويشغّل API (:8000) والواجهة (:3000)
```

```bash
bash scripts/seed-demo.sh   # الحسابات التجريبية الوهمية (مرة واحدة)
```

افتح http://localhost:3000 — توثيق API: http://127.0.0.1:8000/api/docs

### الحسابات التجريبية (وهمية بالكامل)
كلمة المرور لكلها = قيمة `DEMO_ACCOUNT_PASSWORD` في `.env`.

| البريد | الدور | المشروع |
|---|---|---|
| umsalem@demo.dafter.example | صاحب مشروع | حلويات أم سالم — إبراء |
| khalid@demo.dafter.example | صاحب مشروع | بقالة الخير — المضيبي |
| maryam@demo.dafter.example | صاحب مشروع | سعفيات مريم — بدية |
| financier@demo.dafter.example | جهة تمويل | — |
| analyst@demo.dafter.example | جهة تنمية | — |
| admin@demo.dafter.example | مدير النظام | — |

## التشغيل بـ Docker Compose
```bash
docker compose -f infra/docker-compose.yml --env-file .env up --build
```
> ملفات Compose مكتوبة وتمر بفحص `docker compose config`، لكن **لم تُشغَّل فعلياً** لأن خدمة Docker غير متاحة في بيئة التطوير. يرجى التحقق منها على جهازك.

## الاختبارات
```bash
bash scripts/test.sh   # pytest (قاعدة dafter_test) + فحص الأنواع + lint + build للواجهة
```

```bash
bash scripts/e2e.sh    # Playwright على بيئة معزولة (API :8001 + واجهة :3001 + قاعدة الاختبار)
```

## المستندات
[المتطلبات](docs/PROJECT_REQUIREMENTS.md) · [النطاق](docs/PRODUCT_SCOPE.md) · [المعمارية](docs/ARCHITECTURE.md) · [قاعدة البيانات](docs/DATABASE_DESIGN.md) · [الوكيل الذكي](docs/AI_AGENT_DESIGN.md) · [الأمن](docs/SECURITY.md) · [التصميم](docs/UI_UX_DESIGN.md) · [خطة التطوير](docs/DEVELOPMENT_PLAN.md) · [تقرير المرحلة 1](docs/PHASE1_REPORT.md)
