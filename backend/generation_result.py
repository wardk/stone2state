"""Runtime measurements kept separate from generated scientific layers."""

from dataclasses import dataclass
from functools import wraps
from time import perf_counter
from typing import Callable, Generic, ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")


@dataclass(frozen=True)
class GenerationResult(Generic[T]):
    layer: T
    timings: dict[str, float]


@dataclass(frozen=True)
class StageContract:
    """Layer fields or public queries a stage reads, as ``"<layer>.<member>"``.

    Checked by ``backend.stage_contracts``. A query reference records the
    dependency on a layer-owned operation, such as ``sailing.route``.

    Declared here, beside the other stage entry-point helpers, so stage modules
    can declare contracts without importing ``backend.world``.
    """
    stage_id: str
    produces: tuple[str, ...]
    reads: tuple[str, ...]
    source: str

    @property
    def is_evaluator(self) -> bool:
        return not self.produces


@dataclass(frozen=True)
class RuleParameter:
    """A fixed model number that explanations quote, published by the stage that uses it.

    ``constant`` names the module attribute the stage code itself reads, as
    ``"backend.<module>.<NAME>"``; the value is looked up, never copied, so an
    explanation cannot drift from the code.  Configurable numbers are not rule
    parameters: explanations read them from the exported config directly.
    """
    id: str
    constant: str
    unit: str
    description: str


def timed_generation(key: str) -> Callable[[Callable[P, T]], Callable[P, GenerationResult[T]]]:
    """Create a timed module entry point without changing its layer-only API."""
    def decorate(generate: Callable[P, T]) -> Callable[P, GenerationResult[T]]:
        @wraps(generate)
        def build(*args: P.args, **kwargs: P.kwargs) -> GenerationResult[T]:
            started = perf_counter()
            layer = generate(*args, **kwargs)
            return GenerationResult(layer, {key: perf_counter() - started})
        return build
    return decorate
