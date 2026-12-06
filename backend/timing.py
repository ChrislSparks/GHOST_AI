# G.H.O.S.T. - timing logs
# Prints how long each step takes, e.g.  [timing] chat reply: 1840 ms
# so we can see where the time goes when G.H.O.S.T. feels slow.

import logging
import time
from contextlib import contextmanager

logger = logging.getLogger("ghost.timing")


@contextmanager
def timed(step: str, **details):
    start = time.perf_counter()
    try:
        yield
    finally:
        ms = (time.perf_counter() - start) * 1000
        extra = "".join(f", {k}={v}" for k, v in details.items())
        logger.info("[timing] %s: %.0f ms%s", step, ms, extra)
