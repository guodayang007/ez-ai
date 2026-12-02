from collections.abc import Awaitable, Callable

from .. import config
from ..execution.context import ExecutionContext, Outcome

StepFn = Callable[[ExecutionContext, dict], Awaitable[Outcome]]
REGISTRY: dict[str, StepFn] = {}


def register(step_type: str):
    def decorator(fn: StepFn) -> StepFn:
        REGISTRY[step_type] = fn
        return fn
    return decorator


def timeout_of(step: dict) -> int:
    return int(step.get("timeout_ms") or config.DEFAULT_STEP_TIMEOUT_MS)


def get(step_type: str) -> StepFn:
    # 延迟导入以完成注册
    from . import basic, payment  # noqa: F401
    return REGISTRY[step_type]
