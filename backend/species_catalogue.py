"""Versioned species authoring schema and Fauna & Flora projection."""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import yaml

ROOT = Path(__file__).resolve().parents[1]
APPROVED = ROOT / "backend/data/species_catalog.yaml"
RUNTIME = ROOT / "backend/data/species_catalog.json"
PRODUCTION_MODE_PATH = ROOT / "backend/data/production_modes.yaml"
GUILDS = ("CANOPY", "GROUND", "CROP_WILD", "AQUATIC", "HERB_SMALL", "HERB_LARGE",
          "PREDATOR", "DECOMPOSER", "ANOMALY")
DISPERSAL = ("LOCAL", "REGIONAL", "WIDE")
USES = ("human_food", "animal_feed", "material", "service")
# metric -> (legacy prefix, required bounds, lower/upper limits, viewer coverage)
METRICS = {
    "mean_air_temperature_c": ("T_avg", ("min", "opt", "max"), (-273.15, None), "Used · °C"),
    "air_temperature_seasonal_range_c": ("T_amp", ("min", "max"), (0, None), "Used · full seasonal range in °C"),
    "annual_precipitation_mm": ("P_ann", ("min", "opt", "max"), (0, None), "Used · mm/year"),
    "precipitation_seasonality_index": ("P_seas", ("max",), (0, 1), "Proxy · rainfall seasonality index"),
    "elevation_m": ("Elev", ("min", "max"), (None, None), "Used for habitat flags · m above sea level"),
    "slope_degrees": ("Slope", ("min", "max"), (0, 90), "Used for habitat flags · degrees"),
    "soil_moisture_index": ("Drain", ("min", "opt", "max"), (0, 1), "Proxy · vegetation moisture"),
    "soil_nutrient_index": ("Soil_Fert", ("min", "opt", "max"), (0, 1), "Proxy · mineral nutrient supply (bounds)"),
    "sea_surface_temperature_c": (None, (), (-273.15, None), "Awaiting support · °C"),
    "water_temperature_seasonal_range_c": (None, (), (0, None), "Awaiting support · °C"),
    "seawater_practical_salinity": (None, (), (0, None), "Awaiting support · practical salinity"),
    "seabed_elevation_m": (None, (), (None, 0), "Awaiting support · m relative to sea level"),
}
LEGACY_FIELDS = {
    "Allowed_Regions": "Stored · awaiting geographic mapping",
    "Req_Geo_Tag": "Used for habitat flags · geological niche",
    "Req_Guild": "Used for habitat flags · unresolved dependency",
    "Req_Min_Score": "Stored · awaiting availability calibration",
    "Resource_Tags": "Displayed · awaiting product mapping",
}
LEGACY_DEFAULTS = {
    "Allowed_Regions": "ANY", "Req_Geo_Tag": "ANY", "Req_Guild": "NONE",
    "Req_Min_Score": 0.0, "Resource_Tags": "NONE",
}
CODE = re.compile(r"[A-Z][A-Z0-9_]*")
HABITAT_FIELDS = {"environment", "ranges", "realms", "settings_any_of", "water_layer", "occupied_depth_m"}
TEXT_FIELDS = {"scientific_name", "name_concept", "source_record", "review_note"}
COMMON = {"id", "name", "source_values", "products"} | TEXT_FIELDS
SPECIES_FIELDS = COMMON | {"runtime", "production_only", "role", "lore", "guild", "habitat", "dependencies",
                           "competition_weight", "domestication_tier", "aquaculture_tier",
                           "legacy", "dispersal_class", "harvest_operations"}
HARVEST_ID = re.compile(r"[a-z][a-z0-9_]*")
CROP_NUTRIENTS = {
    "energy_kcal_per_edible_kg": (0, 9000), "protein_kg_per_edible_kg": (0, 1),
    "fat_kg_per_edible_kg": (0, 1), "fibre_kg_per_edible_kg": (0, 1),
}
CROP_RECOVERY = {"harvest_to_food_fraction": (0.001, 1), "storage_survival": (0, 1)}
CROP_FEED_RECOVERY = {"dry_kg_per_kg_harvest": (0.001, 1), "labor_hours_per_dry_kg": (0, None)}
LIVESTOCK_SYSTEMS = {
    "woodland_pigs": "Woodland pigs", "grazing_sheep": "Grazing sheep",
    "wetland_ducks": "Wetland ducks", "upland_dairying": "Upland dairying",
}
LIVESTOCK_PARAMETERS = {
    "woodland_pigs": {"mast_access_fraction": (0, 1), "grain_ration_fraction": (0.001, 0.999), "max_grain_fraction": (0, 1)},
    "grazing_sheep": {"minimum_slope_deg": (0, 90)},
    "wetland_ducks": {"max_grain_fraction": (0, 1), "max_feed_kg_per_wet_ha": (0, None), "max_salinity": (0, 1)},
    "upland_dairying": {"minimum_slope_deg": (0, 90), "annual_forage_dry_kg_per_ewe": (0.001, None),
                       "milk_kg_per_ewe_year": (0.001, None), "labor_hours_per_ewe_year": (0, None)},
}


Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
Dumper = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


