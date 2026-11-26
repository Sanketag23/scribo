"""Resilient Gemini calls: retry on transient overload and fail over to a lighter model."""

import os
import time
from typing import Any, Optional

_TRANSIENT_MARKERS = (
    "503", "429", "500", "504",
    "UNAVAILABLE", "RESOURCE_EXHAUSTED", "INTERNAL",
    "TIMEOUT", "TIMED OUT", "DEADLINE",
)


def is_transient_error(err: Exception) -> bool:
    msg = str(err).upper()
    return any(marker in msg for marker in _TRANSIENT_MARKERS)


def generate_with_fallback(
    client: Any,
    model: str,
    contents: Any,
    config: Any = None,
    fallback_model: Optional[str] = None,
    primary_attempts: int = 2,
    fallback_attempts: int = 2,
):
    """Call ``client.models.generate_content`` with retries and model failover.

    Non-transient errors (bad request, auth, ...) are raised immediately.
    """
    fallback = fallback_model if fallback_model is not None else os.getenv("GEMINI_FALLBACK_MODEL", "")
    plan = [(model, primary_attempts)]
    if fallback and fallback != model:
        plan.append((fallback, fallback_attempts))

    last_err: Optional[Exception] = None
    for model_name, attempts in plan:
        for attempt in range(attempts):
            try:
                return client.models.generate_content(model=model_name, contents=contents, config=config)
            except Exception as e:  # noqa: BLE001 - re-raised below when not transient
                last_err = e
                if not is_transient_error(e):
                    raise
                time.sleep(2 * (attempt + 1))
    assert last_err is not None
    raise last_err
