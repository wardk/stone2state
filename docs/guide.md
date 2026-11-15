# Guide

## 1. The project's core idea

**stone2state** is the working title for a world generator intended to support a sandbox RPG. It builds a world in connected layers: the shape of the land affects climate and rivers; those shape soils, vegetation, resources, and where people might live. The aim is for places to have reasons behind them, so exploring feels like discovering a world that existed before the player arrived.

The world begins in broad strokes and gains detail where a journey or story needs it. A river established on the world map should still be there when we look closely at a valley. The current prototype focuses mainly on geography and its consequences. Creatures, cultures, and much of the lived-in world remain open to creative input.

## 2. What someone sees and does

The intended experience is to travel through a world that invites curiosity. From a distance, you might see a mountain range, a river leading inland, or settlements along a coast. As you approach, those broad shapes become particular places: a pass through the mountains, a bend in the river, a sheltered harbour. You choose where to go and what to investigate, and the terrain affects those choices.

The world should also offer encounters that feel rooted in their surroundings. A creature, community, or route has a place in the landscape rather than appearing at random. This is the experience the project is working toward; **stone2state is currently a world generator, not a playable RPG**.

## 3. The world's layers

The world starts with its **physical shape**. Tectonic activity helps determine mountains and lowlands. Elevation influences temperature, rainfall, and where water flows. Rivers, lakes, climate, and geology then help determine soils, vegetation, and available resources. Each layer gives the next one a setting to respond to.

Those conditions create different possibilities for **life and settlement**. Some places can support dense plant growth or reliable food production; others are difficult to cross or live in. The generator uses these differences to estimate where people might settle and which routes between places might matter. It is beginning to sketch a human geography, but it does not yet give those places a full history or daily life.

Eventually, the same surroundings could help shape **creatures, cultures, and encounters**. A floating animal might belong to particular winds, climates, and food sources; people living near it might fear it, hunt it, depict it, or barely notice it. Those relationships are creative possibilities, not systems the project already generates. The goal is for each new layer to add character while remaining connected to the world beneath it.

## 4. How places get names

The generator first identifies a whole river, lake, mountain range, sea, landmass, or region, then gives that feature a local name. Behind the name is an invented linguistic tradition. Traditions are arranged in families: related ones inherit a small stock of ancestral name elements, but their sounds change along different paths. This produces recognisable relationships between names without making neighbouring traditions identical. Each tradition also has preferences for which sounds can sit together, where stress falls, how words are spelled, whether descriptive parts come before or after the main word, and which patterns it tends to use for different kinds of places. Neighbours may borrow words and reshape them to fit their own pronunciation. The result is a name built within a consistent tradition, rather than a random string of syllables.

The generator also makes a **familiar form** of each local name. It currently uses West Frisian as a reference: it can adapt an unfamiliar name to Frisian-like sounds and spelling, or sometimes translate its parts if their meaning is clear. Frisian also influences the sounds of invented traditions closest to a provisional “home” region. This gives someone approaching the world a few names that feel easier to read and remember, while allowing more distant names to feel less familiar. The home region and naming cultures are placeholders for now, not established parts of the world’s history.

## 5. How the world is generated

The generator begins with a seed: a number that lets it make the same world again. The normal launcher reads `world.toml` and generates a world **16,000 km from east to west and 10,000 km from north to south**, drawn as a grid of 25 km cells. Its eastern and western edges join, so you can keep travelling around it. At this scale, the generator can establish continents, mountains, climate, and major rivers without deciding the shape of every hillside or stream.

It then builds connected layers. The land influences wind, rain, and the flow of water. Water, climate, and rock help determine soil and vegetation. Those conditions affect food and resources, which in turn help explain where travel and settlement might be easier. Each layer passes something on to the next, so a place’s characteristics have causes that can be traced through the world.

The long-term design is to add finer detail when a region becomes relevant, while keeping its established coastline, mountains, and major rivers consistent. An early terrain refinement exists, but most local detail is still to come. Many current results describe **opportunities**, not completed events: a good harbour site is not yet a built port, and a promising route is not yet a road.

## 7. Tectonics and elevation

The world begins by dividing its surface into large plates. Each plate has **either continental or oceanic crust** and a direction of movement. Where plates meet, the generator distinguishes places where they push together, pull apart, or slide past one another. Colliding continental plates can raise mountain belts. Where two oceanic plates converge, one side forms a deep trench and the other can rise into a chain of volcanic islands.

