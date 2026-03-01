import asyncio
import functools
from typing import Callable, TypeVar, Any
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from .logger import get_logger

T = TypeVar("T")
logger = get_logger()


def with_retry(
    max_attempts: int = 3,
    min_wait: float = 1.0,
    max_wait: float = 30.0,
    exponential_base: float = 2.0,
    exceptions: tuple = (Exception,),
):
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        @retry(
            stop=stop_after_attempt(max_attempts),
            wait=wait_exponential(multiplier=min_wait, min=min_wait, max=max_wait, exp_base=exponential_base),
            retry=retry_if_exception_type(exceptions),
            before_sleep=lambda retry_state: logger.warning(
                f"Retry {retry_state.attempt_number} for {func.__name__} after error: {retry_state.outcome.exception()}"
            ),
        )
        async def async_wrapper(*args, **kwargs) -> T:
            return await func(*args, **kwargs)

        @functools.wraps(func)
        @retry(
            stop=stop_after_attempt(max_attempts),
            wait=wait_exponential(multiplier=min_wait, min=min_wait, max=max_wait, exp_base=exponential_base),
            retry=retry_if_exception_type(exceptions),
            before_sleep=lambda retry_state: logger.warning(
                f"Retry {retry_state.attempt_number} for {func.__name__} after error: {retry_state.outcome.exception()}"
            ),
        )
        def sync_wrapper(*args, **kwargs) -> T:
            return func(*args, **kwargs)

        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator
