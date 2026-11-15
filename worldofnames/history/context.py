"""The integration seam with the world simulator.

The engine only needs these few facts. A real simulator supplies an adapter implementing
`WorldContext`; `mock_world.MockWorld` implements it for testing and the demo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Sequence

from ..family import CultureSpec


@dataclass(frozen=True)
class Layer:
    """A culture present in a region over a period. `end=None` means it is present today."""
    culture: str
    start: int
    end: int | None = None
    role: str = "dominant"   # "dominant" (named things) or "conquest" (elite overlay)

    def active(self, t: int) -> bool:
        return self.start <= t and (self.end is None or t < self.end)


@dataclass(frozen=True)
class EntityRef:
    id: str
    kind: str                 # river, mountain, settlement, region, person, people
    region: str
    founded: int | None = None  # None: natural feature, present before any culture
    attrs: dict = field(default_factory=dict, hash=False, compare=False)


class WorldContext(Protocol):
    def cultures(self) -> Sequence[CultureSpec]: ...
    def regions(self) -> Sequence[str]: ...
    def neighbors(self, region: str) -> Sequence[str]: ...
    def layers(self, region: str) -> Sequence[Layer]: ...
    def entity(self, entity_id: str) -> EntityRef: ...
    def entities(self, region: str) -> Sequence[str]: ...