class CatalogueLoader(Loader):
    """Treat YAML mappings as data and reject duplicate keys and aliases."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are unsupported in catalogue records")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise ValueError(f"Invalid or duplicate YAML key {key!r} at line {key_node.start_mark.line + 1}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


# Keep ISO dates in source metadata as strings.
CatalogueLoader.yaml_implicit_resolvers = {
    key: [entry for entry in resolvers if entry[0] != "tag:yaml.org,2002:timestamp"]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def load_yaml(text):
    try:
        # The compiled parser does not call the Python composition hook.
        if yaml.__with_libyaml__ and any(isinstance(token, yaml.AliasToken)
                                       for token in yaml.scan(text, Loader=CatalogueLoader)):
            raise ValueError("YAML aliases are unsupported in catalogue records")
        value = yaml.load(text, Loader=CatalogueLoader)
    except yaml.YAMLError as error:
        raise ValueError(str(error)) from error
    json.dumps(value, allow_nan=False)  # Restrict source evidence to portable data.
    return value


def dump_yaml(value):
    return yaml.dump(value, Dumper=Dumper, allow_unicode=True, sort_keys=False, width=108).encode("utf-8")


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            staged = Path(stream.name)
            stream.write(data)
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def product_options():
    from .food_catalog import FOODS
    from .resource_potential import DEFAULT_RESOURCE_DEFINITIONS

    return {
        "food_id": {key: item.name for key, item in FOODS.items()},
        "resource_id": {item.id: item.name for item in DEFAULT_RESOURCE_DEFINITIONS},
    }


@lru_cache(maxsize=1)
def production_options():
    from .food_catalog import PRODUCTION_SYSTEMS

    return PRODUCTION_SYSTEMS


def product_land_capabilities():
    from .agriculture import LAND_CAPABILITY_NAMES

    return tuple(name for name in LAND_CAPABILITY_NAMES if name != "unusable")


def runtime_payload(catalogue):
    registry = production_mode_registry()
    payload = {"source": catalogue["source"], "production_modes": production_mode_labels(registry),
               "production_mode_registry": registry,
               "species": [], "production_species": []}
    for record in catalogue["species"]:
        if record.get("runtime"):
            destination = "production_species" if record.get("production_only") else "species"
            payload[destination].append(project(record))
    return payload


def runtime_bytes(catalogue):
    return json.dumps(runtime_payload(catalogue), ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def product_modes(product, operations):
    operation = operations.get(product.get("harvest_operation_id"), {})
    return operation.get("production_mode_ids", product.get("production_mode_ids", ["baseline"]))


def project(record):
    habitat = record["habitat"]
    ranges = {entry["metric"]: entry for entry in habitat["ranges"]}
    legacy = LEGACY_DEFAULTS | record.get("legacy", {})
    localized = lambda key: record[key].get("nl") or record[key]["en"]
    result = {
        "Species_ID": record["id"], "Name_Common": localized("name"),
        "Archetype_Role": localized("role"), "Guild_ID": record["guild"],
        "Realm_ID": "|".join(habitat.get("realms", ["ALL"])),
        "Allowed_Regions": legacy["Allowed_Regions"],
    }
    for metric, (prefix, bounds, _, _) in METRICS.items():
        for bound in bounds:
            result[f"{prefix}_{bound.title()}"] = ranges[metric][bound]
    result.update({
        "Req_Geo_Tag": legacy["Req_Geo_Tag"], "Req_Guild": legacy["Req_Guild"],
        "Req_Min_Score": legacy["Req_Min_Score"], "Comp_Weight": record["competition_weight"],
        "Domestication_Tier": record["domestication_tier"], "Resource_Tags": legacy["Resource_Tags"],
        "Lore_Notes": localized("lore"), "Dispersal_Class": record["dispersal_class"],
    })
    if "en" in record["name"]:
        result["Name_English"] = record["name"]["en"]
    if "settings_any_of" in habitat:
        result["Habitat_Settings"] = habitat["settings_any_of"]
    if "source_record" in record:
        result["Source_Record"] = record["source_record"]
    if "products" in record:
        operations = {item["id"]: item for item in record.get("harvest_operations", [])}
        result["products"] = [
            {**product, "production_mode_ids": product_modes(product, operations)}
            if "harvest_operation_id" in product else product for product in record["products"]
        ]
    if "harvest_operations" in record:
        result["harvest_operations"] = record["harvest_operations"]
    return result


class Validator:
    def __init__(self):
        self.issues = []

    def issue(self, path, message):
        self.issues.append({"path": path, "message": message})

    def mapping(self, value, path, allowed=None, required=()):
        if not isinstance(value, dict):
            self.issue(path, "Expected a mapping.")
            return {}
        for key in sorted(set(value) - set(allowed)) if allowed is not None else ():
            self.issue(f"{path}.{key}", "Unknown field.")
        for key in required:
            if key not in value:
                self.issue(f"{path}.{key}", "Required field.")
        return value

    def items(self, value, path, nonempty=False):
        if not isinstance(value, list) or (nonempty and not value):
            self.issue(path, "Expected a nonempty list." if nonempty else "Expected a list.")
            return []
        return list(enumerate(value))

    def string(self, value, path, options=None, pattern=None):
        if not isinstance(value, str) or not value.strip() or value.strip() != value:
            self.issue(path, "Expected nonempty text without surrounding whitespace.")
        elif options is not None and value not in options:
            self.issue(path, "Unknown value " + value + ".")
        elif pattern and not pattern.fullmatch(value):
            self.issue(path, "Invalid identifier.")

    def number(self, value, path, low=None, high=None, integer=False, positive=False):
        if type(value) not in (int, float) or abs(value) > 1e308 or not math.isfinite(value):
            self.issue(path, "Expected a finite number.")
            return False
        if ((low is not None and value < low) or (high is not None and value > high)
                or (integer and int(value) != value) or (positive and value <= 0)):
            self.issue(path, "Number outside the permitted scale.")
        return True

    def bounds(self, value, path, allowed, required, limits):
        row = self.mapping(value, path, allowed, required)
        numbers = [row[key] for key in ("min", "opt", "max") if key in row
                   and self.number(row[key], f"{path}.{key}", *limits)]
        if numbers != sorted(numbers) or (
            "min" in row and "max" in row and len(numbers) >= 2 and row["min"] == row["max"]
        ):
            self.issue(path, "Bounds must increase, with any optimum between minimum and maximum.")
        if not numbers:
            self.issue(path, "Supply at least one numeric bound.")
        return row

    def habitat(self, value, path, runtime):
        row = self.mapping(value, path, HABITAT_FIELDS)
        if "environment" in row:
            self.string(row["environment"], path + ".environment", {"terrestrial", "marine"})
        if "water_layer" in row:
            self.string(row["water_layer"], path + ".water_layer", {"surface", "water_column", "seabed"})
        if "occupied_depth_m" in row:
            self.bounds(row["occupied_depth_m"], path + ".occupied_depth_m", {"min", "max"}, (), (0, None))
        for field in ("realms", "settings_any_of"):
            if field in row:
                codes = []
                for i, code in self.items(row[field], f"{path}.{field}", nonempty=field == "realms"):
                    self.string(code, f"{path}.{field}.{i}", pattern=CODE)
                    if isinstance(code, str):
                        codes.append(code)
                if len(codes) != len(set(codes)) or field == "realms" and "ALL" in codes and len(codes) > 1:
                    self.issue(f"{path}.{field}", "Use distinct codes and keep the unrestricted realm ALL on its own.")
        seen = set()
        for i, entry in self.items(row.get("ranges", []), path + ".ranges"):
            item_path = f"{path}.ranges.{i}"
            metric = entry.get("metric") if isinstance(entry, dict) else None
            if not isinstance(metric, str) or metric not in METRICS:
                self.issue(item_path + ".metric", "Unknown metric or units. Record unresolved values under source_values.")
                continue
            if metric in seen:
                self.issue(item_path + ".metric", "Duplicate metric.")
            seen.add(metric)
            prefix, bounds, limits, _ = METRICS[metric]
            keys = set(bounds) if prefix else {"min", "opt", "max"}
            self.bounds(entry, item_path, keys | {"metric"}, bounds if runtime and prefix else (), limits)
        if runtime:
            for metric, (prefix, _, _, _) in METRICS.items():
                if prefix and metric not in seen:
                    self.issue(path + ".ranges", "Missing viewer metric " + metric + ".")

    def measurement(self, value, path, availability=False):
        required = ("value", "unit", "basis") if availability else ("metric", "value", "unit", "basis")
        row = self.mapping(value, path, required, required)
        for key in set(required) - {"value"}:
            if key in row:
                self.string(row[key], f"{path}.{key}")
        if "value" in row:
            unit = row.get("unit")
            normalized = unit.strip().lower() if isinstance(unit, str) else ""
            upper = {"fraction": 1, "%": 100, "percent": 100}.get(normalized)
            self.number(row["value"], path + ".value", 0, upper)

    def dependencies(self, value, path, species_id, ids, guilds):
        for i, entry in self.items(value, path):
            loc = f"{path}.{i}"
            group = self.mapping(entry, loc, {"relationship", "match", "targets", "minimum_availability"},
                                 ("relationship", "match", "targets"))
            self.string(group.get("relationship"), loc + ".relationship")
            self.string(group.get("match"), loc + ".match", {"any", "all"})
            if "minimum_availability" in group:
                self.measurement(group["minimum_availability"], loc + ".minimum_availability", True)
            seen = set()
            for j, target in self.items(group.get("targets"), loc + ".targets", nonempty=True):
                ref = f"{loc}.targets.{j}"
                target = self.mapping(target, ref, {"kind", "id", "minimum_availability"}, ("kind", "id"))
                kind, ident = target.get("kind"), target.get("id")
                self.string(kind, ref + ".kind", {"species", "guild"})
                if isinstance(ident, str) and isinstance(kind, str):
                    if (kind, ident) in seen:
                        self.issue(ref + ".id", "Duplicate dependency target.")
                    seen.add((kind, ident))
                if kind == "species" and ident != species_id:
                    self.string(ident, ref + ".id", ids)
                elif kind == "guild":
                    self.string(ident, ref + ".id", guilds)
                elif kind == "species":
                    self.issue(ref + ".id", "A species cannot require itself.")
                if "minimum_availability" in target:
                    self.measurement(target["minimum_availability"], ref + ".minimum_availability", True)

    def mode_links(self, value, path, *, crop_only=True):
        seen = set()
        for i, mode in self.items(value, path, nonempty=True):
            ref = f"{path}.{i}"
            self.string(mode, ref, production_mode_labels(crop_only=crop_only))
            if isinstance(mode, str):
                if mode in seen:
                    self.issue(ref, "Duplicate production mode.")
                seen.add(mode)

    def harvest_operations(self, value, path):
        operations = {}
        for i, entry in self.items(value, path):
            loc = f"{path}.{i}"
            operation = self.mapping(entry, loc, {"id", "name", "production_mode_ids", "effort_tier", "basis", "livestock"}, ("id", "name"))
            ident = operation.get("id")
            self.string(ident, loc + ".id", pattern=HARVEST_ID)
            self.string(operation.get("name"), loc + ".name")
            if isinstance(ident, str):
                if ident in operations:
                    self.issue(loc + ".id", "Duplicate harvest operation identifier.")
                operations[ident] = operation
            if "production_mode_ids" in operation:
                self.mode_links(operation["production_mode_ids"], loc + ".production_mode_ids",
                                crop_only="livestock" not in operation)
            if "effort_tier" in operation:
                self.number(operation["effort_tier"], loc + ".effort_tier", 1, 4, integer=True)
            if "basis" in operation or "effort_tier" in operation:
                self.string(operation.get("basis"), loc + ".basis")
            if "livestock" in operation:
                livestock_path = loc + ".livestock"
                common = {"feed_to_gross_meat_fraction": (0.001, 1), "labor_hours_per_kg_feed": (0, None)}
                value = self.mapping(operation["livestock"], livestock_path)
                system = value.get("system")
                self.string(system, livestock_path + ".system", LIVESTOCK_SYSTEMS)
                if isinstance(system, str) and system in LIVESTOCK_PARAMETERS:
                    parameters = LIVESTOCK_PARAMETERS[system]
                    if system != "upland_dairying":
                        parameters = common | parameters
                    optional = {"max_recovered_feed_fraction"} if system in ("woodland_pigs", "wetland_ducks") else set()
                    self.mapping(value, livestock_path, {"system", *parameters, *optional}, {"system", *parameters})
                    for key, (low, high) in parameters.items():
                        self.number(value.get(key), f"{livestock_path}.{key}", low, high)
                    if optional and "max_recovered_feed_fraction" in value:
                        self.number(value["max_recovered_feed_fraction"], livestock_path + ".max_recovered_feed_fraction", 0, 0.999)
                if system == "upland_dairying":
                    if operation.get("production_mode_ids") != ["upland_dairying"]:
                        self.issue(loc + ".production_mode_ids", "Link upland dairying to its production mode.")
                elif "production_mode_ids" in operation:
                    self.issue(loc + ".production_mode_ids", "Livestock husbandry runs alongside the selected crop mode.")
        return operations

    def products(self, value, path, operations=None):
        operations = operations or {}
        seen = set()
        modeled_harvests = set()
        for i, entry in self.items(value, path):
            loc = f"{path}.{i}"
            required = ("id", "name", "part", "uses")
            fields = set(required) | {"form", "food_id", "resource_id", "production_system_ids",
                                      "land_capability_ids", "production_mode_ids", "harvest_operation_id",
                                      "intercrop_group", "measurements", "source_record", "nutrition", "post_harvest",
                                      "feed_recovery"}
            product = self.mapping(entry, loc, fields, required)
            for key in ("id", "name", "part", "form", "source_record"):
                if key in product:
                    self.string(product[key], f"{loc}.{key}")
            ident = product.get("id")
            uses = product.get("uses")
            human_food = isinstance(uses, list) and any(isinstance(use, dict) and use.get("kind") == "human_food" for use in uses)
            operation_id = product.get("harvest_operation_id")
            operation = operations.get(operation_id, {}) if isinstance(operation_id, str) else {}
            livestock = "livestock" in operation
            stock = operation.get("livestock")
            dairy = isinstance(stock, dict) and stock.get("system") == "upland_dairying"
            stock_food = "food.dairy" if dairy else "food.terrestrial_meat"
            human_stock_food = livestock and human_food and product.get("food_id") == stock_food
            if product.get("food_id") == "food.dairy" and not (dairy and human_stock_food):
                self.issue(loc + ".harvest_operation_id", "Link stored dairy to an upland dairying operation.")
            if dairy and human_stock_food:
                for key in ("nutrition", "post_harvest"):
                    if key not in product:
                        self.issue(f"{loc}.{key}", "Supply a product override for stored dairy.")
            for key, bounds in (("nutrition", CROP_NUTRIENTS), ("post_harvest", CROP_RECOVERY)):
                if key not in product:
                    continue
                ref = f"{loc}.{key}"
                if not human_food or not (product.get("production_system_ids") or dairy and human_stock_food):
                    self.issue(ref, "Link a human-food crop or dairy product before setting product overrides.")
                fields = {"basis", *bounds}
                parameters = self.mapping(product[key], ref, fields, fields)
                self.string(parameters.get("basis"), ref + ".basis")
                for field, (low, high) in bounds.items():
                    self.number(parameters.get(field), f"{ref}.{field}", low, high)
            if "feed_recovery" in product:
                ref = loc + ".feed_recovery"
                if not human_food or not product.get("production_system_ids"):
                    self.issue(ref, "Link a human-food crop before setting recoverable feed.")
                fields = {"name", "basis", *CROP_FEED_RECOVERY}
                feed = self.mapping(product["feed_recovery"], ref, fields, fields)
                for key in ("name", "basis"):
                    self.string(feed.get(key), f"{ref}.{key}")
                for key, (low, high) in CROP_FEED_RECOVERY.items():
                    self.number(feed.get(key), f"{ref}.{key}", low, high)
                recovery = product.get("post_harvest")
                food_fraction = recovery.get("harvest_to_food_fraction") if isinstance(recovery, dict) else None
                feed_fraction = feed.get("dry_kg_per_kg_harvest")
                if type(food_fraction) in (float, int) and type(feed_fraction) in (float, int) and food_fraction + feed_fraction > 1:
                    self.issue(ref, "Food and feed fractions cannot exceed one gross harvest.")
            if isinstance(ident, str):
                if ident in seen:
                    self.issue(loc + ".id", "Duplicate product identifier.")
                seen.add(ident)
            for key, options in product_options().items():
                if key in product:
                    self.string(product[key], f"{loc}.{key}", options)
            if "production_system_ids" in product:
                systems = production_options()
                linked = set()
                for j, system in self.items(product["production_system_ids"], loc + ".production_system_ids"):
                    ref = f"{loc}.production_system_ids.{j}"
                    self.string(system, ref, systems)
                    if not isinstance(system, str):
                        continue
                    if system in linked:
                        self.issue(ref, "Duplicate production system.")
                    linked.add(system)
                    if system in systems and product.get("food_id") != systems[system].output_food_id:
                        self.issue(ref, f"{system} outputs {systems[system].output_food_id}. Set the matching food category.")
            if "land_capability_ids" in product:
                if not product.get("production_system_ids"):
                    self.issue(loc + ".land_capability_ids", "Link a production system to assign land capabilities.")
                land_classes = set()
                for j, land_class in self.items(product["land_capability_ids"], loc + ".land_capability_ids", nonempty=True):
                    ref = f"{loc}.land_capability_ids.{j}"
                    self.string(land_class, ref, product_land_capabilities())
                    if isinstance(land_class, str):
                        if land_class in land_classes:
                            self.issue(ref, "Duplicate land capability.")
                        land_classes.add(land_class)
            if "production_mode_ids" in product:
                if not product.get("production_system_ids"):
                    self.issue(loc + ".production_mode_ids", "Link a production system to assign modes.")
                self.mode_links(product["production_mode_ids"], loc + ".production_mode_ids")
            if "harvest_operation_id" in product:
                operation = product["harvest_operation_id"]
                self.string(operation, loc + ".harvest_operation_id", operations)
                if "production_mode_ids" in product:
                    self.issue(loc + ".production_mode_ids", "Set modes on the linked harvest operation.")
                if livestock and (product.get("production_system_ids") or product.get("food_id") and not human_stock_food):
                    self.issue(loc + ".harvest_operation_id", f"Use {stock_food} for the modeled human-food product, or document a coproduct without a food category.")
                if isinstance(operation, str) and (product.get("production_system_ids") or human_stock_food):
                    if operation in modeled_harvests:
                        self.issue(loc + ".harvest_operation_id", "A shared harvest can currently have one modeled output. Leave coproduct production systems unassigned.")
                    modeled_harvests.add(operation)
            if "intercrop_group" in product:
                self.string(product["intercrop_group"], loc + ".intercrop_group", pattern=re.compile(r"[a-z][a-z0-9_]*"))
            for j, use in self.items(product.get("uses"), loc + ".uses", nonempty=True):
                ref = f"{loc}.uses.{j}"
                use = self.mapping(use, ref, {"kind", "consumer", "preparation", "access"}, ("kind",))
                self.string(use.get("kind"), ref + ".kind", USES)
                for key in ("consumer", "preparation", "access"):
                    if key in use or key == "consumer" and use.get("kind") == "animal_feed":
                        self.string(use.get(key), f"{ref}.{key}")
            for j, measurement in self.items(product.get("measurements", []), loc + ".measurements"):
                ref = f"{loc}.measurements.{j}"
                self.measurement(measurement, ref)
                if isinstance(measurement, dict) and measurement.get("metric") == "reference_harvest_yield":
                    if measurement.get("unit") != "kg/ha/year":
                        self.issue(ref + ".unit", "Reference harvest yield uses kg/ha/year.")
                    self.number(measurement.get("value"), ref + ".value", positive=True)
        for ident, operation in operations.items():
            if "livestock" in operation and ident not in modeled_harvests:
                self.issue(path, f"Link one human-food product to livestock operation {ident}.")

    def record(self, value, path, collection, ids, guilds, runtime_ids):
        record = self.mapping(value, path, SPECIES_FIELDS if collection == "species" else COMMON, ("id", "name"))
        self.string(record.get("id"), path + ".id", pattern=CODE)
        for key in TEXT_FIELDS & record.keys():
            self.string(record[key], f"{path}.{key}")
        runtime = record.get("runtime", False)
        if type(runtime) is not bool:
            self.issue(path + ".runtime", "Expected true or false.")
        runtime = runtime is True
        if "production_only" in record and type(record["production_only"]) is not bool:
            self.issue(path + ".production_only", "Expected true or false.")
        for key in ("name", "role", "lore"):
            if key in record or key == "name" or runtime:
                loc = f"{path}.{key}"
                labels = self.mapping(record.get(key), loc)
                if not any(lang in labels for lang in ("en", "nl")):
                    self.issue(loc, "Supply English or Dutch text.")
                for lang, label in labels.items():
                    self.string(lang, loc, pattern=re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]+)*"))
                    self.string(label, f"{loc}.{lang}")
        if "source_values" in record:
            self.mapping(record["source_values"], path + ".source_values")
        operations = self.harvest_operations(record.get("harvest_operations", []), path + ".harvest_operations")
        if "products" in record or operations:
            self.products(record.get("products", []), path + ".products", operations)
        if "habitat" in record or runtime:
            self.habitat(record.get("habitat"), path + ".habitat", runtime)
        if "guild" in record or runtime:
            self.string(record.get("guild"), path + ".guild", GUILDS if runtime else None, CODE)
        if "dispersal_class" in record or runtime:
            self.string(record.get("dispersal_class"), path + ".dispersal_class", DISPERSAL)
        if "competition_weight" in record or runtime:
            self.number(record.get("competition_weight"), path + ".competition_weight", positive=True)
        for key in ("domestication_tier", "aquaculture_tier"):
            if key in record or (runtime and key == "domestication_tier"):
                self.number(record.get(key), f"{path}.{key}", 0, 3, integer=True)
        if "dependencies" in record:
            self.dependencies(record["dependencies"], path + ".dependencies", record.get("id"), ids, guilds)
        if "legacy" in record:
            legacy = self.mapping(record["legacy"], path + ".legacy", LEGACY_FIELDS)
            for key, item in legacy.items():
                loc = f"{path}.legacy.{key}"
                if key == "Req_Min_Score":
                    self.number(item, loc, 0, 1)
                elif key == "Req_Guild" and isinstance(item, str) and item != "NONE":
                    options = (set(GUILDS) | runtime_ids) if runtime else guilds | ids
                    tokens = item.split("|")
                    for code in tokens:
                        self.string(code, loc, options)
                    if record.get("id") in tokens or len(set(tokens)) != len(tokens):
                        self.issue(loc, "Use distinct targets other than the species itself.")
                else:
                    self.string(item, loc)


_BENCH_PARAMETERS = {
    "min_slope_deg": (0, 90), "max_slope_deg": (0, 90), "min_soil_depth_m": (0, None),
    "area_fraction": (0, 1), "prepared_slope_deg": (0, 90),
}
_WATER_SEASON_PARAMETERS = {"water_minimum_temperature_c": (-273.15, None), "water_growing_quarters": (1, 4)}
_MODE_RULES = {
    "reference_portfolio": {},
    "highland_land_treatments": {},
    "pulse_rotation": {"area_fraction": (0, 1)},
    "existing_fields": {"area_fraction": (0, 1)},
    "grazing_dairy": {"forage_dry_matter_fraction": (0.001, 1)},
    "irrigated_bench": {**_BENCH_PARAMETERS, **_WATER_SEASON_PARAMETERS, "moisture": (0, 1),
                        "minimum_gravity_head_m": (0, None), "irrigation_demand_l_s_per_ha": (0.001, None),
                        "conservative_diversion_fraction": (0, 1), "upper_diversion_fraction": (0, 1)},
    "seasonal_flood_recession": {"max_quarters_after_peak": (1, 3), "max_discharge_fraction_of_peak": (0, 1),
                                 "default_minimum_temperature_c": (-273.15, None), "days_per_quarter": (1, 92), "moisture": (0, 1)},
    "controlled_wetland": {**_WATER_SEASON_PARAMETERS, "max_slope_deg": (0, 90), "max_salinity": (0, 1),
                           "moisture": (0, 1), "conservative_control_fraction": (0, 1), "upper_control_fraction": (0, 1)},
}
_TREATMENT_RULES = {
    "existing_fields": {"area_fraction": (0, 1)},
    "drained_bench": _BENCH_PARAMETERS,
    "raised_beds": {"max_slope_deg": (0, 90), "min_soil_depth_m": (0, None), "min_waterlogging": (0, 1),
                    "max_salinity": (0, 1), "area_fraction": (0, 1), "prepared_slope_deg": (0, 90), "moisture_cap": (0, 1)},
}


def validate_production_modes(registry):
    validator = Validator()
    ident = re.compile(r"[a-z][a-z0-9_]*")
    root = validator.mapping(registry, "registry", {"format_version", "modes"}, ("format_version", "modes"))
    validator.number(root.get("format_version"), "registry.format_version", 1, 1, integer=True)
    modes = validator.mapping(root.get("modes"), "modes")
    baseline = modes.get("baseline")
    if not isinstance(baseline, dict) or baseline.get("rule") != "reference_portfolio":
        validator.issue("modes.baseline", "A reference portfolio baseline is required.")

    def parameters(row, path, rule_options):
        rule = row.get("rule")
        validator.string(rule, path + ".rule", rule_options)
        if not isinstance(rule, str) or rule not in rule_options:
            return
        bounds = rule_options[rule]
        values = validator.mapping(row.get("parameters", {}), path + ".parameters", bounds, bounds)
        for key, (low, high) in bounds.items():
            if key in values:
                validator.number(values[key], f"{path}.parameters.{key}", low, high,
                                 integer=key in {"max_quarters_after_peak", "days_per_quarter", "water_growing_quarters"})
        low, high = values.get("min_slope_deg"), values.get("max_slope_deg")
        if type(low) in (int, float) and type(high) in (int, float) and low > high:
            validator.issue(path + ".parameters", "Minimum slope exceeds maximum slope.")
        for kind in ("diversion", "control"):
            low, high = values.get(f"conservative_{kind}_fraction"), values.get(f"upper_{kind}_fraction")
            if type(low) in (int, float) and type(high) in (int, float) and low > high:
                validator.issue(path + ".parameters", f"Conservative {kind} fraction exceeds the upper fraction.")

    anchors = set()
    shared = {"name", "rule", "land_pool", "parameters"}
    labor_key = "annual_extra_labor_hours_per_ha"
    for mode_id, value in modes.items():
        path = f"modes.{mode_id}"
        validator.string(mode_id, path, pattern=ident)
        mode = validator.mapping(value, path, shared | {"documentation_anchor", "overlay", "land_treatments", "water_area_label",
                                                       "pulse_rotation_treatment", labor_key},
                                 ("name", "rule", "documentation_anchor", "overlay"))
        validator.string(mode.get("name"), path + ".name")
        anchor = mode.get("documentation_anchor")
        validator.string(anchor, path + ".documentation_anchor", pattern=ident)
        if isinstance(anchor, str):
            if anchor in anchors:
                validator.issue(path + ".documentation_anchor", "Duplicate guide anchor.")
            anchors.add(anchor)
        parameters(mode, path, _MODE_RULES)
        if mode.get("rule") in ("pulse_rotation", "existing_fields") and mode.get("land_pool") != "cultivable_fields":
            validator.issue(path + ".land_pool", "This mode uses existing cultivable fields.")
        if "pulse_rotation_treatment" in mode and mode.get("rule") != "highland_land_treatments":
            validator.issue(path + ".pulse_rotation_treatment", "Choose an existing-field treatment on a highland mode.")
        if mode.get(labor_key) is not None:
            validator.number(mode[labor_key], f"{path}.{labor_key}", 0)
        if mode_id == "baseline":
            continue
        if mode.get("rule") == "grazing_dairy":
            if mode_id != "upland_dairying" or mode.get("land_pool") != "marginal_upland":
                validator.issue(path + ".land_pool", "Upland dairying uses the marginal upland forage pool.")
            if mode.get("overlay") is not None or "land_treatments" in mode:
                validator.issue(path, "Dairying runs alongside crop modes and uses the livestock ledger.")
            continue
        if mode.get("rule") == "reference_portfolio":
            validator.issue(path + ".rule", "The reference portfolio rule belongs to the baseline mode.")
        overlay = validator.mapping(mode.get("overlay"), path + ".overlay", {"rgb", "note"}, ("rgb", "note"))
        validator.string(overlay.get("note"), path + ".overlay.note")
        rgb = validator.items(overlay.get("rgb"), path + ".overlay.rgb")
        if len(rgb) != 3:
            validator.issue(path + ".overlay.rgb", "Expected three color channels.")
        for index, channel in rgb:
            validator.number(channel, f"{path}.overlay.rgb.{index}", 0, 255, integer=True)
        if mode.get("rule") != "highland_land_treatments":
            if "land_treatments" in mode:
                validator.issue(path + ".land_treatments", "Land treatments require the highland land allocation rule.")
            validator.string(mode.get("land_pool"), path + ".land_pool", product_land_capabilities())
            if mode.get("rule") in ("irrigated_bench", "controlled_wetland"):
                validator.string(mode.get("water_area_label"), path + ".water_area_label")
            continue
        treatments = validator.mapping(mode.get("land_treatments"), path + ".land_treatments")
        if "pulse_rotation_treatment" in mode:
            rotation_id = mode["pulse_rotation_treatment"]
            validator.string(rotation_id, path + ".pulse_rotation_treatment", treatments)
            treatment = treatments.get(rotation_id) if isinstance(rotation_id, str) else None
            if isinstance(treatment, dict) and (treatment.get("rule") != "existing_fields" or treatment.get("land_pool") != "cultivable_fields"):
                validator.issue(path + ".pulse_rotation_treatment", "Rotation requires existing cultivable fields.")
        pools = set()
        if not treatments:
            validator.issue(path + ".land_treatments", "Supply at least one treatment.")
        for treatment_id, item in treatments.items():
            ref = f"{path}.land_treatments.{treatment_id}"
            validator.string(treatment_id, ref, pattern=ident)
            treatment = validator.mapping(item, ref, shared | {labor_key}, shared)
            validator.string(treatment.get("name"), ref + ".name")
            if treatment.get(labor_key) is not None:
                validator.number(treatment[labor_key], f"{ref}.{labor_key}", 0)
            pool = treatment.get("land_pool")
            validator.string(pool, ref + ".land_pool", product_land_capabilities())
            if isinstance(pool, str):
                if pool in pools:
                    validator.issue(ref + ".land_pool", "Treatments must use distinct source pools.")
                pools.add(pool)
            parameters(treatment, ref, _TREATMENT_RULES)
    return validator.issues


@lru_cache(maxsize=1)
def _load_production_mode_registry(_mtime_ns):
    registry = load_yaml(PRODUCTION_MODE_PATH.read_text(encoding="utf-8-sig"))
    issues = validate_production_modes(registry)
    if issues:
        raise ValueError("Invalid production mode registry: " + ", ".join(f"{i['path']} {i['message']}" for i in issues))
    return registry


def production_mode_registry():
    return _load_production_mode_registry(PRODUCTION_MODE_PATH.stat().st_mtime_ns)


def production_mode_labels(registry=None, *, crop_only=False):
    return {mode_id: item["name"] for mode_id, item in (registry or production_mode_registry())["modes"].items()
            if not crop_only or item["rule"] != "grazing_dairy"}


def validate(catalogue):
    validator = Validator()
    root = validator.mapping(catalogue, "catalogue", {"format_version", "source", "species", "resources"},
                             ("format_version", "source", "species", "resources"))
    if type(root.get("format_version")) is not int or root.get("format_version") != 1:
        validator.issue("format_version", "Expected catalogue format version 1.")
    validator.string(root.get("source"), "source")
    species_ids, all_ids, runtime_ids = set(), set(), set()
    guilds = set(GUILDS)
    records = []
    for collection in ("species", "resources"):
        for i, record in validator.items(root.get(collection), collection):
            ident = record.get("id") if isinstance(record, dict) else None
            path = f"{collection}.{ident if isinstance(ident, str) and CODE.fullmatch(ident) else i}"
            records.append((record, path, collection))
            if not isinstance(ident, str):
                continue
            if ident in all_ids:
                validator.issue(path + ".id", "Duplicate record identifier.")
            all_ids.add(ident)
            if collection == "species":
                species_ids.add(ident)
                if record.get("runtime") is True:
                    runtime_ids.add(ident)
                if isinstance(record.get("guild"), str):
                    guilds.add(record["guild"])
    if not runtime_ids:
        validator.issue("species", "At least one species must be enabled for the viewer.")
    for record, path, collection in records:
        validator.record(record, path, collection, species_ids, guilds, runtime_ids)
    return validator.issues


def require_valid(catalogue):
    issues = validate(catalogue)
    if issues:
        raise ValueError("\n".join(f"{item['path']}: {item['message']}" for item in issues))


def merge_submission(catalogue, submission):
    """Merge partial mappings by field and replace supplied lists in full."""
    if not isinstance(submission, dict) or type(submission.get("format_version")) is not int or submission["format_version"] != 1:
        raise ValueError("Expected contributor format_version 1.")
    if set(submission) - {"format_version", "submission", "species", "resources"}:
        raise ValueError("Unknown contributor document fields.")
    metadata = submission.get("submission", {})
    if not isinstance(metadata, dict) or any(not isinstance(value, str) for value in metadata.values()):
        raise ValueError("Expected text under submission metadata.")

    def merge(original, changes):
        for key, value in changes.items():
            if isinstance(value, dict) and isinstance(original.get(key), dict):
                merge(original[key], value)
            else:
                original[key] = deepcopy(value)

    result = deepcopy(catalogue)
    existing_groups = {record["id"]: group for group in ("species", "resources")
                       for record in result[group]}
    seen = set()
    for collection in ("species", "resources"):
        entries = submission.get(collection, [])
        if not isinstance(entries, list):
            raise ValueError(f"{collection} must be a list.")
        index = {record["id"]: record for record in result[collection]}
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not CODE.fullmatch(entry["id"]):
                raise ValueError(f"Each {collection} entry needs a valid id.")
            ident = entry["id"]
            if ident in seen:
                raise ValueError(f"Duplicate submission ID {ident}.")
            if existing_groups.get(ident, collection) != collection:
                raise ValueError(f"{ident} already belongs to {existing_groups[ident]}.")
            seen.add(ident)
            change = dict(entry)
            if "source_record" not in change and metadata.get("source"):
                change["source_record"] = metadata["source"]
            if ident in index:
                merge(index[ident], change)
            else:
                result[collection].append(deepcopy(change))
    if not seen:
        raise ValueError("The submission contains no records.")
    return result
