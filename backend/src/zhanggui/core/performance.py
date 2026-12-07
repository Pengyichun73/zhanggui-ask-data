import inspect
import logging
import time
from contextlib import contextmanager
from functools import wraps


@contextmanager
def measurement(field: str, *, step_id: str | None = None):
    started = time.monotonic()
    outcome = "error"
    try:
        yield
        outcome = "completed"
    finally:
        logging.getLogger(__name__).info("latency.phase", extra={field: round((time.monotonic() - started) * 1000, 2), "outcome": outcome, "step_id": step_id})


def timed(field: str):
    def decorate(function):
        if inspect.iscoroutinefunction(function):
            @wraps(function)
            async def asynchronous(*args, **kwargs):
                with measurement(field, step_id=function.__qualname__):
                    return await function(*args, **kwargs)
            return asynchronous

        @wraps(function)
        def synchronous(*args, **kwargs):
            with measurement(field, step_id=function.__qualname__):
                return function(*args, **kwargs)
        return synchronous
    return decorate
