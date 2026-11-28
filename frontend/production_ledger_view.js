"use strict";

(function (root) {
  const human = typeof module !== "undefined" ? require("./production_population.js") : root.ProductionPopulation;
  const labels = {
    grain: "Grain", pulses: "Pulses", roots: "Roots and tubers", fruit: "Fruit",
    managed_leafy_browse_forage: "Managed forage", cultivable_fields: "Cultivable fields",
    wet_ground: "Wet ground", orchard_ground: "Orchard ground", marginal_upland: "Marginal upland",
  };
  const massBasis = {grain: "Dry grain", pulses: "Dry pulses", roots: "Fresh roots and tubers", fruit: "Fresh fruit", managed_leafy_browse_forage: "Fresh forage"};
  const format = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
  const plain = value => !Number.isFinite(value) ? "Unavailable" : value > 0 && value < 0.01 ? "<0.01" : format.format(value);
  const compactScales = [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "K"]];
  function n(value) {
    if (!Number.isFinite(value)) return plain(value);
    const scale = compactScales.find(([divisor]) => Math.abs(value) >= divisor * 0.999995);
    return scale ? `${format.format(value / scale[0])}${scale[1]}` : plain(value);
  }
  const pct = value => Number.isFinite(value) ? `${plain(value * 100)}%` : "Unavailable";
  const safe = value => String(value).replace(/[&<>"']/g, char => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char]));
  const rows = entries => `<dl class="ledger-values">${entries.map(([label, value]) => `<div><dt>${safe(label)}</dt><dd>${safe(value)}</dd></div>`).join("")}</dl>`;

  const factorColumns = ["Environmental input", "Tile value", "Rule", "Response"];

  function factorEntries(factors) {
    return factors.map(item => {
      const bounds = item.min === null ? `≤ ${n(item.max)}` : `${n(item.min)} to ${n(item.max)}`;
      const rule = item.rule ?? (item.scale === "linear" ? `${bounds}, optimum ${n(item.opt)} (linear)` : bounds);
      const unit = item.unit && Number.isFinite(item.value) ? ` ${item.unit}` : "";
      return [item.label, `${n(item.value)}${unit}`, rule, pct(item.score)];
    });
  }

  function factorsTable(factors) {
    if (!factors.length) return "";
    const headers = factorColumns.map(label => `<th scope="col">${safe(label)}</th>`).join("");
    const body = factorEntries(factors).map(([label, ...values]) =>
      `<tr><th scope="row">${safe(label)}</th>${values.map(value => `<td>${safe(value)}</td>`).join("")}</tr>`).join("");
    return `<div class="ledger-table"><table><thead><tr>${headers}</tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function harvestEntries(flow, feed) {
    return [
      ["Gross harvest", `${n(flow.hectares)} ha × ${plain(flow.yieldPerHa)} kg/ha = ${n(flow.gross)} kg/yr`],
      ...(flow.recovery ? [["Harvest-to-food recovery", `${pct(flow.edibleFraction)} recovered as food · ${n(flow.inedibleLoss)} kg left after food and feed recovery`],
        ["Recovery basis", flow.recovery.basis]] : [
        ["Inedible portion", `${pct(flow.edibleFraction)} usable · ${n(flow.inedibleLoss)} kg lost`],
        ["Processing", `${pct(flow.processing)} retained · ${n(flow.processingLoss)} kg lost`],
      ]),
      ...(flow.recoveredFeed ? [
        [flow.recoveredFeed.name, `Up to ${pct(flow.recoveredFeed.fraction)} of gross harvest · ${n(flow.recoveredFeed.kg)} kg dry feed recovered before storage · ${n(flow.recoveredFeed.labor)} h/year if all is used`],
        ["Feed recovery basis", flow.recoveredFeed.basis],
      ] : []),
      ["Storage", `${pct(flow.storage)} retained · ${n(flow.storageLoss)} kg lost`],
      [feed ? "Stored feed" : "Stored edible food", `${n(flow.stored)} kg/yr`],
      ...(feed ? [] : [["Stored food energy", `${n(flow.stored)} kg × ${plain(flow.energyDensity)} kcal/kg = ${n(flow.kcal)} kcal/yr`]]),
      ["Labor", `${n(flow.hectares)} ha × ${n(flow.laborPerHa)} h/ha = ${n(flow.labor)} h/yr`],
    ];
  }

  const isFeed = group => group.systemId === "managed_leafy_browse_forage";
  const candidateStatus = candidate => candidate.seedAvailable === false ? "Seed unavailable"
    : candidate.flow ? `${n(candidate.flow.hectares)} ha allocated` : candidate.score === null
    ? "Inputs unavailable" : candidate.score === 0 ? "Outside suitability limits" : "Eligible · no allocation";

  function candidateEntries(candidate, group) {
    const uses = candidate.product.uses.filter(use => use.kind === (isFeed(group) ? "animal_feed" : "human_food"));
    const effort = candidate.harvestEffort;
    return [
      ["Eligible land pool", labels[candidate.landClass]],
      ...(group.candidates.some(item => item.treatment?.id !== candidate.treatment?.id)
        ? [["Land treatment", candidate.treatment.label]] : []),
      ["Catalogue product", [candidate.product.name, candidate.product.part, candidate.product.form].filter(Boolean).join(" · ")],
      ...(candidate.product.nutrition ? [["Nutrition per edible kilogram", `${plain(candidate.nutrition.energy_kcal_per_edible_kg)} kcal · ${n(candidate.nutrition.protein_kg_per_edible_kg * 1000)} g protein · ${n(candidate.nutrition.fat_kg_per_edible_kg * 1000)} g fat · ${n(candidate.nutrition.fibre_kg_per_edible_kg * 1000)} g fibre`],
        ["Nutrition basis", candidate.product.nutrition.basis]] : []),
      ...(effort?.name ? [["Harvest operation", effort.name]] : []),
      ...(effort ? [["Harvest effort", `Tier ${effort.tier}${effort.defaulted ? " (default)" : ""} · ${n(effort.multiplier)}× base labor per hectare`]] : []),
      ...(effort?.basis ? [["Effort basis", effort.basis]] : []),
      ...(effort?.sharedOutputs.length ? [["Shared harvest outputs", `${effort.sharedOutputs.join(", ")} share the harvest and add no harvest labor. Their quantities are unestimated.`]] : []),
      ...(candidate.flow?.baseLaborPerHa != null ? [["Labor per hectare", `${n(candidate.flow.baseLaborPerHa)} h/ha × ${n(candidate.flow.effortMultiplier)} effort + ${n(candidate.flow.extraLabor)} h/ha mode labor = ${n(candidate.flow.laborPerHa)} h/ha`]] : []),
      ...(candidate.product.intercrop_group ? [["Mixed sowing", "Eligible crops in this seed mix divide the chosen grain hectares equally."]] : []),
      ...uses.flatMap(use => [["Consumer", use.consumer], ["Preparation", use.preparation], ["Access", use.access]].filter(([, value]) => value)),
      ...(candidate.source ? [["Catalogue source", candidate.source]] : []),
      ...(candidate.realm ? [["Catalogue realm", candidate.realm]] : []),
      ["Yield per hectare", candidate.score === null ? "Unavailable" : `${plain(candidate.reference ?? group.reference)} kg/ha × ${n(group.multiplier)} technology × ${pct(candidate.score)} suitability = ${plain(candidate.yieldPerHa)} kg/ha/yr`],
      ...(candidate.yieldMeasurement ? [["Reference harvest yield basis", candidate.yieldMeasurement.basis]] : []),
      ["Limiting factors", candidate.limits.join(", ") || candidateStatus(candidate)],
    ];
  }

  const groupLabel = group => [labels[group.systemId], group.rotationPhase].filter(Boolean).join(" · ");
  const budgetEntries = (group, mode) => group.flexibleHa !== undefined ? [
    ["Area used", `${n(group.flexibleHa)} ha from the shared land pools`],
    ["Generic harvest mass basis", massBasis[group.systemId]],
  ] : group.rotationPhase ? [
    ["Annualized area", `${n(group.budget)} ha in an average year across the two-year cycle.`],
  ] : mode ? [
    ["Budget", `${pct(group.modeShare)} of ${mode.rotation ? "the area available outside rotation" : "the scenario area"} = ${n(group.budget)} ha`],
    ["Unused budget", `${n(group.remaining)} ha`],
  ] : [
    ["Budget", `${pct(group.share)} of ${labels[group.genericPool].toLowerCase()} = ${n(group.budget)} ha`],
    ["Unused budget", `${n(group.remaining)} ha`], ["Generic harvest mass basis", massBasis[group.systemId]],
  ];
  const genericEntries = group => [
    ["Generic yield", `Exported gross yield × ${n(group.multiplier)} technology = ${plain(group.generic.yieldPerHa)} kg/ha/yr`],
    ...group.genericFactors.map(([label, value]) => [label, pct(value)]),
    ...harvestEntries(group.generic, isFeed(group)),
  ];

  function groupMarkup(group, mode) {
    const feed = isFeed(group);
    const active = group.candidates.filter(candidate => candidate.flow);
    const candidateSummary = active.length ? active.map(candidate => candidate.name).join(" + ")
      : group.catalogueMissing ? "No named product is authored. No generic harvest is available." : "No hectares allocated";
    const candidates = group.candidates.map(candidate => {
      return `<details class="ledger-candidate"${candidate.flow ? " open" : ""}>
        <summary><strong>${safe(candidate.name)} <small>${safe(candidate.id)}${mode?.treatments.length > 1 ? ` · ${safe(candidate.treatment.label)}` : ""}</small></strong><span>${safe(candidateStatus(candidate))}</span></summary>
        ${rows(candidateEntries(candidate, group))}
        ${candidate.flow ? rows(harvestEntries(candidate.flow, feed)) : ""}
        ${factorsTable(candidate.factors)}
      </details>`;
    }).join("");
    return `<details class="ledger-group">
      <summary><div><strong>${safe(groupLabel(group))}</strong><small>${safe(candidateSummary)}</small></div><span>${group.flexibleHa === undefined
        ? `${safe(n(group.budget - group.remaining))} / ${safe(n(group.budget))} ha` : `${safe(n(group.flexibleHa))} ha`}</span></summary>
      <div class="ledger-group-body">
        ${rows(budgetEntries(group, mode))}
        ${mode ? "" : `<details class="ledger-candidate"><summary><strong>Generic comparison</strong><span>${safe(n(feed ? group.generic.stored : group.generic.kcal))} ${feed ? "kg feed/yr" : "kcal/yr"}</span></summary>
          ${rows(genericEntries(group))}
        </details>`}
        ${candidates}
      </div>
    </details>`;
  }

  function inputsNotice(ledger) {
    const unavailable = ledger.groups.flatMap(group => group.candidates.filter(candidate => candidate.score === null));
    return unavailable.length ? `Inputs are unavailable for ${unavailable.map(candidate => candidate.name).join(", ")}. The catalogue total uses candidates with complete inputs.` : "";
  }

  const mastNote = "The reference is a provisional low-mast proxy. The livestock calculation limits mast access and requires supplementary grain.";
  const mastSource = "https://doi.org/10.2478/fsmu-2023-0002";
  const mastYield = mast => mast.mastKg === null ? "Unavailable" : `${n(mast.mastKg)} kg/yr`;

  function mastEntries({mast, usedHa}) {
    return [
      ...(mast.product?.uses.filter(use => use.kind === "animal_feed").flatMap(use => [["Consumer", use.consumer], ["Access", use.access]].filter(([, value]) => value)) ?? []),
      ["Potential tree-covered area", `${n(mast.woodedHa)}${mast.woodedHa === null ? "" : " ha"}`],
      ["Conservative woodland retained", mast.retainedHa === null ? "Unavailable" : `max(0, ${n(mast.woodedHa)} wooded ha − ${n(usedHa)} cropped ha) = ${n(mast.retainedHa)} ha`],
      ["Mast formula", `${n(mast.retainedHa)} ha × ${pct(mast.score)} oak suitability × ${n(mast.mastReference)} kg/ha/yr`],
    ];
  }

  const modeNote = "Managed hectares are reserved from their source pools. The flexible rain-fed solver allocates the remaining area and accounts for the managed harvest, feed and labour in the same plan. Crop yield, losses, and labour use provisional food-system defaults. Construction labour is unestimated.";

  const guidePath = anchor => `../docs/production_modes.md#${anchor}`;
  const genericFallbackNote = "Generic crops can fill gaps where named crops for a production group have zero yield on a compatible land pool. Generic grazing livestock can use upland forage where the broad browse screen passes and named grazing stock is outside its habitat limits.";
  const rainfedNotes = [
    "Rain-fed hand cultivation, basic storage, mature orchards, and seed and stock access as selected. Yield, losses, labour, and energy density use provisional food-system values.",
    "Catalogue yield multiplies reference yield by the technology factor and the lowest environmental response. The crop rows show the response inputs and rules. On wet ground, the moisture estimate accounts for waterlogging.",
    "Eligible crops share the available hectares in each land pool. Crops, livestock, and fishing supply a complete diet within the annual labour allowance. Feed consumed by livestock comes from the same harvest. The generic comparison uses fixed allocations.",
    genericFallbackNote,
    "The crop totals cover terrestrial production. The diet includes eligible livestock and fishing. Clover and oak mast enter the feed account.",
  ];

  function scenarioAssumptions(ledger, method, modelVersion) {
    if (ledger.mapReference) return {
      notes: [ledger.caps
        ? "This export uses the published rain-fed catalogue with fixed production caps inside each land pool."
        : "The map uses the published rain-fed catalogue at the configured map technology. Crops can use the available area in each land pool, subject to crop eligibility, feed, and labour constraints.",
        ...(modelVersion === "reference-human-food-6" ? [genericFallbackNote] : [])],
      entries: modelVersion ? [["Model version", modelVersion]] : [],
    };
    if (ledger.reference) return {
      notes: ledger.caps ? [
        "Rain-fed uses compete for land within each pool's production cap. The model chooses the mix that feeds the most people within the labour allowance.",
        "Browse on cultivable fields uses a provisional yield of half the marginal-upland rate. Fishing can use up to the existing catch entitlement.",
        "The yield column shows eligible production potential. Land and labour are charged only to the selected plan. Each nutrient ceiling is calculated independently before labour.",
      ] : ["The map uses the exported crop portfolio, browse-fed meat, and accessible fisheries to estimate local food support."],
      entries: modelVersion ? [["Model version", modelVersion]] : [],
    };
    return ledger.mode
      ? {notes: [modeNote], entries: modeEntries(ledger.mode), guide: guidePath(ledger.mode.documentationAnchor)}
      : {notes: method?.length ? method : rainfedNotes, entries: [], guide: guidePath("baseline")};
  }

  function treatmentRule(treatment) {
    const p = treatment.parameters;
    const pctArea = p.area_fraction == null ? "" : `${pct(p.area_fraction)} of ${labels[treatment.source].toLowerCase()}`;
    if (treatment.rule === "existing_fields") return pctArea;
    if (treatment.rule === "raised_beds") {
      return `${pctArea} if slope ≤ ${n(p.max_slope_deg)}°, soil depth ≥ ${n(p.min_soil_depth_m)} m, waterlogging ≥ ${pct(p.min_waterlogging)}, and salinity ≤ ${n(p.max_salinity)}. Prepared slope ${n(p.prepared_slope_deg)}°. Moisture capped at ${n(p.moisture_cap)}.`;
    }
    return `${pctArea} with slope ${n(p.min_slope_deg)}–${n(p.max_slope_deg)}° and soil depth ≥ ${n(p.min_soil_depth_m)} m. Prepared slope ${n(p.prepared_slope_deg)}°.`;
  }

  function modeEntries(mode) {
    const entries = [
      ["Production scenario", mode.label], ["Area limit", `${n(mode.areaHa)} ha`],
    ];
    if (mode.rotation) {
      const {plantedHa, areaHa, pulse, companion, kcal, proteinKg, pulseKg, continuous} = mode.rotation;
      entries.push(["Pulse rotation", `${n(plantedHa)} ha in rotation of up to ${n(areaHa)} ha eligible for evaluation. The same ground alternates crops and is reserved once. Harvest and crop labor are annual averages.`]);
      if (plantedHa > 0) entries.push(["Rotation crops", `${pulse.name} for one year · ${companion.name} for one year`],
        ["Average harvest on rotated fields", `${n(kcal)} kcal/year · ${n(proteinKg)} kg protein/year · ${n(pulseKg)} kg stored pulses/year`],
        ["Same fields with the companion crop every year", `${n(continuous.kcal)} kcal/year · ${n(continuous.proteinKg)} kg protein/year · 0 kg pulses/year`]);
      else entries.push(["Rotation requirement", "Both a suitable pulse and a suitable grain or tuber with available seed are required."]);
      entries.push(["Soil response", "The rotation uses the existing crop yield rules. Soil fertility and yield changes from rotating crops are unestimated."]);
    }
    if (mode.rule === "pulse_rotation") return entries;
    if (mode.rule === "highland_land_treatments") {
      const screened = mode.treatments.find(item => item.rule === "raised_beds")
        ?? mode.treatments.find(item => item.rule === "drained_bench");
      if (screened) entries.push(["Tile terrain and soil", `${n(screened.slope)}° slope · ${n(screened.soilDepth)} m soil depth${screened.waterlogging == null ? "" : ` · ${pct(screened.waterlogging)} waterlogging · ${n(screened.salinity)} salinity`}`]);
      for (const treatment of mode.treatments) {
        const labor = treatment.extraLabor === null ? "Extra annual labor unestimated." : `Extra annual labor ${n(treatment.extraLabor)} h/ha.`;
        entries.push([treatment.label, `${n(treatment.plantedHa)} ha planted of ${n(treatment.areaHa)} ha screened · ${treatment.limit}. ${treatmentRule(treatment)} ${labor}`]);
      }
      return entries;
    }
    const p = mode.parameters;
    entries.push(["Source land pool", labels[mode.source]], ["Limiting factor", mode.limit]);
    if (mode.extraLabor !== null) entries.push(["Extra annual labor", `${n(mode.extraLabor)} h/ha`]);
    if (mode.rule === "existing_fields") {
      entries.push(["Existing fields", `${n(mode.treatments[0].plantedHa)} ha planted under the ${treatmentRule(mode)} limit. Planted hectares are reserved from rain-fed production.`]);
    } else if (mode.rule === "irrigated_bench") {
      entries.push(["Terrain screen", `${n(mode.slope)}° tile-scale slope and ${n(mode.soilDepth)} m soil depth. ${treatmentRule(mode)}`],
        ["Buildable upland proxy", `${n(mode.terrainHa)} ha`]);
    } else if (mode.rule === "controlled_wetland") {
      entries.push(["Freshwater and terrain screen", `${n(mode.slope)}° tile-scale slope · salinity index ${n(mode.salinity)}. Limits of ${n(p.max_slope_deg)}° and ${n(p.max_salinity)} salinity, with seasonal channel flow.`],
        ["Screened wet-ground area", `${n(mode.terrainHa)} ha within the floodplain and wet-ground pools.`],
        ["Cattail starch proxy", "The ledger uses fresh rhizome equivalents and provisional root-crop defaults for yield, losses, and calories."]);
    } else {
      entries.push(["Potential exposed area", `${n(mode.exposedHa)} ha from the smaller of floodplain and seasonal inundation fractions, capped by wet ground for allocation.`],
        ["Hydraulic recession window", `${n(mode.windowDays)} days. Up to ${p.max_quarters_after_peak} consecutive quarters of ${p.days_per_quarter} days after peak flow, each with discharge at most ${pct(p.max_discharge_fraction_of_peak)} of peak. Default minimum temperature ${n(p.default_minimum_temperature_c)}°C, with crop overrides shown below.`]);
      if (mode.discharge.length) {
        entries.push(["Seasonal discharge", `${mode.discharge.map(n).join(" / ")} m³/s`],
          ["Seasonal temperature", `${mode.temperatures.map(n).join(" / ")} °C`]);
      }
    }
    if (mode.water) {
      const {conservativeHa, upperHa, conservativeSource, upperSource, window, exposure, duration, reason} = mode.water;
      const windowText = item => `${n(item.flow)} m³/s minimum quarterly flow · quarters ${item.quarters.map(index => index + 1).join(", ")}`;
      const sourceText = item => `${windowText(item)} · source cell ${item.x}, ${item.y} · ${item.local ? "in-cell channel, head unresolved" : `${n(item.head)} m coarse elevation difference`}`;
      const caseLabel = mode.waterCase === "upper" ? "Upper estimate" : mode.waterCase === "manual" ? "Manual override" : "Conservative estimate";
      entries.push(["Water case used", `${caseLabel} · ${n(mode.waterHa)} ha before the terrain cap`],
        ["Estimated workable area", `${n(conservativeHa)} ha conservative · ${n(upperHa)} ha upper. ${reason}.`],
        ["Water season screen", `${p.water_growing_quarters} consecutive quarters with mean temperature at least ${n(p.water_minimum_temperature_c)}°C and positive flow.`],
        ["Water estimate scope", "Provisional 25 km screening. Intake and drainage routes require finer terrain. Water withdrawals are estimated independently for each cell."]);
      if (mode.rule === "irrigated_bench") {
        entries.push(["Conservative water source", conservativeSource ? sourceText(conservativeSource) : "None with qualifying head"],
          ["Upper water source", upperSource ? sourceText(upperSource) : "No qualifying source"],
          ["Irrigation proxy", `${pct(p.conservative_diversion_fraction)} or ${pct(p.upper_diversion_fraction)} of minimum growing-window flow at ${n(p.irrigation_demand_l_s_per_ha)} L/s per hectare. Conservative requires an upstream channel cell at least ${n(p.minimum_gravity_head_m)} m higher.`]);
      } else {
        if (window) entries.push(["Freshwater window", windowText(window)], ["Flood exposure", `${pct(exposure)} of floodplain seasonally inundated · ${pct(duration)} mean overbank response`]);
        entries.push(["Sluice control proxy", `${pct(p.conservative_control_fraction)} of screened ground reduced by inundated share and mean overbank response, or ${pct(p.upper_control_fraction)} in the upper case.`]);
      }
      if (mode.waterCase === "manual") entries.push([mode.rule === "irrigated_bench" ? "Assumed irrigable hectares" : "Assumed sluice-controlled hectares", `${n(mode.waterHa)} ha`]);
    }
    return entries;
  }

  const populationNote = "Both trial diets use the reference human, baseline technology, and the same fishing entitlements. The fixed generic comparison includes browse-fed meat. The catalogue trial debits livestock grain from human food.";
  const people = result => result ? `${n(Math.floor(result.population + 1e-8))} people` : "Unavailable";

  function populationConstraint(result) {
    if (!result) return "Unavailable";
    if (result.population <= 0) {
      return result.missingNutrients.length ? `No usable supply for ${result.missingNutrients.join(", ")}.`
        : "The solver found no feasible positive population under these food and labor constraints.";
    }
    const labels = result.bindingNutrients.map(key => key.split(":")[1].replaceAll("_", " "));
    if (result.laborCapacityUtilization >= 1 - 1e-8) labels.push("food labor");
    return labels.length ? labels.join(", ") : "Food supply";
  }

  function populationEntries(population, mode) {
    const {generic, grounded} = population;
    const entries = [
      [population.legacyWorld ? "Legacy map support" : "Map reference support", Number.isFinite(population.worldPeople) ? `${n(population.worldPeople)} people` : "Unavailable"],
      ["Fixed generic food support", people(generic)],
      ["Lore-grounded population support", people(grounded)],
      ["Seed and stock access", population.seedNote],
    ];
    if (population.error) entries.push(["Solver status", population.error]);
    else {
      entries.push(["Generic solver constraints", populationConstraint(generic)],
        ["Lore-grounded solver constraints", populationConstraint(grounded)]);
    }
    if (generic && grounded) {
      entries.push(["Stored fish in the catalogue trial", `${n(population.fishKg)} kg/year`]);
      if (mode) entries.push(["Managed hectares reserved", Object.entries(population.managedPools).map(([pool, hectares]) => `${n(hectares)} ha from ${labels[pool].toLowerCase()}`).join(" · ") || "0 ha"],
        [population.flexibleRainfed ? "Flexible rain-fed plan on remaining land" : "Fixed rain-fed plan on remaining land",
          `${n(population.rainfedHa)} ha planted · ${n(population.rainfedKcal)} stored kcal/year`]);
    }
    return entries;
  }

  const foodColumns = ["Stored edible food (kg/year)", "Generic food", "Lore-grounded food"];
  const foodEntries = population => (population.foods ?? []).map(([label, generic, grounded]) => [label, n(generic), n(grounded)]);
  const livestockColumns = ["Product", "Feed used (kg/year)", "Gross harvest (kg/year)", "Stored food (kg/year)", "Labor (h/year)"];
  const feedLabels = {acorns: "oak mast", forage: "stored forage", grain: "stored grain", recovered: "recovered dry feed"};
  const livestockEntries = population => (population.livestock?.outputs ?? []).map(output => [
    `${output.name} (${output.speciesId})`,
    Object.entries(output.feed).filter(([, kg]) => kg > 0).map(([id, kg]) => `${n(kg)} ${feedLabels[id]}`).join(" · "),
    output.dairy ? `${n(output.gross)} milk` : n(output.gross), n(output.edible), n(output.labor),
  ]);
  const livestockOptionColumns = ["Livestock tested", "Grain diverted (kg/year)", "Recovered feed (dry kg/year)", "Diet support (people)"];
  const livestockOptionEntries = population => (population.livestockOptions ?? []).map(option => [
    `${option.names.join(" + ") || "No livestock"}${option.selected ? " · selected" : ""}`,
    n(option.grainUsed), n(option.recoveredFeedUsed ?? 0), n(Math.floor(option.population + 1e-8)),
  ]);
  function livestockNotes(population) {
    const {livestock} = population;
    const entries = [["Grain diverted from human food", `${n(livestock.grainUsed)} kg/year`]];
    if (livestock.recoveredFeedAvailable > 0) {
      const sources = new Map();
      for (const {name, kg} of livestock.recoveredFeed) sources.set(name, (sources.get(name) ?? 0) + kg);
      entries.push(["Shared recoverable feed", `${n(livestock.recoveredFeedAvailable)} dry kg/year available · ${n(livestock.recoveredFeedUsed)} used · ${n(livestock.recoveredFeedAvailable - livestock.recoveredFeedUsed)} unused`],
        ["Feed sources", [...sources].map(([name, kg]) => `${name} (${n(kg)} dry kg/year)`).join(" · ")]);
    }
    if (population.genericMeat) entries.push(["Generic browse-fed meat", `${n(population.genericMeat.edible)} kg/year from ${n(population.genericMeat.hectares)} ha`]);
    for (const output of population.livestock.outputs) {
      if (output.dairy) continue;
      entries.push([output.effort.name, `${pct(output.suitability)} habitat suitability · ${pct(output.conversion)} feed-to-gross-meat conversion · tier ${output.effort.tier}${output.effort.defaulted ? " (default)" : ""} · ${n(output.feedLabor)} h feed labor + ${n(output.stockLabor)} h stock labor/year. ${output.effort.basis ?? ""}`]);
      entries.push([`${output.name} after losses`, `${n(output.gross)} kg gross × ${pct(output.edibleFraction)} edible × ${pct(output.processing)} processing survival × ${pct(output.storage)} storage survival = ${n(output.edible)} kg/year`]);
      if (output.effort.sharedOutputs.length) entries.push(["Shared harvest outputs", `${output.effort.sharedOutputs.join(", ")} · quantities unestimated`]);
    }
    const option = population.dairyOption;
    if (option) {
      const dairy = option.dairy;
      const selected = population.livestock.outputs.some(output => output.kind === option.kind);
      entries.push(
        [dairy.mode, selected ? "Selected for this diet. Uses the same forage pool as meat sheep." : "Tested as an alternative to meat sheep."],
        ["Forage and flock", `${n(dairy.forageHa)} effective forage ha · ${n(option.feed.forage)} kg stored forage × ${pct(dairy.dryMatterFraction)} dry matter = ${n(dairy.forageDryKg)} kg dry matter/year. At ${n(dairy.annualFeedKgPerEwe)} kg per ewe per year, this supports ${n(dairy.ewes)} ewe equivalents.`],
        ["Milk and cheese", `${n(dairy.ewes)} ewes × ${n(dairy.milkKgPerEwe)} kg milk per ewe after suckling = ${n(option.gross)} kg milk/year. That milk × ${pct(option.recovery)} cheese recovery × ${pct(option.storage)} storage survival = ${n(option.edible)} kg stored cheese/year.`],
        ["Stored dairy nutrition", `${n(dairy.fatKg)} kg fat · ${n(dairy.proteinKg)} kg protein · ${n(option.kcal)} kcal/year.`],
        ["Dairy labor", `${n(option.feedLabor)} h forage labor + ${n(option.stockLabor)} h flock, milking and cheesemaking labor at ${n(dairy.laborHoursPerEwe)} h per ewe before effort tier ${option.effort.tier}.`]
      );
    }
    return entries;
  }

  const dailyNote = "This is an average day at the modeled support limit, using stored edible food values. The harvest can meet a calorie target even when the available foods or labor cannot provide a complete diet. Scaling multiplies the daily diet by the chosen headcount. Tile support is reported above.";
  const dietLabels = {grounded: "Lore-grounded food", generic: "Generic food"};
  const dietColumns = ["Food group", "Grams/person/day", "Usable kcal/person/day", "Share of kcal"];
  const dailyTotal = diet => diet.reduce((total, food) => total + food.kcal, 0);
  const dietEntries = result => {
    const kcal = dailyTotal(result.diet);
    const entries = result.diet.map(food => [food.name, plain(food.grams), plain(food.kcal), pct(kcal ? food.kcal / kcal : 0)]);
    if (entries.length) entries.push(["Total", plain(result.diet.reduce((sum, food) => sum + food.grams, 0)), plain(kcal), "100%"]);
    return entries;
  };

  function dailyEntries(result, count) {
    const {daysPerYear} = human;
    const dailyTargets = result.targets ?? human.dailyTargets;
    const allocatedKcal = dailyTotal(result.diet);
    const unit = count === 1 ? "1 person" : `${n(count)} people`;
    return [
      ["Tile harvest after losses", `${n(result.storedKcal / daysPerYear)} kcal/day · ${n(result.storedKcal)} kcal/year`],
      ["Harvest in daily calorie rations", `${n(result.storedKcal / daysPerYear / dailyTargets.energy)} people at ${plain(dailyTargets.energy)} kcal/day, by energy alone`],
      [`Energy target for ${unit}`, `${n(dailyTargets.energy * count)} kcal/day · ${n(dailyTargets.energy * count * daysPerYear)} kcal/year`],
      ...(result.diet.length ? [
        [`Same diet scaled to ${unit}`, `${n(allocatedKcal * count)} kcal/day · ${n(allocatedKcal * count * daysPerYear)} kcal/year`],
        ["Modeled nutrients per person per day", ["protein", "fat", "fibre"].map(nutrient =>
          `${n(result.diet.reduce((sum, food) => sum + food[nutrient], 0))} g ${nutrient}`).join(" · ")],
      ] : [["Allocated diet", populationConstraint(result)]]),
    ];
  }

  function dailyMarkup(result, count) {
    const entries = dietEntries(result);
    return rows(dailyEntries(result, count)) + (entries.length ? ledgerTable(dietColumns, entries) : "");
  }

  function ledgerTable(columns, entries) {
    return `<div class="ledger-table"><table><thead><tr>${columns.map(label => `<th scope="col">${safe(label)}</th>`).join("")}</tr></thead>
      <tbody>${entries.map(([label, ...values]) => `<tr><th scope="row">${safe(label)}</th>${values.map(value => `<td>${safe(value)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  let dietSource = "grounded";
  let dietCount = 1;

  function trialDetails(population, mode) {
    return `<details class="ledger-group"><summary>Trial comparisons and livestock</summary>
      <div class="ledger-group-body"><p>${safe(populationNote)}</p>${rows(populationEntries(population, mode))}
      ${foodEntries(population).length ? ledgerTable(foodColumns, foodEntries(population)) : ""}
      ${population.livestock ? `<h3>Livestock</h3>${rows(livestockNotes(population))}${livestockEntries(population).length
        ? ledgerTable(livestockColumns, livestockEntries(population)) : "<p>No livestock selected for this diet.</p>"}
        ${population.livestockOptions?.length > 1 ? ledgerTable(livestockOptionColumns, livestockOptionEntries(population)) : ""}` : ""}</div>
    </details>`;
  }

  function referenceLivestock(population) {
    const livestock = livestockEntries(population);
    return `<details class="ledger-group"><summary>Livestock and fishing</summary><div class="ledger-group-body">
      ${rows([["Stored fish", `${n(population.fishKg)} kg/year`], ...livestockNotes(population)])}
      ${livestock.length ? ledgerTable(livestockColumns, livestock) : ""}</div></details>`;
  }

  function reportMarkup(report, annual, details = "") {
    const mode = report.diets.generic ? dietSource : "grounded";
    const diet = report.diets[mode];
    const sources = report.productionSources.map(({heading, columns, entries, empty}) =>
      `<h3>${safe(heading)}</h3>${entries.length ? ledgerTable(columns, entries) : `<p>${safe(empty)}</p>`}`).join("");
    return `<section class="capacity-section ledger-section"><h2>Population support</h2>${rows(report.summary)}</section>
      <section class="capacity-section ledger-section"><h2>Land budget</h2>${rows(report.landTotals)}${ledgerTable(report.landColumns, report.land)}</section>
      <section class="capacity-section ledger-section"><h2>Annual production and losses</h2>
        ${sources ? `<p>${cropOutputNote}</p>${sources}<h3>Combined food supply</h3>` : ""}
        ${report.food.length ? ledgerTable(storedFoodColumns, report.food) : diet ? `<p>${report.emptyFood}</p>` : ""}
        ${annual}${details}</section>
      ${diet ? `<section class="capacity-section ledger-section"><h2>Nutrition and labour</h2>
        <h3>Nutrient ceilings before labour</h3><div id="ledgerNutrientCeilings">${rows(nutrientEntries(diet))}</div>
        <h3>One person, one day</h3>
        <div class="ledger-scenario">
          ${report.diets.generic ? `<label>Food estimate <select id="ledgerDietSource">${Object.entries(dietLabels).map(([key, label]) =>
            `<option value="${key}"${key === mode ? " selected" : ""}>${safe(label)}</option>`).join("")}</select></label>` : ""}
          <label>People to scale to <input type="number" id="ledgerDietCount" min="1" step="1" value="${dietCount}"></label>
        </div><div id="ledgerDailyResults">${dailyMarkup(diet, dietCount)}</div>
      </section>` : ""}
    `;
  }

  function markup(ledger, population, world) {
    const report = reportData(ledger, population, world);
    const {notes, entries, guide} = scenarioAssumptions(ledger, undefined, report.modelVersion);
    const assumptions = `<details class="ledger-group"><summary>Scenario assumptions</summary><div class="ledger-group-body">
      ${notes.map(note => `<p>${safe(note)}</p>`).join("")}${entries.length ? rows(entries) : ""}
      ${guide ? `<a href="${safe(guide)}">Production modes guide</a>` : ""}</div></details>`;
    if (ledger.reference) return reportMarkup(report, ledgerTable(referenceColumns, referenceEntries(ledger)), assumptions);
    const {mast, mode} = ledger;
    const notice = inputsNotice(ledger);
    const annual = `${rows(cropEntries(ledger))}
      ${ledger.groups.map(group => groupMarkup(group, mode)).join("")}`;
    const details = `${assumptions}${ledger.mapReference ? referenceLivestock(population) : population ? trialDetails(population, mode) : ""}
      ${mode ? "" : `<details class="ledger-group"><summary>Woodland pig feed · ${safe(mastYield(mast))}</summary>
      <div class="ledger-group-body">${rows(mastEntries(ledger))}<p>${mastNote} <a href="${mastSource}">Pedunculate oak field study</a></p>${factorsTable(mast.factors)}</div></details>`}`;
    return `${notice ? `<p class="ledger-status">${safe(notice)}</p>` : ""}${reportMarkup(report, annual, details)}`;
  }

  const md = value => String(value).replace(/[\r\n]+/g, " ").replace(/[\\`*_{}\[\]<>|]/g, "\\$&");
  const bullets = entries => entries.map(([label, value]) => `- **${md(label)}** — ${md(value)}`).join("\n");

  function markdownTable(columns, entries) {
    if (!entries.length) return "";
    return [columns, columns.map(() => "---"), ...entries]
      .map(line => `| ${line.map(md).join(" | ")} |`).join("\n");
  }

  const referenceColumns = ["Production", "Land used (ha)", "Potential gross yield (kg/ha)", "Catch entitlement (kg)",
    "Feed input (kg)", "Conversion remainder (kg)", "Gross output (kg)", "Inedible (kg)", "Processing loss (kg)", "Storage loss (kg)",
    "Stored food (kg)", "Labour (h)"];
  const referenceEntries = result => result.flows.map(flow => [
    flow.name, flow.pool ? n(flow.hectares) : "—", flow.pool && Number.isFinite(flow.yieldPerHa) ? plain(flow.yieldPerHa) : "—",
    flow.entitlement ? n(flow.entitlement) : "—", Number.isFinite(flow.input) ? n(flow.input) : "—",
    n(flow.conversionLoss), n(flow.gross), n(flow.inedibleLoss), n(flow.processingLoss),
    n(flow.storageLoss), n(flow.stored), n(flow.labor),
  ]);
  const storedFoodColumns = ["Food source", "Stored edible food (kg/year)"];
  const nutrientEntries = diet => Object.entries(diet.nutrientCeilings ?? {}).map(([name, limit]) =>
    [name[0].toUpperCase() + name.slice(1), `${n(limit)} people`]);
  const cropOutputNote = "Crop output is shown after losses and before grain is diverted to livestock. The combined food supply deducts that feed.";
  const cropProductionColumns = ["Crop", "Land pool", "Used ha", "Stored crop output (kg/year)", "Labour (h/year)"];
  const cropProductionEntries = crops => crops.map(({name, pool, hectares, stored, labor}) =>
    [name, labels[pool], n(hectares), n(stored), n(labor)]);

  function managedProductionSources(ledger, population) {
    const managed = ledger.groups.flatMap(group => group.candidates.filter(crop => crop.flow)
      .map(({name, landClass: pool, flow: {hectares, stored, labor}}) => ({name, pool, hectares, stored, labor})));
    const fisheries = population.fishHarvest ?? [];
    const livestock = population.livestock?.outputs ?? [];
    return [
      {heading: `${ledger.mode.label} · Managed crops`, columns: cropProductionColumns,
        entries: cropProductionEntries(managed), empty: "The managed practice planted 0 ha."},
      {heading: "Rain-fed crops on remaining land", columns: cropProductionColumns,
        entries: cropProductionEntries(population.rainfedPlantings), empty: "The rain-fed plan planted 0 ha."},
      {heading: "Livestock and fishing", columns: storedFoodColumns,
        entries: [...livestock, ...fisheries].map(({name, edible}) => [name, n(edible)]),
        empty: "The combined plan produced no livestock or fish."},
    ];
  }
  const cropEntries = ledger => [
    [ledger.mode ? "Managed crop energy" : "Catalogue crop energy", `${n(ledger.kcal)} stored kcal/year`],
    [ledger.mode ? "Whole-tile fixed rain-fed comparison" : "Generic crop comparison", `${n(ledger.mode ? ledger.baselineKcal : ledger.genericKcal)} stored kcal/year`],
    ["Crop labour", `${n(ledger.labor)} h/year · includes forage`],
  ];

  function referenceInputs(catalog) {
    const profile = catalog?.reference_human;
    const defaults = human.dailyTargets;
    return [
      ["Daily diet targets", `${plain(profile?.energy_requirement_kcal_per_day ?? defaults.energy)} kcal · ${plain(profile?.protein_requirement_g_per_day ?? defaults.protein)} g protein · ${plain(profile?.fat_requirement_g_per_day ?? defaults.fat)} g fat · ${plain(profile?.fibre_requirement_g_per_day ?? defaults.fibre)} g fibre`],
      ["Food labour allowance", `${plain(catalog?.reference_labor_hours_per_person ?? human.defaultLaborHoursPerPerson)} h/person/year`],
    ];
  }

  function referenceSeedInputs(scenario) {
    if (scenario.catalogue_records) return [
      ["Rain-fed crop seeds", "All catalogue crop seeds are assumed available where the crop is eligible."],
      ["Livestock stock", "All supported catalogue livestock is assumed available where habitat and feed allow."],
    ];
    return [
      ["Crop seeds", "Generic crop seed is assumed available where the crop is eligible."],
      ...(scenario.options?.some(option => option.id === "pearl_millet")
        ? [["Pearl millet seed", "Assumed available where pearl millet is eligible."]] : []),
      ["Livestock stock", "Generic browse-fed livestock is assumed available where the system is eligible."],
      ["When these assumptions apply", "Fixed when the world is generated."],
    ];
  }

  function reportData(ledger, population, world) {
    const reference = ledger.reference;
    const catalog = world?.carrying_capacity_catalog;
    const scenario = world?.reference_food_support;
    const splitProduction = Boolean(ledger.mode && population?.rainfedPlantings);
    const productionSources = splitProduction ? managedProductionSources(ledger, population) : [];
    const diet = reference ? {...ledger.diet, nutrientCeilings: ledger.nutrientCeilings} : population?.grounded;
    const food = (reference ? ledger.flows.map(flow => [flow.name, flow.stored])
      : (population?.foods ?? []).map(([name, , grounded]) => [name, grounded]))
      .filter(([, stored]) => stored > 0).map(([name, stored]) => [name, n(stored)]);
    const plantedByPool = reference ? Object.fromEntries(Object.keys(ledger.pools).map(pool => [
      pool, ledger.flows.filter(flow => flow.pool === pool).reduce((sum, flow) => sum + flow.hectares, 0),
    ])) : population?.plantedByPool ?? ledger.plantedByPool;
    const land = Object.entries(ledger.pools).map(([pool, total]) => {
      const planted = plantedByPool[pool] ?? 0;
      const managed = population?.managedPools?.[pool] ?? 0;
      return [labels[pool], n(total), ...(ledger.caps ? [n(ledger.caps[pool] ?? 0)] : []),
        ...(splitProduction ? [n(managed), n(Math.max(0, planted - managed))] : []),
        n(planted), n(Math.max(0, total - planted))];
    });
    const planted = Object.values(plantedByPool).reduce((total, hectares) => total + hectares, 0);
    const support = reference ? ledger.people : diet?.population;
    const constraints = reference || ledger.mapReference
      ? (ledger.constraints ?? population.constraints).map(name => name.replaceAll("_", " ")).join(", ") || "Food supply"
      : population?.error ?? populationConstraint(diet);
    const flexible = ledger.flexible || ledger.caps || population?.flexibleRainfed;
    const landColumns = ["Pool", "Available ha", ...(ledger.caps ? ["Production cap (ha)"] : []),
      ...(splitProduction ? ["Managed ha", "Rain-fed ha"] : []),
      flexible ? "Used ha" : "Allocated ha", "Unused ha"];
    const emptyFood = flexible ? "No complete local diet fits the eligible options and labour allowance. No production plan was selected."
      : "No stored edible food.";
    return {land, landColumns, food, emptyFood, productionSources, diets: {grounded: diet, generic: population?.generic},
      scenarioName: ledger.mapReference ? "Catalogue rain-fed map reference"
        : reference ? (ledger.caps ? "Flexible rain-fed map reference" : catalog.reference_portfolios[scenario.scenario].name)
        : ledger.mode?.label ?? "Rain-fed baseline",
      modelVersion: reference || ledger.mapReference ? scenario.version : undefined,
      landTotals: [
        [flexible ? "Land used" : "Land allocated", `${n(planted)} ha`],
        ["Unallocated dry land", `${n(Math.max(0, ledger.dryHa - planted))} ha`],
      ], summary: [
      ["Local food support", Number.isFinite(support) ? `${n(support)} people` : "Unavailable"],
      ["Constraints", constraints],
      ["Technology", reference ? catalog.technologies[scenario.technology].name : population?.technologyName ?? "Rain-fed hand cultivation and basic storage"],
      ["Stored edible food", `${n(reference ? ledger.stored : diet?.storedKg)} kg/year`],
      ["Labour used / available", `${n(diet?.activeLabor)} / ${n(diet?.laborCapacity)} h/year`],
    ]};
  }

  const markdownFactors = factors => markdownTable(factorColumns, factorEntries(factors));

  function markdown(ledger, world, cell, method = [], population, count = 1) {
    const {mode} = ledger;
    const biome = world.biome_names?.[cell.biome_code]?.replaceAll("_", " ") ?? "Unavailable";
    const report = reportData(ledger, population, world);
    const blocks = [
      "# Production ledger",
      bullets([["World seed", world.seed], ["Tile", `${cell.x_index}, ${cell.y_index}`],
        ["Resolution", `${world.cell_width_km} × ${world.cell_height_km} km`], ["Potential biome", biome],
        ["Dry land", `${n(ledger.dryHa)} ha`], ["Scenario", report.scenarioName]]),
      "## Reference human assumptions", bullets(referenceInputs(world.carrying_capacity_catalog)),
    ];
    blocks.push("## Population support", bullets(report.summary),
      "## Land budget", bullets(report.landTotals), markdownTable(report.landColumns, report.land), "## Annual production and losses");
    if (report.productionSources.length) {
      blocks.push(cropOutputNote);
      for (const {heading, columns, entries, empty} of report.productionSources) {
        blocks.push(`### ${md(heading)}`, markdownTable(columns, entries) || empty);
      }
      blocks.push("### Combined food supply");
    }
    if (report.diets.grounded) blocks.push(report.food.length
      ? markdownTable(storedFoodColumns, report.food) : report.emptyFood);
    if (ledger.reference) {
      blocks.push(markdownTable(referenceColumns, referenceEntries(ledger)));
    } else {
      blocks.push(bullets(cropEntries(ledger)),
        cell.surface_class_code === 2 ? inputsNotice(ledger) : "Open water has zero terrestrial production in this ledger.");
      if (population?.generic) blocks.push("### Trial comparisons", md(populationNote), bullets(populationEntries(population, mode)),
        markdownTable(foodColumns, foodEntries(population)));
      if (ledger.mapReference) blocks.push(bullets([["Stored fish", `${n(population.fishKg)} kg/year`]]));
      if (population?.livestock) blocks.push("### Livestock", bullets(livestockNotes(population)),
        livestockEntries(population).length ? markdownTable(livestockColumns, livestockEntries(population)) : "No livestock selected for this diet.",
        population.livestockOptions?.length > 1 ? markdownTable(livestockOptionColumns, livestockOptionEntries(population)) : "");
    }
    if (report.diets.grounded) {
      blocks.push("## Nutrition and labour",
        "### One person, one day", md(dailyNote));
      for (const [key, result] of Object.entries(report.diets)) {
        if (!result) continue;
        if (report.diets.generic) blocks.push(`#### ${md(dietLabels[key])}`);
        blocks.push("**Nutrient ceilings before labour**", bullets(nutrientEntries(result)),
          bullets(dailyEntries(result, count)), markdownTable(dietColumns, dietEntries(result)));
      }
    }
    const assumptions = scenarioAssumptions(ledger, method, report.modelVersion);
    const guide = assumptions.guide && (typeof location === "undefined" ? assumptions.guide : new URL(assumptions.guide, location.href).href);
    blocks.push("## Scenario assumptions", ...assumptions.notes.map(md), bullets(assumptions.entries),
      guide ? `[Production modes guide](${guide})` : "");
    if (ledger.reference || ledger.mapReference) {
      blocks.push("### Seed and stock assumptions", bullets(referenceSeedInputs(world.reference_food_support)));
      if (ledger.reference) return blocks.filter(Boolean).join("\n\n") + "\n";
    }
    blocks.push("## Production by food system");
    for (const group of ledger.groups) {
      blocks.push(`### ${md(groupLabel(group))}`, bullets(budgetEntries(group, mode)));
      if (!mode) blocks.push("#### Generic comparison", bullets(genericEntries(group)));
      for (const candidate of group.candidates) {
        const entries = [["Allocation", candidateStatus(candidate)], ...candidateEntries(candidate, group)];
        if (candidate.flow) entries.push(...harvestEntries(candidate.flow, isFeed(group)));
        const treatment = mode?.treatments.length > 1 ? ` · ${md(candidate.treatment.label)}` : "";
        blocks.push(`#### ${md(candidate.name)} (${md(candidate.id)})${treatment}`, bullets(entries), markdownFactors(candidate.factors));
      }
    }
    const {mast} = ledger;
    if (!mode) blocks.push("## Woodland pig feed", `### ${md(mast.product?.name ?? "Oak acorns")} (FL\\_002)`,
      bullets([["Whole acorn mast potential", mastYield(mast)], ...mastEntries(ledger)]),
      mastNote, `[Pedunculate oak field study](${mastSource})`, markdownFactors(mast.factors));
    return blocks.filter(Boolean).join("\n\n") + "\n";
  }

  function downloadMarkdown(ledger, world, cell, population) {
    const content = markdown(ledger, world, cell, [], population, dietCount);
    const file = new Blob([content], {type: "text/markdown;charset=utf-8"});
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    const modeSuffix = ledger.reference || ledger.mapReference ? "-map-reference" : ledger.mode ? `-${ledger.mode.id.replaceAll("_", "-")}` : "";
    const rotationSuffix = ledger.mode?.rotation && ledger.mode.rule !== "pulse_rotation" ? "-with-pulse-rotation" : "";
    link.download = `production-ledger-seed-${world.seed}-cell-${cell.x_index}-${cell.y_index}${modeSuffix}${rotationSuffix}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  let catalogueRequest;

  async function serverScenario(world, cell, options) {
    const exportId = world.reference_food_support?.export_id;
    if (!exportId) return null;
    const query = new URLSearchParams({seed: world.seed, export: exportId, x: cell.x_index, y: cell.y_index, mode: options.modeId});
    if (options.waterCase) query.set("water", options.waterCase);
    if (options.irrigableHa !== undefined) query.set("hectares", options.irrigableHa);
    if (options.pulseRotation) query.set("rotation", "1");
    for (const id of options.unavailableCropIds ?? []) query.append("unavailable", id);
    try {
      const response = await fetch(`../api/food/tile?${query}`);
      return response.ok ? await response.json() : null;
    } catch {
      return null;
    }
  }

  function loadCatalogue() {
    catalogueRequest ??= fetch("../backend/data/species_catalog.json", {cache: "no-cache"}).then(async response => {
      if (!response.ok) throw Error(`Could not load the species catalogue (HTTP ${response.status}).`);
      const catalogue = await response.json();
      if (!Array.isArray(catalogue.species)) throw Error("The species catalogue is missing its records.");
      root.ProductionLedger.configureModes(catalogue.production_mode_registry);
      return catalogue;
    }).catch(error => {
      catalogueRequest = undefined;
      throw error;
    });
    return catalogueRequest;
  }
  let requestId = 0;
  let irrigationTile;
  let seedControlsKey;
  const seedsByTile = new Map();

  function seedControls(species, key, unavailable, rerender, referenceSystems) {
    const readOnly = Boolean(referenceSystems);
    const crops = species.filter(record => record.harvest_operations?.some(operation => operation.livestock)
      || record.products?.some(product => {
        if (!readOnly) return product.production_system_ids?.length && product.uses.some(use => use.kind === "human_food");
        return (product.production_mode_ids ?? ["baseline"]).includes("baseline")
          && product.production_system_ids?.some(id => referenceSystems[id]?.output_food_id === product.food_id
            && product.uses.some(use => use.kind === (id === "managed_leafy_browse_forage" ? "animal_feed" : "human_food")));
      }));
    const name = record => record.Name_English ?? record.Name_Common;
    const holder = document.getElementById("ledgerSeedChoices");
    if (key !== seedControlsKey) {
      const labels = crops.map(record => {
        const input = document.createElement("input");
        input.type = "checkbox";
        input.checked = !unavailable?.has(record.Species_ID);
        input.disabled = readOnly;
        if (!readOnly) input.onchange = () => {
          if (input.checked) unavailable.delete(record.Species_ID);
          else unavailable.add(record.Species_ID);
          rerender();
        };
        const label = document.createElement("label");
        label.append(input, name(record));
        return label;
      });
      holder.replaceChildren(...labels);
      seedControlsKey = key;
    }
    const excluded = crops.filter(record => unavailable?.has(record.Species_ID)).map(name);
    document.getElementById("ledgerSeedAccess").hidden = !crops.length;
    document.getElementById("ledgerSeedSummary").textContent = readOnly
      ? "Assumed seed and stock access · all available (read-only)" : excluded.length
      ? `Assumed seed and stock access · ${excluded.length} unavailable` : "Assumed seed and stock access · all available";
    return excluded.length ? `Unavailable on this tile: ${excluded.join(", ")}` : "All linked crops and livestock assumed available";
  }

  function bindDailyControls(report) {
    const source = document.getElementById("ledgerDietSource");
    const count = document.getElementById("ledgerDietCount");
    if (!count) return;
    const results = document.getElementById("ledgerDailyResults");
    const update = () => {
      const diet = report.diets[source?.value ?? "grounded"];
      results.innerHTML = dailyMarkup(diet, dietCount);
      document.getElementById("ledgerNutrientCeilings").innerHTML = rows(nutrientEntries(diet));
    };
    if (source) source.onchange = () => {
      dietSource = source.value;
      update();
    };
    count.oninput = () => {
      if (!Number.isSafeInteger(count.valueAsNumber) || count.valueAsNumber < 1) return;
      dietCount = count.valueAsNumber;
      update();
    };
    count.onchange = () => { count.value = dietCount; };
  }

  async function render(world, cell, selectedMode, selectedWaterCase) {
    const id = ++requestId;
    const label = document.getElementById("ledgerCellLabel");
    const shared = document.getElementById("ledgerReferenceAssumptions");
    const status = document.getElementById("ledgerStatus");
    const results = document.getElementById("ledgerResults");
    const download = document.getElementById("ledgerDownload");
    const select = document.getElementById("ledgerMode");
    const irrigation = document.getElementById("ledgerIrrigableHa");
    const waterCase = document.getElementById("ledgerWaterCase");
    const rotationChoice = document.getElementById("ledgerPulseRotation");
    const tile = cell ? `${world.seed}/${cell.x_index}/${cell.y_index}` : null;
    const scenario = world?.reference_food_support;
    const modeId = selectedMode ?? (select.value || (scenario ? "reference" : "baseline"));
    const mapReference = Boolean(cell && modeId === "reference" && scenario);
    const seedAccess = document.getElementById("ledgerSeedAccess");
    const seedChoices = document.getElementById("ledgerSeedChoices");
    const referenceSeed = document.getElementById("ledgerReferenceSeedInputs");
    const legacyReference = mapReference && !scenario.catalogue_records;
    seedAccess.hidden = !legacyReference;
    seedChoices.hidden = legacyReference;
    referenceSeed.hidden = !legacyReference;
    if (legacyReference) {
      document.getElementById("ledgerSeedSummary").textContent = "Seed and stock assumptions · map reference";
      referenceSeed.innerHTML = rows(referenceSeedInputs(scenario));
    } else if (mapReference) {
      const catalog = world.carrying_capacity_catalog;
      const shares = catalog.reference_portfolios[scenario.scenario].system_shares;
      const referenceSystems = Object.fromEntries(Object.keys(shares)
        .map(id => [id, catalog.production_systems[id]]));
      seedControls(scenario.catalogue_records, `${tile}/${scenario.export_id}/reference`, undefined, undefined, referenceSystems);
    }
    document.getElementById("ledgerIrrigation").hidden = true;
    document.getElementById("ledgerWaterCaseControl").hidden = true;
    document.getElementById("ledgerPulseRotationControl").hidden = true;
    const rerender = () => render(world, cell);
    select.onchange = irrigation.onchange = waterCase.onchange = rotationChoice.onchange = rerender;
    download.disabled = true;
    download.onclick = null;
    results.replaceChildren();
    status.hidden = false;
    const area = world?.cell_width_km * world?.cell_height_km * 100;
    const dry = cell?.surface_class_code === 2 ? area * cell.shore_dry_land_fraction : 0;
    label.textContent = cell ? `Cell ${cell.x_index}, ${cell.y_index} · ${world.cell_width_km} × ${world.cell_height_km} km · ${n(dry)} ha dry land`
      : "Select a world cell to begin.";
    shared.hidden = !cell;
    if (cell) document.getElementById("ledgerReferenceInputs").innerHTML = rows(referenceInputs(world.carrying_capacity_catalog));
    status.textContent = cell ? "Loading the species catalogue…" : "Choose a tile on the map to see its annual production ledger.";
    if (!cell) return;
    try {
      const catalogue = await loadCatalogue();
      if (id !== requestId) return;
      const modes = catalogue.production_modes ?? {baseline: "Rain-fed baseline"};
      select.replaceChildren(...(scenario ? [new Option("Map reference scenario", "reference")] : []), ...Object.entries(modes)
        .filter(([id]) => catalogue.production_mode_registry.modes[id]?.rule !== "grazing_dairy")
        .map(([id, label]) => new Option(label, id)));
      select.value = modeId;
      const foodCatalog = world.carrying_capacity_catalog;
      if (modeId === "reference" && scenario) {
        const remote = await serverScenario(world, cell, {modeId});
        if (id !== requestId) return;
        if (scenario.catalogue_records) {
          const {ledger, population} = remote?.ledger?.mapReference ? remote
            : human.prepareCatalogueReference(area, foodCatalog, scenario)(cell);
          results.innerHTML = markup(ledger, population, world);
          bindDailyControls(reportData(ledger, population, world));
          download.onclick = () => downloadMarkdown(ledger, world, cell, population);
          download.disabled = false;
          status.hidden = true;
          return;
        }
        const reference = remote?.reference;
        // Static exports include the authoritative headline. Reconstruct
        // the trace locally when the regional API is unavailable.
        const ledger = {...(reference?.people === cell.local_food_support_people
          && reference?.stored === cell.local_food_support_stored_kg
          ? reference : human.reference(cell, area, foodCatalog, scenario)), reference: true};
        results.innerHTML = markup(ledger, undefined, world);
        bindDailyControls(reportData(ledger, undefined, world));
        download.onclick = () => downloadMarkdown(ledger, world, cell);
        download.disabled = false;
        status.hidden = true;
        return;
      }
      const definition = catalogue.production_mode_registry.modes[modeId];
      const rotationAvailable = Boolean(definition?.pulse_rotation_treatment);
      document.getElementById("ledgerPulseRotationControl").hidden = !rotationAvailable;
      const waterLabel = definition?.water_area_label;
      if (waterLabel) {
        const waterKey = `${tile}/${modeId}`;
        if (waterKey !== irrigationTile) {
          irrigation.value = "";
          waterCase.value = "conservative";
        }
        irrigationTile = waterKey;
        if (selectedWaterCase) waterCase.value = selectedWaterCase;
        document.getElementById("ledgerWaterCaseControl").hidden = false;
        document.getElementById("ledgerIrrigation").hidden = waterCase.value !== "manual";
        document.getElementById("ledgerWaterAreaLabel").textContent = waterLabel;
      }
      const species = [...catalogue.species, ...(catalogue.production_species ?? [])];
      if (!seedsByTile.has(tile)) seedsByTile.set(tile, new Set());
      const unavailableCropIds = seedsByTile.get(tile);
      const seedNote = seedControls(species, tile, unavailableCropIds, rerender);
      const options = {modeId, waterCase: waterLabel ? waterCase.value : "conservative",
        pulseRotation: rotationAvailable && rotationChoice.checked,
        irrigableHa: waterLabel && waterCase.value === "manual" ? (irrigation.valueAsNumber || 0) : undefined,
        riceSources: modeId === "irrigated_rice_terrace"
          ? root.ProductionLedger.riceWaterSources(world, cell.y_index * world.grid_width + cell.x_index) : undefined,
        unavailableCropIds};
      const remote = scenario ? await serverScenario(world, cell, options) : null;
      if (id !== requestId) return;
      const {ledger, population} = remote?.population?.worldPeople === cell.local_food_support_people && remote?.ledger
        ? remote : human.evaluateScenario(cell, area, foodCatalog, species, options);
      population.seedNote = seedNote;
      results.innerHTML = markup(ledger, population, world);
      bindDailyControls(reportData(ledger, population, world));
      download.onclick = () => downloadMarkdown(ledger, world, cell, population);
      download.disabled = false;
      status.hidden = cell.surface_class_code === 2;
      status.textContent = status.hidden ? "" : "Open water has zero terrestrial production in this ledger.";
    } catch (error) {
      if (id === requestId) status.textContent = error.message;
    }
  }

  root.ProductionLedgerView = {render, loadCatalogue};
  if (typeof module !== "undefined") module.exports = {markup, markdown};
})(typeof window !== "undefined" ? window : globalThis);
