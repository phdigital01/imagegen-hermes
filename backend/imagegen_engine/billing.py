"""Reserve estimated spend across processes before any billable submission."""
from __future__ import annotations

import contextvars
import logging
from typing import Callable, Optional, TypeVar

from imagegen_engine import store
from imagegen_engine.errors import ImageGenError, MODEL_INVALID, PROVIDER_UNAVAILABLE

T = TypeVar("T")
# CLI retries may only repeat work before a submission could have been billed.
before_submit = contextvars.ContextVar("imagegen_before_submit", default=None)
logger = logging.getLogger(__name__)


def run(provider: str, model: str, estimate: Optional[float], operation: Callable[[], T], *, count: int = 1) -> T:
    reservation = store.reserve_spend(provider, model, estimate, count)
    started = False
    try:
        callback = before_submit.get()
        if callback is not None and provider != "local":
            callback()
        started = True
        result = operation()
    except BaseException as exc:
        rejected = not started or (isinstance(exc, ImageGenError) and exc.code in (MODEL_INVALID, PROVIDER_UNAVAILABLE))
        cause = exc
        while cause is not None:
            status = getattr(cause, "status_code", None) or getattr(cause, "code", None)
            if status in (400, 401, 403, 404, 422):
                rejected = True
            cause = cause.__cause__
        try:
            store.settle_spend(reservation, "rejected" if rejected else "uncertain")
        except Exception:
            logger.exception("Could not settle spend reservation %s", reservation)
        raise
    # A provider may report a failure in its answer; the attempt may still have been billed.
    failed = isinstance(result, dict) and result.get("success") is False
    # The reservation already counts toward the limit if this final write fails.
    try:
        reported = result.get("model") if isinstance(result, dict) else None
        store.settle_spend(reservation, "uncertain" if failed else "submitted",
                           reported if isinstance(reported, str) and not failed else "")
    except Exception:
        logger.exception("Could not settle spend reservation %s", reservation)
    return result
