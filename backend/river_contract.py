"""Sparse parent-river interfaces for deterministic regional refinement.

The contract fixes the 25 km graph and permits deterministic child crossings. Riverbed ranges
use local parent relief; water-level ceilings use the parent's depression-filled
surface, including shallow filled river corridors below the named-lake cutoff.
This is not a carved 5 km valley. Child routing selects crossing coordinates and
reports its route or failure separately.
"""
from __future__ import annotations

from dataclasses import asdict
import heapq

from .surface_classes import SURFACE_OCEAN


CONTRACT_VERSION = "parent-river-contract-4"
MIN_PARENT_DROP_M = 0.0
LAND_BED_FLOOR_ABOVE_SEA_M = 0.0
BED_PRECISION_TOLERANCE_M = 0.1


def _value(item, key):
    return item[key] if isinstance(item, dict) else getattr(item, key)


def _sea_level(world):
    config = world.config
    return (config["landscape_foundation"]["elevation"]["sea_level_m"]
            if isinstance(config, dict) else config.landscape_foundation.elevation.sea_level_m)


def _cell_id(address):
    return f"cell:{address[0]}:{address[1]}"


def _parent_connection(world, source, destination):
    """Validate a neighbouring parent graph link, including the wrapped seam."""
    width = world.topology.grid_width
    dx = (destination[0] - source[0]) % width
    if dx > width // 2:
        dx -= width
    dy = destination[1] - source[1]
    if max(abs(dx), abs(dy)) != 1:
        return None
    return {"dx_parent": dx, "dy_parent": dy, "wrapped_seam": bool(dx and
            abs(destination[0] - source[0]) > 1),
            "source_parent": list(source), "destination_parent": list(destination)}


def _local_relief_floor(world, address):
    x, y = address
    width, height = world.topology.grid_width, world.topology.grid_height
    return min(float(world.elevation.elevation_m[ny, nx % width])
               for ny in range(max(0, y - 1), min(height, y + 2))
               for nx in range(x - 1, x + 2))


