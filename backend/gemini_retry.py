# G.H.O.S.T. - shared Gemini retry logic
# Used by chat (llm.py), speech-to-text and text-to-speech.
#
# When Gemini is overloaded (500/503) we wait and retry the same model.
# A timeout or 504 (Google gave up after a long wait) switches to the backup model right away.
# If it's still overloaded, or that model hit its rate limit (429), we switch to
# a backup model, which has its own capacity and its own free-tier limits.

import logging
import time

logger = logging.getLogger(__name__)

RETRYABLE_CODES = {500, 503}       # temporary and quick to fail: worth waiting and retrying
GATEWAY_TIMEOUT = 504              # Google gave up after a long wait: don't wait again, switch models
RATE_LIMIT_CODE = 429              # this model's quota is used up: try another model
MAX_RETRIES = 2                    # retries per model, so 3 attempts per model
RETRY_DELAYS = (1, 3)              # seconds to wait before retry 1 and retry 2


class GeminiBusyError(Exception):
    """Every model stayed overloaded after all retries."""


def is_timeout(error: Exception) -> bool:
    """True if a request gave up waiting for Gemini (works across SDK and HTTP library versions)."""
    if isinstance(error, TimeoutError):
        return True
    name = type(error).__name__.lower()
    return "timeout" in name or "timed out" in str(error).lower()


def call_with_retry(call, models, max_retries: int = MAX_RETRIES, sleep=time.sleep):
    """Run call(model) for each model in order until one succeeds.

    call:   function that takes a model name and makes the Gemini request
    models: model names to try, main model first, then backups
    """

    models = [m for i, m in enumerate(models) if m and m not in models[:i]]  # drop blanks/duplicates
    last_error = None

    for index, model in enumerate(models):
        has_backup = index < len(models) - 1

        for attempt in range(max_retries + 1):
            try:
                return call(model)
            except Exception as e:
                code = getattr(e, "code", None)

                if is_timeout(e) or code == GATEWAY_TIMEOUT:
                    # Waiting again on a model that just timed out wastes time: move on
                    last_error = e
                    if has_backup:
                        logger.warning("%s timed out, switching to %s", model, models[index + 1])
                    else:
                        logger.warning("%s timed out", model)
                    break

                if code == RATE_LIMIT_CODE and has_backup:
                    logger.warning("%s hit its rate limit, switching to %s", model, models[index + 1])
                    last_error = e
                    break
                if code not in RETRYABLE_CODES:
                    raise  # real problem (bad key, bad request, rate limit with no backup)

                last_error = e
                if attempt == max_retries:
                    if has_backup:
                        logger.warning("%s is still busy, switching to %s", model, models[index + 1])
                    break

                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                logger.warning("%s returned %s, retrying in %ss (attempt %s)",
                               model, code, delay, attempt + 1)
                sleep(delay)

    if getattr(last_error, "code", None) == RATE_LIMIT_CODE:
        raise last_error
    if last_error is not None and is_timeout(last_error):
        raise GeminiBusyError("Gemini took too long to respond") from last_error
    raise GeminiBusyError(str(last_error)) from last_error