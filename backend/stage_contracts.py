"""Declared data dependencies of each generation stage, and a tracer that checks them.

Each stage module declares a ``CONTRACT`` naming the layer fields or public
queries it reads, as ``"<layer>.<member>"`` references such as
``"climate.annual_temperature_c"`` or ``"sailing.route"``.
The contracts are the code-side source of truth for the model atlas: a test
generates a small world with a :class:`ReadTracer` and requires the traced
reads to equal the declared ones, and the atlas is then checked against the
contracts.  Tracing is opt-in; without a tracer generation is unchanged.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import fields, replace
import importlib
from typing import Iterator

from .generation_result import StageContract
from .ecological_features import EcologicalFeaturesLayer
from .volcanism import VolcanismLayer
from .resource_potential import ResourcePotentialLayer
from .population_geography import PopulationGeographyLayer
from .network_development import NetworkDevelopmentLayer
from .settlement_snapshot import SettlementSnapshotLayer
from .sailing import SailingLayer
from .world import (
    BedrockLayer,
    ClimateLayer,
    ElevationLayer,
    FoodProductionPotentialLayer,
    HydrologyLayer,
    LandscapeFoundationLayer,
    SoilLayer,
    SurfaceAndSoilLayer,
    SurfaceLayer,
    TectonicsLayer,
    VegetationLayer,
    World,
)


LAYER_CLASSES: dict[str, type] = {
    "tectonics": TectonicsLayer,
    "elevation": ElevationLayer,
    "bedrock": BedrockLayer,
    "climate": ClimateLayer,
    "hydrology": HydrologyLayer,
    "surface": SurfaceLayer,
    "soil": SoilLayer,
    "vegetation": VegetationLayer,
    "ecological_features": EcologicalFeaturesLayer,
    "volcanism": VolcanismLayer,
    "food": FoodProductionPotentialLayer,
    "resource_potential": ResourcePotentialLayer,
    "sailing": SailingLayer,
    "population_geography": PopulationGeographyLayer,
    "network_development": NetworkDevelopmentLayer,
    "settlement_snapshot": SettlementSnapshotLayer,
}
LAYER_NAMES: dict[type, str] = {cls: name for name, cls in LAYER_CLASSES.items()}
# Containers group layers without holding fields of their own.
CONTAINER_CLASSES = (LandscapeFoundationLayer, SurfaceAndSoilLayer)
# Produced layers that no later stage reads; they carry no field references.
TERMINAL_LAYERS = ("settlement_snapshot",)

# Modules declaring a ``CONTRACT`` for a generation stage, in pipeline order.
STAGE_MODULES = (
    "backend.landscape_foundation",
    "backend.climate",
    "backend.hydrology",
    "backend.volcanism",
    "backend.surface_and_soil",
    "backend.vegetation",
    "backend.ecological_features",
    "backend.agriculture",
    "backend.resource_potential",
    "backend.sailing",
    "backend.population_geography",
    "backend.network_development",
    "backend.settlement_snapshot",
)
# On-demand evaluators and the module attribute holding their contract.
EVALUATOR_CONTRACTS = (
    ("backend.agriculture", "CELL_FOOD_ENVIRONMENT_CONTRACT"),
    ("backend.fishing", "FISHING_CONTRACT"),
)


def is_valid_field_ref(ref: str) -> bool:
    layer, _, name = ref.partition(".")
    cls = LAYER_CLASSES.get(layer)
    if cls is None or not name:
        return False
    member = getattr(cls, name, None)
    return name in {item.name for item in fields(cls)} or isinstance(member, property) or (
        not name.startswith("_") and callable(member)
    )


def all_stage_contracts() -> dict[str, StageContract]:
    """Every declared contract keyed by stage id: generation stages first, then evaluators."""
    contracts = [importlib.import_module(module).CONTRACT for module in STAGE_MODULES]
    contracts += [getattr(importlib.import_module(module), name) for module, name in EVALUATOR_CONTRACTS]
    return {contract.stage_id: contract for contract in contracts}


def resolve_constant(path: str):
    """Value of a ``"backend.<module>.<NAME>"`` module attribute."""
    module, _, name = path.rpartition(".")
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError) as error:
        raise ValueError(f"rule parameter names a missing constant {path}") from error


def all_rule_parameters() -> dict[str, dict]:
    """Every stage's published rule parameters, resolved to the values its code uses."""
    result: dict[str, dict] = {}
    for module_name in STAGE_MODULES:
        module = importlib.import_module(module_name)
        for parameter in getattr(module, "RULE_PARAMETERS", ()):
            if parameter.id in result:
                raise ValueError(f"rule parameter {parameter.id!r} is published twice")
            value = resolve_constant(parameter.constant)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"rule parameter {parameter.id!r} is not a number")
            result[parameter.id] = {
                "value": value,
                "unit": parameter.unit,
                "description": parameter.description,
                "stage": module.CONTRACT.stage_id,
                "constant": parameter.constant,
            }
    return result