The plates provide a broad structure, while additional variation forms uplands, basins, hills, and valleys. The resulting elevation determines which areas lie above sea level and where coastlines fall. Islands emerge wherever a separate piece of land rises above the water; the volcanic chain is one specific way the model creates them. Elevation also gives later layers slopes and barriers to respond to. Mountains affect rainfall, high ground directs water downhill, and steep terrain can make travel and settlement harder.

This is a model of **large-scale terrain**, not a simulation of plates moving through geological time. A mountain range or island chain on the 25 km map has a broad location and shape, but its individual peaks, cliffs, coves, and paths remain unresolved. Finer regional terrain can build on those established features.

## 8. Climate

Once the terrain is in place, the generator gives each part of the world a broad climate. **Latitude** provides the starting temperature: places near the equator are generally warmer than those near the poles. Higher ground is cooler, while the ocean moderates temperatures along nearby coasts. The model also estimates seasonal changes, which are stronger in many inland and high-latitude places than over the sea.

Rainfall depends on more than latitude. The generator sets broad prevailing wind patterns, supplies moisture over the ocean, and carries it across the map. Some moisture falls as rain along the way. When wind meets rising land, it can produce extra rain on the approach to a mountain range, leaving less moisture to travel beyond it. This helps create contrasts such as wet coasts and drier interiors.

The climate layer records average temperature, seasonal temperature range, prevailing wind, and annual and seasonal rainfall. Later layers use these conditions to work out where water gathers, what vegetation could grow, what food the land could produce, and how favourable a sailing direction might be. These are **long-term climate patterns**, not a forecast of individual storms or the weather on a particular day.

## 9. Water

The water layer starts with the terrain and climate established by the earlier layers. It works in this order:

1. **Find downhill routes.** The generator decides which neighbouring cell each piece of land drains into. These routes join as they travel downhill.
2. **Identify lakes.** Depressions in the terrain become lake candidates. Each lake is given one outlet, and water is routed through it towards that outlet. Lake placement comes from the shape of the land; the model does not yet check whether rainfall could keep every lake full.
3. **Gather water into watersheds.** Land that ultimately drains to the same outlet forms a watershed—the coloured areas in the map. The generator estimates runoff from annual and seasonal rainfall, then adds it together along the downhill routes. This gives each part of the network an estimated flow.
4. **Identify rivers.** Routes with enough flow and a large enough area draining into them become major rivers. The model also identifies smaller **secondary reaches** on the same network, provided their flow and seasonal reliability meet its thresholds. The thin branching lines in the map are these secondary reaches. They are connected parts of the drainage system, not rivers added separately afterward.
5. **Estimate floodplains and estuaries.** Beside sufficiently large rivers, the model estimates how much of a coarse map cell could be floodplain and how much might be underwater during high-flow seasons. This affects later estimates of soil, food production, and fishing habitat. Where a river enters the ocean, the model identifies a possible estuary and estimates its habitat area from the flow and coastal terrain. That contributes to fishing and access opportunities.

At 25 km resolution, this layer establishes **where water connects and roughly how much flows**. River bends, smaller streams, lake shores, flood boundaries, and estuary shorelines are not yet mapped in local detail.

## 10. Rock, sediment, and soil

This layer has two starting points in the generation sequence. **Bedrock** is assigned alongside the tectonic landscape, before climate and rivers. **Surface material and soil** are worked out later, once the generator knows the rainfall and drainage routes.

1. **Establish the rock beneath the ground.** The model divides plates into broad geological provinces and assigns kinds of rock, such as volcanic, sedimentary, or metamorphic rock. Plate boundaries can alter the neighbouring geology. Different rocks have different properties: some weather more readily, some supply different minerals, and some are harder to wear away.
2. **Wear down and move material.** Using rock type, slope, and runoff, the model estimates where erosion is more likely. It carries an abstract amount of loose material along the drainage routes and deposits more of it in flatter places and lakes. This helps distinguish exposed rock on steep ground from material collected lower down.
3. **Describe what soil forms from.** That surface material might be weathered rock in place, loose material from a slope, river sediment, a floodplain deposit, lake sediment, or volcanic material. Where a floodplain covers only part of a 25 km cell, the model applies its influence to that part rather than treating the entire cell as floodplain.
4. **Estimate mineral soil.** Finally, rock and surface material combine with climate and water to give the ground properties such as depth, sand, silt and clay content, mineral nutrient supply, drainage, water storage, acidity, and salinity. A steep ridge may have thin, rocky ground; a low area receiving sediment may have deeper soil with a different texture.

