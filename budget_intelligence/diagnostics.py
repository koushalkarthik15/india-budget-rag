"""Opt-in JSON events. Pass controlled metadata only, never request or model text."""
import json
import logging
import os
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
from time import perf_counter
from uuid import uuid4

logger = logging.getLogger("budget_intelligence.trace")
logger.propagate = False
logger.addHandler(logging.StreamHandler())
logger.setLevel({"INFO": logging.INFO, "DEBUG": logging.DEBUG}.get(
    os.getenv("BUDGET_LOG_LEVEL", "").upper(), logging.CRITICAL + 1))
_request_id = ContextVar("budget_request_id", default=None)


def event(name, *, level=logging.INFO, **fields):
    if logger.isEnabledFor(level):
        logger.log(level, json.dumps(dict(
            timestamp=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            level=logging.getLevelName(level), request_id=_request_id.get(), event=name, **fields)))


@contextmanager
def request_trace():
    token = _request_id.set(uuid4().hex)
    start = perf_counter()
    try:
        yield _request_id.get()
    except Exception as exc:
        event("request_error", error_type=type(exc).__name__)
        raise
    finally:
        event("request_end", elapsed_ms=round((perf_counter() - start) * 1000, 1))
        _request_id.reset(token)


def trace_answer(function):
    """Reuse an HTTP or outer planner trace for nested local fallbacks."""
    @wraps(function)
    def traced(self, *args, **kwargs):
        with request_trace() if _request_id.get() is None else nullcontext():
            result = function(self, *args, **kwargs)
            if isinstance(result, dict):
                event("answer", handler=function.__name__, route=result.get("route"),
                      citations=len(result.get("citations") or []))
            return result
    return traced
