from slowapi import Limiter
from starlette.requests import Request

from app.core.http import client_ip


def _key(request: Request) -> str:
    return client_ip(request)


limiter = Limiter(key_func=_key, default_limits=["120/minute"], headers_enabled=False)
