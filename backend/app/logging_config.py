"""Structured JSON logging with masking of secrets and personal data."""

import logging
import re
import sys

import structlog

_SENSITIVE_KEYS = {"password", "token", "access_token", "authorization", "api_key", "secret", "openrouter_api_key"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _mask(_, __, event: dict) -> dict:
    for k, v in list(event.items()):
        if k.lower() in _SENSITIVE_KEYS:
            event[k] = "***"
        elif isinstance(v, str):
            event[k] = _EMAIL.sub("[email]", v)
    return event


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(stream=sys.stdout, level=level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _mask,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str = "app"):
    return structlog.get_logger(name)
