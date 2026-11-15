# General Brief: Hierarchical World Generator for a Sandbox RPG

## Purpose

Build a reusable procedural world-generation framework for a simulation-heavy sandbox RPG.

The generator should support many layers of the world, including eventually:

- tectonics
- elevation
- climate
- hydrology
- geology and resources
- soils
- vegetation
- settlements
- roads and transport networks
- population
- economy
- politics
- history
- local landscapes
- encounter-scale environments

The central requirement is that these layers form a **coherent hierarchy** rather than a collection of unrelated procedural generators.

The world must be able to exist at very large scale without being generated everywhere at maximum detail.

---

# Core Design Philosophy

The world should support:

> **coarse existence everywhere, detailed instantiation only where needed.**

A distant part of the world may exist only as broad structural information.

As it becomes relevant, it can be refined into increasingly detailed geography, settlements, networks, populations and local environments.

Refinement must add detail without contradicting what has already been established.

The system should therefore distinguish between:

- what is known structurally;
- what is simulated abstractly;
- what has been concretely generated;
- what has been modified by game history.

---

# Fundamental Principle: Hierarchical Generation

Generation should happen at multiple spatial levels.

Example:

```text
WORLD
  ↓
REGION
  ↓
LANDSCAPE
  ↓
LOCAL AREA
  ↓
ENCOUNTER
```

Approximate scales might be:

```text
World          50–100 km resolution
Region          5–20 km resolution
Landscape       0.5–2 km resolution
Local          50–200 m resolution
Encounter       1–10 m resolution
```

These values are guidelines rather than hard requirements.

Not every layer must use the same resolution hierarchy.

The important rule is:

> A child level inherits constraints from its parent and resolves them into more detail.

---

# Parent-to-Child Constraints

Every generated level must provide enough information for later refinement.

For example, a coarse region may establish:

```text
major river enters north edge
major river exits southwest edge
mountain belt runs NW–SE
western half is wetter
eastern half is upland
main settlement lies near river
major road connects east and west boundaries
```

A finer generator may choose:

- exact river bends;
- tributaries;
- hills;
- villages;
- forests;
- bridges;

but may not contradict the existing structural facts.

Generation should therefore behave more like:

```text
existing constraints
+ deterministic refinement
+ local variation
= detailed child state
```

than:

```text
generate a new random map
```

---

# Progressive Crystallization

Treat generation as progressive crystallization of an already-existing world.

A distant province might only have:

```text
population
climate
major terrain
political owner
major city
principal river
trade connections
```

When approached, it can resolve into:

```text
towns
villages
roads
river geometry
estates
forests
specific local actors
```

When entered, it may resolve further into:

```text
streets
buildings
shops
minor NPCs
local incidents
```

The detailed world should feel as though it was always there.

---

# Existence, Simulation and Instantiation Are Different

Do not conflate these concepts.

An object or region may:

### Exist

The world knows that it is there.

### Be simulated

Its broad state changes over time.

### Be instantiated

Its detailed internal structure currently exists.

Example:

A distant city may exist and have changing population, wealth and politics without yet having generated street geometry, shopkeepers or individual houses.

This distinction is central to scalability.

---

# Determinism

Procedural generation must be deterministic.

The same:

```text
world seed
+ object identity
+ parent identity
+ detail level
```

should generate the same result.

A useful conceptual pattern is:

```python
child_seed = deterministic_hash(
    world_seed,
    layer,
    parent_id,
    child_id,
    detail_level,
)
```

Do not rely on the order in which areas happen to be visited.

Travelling east first and west later must generate the same world as travelling west first and east later.

---

# Stable Identity

Important generated objects must have stable IDs independent of whether their detailed state is currently loaded.

Examples:

```text
region
river
settlement
road
estate
character
faction
geological feature
```

The world should be able to refer to an object before all of its detailed properties have been generated.

Avoid using transient array position as permanent identity.

---

# Procedural Baseline + Persistent Overrides

Whenever practical, do not store every generated detail permanently.

Instead distinguish:

```text
procedural baseline
+
persistent changes
```

Example:

A forest is deterministically generated.

If the player later clears half of it, store the change:

```text
forest_clearance = polygon / amount / event
```

