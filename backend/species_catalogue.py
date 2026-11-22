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
GUILDS = ("CANOPY", "GROUND", "CROP_WILD", "AQUATIC", "HERB_SMALL", "HERB_LARGE",
          "PREDATOR", "DECOMPOSER", "ANOMALY")
DISPERSAL = ("LOCAL", "REGIONAL", "WIDE")
USES = ("human_food", "animal_feed", "material", "service")
PRODUCTION_MODES = {
    "baseline": "Rain-fed baseline",
    "irrigated_rice_terrace": "Irrigated rice terraces",
    "andean_bench": "Andean benches",
    "flood_recession": "Flood-recession cropping",
    "sluice_managed_fields": "Sluice-managed fields",
}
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
                           "legacy", "dispersal_class"}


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
    payload = {"source": catalogue["source"], "production_modes": PRODUCTION_MODES,
               "species": [], "production_species": []}
    for record in catalogue["species"]:
        if record.get("runtime"):
            destination = "production_species" if record.get("production_only") else "species"
            payload[destination].append(project(record))
    return payload


def runtime_bytes(catalogue):
    return json.dumps(runtime_payload(catalogue), ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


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
        result["products"] = record["products"]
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

    def products(self, value, path):
        seen = set()
        for i, entry in self.items(value, path):
            loc = f"{path}.{i}"
            required = ("id", "name", "part", "uses")
            fields = set(required) | {"form", "food_id", "resource_id", "production_system_ids",
                                      "land_capability_ids", "production_mode_ids", "intercrop_group", "measurements", "source_record"}
            product = self.mapping(entry, loc, fields, required)
            for key in ("id", "name", "part", "form", "source_record"):
                if key in product:
                    self.string(product[key], f"{loc}.{key}")
            ident = product.get("id")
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
                modes = set()
                for j, mode in self.items(product["production_mode_ids"], loc + ".production_mode_ids", nonempty=True):
                    ref = f"{loc}.production_mode_ids.{j}"
                    self.string(mode, ref, PRODUCTION_MODES)
                    if isinstance(mode, str):
                        if mode in modes:
                            self.issue(ref, "Duplicate production mode.")
                        modes.add(mode)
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
                self.measurement(measurement, f"{loc}.measurements.{j}")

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
        if "products" in record:
            self.products(record["products"], path + ".products")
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