def layer_owner(contracts: dict[str, StageContract]) -> dict[str, str]:
    return {layer: contract.stage_id for contract in contracts.values() for layer in contract.produces}


def validate_contracts(contracts: dict[str, StageContract]) -> None:
    owners: dict[str, str] = {}
    for contract in contracts.values():
        for layer in contract.produces:
            if layer not in LAYER_CLASSES and layer not in TERMINAL_LAYERS:
                raise ValueError(f"{contract.stage_id} produces unknown layer {layer!r}")
            if layer in owners:
                raise ValueError(f"Layer {layer!r} is produced by both {owners[layer]} and {contract.stage_id}")
            owners[layer] = contract.stage_id
        if len(set(contract.reads)) != len(contract.reads):
            raise ValueError(f"{contract.stage_id} declares a read more than once")
        for ref in contract.reads:
            if not is_valid_field_ref(ref):
                raise ValueError(f"{contract.stage_id} declares unknown field {ref!r}")
            if ref.partition(".")[0] in contract.produces:
                raise ValueError(f"{contract.stage_id} declares a read of its own layer: {ref}")
        module, _, symbol = contract.source.rpartition(".")
        if not hasattr(importlib.import_module(module), symbol):
            raise ValueError(f"{contract.stage_id} names a missing source {contract.source}")
    missing = set(LAYER_CLASSES) - set(owners)
    if missing:
        raise ValueError(f"No stage produces {sorted(missing)}")


class _TracedLayer:
    """Read-only view of a layer that reports each field it hands out."""

    __slots__ = ("_traced_layer", "_traced_name", "_tracer")

    def __init__(self, layer: object, name: str | None, tracer: "ReadTracer") -> None:
        object.__setattr__(self, "_traced_layer", layer)
        object.__setattr__(self, "_traced_name", name)
        object.__setattr__(self, "_tracer", tracer)

    def __getattr__(self, attr: str):
        value = getattr(self._traced_layer, attr)
        return self._tracer._observe(self._traced_name, attr, value)

    def __setattr__(self, attr: str, value) -> None:
        raise AttributeError("traced layers are read-only")


class ReadTracer:
    """Records which layer fields are read while each stage runs."""

    def __init__(self, contracts: dict[str, StageContract] | None = None) -> None:
        self.contracts = contracts if contracts is not None else all_stage_contracts()
        self.reads: dict[str, set[str]] = {}
        self._active: StageContract | None = None

    @contextmanager
    def stage(self, stage_id: str) -> Iterator[None]:
        previous, self._active = self._active, self.contracts[stage_id]
        self.reads.setdefault(stage_id, set())
        try:
            yield
        finally:
            self._active = previous

    def wrap(self, layer):
        if type(layer) in LAYER_NAMES:
            return _TracedLayer(layer, LAYER_NAMES[type(layer)], self)
        if isinstance(layer, CONTAINER_CLASSES):
            return _TracedLayer(layer, None, self)
        return layer

    def _observe(self, layer_name: str | None, attr: str, value):
        if type(value) in LAYER_NAMES or isinstance(value, CONTAINER_CLASSES):
            return self.wrap(value)
        if layer_name is not None:
            if self._active is None:
                self.reads.setdefault("<outside any stage>", set()).add(f"{layer_name}.{attr}")
            elif layer_name not in self._active.produces:
                self.reads[self._active.stage_id].add(f"{layer_name}.{attr}")
        return value


def traced_world(world: World, tracer: ReadTracer) -> World:
    """A copy of ``world`` whose layers report reads to ``tracer``, for evaluator contracts."""
    return replace(
        world,
        landscape_foundation=tracer.wrap(world.landscape_foundation),
        climate=tracer.wrap(world.climate),
        hydrology=tracer.wrap(world.hydrology),
        surface_and_soil=tracer.wrap(world.surface_and_soil),
        vegetation=tracer.wrap(world.vegetation),
        food_production_potential=tracer.wrap(world.food_production_potential),
    )
