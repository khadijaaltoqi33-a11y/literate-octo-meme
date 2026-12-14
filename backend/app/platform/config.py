"""Feature flags and application settings (global, administrator-managed, audited on change)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import AppSetting, FeatureFlag

# defaults if a row is missing; settings are validated on write (see admin service)
SETTING_DEFAULTS = {"share_default_days": 14, "share_max_days": 30, "econ_min_group": 5, "trial_days": 30}
SETTING_RANGES = {"share_default_days": (1, 90), "share_max_days": (1, 90), "econ_min_group": (5, 50),
                  "trial_days": (0, 90)}


async def flag(db: AsyncSession, key: str) -> bool:
    v = (await db.execute(select(FeatureFlag.enabled).where(FeatureFlag.key == key))).scalar_one_or_none()
    return bool(v) if v is not None else False


async def setting(db: AsyncSession, key: str) -> int:
    v = (await db.execute(select(AppSetting.value).where(AppSetting.key == key))).scalar_one_or_none()
    val = int((v or {}).get("v", SETTING_DEFAULTS[key]))
    lo, hi = SETTING_RANGES[key]
    return max(lo, min(hi, val))   # never outside the allowed range (k can never drop below 5)


def feature_disabled(key: str) -> AppError:
    return AppError(503, "feature_disabled", "هذه الميزة متوقفة حالياً من إدارة النظام",
                    "This feature is currently disabled by the administrator", {"flag": key})


async def require_flag(db: AsyncSession, key: str) -> None:
    if not await flag(db, key):
        raise feature_disabled(key)
