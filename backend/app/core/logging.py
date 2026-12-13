"""Structured JSON logging with redaction of sensitive fields."""

import logging
import re
import sys

import structlog

SENSITIVE_KEYS = {"password", "new_password", "token", "access_token", "refresh_token", "authorization",
                  "cookie", "set-cookie", "api_key", "jwt_secret", "csrf", "secret", "phone"}
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?968[\s-]?)?[79]\d{3}[\s-]?\d{4}(?!\d)")


def _redact(_, __, event_dict: dict) -> dict:
    for k in list(event_dict):
        if k.lower() in SENSITIVE_KEYS:
            event_dict[k] = "[REDACTED]"
        elif isinstance(event_dict[k], str) and k not in ("event", "timestamp", "request_id"):
            event_dict[k] = _PHONE_RE.sub("[REDACTED_PHONE]", event_dict[k])
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        cache_logger_on_first_use=True,
    )


log = structlog.get_logger("dafter")