rather than storing the entire unchanged baseline again.

The same principle can later apply to:

- roads;
- settlements;
- buildings;
- ownership;
- vegetation;
- infrastructure.

---

# World Topology

The world uses **cylindrical topology**.

This means:

- east–west wraps continuously;
- north–south does not wrap;
- the rectangular map has no meaningful eastern or western edge.

All layers must respect this.

A tectonic plate, river basin, climate system, road network, political state or migration pattern may cross the display seam.

Centralize topology logic.

Provide helpers such as:

```python
wrap_x(x)
delta_x(x1, x2)
distance(a, b)
neighbor(position, offset)
```

Individual generation layers should not implement their own incompatible wraparound logic.

The display seam is not part of the world.

---

# Coordinates and Units

Use consistent world coordinates.

Prefer real metric units:

```text
distance: metres / kilometres
elevation: metres
area: km² where appropriate
speed: km/day or equivalent simulation units
```

Avoid arbitrary game units where real units are practical.

Do not make the coordinate system itself dependent on a specific grid resolution.

A point at:

```text
x = 2,450 km
y = 1,820 km
```

remains the same place regardless of how much detail is currently generated there.

---

# Continuous Geography, Discrete Computation

Conceptually, geography should be continuous.

Features may be represented as:

```text
points
polylines
polygons
graphs
fields
```

Examples:

```text
town       → point / area
river      → polyline + network
road       → polyline + network
forest     → polygon / coverage field
province   → polygon
```

Internally, grids or cells may be used where useful for computation.

Do not expose the entire architecture as one giant permanent world grid.

Prefer:

> geometry for the conceptual world, grids for particular calculations.

---

# Layer Independence

Each layer should have a clear responsibility.

For example:

```text
tectonics
    ↓
elevation
    ↓
climate
    ↓
hydrology
    ↓
soils / vegetation
    ↓
human geography
```

Later layers may depend on earlier layers.

Earlier layers should not depend on game-specific later systems.

For example:

- geology should not know about cities;
- hydrology should not know about political borders;
- climate should not know about trade routes.

This keeps the generation pipeline reusable and understandable.

---

# Layer Interfaces

Other systems should query layers through stable interfaces.

Prefer:

```python
world.get_elevation(position)
world.get_temperature(position, date)
world.get_precipitation(position)
world.get_watershed(position)
world.get_soil(position)
world.get_population_density(position)
```

rather than:

```python
world.grid[y][x].climate.rainfall
```

The internal implementation may change later.

Callers should not need to know whether the answer came from:

- a coarse field;
- a detailed generated region;
- interpolation;
- procedural regeneration;
- stored overrides.

---

# Dependency Graph, Not One Giant Generator

Do not build one monolithic `generate_world()` function containing every step.

Treat world generation as a dependency graph.

Example:

```text
TOPOLOGY
    ↓
TECTONICS
    ↓
ELEVATION
   ↙   ↘
CLIMATE HYDROLOGY
    ↓       ↓
VEGETATION / SOILS
        ↓
HUMAN GEOGRAPHY
```

A layer should declare:

- inputs;
- outputs;
- spatial level;
- generation parameters;
- dependencies.

This will allow individual layers to evolve independently.

---

# Coarse First

Generate broad structure before detail.

For any layer:

```text
large-scale structure
→ regional structure
→ local variation
```

Do not allow high-frequency procedural noise to determine large-scale geography.

Examples:

Mountains:

```text
tectonic belt
→ mountain range
→ individual ridges
→ local slopes
```

Rivers:

```text
continental watershed
→ major river
→ tributaries
→ streams
```

Human settlement:

```text
population region
→ town network
→ villages
→ individual buildings
```

---

# Topology Before Geometry

At coarse levels, relationships are often more important than exact shapes.

The world may know:

```text
River A flows through Region B into Sea C.
Road X connects City D to City E.
Province F borders Province G.
```

before exact detailed geometry exists.

Therefore preserve a distinction between:

### Topology

What connects to what.

### Geometry

Exactly where it goes.

Detailed geometry may be generated later while preserving established topology.

---

# Geography Should Generate Networks

Roads, rivers, trade routes and similar systems should not merely be painted onto maps.