These are broad **mineral-soil conditions** that later layers use to estimate vegetation and food production. The model does not yet build living topsoil through plants, animals, and long-term ecological feedback, or show individual rock outcrops and soil patches at walking scale.

## 11. Vegetation

After climate, water, and mineral soil, the generator estimates the **natural vegetation a place could support**. It first works out how much of the year is warm enough for growth. Rainfall, seasonal dryness, soil water storage, nutrients, soil depth, acidity, and salinity then affect how much plants could grow. Rivers and floodplains can give a small area extra moisture without turning an entire 25 km cell into wet ground.

From these conditions, the model estimates yearly plant growth, standing biomass, and the proportions of trees, shrubs, grasses, and bare ground. It also estimates how prone the vegetation might be to burning. A **biome** is a broad name for the resulting pattern:

| Biome | Broad picture |
|---|---|
| **Open water** | Ocean or lake; aquatic plants are not yet described. |
| **Polar desert** | Extremely cold land with little potential growth, regardless of how much precipitation it receives. |
| **Tundra** | Cold land with a short growing season and little or no tree cover. |
| **Alpine tundra** | High, cold ground above broad tree-growing conditions. |
| **Cold desert** | Cold, dry land with sparse vegetation. |
| **Temperate desert** | Mild to warm land with very little available moisture. |
| **Hot desert** | Hot land with very little available moisture. |
| **Cold steppe** | Cool, fairly dry open country with more growth than a cold desert. |
| **Temperate grassland** | Predominantly open land; also the model’s default label where no more specific rule applies. |
| **Tropical savanna** | Warm, open land with relatively few trees. |
| **Boreal forest** | Cool land with enough moisture for substantial tree cover. |
| **Temperate woodland** | Moderate-temperature land with partial tree cover. |
| **Temperate forest** | Moderate-temperature land with denser tree cover. |
| **Tropical dry forest** | Warm, tree-covered land that is less moist than a rainforest. |
| **Tropical rainforest** | Warm, tree-covered land with high available moisture. |
| **Wetland** | Wet, poorly drained ground where waterlogging shapes the vegetation. |

These labels summarise potential conditions; two places called “temperate forest” may still differ in growth, soil, and tree cover. Nor does a forest label mean the land is presently untouched. The model has not yet added human clearing, individual plant species, fires, or ecological feedback that changes soil and climate over time. It gives future creatures and local landscapes a broad living setting to build on.

## 12. Food production

Natural vegetation tells us what might grow without cultivation. The food-production layer asks a different question: **what could people produce here if they used the land?** It estimates possibilities, not existing farms or harvests.

1. **Divide the land by use.** Each 25 km cell is split into shares suited to fields, wet-ground cultivation, marginal upland, and orchards, with a remaining unusable share. Slope, soil depth, stones, salinity, erosion risk, and persistent or seasonal wetness all affect that division. At coasts and lake shores, the generator counts the dry 1 km cells implied by the same shoreline rule used in local detail; water-covered area cannot be assigned to a land use. A cell can contain several kinds of land at once.
2. **Test production systems.** The current model considers grain, pulses, roots, fruit, and managed leafy browse or forage. They use different parts of the land: for example, roots can use some wet ground, fruit needs orchard ground, and browse can use marginal upland.
3. **Find what limits the yield.** For each system, the model checks temperature, growing-season length, plant-available moisture, mineral nutrients, slope, waterlogging, and salinity. The weakest condition sets its estimated gross yield. A valley may have deep soil but still be too cold for a crop; another may be warm but held back by salt or lack of water.

These estimates describe **environmental potential**, before anyone chooses crops, clears land, works it, stores food, or loses part of a harvest. A separate evaluator can combine the potential yields with a proposed land-use plan, technology, labour, food losses, and the dietary needs of different peoples to estimate how many could be supported. Those scenarios are provisional ways to explore consequences, not a record of who actually lives or farms there.

## 13. Resources

The resource layer gathers what earlier layers have established and asks: **what could this place offer to people?** It runs after food-production potential, drawing on bedrock, soil, climate, vegetation, water, terrain, and possible food yields.