def build_parent_river_contract(world):
    hydrology = getattr(world, "hydrology", None)
    if hydrology is None:
        return {"version": CONTRACT_VERSION, "nodes": [], "reaches": [], "lakes": [],
                "validation": {"hydraulic_status": "incomplete", "reason": "no_parent_hydrology"}}
    sea = float(_sea_level(world))
    parent_rivers = {(_value(node, "x_index"), _value(node, "y_index"))
                     for node in hydrology.river_nodes}
    segment_by_link = {}
    for segment in hydrology.river_segments:
        cells = [tuple(cell) for cell in _value(segment, "cells")]
        parent_rivers.update(cells)
        for source, destination in zip(cells, cells[1:]):
            segment_by_link[(source, destination)] = (segment.get("id") if isinstance(segment, dict)
                                                      else segment.id)
    lake_records = {_value(lake, "id"): (lake if isinstance(lake, dict) else asdict(lake))
                    for lake in getattr(hydrology, "lakes", [])}
    lake_ids = {int(lake_id) for row in hydrology.lake_id for lake_id in row if int(lake_id) >= 0}
    lake_ids.update(lake_records)
    missing_lake_metadata = sorted(lake_ids - lake_records.keys())
    nodes = {}
    filled_elevation = getattr(hydrology, "filled_elevation_m", None)

    def cell_node(address):
        node_id = _cell_id(address)
        if node_id not in nodes:
            x, y = address
            elevation = float(world.elevation.elevation_m[y, x])
            surface = getattr(hydrology, "surface_class_code", None)
            ocean = (int(surface[y, x]) == SURFACE_OCEAN if surface is not None
                     else elevation < sea)
            filled = (float(filled_elevation[y, x]) if filled_elevation is not None
                      else elevation)
            shallow_fill = max(0.0, filled - elevation) if not ocean else 0.0
            bed_min = elevation if ocean else _local_relief_floor(world, address)
            bed_max = sea if ocean else elevation
            nodes[node_id] = {
                "id": node_id, "kind": "ocean" if ocean else "land",
                "parent": [x, y], "terrain_elevation_m": elevation,
                "filled_surface_elevation_m": filled,
                "shallow_fill_depth_m": shallow_fill,
                "bed_min_m": bed_min, "bed_max_m": bed_max,
                "water_min_m": sea if ocean else max(bed_min, sea + LAND_BED_FLOOR_ABOVE_SEA_M),
                "water_max_m": sea if ocean else max(elevation, filled),
                "incoming_reach_ids": [], "outgoing_reach_ids": [],
            }
        return node_id

    def lake_node(lake_id):
        node_id = f"lake:{lake_id}"
        if node_id not in nodes:
            lake = lake_records.get(lake_id)
            level = float(lake["surface_elevation_m"]) if lake is not None else None
            depth = float(lake["max_depth_m"]) if lake is not None else None
            nodes[node_id] = {
                "id": node_id, "kind": "lake", "lake_id": lake_id,
                "surface_elevation_m": level,
                "bed_min_m": level - depth if level is not None else None,
                "bed_max_m": level,
                "water_min_m": level, "water_max_m": level,
                "incoming_reach_ids": [], "outgoing_reach_ids": [],
            }
        return node_id

    reaches = []
    invalid_connections = []

    def add_reach(source_id, destination_id, source_parent, destination_parent,
                  discharge, segment_id=None):
        reach_id = f"reach:{source_id}>{destination_id}"
        connection = _parent_connection(world, source_parent, destination_parent)
        if connection is None:
            invalid_connections.append({"reach_id": reach_id, "source_parent": list(source_parent),
                                      "destination_parent": list(destination_parent)})
        reach = {
            "id": reach_id, "source_node_id": source_id, "destination_node_id": destination_id,
            "source_parent": list(source_parent), "destination_parent": list(destination_parent),
            "parent_connection": connection, "crossing_policy": "deterministic_child_route",
            "parent_segment_id": segment_id,
            "discharge_m3_s": float(discharge), "minimum_drop_m": MIN_PARENT_DROP_M,
            "upstream_reach_ids": [], "downstream_reach_ids": [],
        }
        if connection is not None:
            source_bed = nodes[source_id]
            destination_bed = nodes[destination_id]
            if source_bed["bed_min_m"] is not None and destination_bed["bed_min_m"] is not None:
                reach["crossing_riverbed_range_m"] = [min(source_bed["bed_min_m"],
                                                          destination_bed["bed_min_m"]),
                                                     min(source_bed["bed_max_m"],
                                                         destination_bed["bed_max_m"])]
            else:
                reach["crossing_riverbed_range_m"] = [None, None]
        reaches.append(reach)
        nodes[source_id]["outgoing_reach_ids"].append(reach_id)
        nodes[destination_id]["incoming_reach_ids"].append(reach_id)

    height, width = hydrology.downstream_x.shape
    missing_downstream = []
    for source in sorted(parent_rivers, key=lambda address: (address[1], address[0])):
        x, y = source
        source_id = cell_node(source)
        dx, dy = int(hydrology.downstream_x[y, x]), int(hydrology.downstream_y[y, x])
        if not (0 <= dx < width and 0 <= dy < height):
            missing_downstream.append(list(source))
            continue
        destination = (dx, dy)
        lake_id = int(hydrology.lake_id[dy, dx])
        destination_id = lake_node(lake_id) if lake_id >= 0 else cell_node(destination)
        add_reach(source_id, destination_id, source, destination,
                  hydrology.discharge_m3_s[y, x], segment_by_link.get((source, destination)))
    for lake_id, lake in sorted(lake_records.items()):
        source = (int(lake["outlet_x"]), int(lake["outlet_y"]))
        destination = (int(lake["downstream_x"]), int(lake["downstream_y"]))
        if not (0 <= destination[0] < width and 0 <= destination[1] < height):
            missing_downstream.append(["lake", lake_id])
            continue
        source_id = lake_node(lake_id)
        destination_id = cell_node(destination)
        add_reach(source_id, destination_id, source, destination,
                  hydrology.discharge_m3_s[source[1], source[0]])

    reaches.sort(key=lambda reach: reach["id"])
    reach_by_id = {reach["id"]: reach for reach in reaches}
    for node in nodes.values():
        node["incoming_reach_ids"].sort()
        node["outgoing_reach_ids"].sort()
    for reach in reaches:
        reach["upstream_reach_ids"] = nodes[reach["source_node_id"]]["incoming_reach_ids"].copy()
        reach["downstream_reach_ids"] = nodes[reach["destination_node_id"]]["outgoing_reach_ids"].copy()

    indegree = {node_id: len(node["incoming_reach_ids"]) for node_id, node in nodes.items()}
    ready = [node_id for node_id, degree in indegree.items() if degree == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        node_id = heapq.heappop(ready)
        order.append(node_id)
        for reach_id in nodes[node_id]["outgoing_reach_ids"]:
            destination_id = reach_by_id[reach_id]["destination_node_id"]
            indegree[destination_id] -= 1
            if indegree[destination_id] == 0:
                heapq.heappush(ready, destination_id)
    cycle_nodes = sorted(node_id for node_id, degree in indegree.items() if degree > 0)

    required_min = {node_id: node["water_min_m"] for node_id, node in nodes.items()}
    permitted_max = {node_id: node["water_max_m"] for node_id, node in nodes.items()}
    for node_id in reversed(order):
        if required_min[node_id] is None:
            continue
        for reach_id in nodes[node_id]["outgoing_reach_ids"]:
            reach = reach_by_id[reach_id]
            downstream_min = required_min[reach["destination_node_id"]]
            if downstream_min is not None:
                required_min[node_id] = max(required_min[node_id],
                                            downstream_min + reach["minimum_drop_m"])
    for node_id in order:
        if permitted_max[node_id] is None:
            continue
        for reach_id in nodes[node_id]["outgoing_reach_ids"]:
            reach = reach_by_id[reach_id]
            destination_id = reach["destination_node_id"]
            if permitted_max[destination_id] is not None:
                permitted_max[destination_id] = min(
                    permitted_max[destination_id],
                    permitted_max[node_id] - reach["minimum_drop_m"],
                )
    water_conflicts = []
    water_precision_ambiguities = []
    riverbed_conflicts = []
    for node_id, node in sorted(nodes.items()):
        node["allowable_water_min_m"] = required_min[node_id]
        node["allowable_water_max_m"] = permitted_max[node_id]
        node["allowable_bed_min_m"] = node["bed_min_m"]
        node["allowable_bed_max_m"] = (min(node["bed_max_m"], permitted_max[node_id])
                                       if node["bed_max_m"] is not None and permitted_max[node_id] is not None
                                       else None)
        if (node["allowable_bed_min_m"] is not None and node["allowable_bed_max_m"] is not None and
                node["allowable_bed_min_m"] > node["allowable_bed_max_m"] + BED_PRECISION_TOLERANCE_M):
            riverbed_conflicts.append({"node_id": node_id,
                                       "minimum_bed_m": node["allowable_bed_min_m"],
                                       "maximum_bed_m": node["allowable_bed_max_m"]})
        if required_min[node_id] is not None and permitted_max[node_id] is not None:
            deficit = required_min[node_id] - permitted_max[node_id]
            if deficit > 1e-8:
                report = {"node_id": node_id, "required_min_m": required_min[node_id],
                          "permitted_max_m": permitted_max[node_id], "deficit_m": deficit}
                if deficit > BED_PRECISION_TOLERANCE_M:
                    water_conflicts.append(report)
                else:
                    water_precision_ambiguities.append(report)
    discharge_conflicts = []
    for node_id, node in sorted(nodes.items()):
        incoming = sum(reach_by_id[reach_id]["discharge_m3_s"]
                       for reach_id in node["incoming_reach_ids"])
        outgoing = sum(reach_by_id[reach_id]["discharge_m3_s"]
                       for reach_id in node["outgoing_reach_ids"])
        if node["outgoing_reach_ids"] and incoming > outgoing + max(0.05, incoming * 0.001):
            discharge_conflicts.append({"node_id": node_id, "incoming_m3_s": incoming,
                                        "outgoing_m3_s": outgoing})
    for reach in reaches:
        source = nodes[reach["source_node_id"]]
        destination = nodes[reach["destination_node_id"]]
        reach["source_allowable_bed_m"] = [source["allowable_bed_min_m"],
                                           source["allowable_bed_max_m"]]
        reach["destination_allowable_bed_m"] = [destination["allowable_bed_min_m"],
                                                destination["allowable_bed_max_m"]]
        reach["source_allowable_water_m"] = [source["allowable_water_min_m"],
                                             source["allowable_water_max_m"]]
        reach["destination_allowable_water_m"] = [destination["allowable_water_min_m"],
                                                  destination["allowable_water_max_m"]]
        reach["source_shallow_fill_depth_m"] = source.get("shallow_fill_depth_m", 0.0)
        reach["destination_shallow_fill_depth_m"] = destination.get("shallow_fill_depth_m", 0.0)
    hydraulic_status = ("infeasible" if cycle_nodes or invalid_connections or water_conflicts or
                        discharge_conflicts or missing_downstream else
                        "incomplete" if missing_lake_metadata or water_precision_ambiguities or
                        riverbed_conflicts else "feasible")
    lakes = []
    for lake_id in sorted(lake_ids):
        record = lake_records.get(lake_id)
        node = nodes.get(f"lake:{lake_id}")
        lakes.append({"id": lake_id,
                      "surface_elevation_m": record["surface_elevation_m"] if record else None,
                      "max_depth_m": record["max_depth_m"] if record else None,
                      "outlet_parent": [record["outlet_x"], record["outlet_y"]] if record else None,
                      "downstream_parent": [record["downstream_x"], record["downstream_y"]] if record else None,
                      "inlet_reach_ids": node["incoming_reach_ids"] if node else [],
                      "outlet_reach_ids": node["outgoing_reach_ids"] if node else [],
                      "outlet_discharge_m3_s": (reach_by_id[node["outgoing_reach_ids"][0]]["discharge_m3_s"]
                                                if node and node["outgoing_reach_ids"] else None)})
    return {
        "version": CONTRACT_VERSION, "parent_cell_km": world.topology.cell_width_km,
        "crossing_scope": "parent graph links fixed; deterministic 5 km routing selects crossing sequence",
        "bed_policy": "provisional land bed bounded by 3 × 3 parent relief and local terrain; lake bed by maximum depth; ocean bed by bathymetry",
        "water_level_policy": "land water from local bed floor to parent filled surface; shallow filled river cells may hold water above the raw terrain sample; lake and ocean levels fixed",
        "minimum_parent_link_drop_m": MIN_PARENT_DROP_M,
        "nodes": [nodes[node_id] for node_id in sorted(nodes)], "reaches": reaches, "lakes": lakes,
        "validation": {
            "hydraulic_status": hydraulic_status,
            "parent_node_count": len(nodes), "parent_reach_count": len(reaches),
            "shallow_filled_river_node_count": sum(
                node.get("shallow_fill_depth_m", 0.0) > 1e-9 for node in nodes.values()),
            "missing_lake_metadata_ids": missing_lake_metadata,
            "missing_downstream": missing_downstream,
            "invalid_parent_connections": invalid_connections,
            "cycle_node_ids": cycle_nodes,
            "water_level_conflicts": water_conflicts,
            "water_precision_ambiguities": water_precision_ambiguities,
            "riverbed_interval_conflicts": riverbed_conflicts,
            "bed_precision_tolerance_m": BED_PRECISION_TOLERANCE_M,
            "discharge_conflicts": discharge_conflicts,
            "scope": "Parent graph, approximate bed ranges and water-level intervals only; 5 km corridor and water budget are not certified.",
        },
    }