Represent network-like features as graphs.

Example:

```text
nodes:
    towns
    junctions
    bridges
    passes
    ports

edges:
    roads
    navigable rivers
    sea routes
```

Each edge may additionally have continuous geometry for rendering.

This supports:

- pathfinding;
- travel;
- trade;
- strategic chokepoints;
- hierarchical refinement.

---

# Spatial Level of Simulation

Spatial generation detail and simulation detail should reinforce one another.

Example:

```text
Distant world
    coarse geography
    coarse simulation

Current region
    detailed geography
    daily simulation

Immediate surroundings
    local geography
    individual simulation
```

Do not require high-resolution simulation simply because high-resolution geometry could theoretically be generated.

---

# Temporal Level of Simulation

World systems should also support different update frequencies.

Example:

```text
world-scale        monthly / seasonal
regional           weekly
local              daily / hourly
encounter          seconds
```

The world should not iterate over every entity at every tick.

Prefer scheduled events and appropriate aggregation.

Spatial and temporal LOD should be treated as complementary design principles.

---

# Aggregate vs Individual Representation

Use aggregate simulation for populations that do not need individual identity.

Example:

```text
town population: 8,400
```

rather than generating 8,400 persistent characters.

Individually instantiate only meaningful actors.

Potential categories:

```text
aggregate population
persistent notable individuals
temporary local individuals
```

Temporary individuals may become persistent if they become important.

This promotion pattern should be supported by later layers.

---

# History

Significant changes should create structured historical events.

Example:

```python
Event(
    date=...,
    type="bridge_destroyed",
    actors=[...],
    location=...,
    causes=[...],
    effects=[...],
)
```

History should be factual structured state.

Narrative text should be derived from it later.

This enables:

- world history;
- character memory;
- rumours;
- newspapers;
- political consequences;
- procedural storytelling.

---

# Explainability

Procedural results must be inspectable.

Whenever possible, retain or reconstruct meaningful components.

For elevation:

```text
base crust
tectonic uplift
regional relief
local relief
final elevation
```

For settlement attractiveness:

```text
fertile land
river access
road access
defensibility
trade potential
```

For road routing:

```text
distance
slope cost
river crossings
existing infrastructure
traffic demand
```

The development tools should be able to answer:

> Why is this here?

Opaque procedural generation is difficult to debug and balance.

---

# Debug Visualization

Every layer should eventually provide development overlays.

Examples:

```text
plate ownership
boundary type
elevation
temperature
rainfall
watersheds
flow accumulation
soil
vegetation
population
settlement attraction
road cost
political control
```

Debugging views are a first-class requirement, not an afterthought.

The browser frontend is particularly suitable for this.

---

# Browser + Python Architecture

Use:

```text
Python
    world generation
    simulation
    rules
    persistence

Browser
    map visualization
    inspection
    text-heavy interface
    controls
```

Initially, generated state may be exported as JSON.

Later this can evolve into a local API or WebSocket interface if required.

The Python core must remain usable without the browser.

The browser must not become authoritative for simulation state.

---

# Performance Philosophy

Do not pre-generate the entire world at maximum resolution.

Scale through:

- hierarchical generation;
- lazy instantiation;
- aggregation;
- deterministic regeneration;
- caching;
- spatial indexing;
- scheduled simulation.

Optimize measured bottlenecks rather than designing prematurely around hypothetical performance issues.

Python is the intended implementation language for world generation and simulation unless profiling demonstrates a concrete need to optimize a particular subsystem.

---

# Caching

Generated detail may be cached when useful.

A cache is not necessarily authoritative persistent state.

The system should be able to discard procedural detail and reconstruct it from:

```text
seed + parent constraints + stored modifications
```

where practical.

This allows the world to remain very large without unbounded memory usage.

---

# Chunk Boundaries

Detailed generation must not produce visible seams between neighboring chunks.

Neighboring areas must agree on shared constraints such as:

```text
river crossings
elevation edges
roads
coastlines
watershed structure
political boundaries
```

Generation should avoid treating chunk borders as geographic features.

Use overlapping margins, shared boundary constraints, parent fields or another explicit seam-management strategy.

---

# Generation Order Must Not Matter