1. **Read the environmental clues.** Rock and geological setting suggest mineral opportunities; vegetation suggests useful plant materials; water and coastlines suggest aquatic resources and ways to travel.
2. **Estimate each opportunity.** The model produces 39 fields, grouped here by what they describe:

   | Group | Resources and opportunities |
   |---|---|
   | **Metals and fuels** | Iron; coal; copper; tin; lead and zinc; precious metals; peat |
   | **Industrial minerals** | Salt; limestone or lime material; building stone; ordinary clay; ceramic-quality clay; refractory clay; construction sand; glassmaking silica; gypsum |
   | **Biological materials** | Construction timber; large straight timber; fuelwood; charcoal feedstock; woodland regrowth; tannins; resin, pitch and tar; fibre-crop suitability; dye potential |
   | **Water and aquatic** | Freshwater reliability; water-power potential; navigability; fishery potential; shellfish and coastal gathering |
   | **Land opportunities** | Arable suitability; pasture; meadow and hay; orchard suitability; perennial or vineyard-like crops; irrigation potential |
   | **Transport opportunities** | Sheltered harbour; estuarine access; mountain-pass potential |

3. **Allow regional differences.** Nearby places with similar broad conditions need not be identical. The model adds stable regional variation and occasional exceptional formations, giving later, finer maps a particularly promising area to investigate.

The overlap with food production is deliberate. **Arable and orchard suitability reuse the earlier layer's land shares and potential yields**; they are summaries for the resource catalogue, not new harvest calculations. Pasture and meadow-and-hay potential combine vegetation with suitable land, while perennial-crop and irrigation potential add other environmental considerations. These fields describe additional ways the land might be used, not food already being produced.

Most of these fields are **relative indicators of potential**, not measured quantities. The mineral associations are provisional worldbuilding rules: a strong copper signal is a reason to look more closely, not a discovered mine or proven reserve. Likewise, a sheltered harbour is a possible site, not a built port. The layer does not yet account for prospecting, ownership, extraction, trade, or whether anyone has the means or desire to use a resource.

## 14. Movement

The landscape offers different ways to move, even before anyone builds a road, bridge, ferry, or port. The movement models estimate where travel might be easier and which places might be connected.

1. **Cross land.** The generator estimates travel difficulty on foot, with pack animals, and by wagon. Steep slopes, wet or seasonally flooded ground, and dense trees or shrubs make a route harder. It also estimates how much an improved wagon route *could* help; that improvement has not been built.
2. **Follow or cross water.** Lakes and sufficiently navigable river routes offer possible inland-water travel. Rivers can also obstruct land movement. The model notes where conditions might favour a ford, ferry, or bridge, without placing one there.
3. **Sail between coasts.** The sailing layer finds a path across connected ocean cells between two coastal places. That path may cross open sea. Prevailing winds affect its relative difficulty, so the outward and return journeys can differ. Sheltered-harbour potential describes possible access at either end; it does not mean a port or vessel exists.

The next layers use these travel estimates to ask which population centres could reach one another. For now, a route is a **physical opportunity**, not a journey anyone has taken. Land travel costs are broad estimates, and the sailing result compares relative difficulty rather than giving a voyage time. Roads, vessels, currents, storms, seasonal winds, and political access are not yet simulated.

## 15. Population geography and networks

After estimating food, resources, and movement, the generator asks where a population **could be supported and connected**. It uses a shared reference food mix and technology rather than assuming which peoples live in each place.

1. **Estimate local support.** Potential food from land and water becomes a rough number of people a cell might support. Freshwater, temperature, workable ground, seasonal reliability, and hazards such as flooding or erosion can reduce that estimate. Fuel and dependable water also affect where denser settlement might be possible.
2. **Find promising centres.** The model looks for places that could serve their surroundings: productive districts, river mouths, lake shores, sheltered coasts, and possible crossings. Each candidate keeps a reason for its location. It is a plausible site, not yet an occupied town.
3. **Test connections and catchments.** The model checks which candidates could be linked by land, inland water, or sea, recording travel costs and obstacles. It estimates which centres could draw support from surrounding cells and leaves support **unassigned** where no centre can reach it economically.
4. **Develop a possible network.** Nearby centres can form local groups. The model then compares possible exchanges between groups, weighing market size, complementary resources, travel cost, reliability, and how suitable each route is for moving goods. Over several rounds, useful centres and links can reinforce one another. The result gives centres degrees of development and links levels of activity.

These rounds find a stable pattern; they do not represent years of history. The support figures are scenario estimates rather than a census, and an active link does not mean goods have travelled along it or that anyone built a road, port, or ship. A later settlement stage makes a provisional choice about which candidate centres are occupied.