The final world must not depend on which chunk was generated first.

This is a critical requirement.

If regions A and B share a river:

```text
generate A then B
```

must produce the same shared geography as:

```text
generate B then A
```

Shared features should therefore derive from common parent state or stable feature identities rather than whichever child happened to instantiate them first.

---

# Configuration

Every layer should expose tunable parameters through explicit configuration objects.

Avoid scattered magic constants.

Example:

```python
WorldConfig
TectonicsConfig
ClimateConfig
HydrologyConfig
SettlementConfig
```

Configuration should be serializable where practical so generated worlds can record the parameters used to create them.

---

# Reproducibility

A saved world should record at minimum:

```text
world seed
generator version
configuration
persistent modifications
history/state required by simulation
```

Changing generation algorithms in future versions may otherwise change previously generated geography.

Plan for generator versioning from the beginning, even if migration logic comes later.

---

# Testing Principles

Each layer should have deterministic tests.

Important categories include:

### Reproducibility

Same seed and configuration produce the same output.

### Topology

Cylindrical wrap works consistently.

### Seam continuity

East–west world seam and internal chunk seams do not create artifacts.

### Refinement consistency

Detailed children respect parent constraints.

### Generation-order independence

Generating neighboring areas in different orders gives compatible results.

### Plausibility invariants

Examples:

```text
rivers flow downhill
roads connect their declared nodes
ocean cells are below sea level
settlements do not appear in impossible terrain
```

Do not attempt to test whether procedural worlds are aesthetically perfect through unit tests.

Use debug visualizations for that.

---

# Coding Style

Prefer clear, boring, inspectable code.

Use:

- dataclasses;
- type hints;
- named functions;
- explicit data;
- deterministic pure functions where possible;
- small modules;
- clear dependency boundaries.

Avoid:

- deep inheritance trees;
- hidden global state;
- metaprogramming;
- unnecessary frameworks;
- premature distributed processing;
- tightly coupling rendering and generation.

---

# Development Strategy

Build one layer at a time.

Each layer should produce something inspectable before moving to the next.

Suggested progression:

```text
1. topology
2. tectonics
3. elevation
4. climate
5. hydrology
6. vegetation / soils
7. human geography
8. roads / networks
9. history and simulation
10. local refinement
```

These are not rigid phases.

The architecture should permit revisiting earlier layers as later requirements become clearer.

---

# What Not to Build

Do not attempt to reproduce Earth scientifically.

This is a game-world generator.

The goal is:

- coherent causal structure;
- believable geography;
- useful gameplay consequences;
- interesting variation;
- explainability;
- scalability.

A simpler model with understandable results is preferable to a sophisticated model whose behaviour is difficult to control.

Likewise, do not simulate detail simply because it can be simulated.

Only add detail when it contributes to:

- player decisions;
- world coherence;
- emergent history;
- meaningful variation;
- atmosphere.

---

# Definition of Success

The broader world generator succeeds when a very large world can:

- exist everywhere at coarse resolution;
- continue simulated development without full instantiation;
- be explored without having been pre-generated in detail;
- resolve into increasingly rich geography as necessary;
- retain consistency with already established facts;
- preserve player- and simulation-caused changes;
- support multiple later gameplay systems from the same underlying world state.

The player should experience:

> a large world that appears to have existed independently of their presence,

without the computer actually having to simulate or store every metre and every inhabitant continuously.

---

# Architectural Summary

Use these principles throughout every layer:

1. **Coarse first, detail later.**
2. **Parent structure constrains child generation.**
3. **Existence does not imply instantiation.**
4. **Simulation detail depends on relevance.**
5. **Topology can exist before geometry.**
6. **Generation is deterministic.**
7. **Generation order must not matter.**
8. **Procedural baseline and historical modifications are separate.**
9. **World coordinates are stable across resolutions.**
10. **The cylindrical east–west seam does not exist geographically.**
11. **Layers communicate through explicit interfaces.**
12. **Every important generated outcome should be explainable.**
13. **Simulate consequences broadly and causes locally.**
14. **Do not generate or simulate detail that has no gameplay value.**

The overarching idea is:

> **The world should become more specific as the player approaches it, not come into existence when the player approaches it.**