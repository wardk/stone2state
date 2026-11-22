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
  const n = value => !Number.isFinite(value) ? "Unavailable" : value > 0 && value < 0.01 ? "<0.01" : format.format(value);
  const pct = value => Number.isFinite(value) ? `${n(value * 100)}%` : "Unavailable";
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
      ["Gross harvest", `${n(flow.hectares)} ha × ${n(flow.yieldPerHa)} kg/ha = ${n(flow.gross)} kg/yr`],
      ["Inedible portion", `${pct(flow.edibleFraction)} usable · ${n(flow.inedibleLoss)} kg lost`],
      ["Processing", `${pct(flow.processing)} retained · ${n(flow.processingLoss)} kg lost`],
      ["Storage", `${pct(flow.storage)} retained · ${n(flow.storageLoss)} kg lost`],
      [feed ? "Stored feed" : "Stored edible food", `${n(flow.stored)} kg/yr`],
      ...(feed ? [] : [["Stored food energy", `${n(flow.stored)} kg × ${n(flow.energyDensity)} kcal/kg = ${n(flow.kcal)} kcal/yr`]]),
      ["Labor", `${n(flow.hectares)} ha × ${n(flow.laborPerHa)} h/ha = ${n(flow.labor)} h/yr`],
    ];
  }

  const isFeed = group => group.systemId === "managed_leafy_browse_forage";
  const candidateStatus = candidate => candidate.seedAvailable === false ? "Seed unavailable"
    : candidate.flow ? `${n(candidate.flow.hectares)} ha allocated` : candidate.score === null
    ? "Inputs unavailable" : candidate.score === 0 ? "Outside suitability limits" : "Eligible · no allocation";

  function candidateEntries(candidate, group) {
    const uses = candidate.product.uses.filter(use => use.kind === (isFeed(group) ? "animal_feed" : "human_food"));
    return [
      ["Eligible land pool", labels[candidate.landClass]],
      ["Catalogue product", [candidate.product.name, candidate.product.part, candidate.product.form].filter(Boolean).join(" · ")],
      ...(candidate.product.intercrop_group ? [["Mixed sowing", "Eligible crops in this seed mix divide the chosen grain hectares equally."]] : []),
      ...uses.flatMap(use => [["Consumer", use.consumer], ["Preparation", use.preparation], ["Access", use.access]].filter(([, value]) => value)),
      ...(candidate.source ? [["Catalogue source", candidate.source]] : []),
      ...(candidate.realm ? [["Catalogue realm", candidate.realm]] : []),
      ["Yield per hectare", candidate.score === null ? "Unavailable" : `${n(group.reference)} kg/ha × ${n(group.multiplier)} technology × ${pct(candidate.score)} suitability = ${n(candidate.yieldPerHa)} kg/ha/yr`],
      ["Limiting factors", candidate.limits.join(", ") || candidateStatus(candidate)],
    ];
  }

  const budgetEntries = (group, mode) => mode ? [
    ["Budget", `${pct(group.modeShare)} of the scenario area = ${n(group.budget)} ha`],
    ["Unused budget", `${n(group.remaining)} ha`],
  ] : [
    ["Budget", `${pct(group.share)} of ${labels[group.genericPool].toLowerCase()} = ${n(group.budget)} ha`],
    ["Unused budget", `${n(group.remaining)} ha`], ["Generic harvest mass basis", massBasis[group.systemId]],
  ];
  const genericEntries = group => [
    ["Generic yield", `Exported gross yield × ${n(group.multiplier)} technology = ${n(group.generic.yieldPerHa)} kg/ha/yr`],
    ...group.genericFactors.map(([label, value]) => [label, pct(value)]),
    ...harvestEntries(group.generic, isFeed(group)),
  ];

  function groupMarkup(group, mode) {
    const feed = isFeed(group);
    const active = group.candidates.filter(candidate => candidate.flow);
    const candidateSummary = active.length ? active.map(candidate => candidate.name).join(" + ") : "No hectares allocated";
    const candidates = group.candidates.map(candidate => {
      return `<details class="ledger-candidate"${candidate.flow ? " open" : ""}>
        <summary><strong>${safe(candidate.name)} <small>${safe(candidate.id)}</small></strong><span>${safe(candidateStatus(candidate))}</span></summary>
        ${rows(candidateEntries(candidate, group))}
        ${candidate.flow ? rows(harvestEntries(candidate.flow, feed)) : ""}
        ${factorsTable(candidate.factors)}
      </details>`;
    }).join("");
    return `<details class="ledger-group">
      <summary><div><strong>${safe(labels[group.systemId])}</strong><small>${safe(candidateSummary)}</small></div><span>${safe(n(group.budget - group.remaining))} / ${safe(n(group.budget))} ha</span></summary>
      <div class="ledger-group-body">
        ${rows(budgetEntries(group, mode))}
        ${mode ? "" : `<details class="ledger-candidate"><summary><strong>Generic comparison</strong><span>${safe(n(feed ? group.generic.stored : group.generic.kcal))} ${feed ? "kg feed/yr" : "kcal/yr"}</span></summary>
          ${rows(genericEntries(group))}
        </details>`}
        ${candidates}
      </div>
    </details>`;
  }

  function comparisonChange(ledger) {
    const delta = ledger.kcal - ledger.genericKcal;
    return ledger.genericKcal > 0 ? `${delta >= 0 ? "+" : "−"}${pct(Math.abs(delta) / ledger.genericKcal)} vs generic`
      : delta > 0 ? "Generic estimate is zero" : "Both estimates are zero";
  }

  function inputsNotice(ledger) {
    const unavailable = ledger.groups.flatMap(group => group.candidates.filter(candidate => candidate.score === null));
    return unavailable.length ? `Inputs are unavailable for ${unavailable.map(candidate => candidate.name).join(", ")}. The catalogue total uses candidates with complete inputs.` : "";
  }

  const landEntries = ledger => [
    ["Tile area", `${n(ledger.areaHa)} ha`], ["Water or shore deduction", `${n(ledger.areaHa - ledger.dryHa)} ha`],
    ...Object.entries(ledger.pools).map(([key, value]) => [labels[key], `${n(value - ledger.available[key])} of ${n(value)} ha allocated`]),
    ["Dry land outside productive pools", `${n(Math.max(0, ledger.dryHa - Object.values(ledger.pools).reduce((sum, value) => sum + value, 0)))} ha`],
    ["Unallocated dry land", `${n(ledger.unusedDryHa)} ha`],
  ];
  const mastNote = "The reference is a provisional low-mast proxy. Oak cover, harvest access, supplementary feed, and pig conversion would be needed to estimate stored pork.";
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

  const modeNote = "This is a coarse scenario for eligible hectares only. The rain-fed and generic figures cover the whole tile. Scenario hectares come out of the source pool. The estimates are alternatives. Seed is assumed available. Crop yield, losses, and labor use provisional food-system defaults. Construction and maintenance labor are unestimated.";

  function modeEntries(mode) {
    const entries = [
      ["Production scenario", mode.label], ["Source land pool", labels[mode.source]],
      ["Area limit", `${n(mode.areaHa)} ha`], ["Limiting factor", mode.limit],
    ];
    if (mode.bench) {
      entries.push(["Terrain screen", `${n(mode.slope)}° tile-scale slope and ${n(mode.soilDepth)} m soil depth. Limits of ${n(mode.minSlope)}–${n(mode.maxSlope)}° and at least ${n(mode.minSoilDepth)} m.`],
        ["Buildable upland proxy", `${pct(mode.uplandShare)} of qualifying marginal upland = ${n(mode.terrainHa)} ha`]);
      if (mode.id === "irrigated_rice_terrace") {
        entries.push(["Assumed irrigable hectares", `${n(mode.waterHa)} ha. The model uses the smaller of this area and buildable upland.`]);
      }
    } else if (mode.id === "sluice_managed_fields") {
      entries.push(["Freshwater and terrain screen", `${n(mode.slope)}° tile-scale slope · salinity index ${n(mode.salinity)}. Limits of ${n(mode.maxSlope)}° and ${n(mode.maxSalinity)} salinity, with seasonal channel flow.`],
        ["Screened wet-ground area", `${n(mode.terrainHa)} ha within the floodplain and wet-ground pools.`],
        ["Assumed sluice-controlled hectares", `${n(mode.waterHa)} ha. Allocation uses the smaller of this area and screened wet ground.`],
        ["Cattail starch proxy", "The ledger uses fresh rhizome equivalents and provisional root-crop defaults for yield, losses, and calories."]);
    } else {
      entries.push(["Potential exposed area", `${n(mode.exposedHa)} ha from the smaller of floodplain and seasonal inundation fractions, capped by wet ground for allocation.`],
        ["Hydraulic recession window", `${n(mode.windowDays)} days. Up to two consecutive quarters after peak flow, each with discharge at most 75% of peak. Crop rows apply their own temperature and maturity limits.`]);
      if (mode.discharge.length) {
        entries.push(["Seasonal discharge", `${mode.discharge.map(n).join(" / ")} m³/s`],
          ["Seasonal temperature", `${mode.temperatures.map(n).join(" / ")} °C`]);
      }
    }
    return entries;
  }

  const populationNote = "The generic world figure is the exported conservative map estimate. Both food-and-labor calculations use the same generic human profile, baseline technology, and sustainable fishing entitlements. Clover and acorns are feed. The world estimate also accounts for factors such as freshwater access and hazards.";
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
      ["Generic world support", Number.isFinite(population.worldPeople) ? `${n(population.worldPeople)} people` : "Unavailable"],
      ["Generic food through settlement solver", people(generic)],
      ["Lore-grounded population support", people(grounded)],
      ["Reference diet targets per person per day", `${n(human.dailyTargets.energy)} kcal · ${n(human.dailyTargets.protein)} g protein · ${n(human.dailyTargets.fat)} g fat · ${n(human.dailyTargets.fibre)} g fibre`],
      ["Food labor ceiling", `${n(population.laborHoursPerPerson)} h/person/year`],
      ["Seed access", population.seedNote],
    ];
    if (population.error) entries.push(["Solver status", population.error]);
    else {
      entries.push(["Generic solver constraints", populationConstraint(generic)],
        ["Lore-grounded solver constraints", populationConstraint(grounded)]);
    }
    if (generic && grounded) {
      entries.push(["Stored fish in each solver run", `${n(population.fishKg)} kg/year`]);
      if (mode) entries.push(["Managed hectares reserved", `${n(population.managedHa)} ha from ${labels[population.managedPool].toLowerCase()}`],
        ["Rain-fed production on the remaining land", `${n(population.rainfedHa)} ha planted · ${n(population.rainfedKcal)} stored kcal/year`]);
    }
    return entries;
  }

  const foodColumns = ["Stored edible food (kg/year)", "Generic food", "Lore-grounded food"];
  const foodEntries = population => (population.foods ?? []).map(([label, generic, grounded]) => [label, n(generic), n(grounded)]);

  const dailyNote = "This is an average day at the modeled support limit, using stored edible food values. The harvest can meet a calorie target even when the available foods or labor cannot provide a complete diet. Scaling multiplies the daily diet by the chosen headcount. Tile support is reported above.";
  const dietLabels = {grounded: "Lore-grounded food", generic: "Generic food"};
  const dietColumns = ["Food group", "Grams/person/day", "Usable kcal/person/day", "Share of kcal"];
  const dailyTotal = diet => diet.reduce((total, food) => total + food.kcal, 0);
  const dietEntries = result => {
    const kcal = dailyTotal(result.diet);
    const entries = result.diet.map(food => [food.name, n(food.grams), n(food.kcal), pct(kcal ? food.kcal / kcal : 0)]);
    if (entries.length) entries.push(["Total", n(result.diet.reduce((sum, food) => sum + food.grams, 0)), n(kcal), "100%"]);
    return entries;
  };

  function dailyEntries(result, count) {
    const {daysPerYear, dailyTargets} = human;
    const allocatedKcal = dailyTotal(result.diet);
    const unit = count === 1 ? "1 person" : `${n(count)} people`;
    return [
      ["Tile harvest after losses", `${n(result.storedKcal / daysPerYear)} kcal/day · ${n(result.storedKcal)} kcal/year`],
      ["Harvest in daily calorie rations", `${n(result.storedKcal / daysPerYear / dailyTargets.energy)} people at ${n(dailyTargets.energy)} kcal/day, by energy alone`],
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

  function populationMarkup(population, mode) {
    const foods = foodEntries(population);
    return `<section class="capacity-section ledger-section"><h2>Population support</h2>
      <p class="ledger-method">${safe(populationNote)}</p>${rows(populationEntries(population, mode))}
      ${population.generic && population.grounded ? `<h3>One person, one day</h3>
        <p class="ledger-method">${safe(dailyNote)}</p>
        <div class="ledger-scenario">
          <label>Food estimate <select id="ledgerDietSource">${Object.entries(dietLabels).map(([key, label]) =>
            `<option value="${key}"${key === dietSource ? " selected" : ""}>${safe(label)}</option>`).join("")}</select></label>
          <label>People to scale to <input type="number" id="ledgerDietCount" min="1" step="1" value="${dietCount}"></label>
        </div><div id="ledgerDailyResults">${dailyMarkup(population[dietSource], dietCount)}</div>` : ""}
      ${foods.length ? ledgerTable(foodColumns, foods) : ""}
    </section>`;
  }

  function markup(ledger, population) {
    const {mast, mode} = ledger;
    const notice = inputsNotice(ledger);
    return `${notice ? `<p class="ledger-status">${safe(notice)}</p>` : ""}
    <div class="capacity-summary ledger-summary">
      <div class="capacity-headline"><span>${mode ? "SCENARIO FOOD ENERGY" : "CATALOGUE FOOD ENERGY"}</span><strong>${safe(n(ledger.kcal))}</strong><small>stored kcal/year · ${safe(mode ? "eligible hectares only" : comparisonChange(ledger))}</small></div>
      <div class="capacity-metric"><span>${mode ? "WHOLE-TILE RAIN-FED BASELINE" : "GENERIC COMPARISON"}</span><strong>${safe(n(mode ? ledger.baselineKcal : ledger.genericKcal))}</strong><small>stored kcal/year${mode ? ` · generic ${safe(n(ledger.genericKcal))}` : ""}</small></div>
      <div class="capacity-metric"><span>ALLOCATED LAND</span><strong>${safe(n(ledger.usedHa))} ha</strong><small>of ${safe(n(ledger.dryHa))} dry hectares</small></div>
      <div class="capacity-metric"><span>MANAGED CROP LABOR</span><strong>${safe(n(ledger.labor))} h</strong><small>per year${mode ? "" : " · includes forage"}</small></div>
    </div>
    ${population ? populationMarkup(population, mode) : ""}
    ${mode ? `<section class="capacity-section ledger-section"><h2>Scenario assumptions</h2><p class="ledger-method">${safe(modeNote)}</p>${rows(modeEntries(mode))}</section>` : ""}
    <section class="capacity-section ledger-section"><h2>Land budget</h2>
      ${rows(landEntries(ledger))}
    </section>
    <section class="capacity-section ledger-section"><h2>Production by food system</h2>${ledger.groups.map(group => groupMarkup(group, mode)).join("")}</section>
    ${mode ? "" : `<section class="capacity-section ledger-section"><h2>Woodland pig feed</h2>
      <details class="ledger-group"><summary><div><strong>${safe(mast.product?.name ?? "Oak acorns")} <small>FL_002</small></strong><small>Whole acorn mast potential</small></div><span>${safe(mastYield(mast))}</span></summary>
        <div class="ledger-group-body">${rows(mastEntries(ledger))}<p>${mastNote} <a href="${mastSource}">Pedunculate oak field study</a></p>${factorsTable(mast.factors)}</div>
      </details>
    </section>`}`;
  }

  const md = value => String(value).replace(/[\r\n]+/g, " ").replace(/[\\`*_{}\[\]<>|]/g, "\\$&");
  const bullets = entries => entries.map(([label, value]) => `- **${md(label)}** — ${md(value)}`).join("\n");

  function markdownTable(columns, entries) {
    if (!entries.length) return "";
    return [columns, columns.map(() => "---"), ...entries]
      .map(line => `| ${line.map(md).join(" | ")} |`).join("\n");
  }

  const markdownFactors = factors => markdownTable(factorColumns, factorEntries(factors));

  function markdown(ledger, world, cell, method = [], population, count = 1) {
    const {mode} = ledger;
    const biome = world.biome_names?.[cell.biome_code]?.replaceAll("_", " ") ?? "Unavailable";
    const blocks = [
      "# Production ledger",
      bullets([["World seed", world.seed], ["Tile", `${cell.x_index}, ${cell.y_index}`],
        ["Resolution", `${world.cell_width_km} × ${world.cell_height_km} km`], ["Potential biome", biome]]),
      "## Summary",
      bullets([[mode ? "Scenario food energy" : "Catalogue food energy", `${n(ledger.kcal)} stored kcal/year · ${mode ? "eligible hectares only" : comparisonChange(ledger)}`],
        ...(mode ? [["Whole-tile rain-fed baseline", `${n(ledger.baselineKcal)} stored kcal/year`]] : []),
        [mode ? "Whole-tile generic food energy" : "Generic food energy", `${n(ledger.genericKcal)} stored kcal/year`],
        ["Allocated land", `${n(ledger.usedHa)} of ${n(ledger.dryHa)} dry ha`],
        ["Managed crop labor", `${n(ledger.labor)} h/year${mode ? "" : " · includes forage"}`]]),
      cell.surface_class_code === 2 ? inputsNotice(ledger) : "Open water has zero terrestrial production in this ledger.",
    ];
    if (population) blocks.push("## Population support", md(populationNote), bullets(populationEntries(population, mode)),
      markdownTable(foodColumns, foodEntries(population)));
    if (population?.generic && population.grounded) {
      blocks.push("### One person, one day", md(dailyNote));
      for (const [key, label] of Object.entries(dietLabels)) {
        const result = population[key];
        blocks.push(`#### ${md(label)}`, bullets(dailyEntries(result, count)), markdownTable(dietColumns, dietEntries(result)));
      }
    }
    if (mode) blocks.push("## Scenario assumptions", md(modeNote), bullets(modeEntries(mode)));
    else if (method.length) blocks.push("## Assumptions and method", ...method.map(md));
    blocks.push("## Land budget", bullets(landEntries(ledger)), "## Production by food system");
    for (const group of ledger.groups) {
      blocks.push(`### ${md(labels[group.systemId])}`, bullets(budgetEntries(group, mode)));
      if (!mode) blocks.push("#### Generic comparison", bullets(genericEntries(group)));
      for (const candidate of group.candidates) {
        const entries = [["Allocation", candidateStatus(candidate)], ...candidateEntries(candidate, group)];
        if (candidate.flow) entries.push(...harvestEntries(candidate.flow, isFeed(group)));
        blocks.push(`#### ${md(candidate.name)} (${md(candidate.id)})`, bullets(entries), markdownFactors(candidate.factors));
      }
    }
    const {mast} = ledger;
    if (!mode) blocks.push("## Woodland pig feed", `### ${md(mast.product?.name ?? "Oak acorns")} (FL\\_002)`,
      bullets([["Whole acorn mast potential", mastYield(mast)], ...mastEntries(ledger)]),
      mastNote, `[Pedunculate oak field study](${mastSource})`, markdownFactors(mast.factors));
    return blocks.filter(Boolean).join("\n\n") + "\n";
  }

  function downloadMarkdown(ledger, world, cell, population) {
    const method = Array.from(document.querySelectorAll("#ledgerMethod p"), entry => entry.textContent.trim());
    const file = new Blob([markdown(ledger, world, cell, method, population, dietCount)], {type: "text/markdown;charset=utf-8"});
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    const modeSuffix = ledger.mode ? `-${ledger.mode.id.replaceAll("_", "-")}` : "";
    link.download = `production-ledger-seed-${world.seed}-cell-${cell.x_index}-${cell.y_index}${modeSuffix}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  let catalogueRequest;

  function loadCatalogue() {
    catalogueRequest ??= fetch("../backend/data/species_catalog.json", {cache: "no-cache"}).then(async response => {
      if (!response.ok) throw Error(`Could not load the species catalogue (HTTP ${response.status}).`);
      const catalogue = await response.json();
      if (!Array.isArray(catalogue.species)) throw Error("The species catalogue is missing its records.");
      return catalogue;
    }).catch(error => {
      catalogueRequest = undefined;
      throw error;
    });
    return catalogueRequest;
  }
  let requestId = 0;
  let irrigationTile;
  let seedControlsTile;
  const seedsByTile = new Map();

  function seedControls(species, tile, unavailable, rerender) {
    const crops = species.filter(record => record.products?.some(product => product.production_system_ids?.length
      && product.uses.some(use => use.kind === "human_food")));
    const name = record => record.Name_English ?? record.Name_Common;
    const holder = document.getElementById("ledgerSeedChoices");
    if (tile !== seedControlsTile) {
      const labels = crops.map(record => {
        const input = document.createElement("input");
        input.type = "checkbox";
        input.checked = !unavailable.has(record.Species_ID);
        input.onchange = () => {
          if (input.checked) unavailable.delete(record.Species_ID);
          else unavailable.add(record.Species_ID);
          rerender();
        };
        const label = document.createElement("label");
        label.append(input, name(record));
        return label;
      });
      holder.replaceChildren(...labels);
      seedControlsTile = tile;
    }
    const excluded = crops.filter(record => unavailable.has(record.Species_ID)).map(name);
    document.getElementById("ledgerSeedAccess").hidden = !crops.length;
    document.getElementById("ledgerSeedSummary").textContent = excluded.length
      ? `Assumed seed access · ${excluded.length} unavailable` : "Assumed seed access · all available";
    return excluded.length ? `Unavailable on this tile: ${excluded.join(", ")}` : "All linked crops assumed available";
  }

  function bindDailyControls(population) {
    const source = document.getElementById("ledgerDietSource");
    if (!source) return;
    const count = document.getElementById("ledgerDietCount");
    const results = document.getElementById("ledgerDailyResults");
    const update = () => { results.innerHTML = dailyMarkup(population[dietSource], dietCount); };
    source.onchange = () => {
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

  async function render(world, cell, selectedMode) {
    const id = ++requestId;
    const label = document.getElementById("ledgerCellLabel");
    const status = document.getElementById("ledgerStatus");
    const results = document.getElementById("ledgerResults");
    const download = document.getElementById("ledgerDownload");
    const select = document.getElementById("ledgerMode");
    const irrigation = document.getElementById("ledgerIrrigableHa");
    const tile = cell ? `${world.seed}/${cell.x_index}/${cell.y_index}` : null;
    const modeId = selectedMode ?? (select.value || "baseline");
    const waterMode = modeId === "sluice_managed_fields" || modeId === "irrigated_rice_terrace";
    const waterKey = tile && waterMode ? `${tile}/${modeId}` : null;
    if (waterKey !== irrigationTile && waterKey !== null) irrigation.value = "";
    if (waterKey !== null) irrigationTile = waterKey;
    if (tile !== seedControlsTile) document.getElementById("ledgerSeedAccess").hidden = true;
    document.getElementById("ledgerMethod").hidden = modeId !== "baseline";
    document.getElementById("ledgerIrrigation").hidden = !waterMode;
    document.getElementById("ledgerWaterAreaLabel").textContent = modeId === "sluice_managed_fields"
      ? "Assumed sluice-controlled hectares" : "Assumed irrigable hectares";
    const rerender = () => render(world, cell);
    select.onchange = irrigation.onchange = rerender;
    download.disabled = true;
    download.onclick = null;
    results.replaceChildren();
    status.hidden = false;
    label.textContent = cell ? `Cell ${cell.x_index}, ${cell.y_index} · ${world.cell_width_km} × ${world.cell_height_km} km` : "Select a world cell to begin.";
    status.textContent = cell ? "Loading the species catalogue…" : "Choose a tile on the map to see its annual production ledger.";
    if (!cell) return;
    try {
      const catalogue = await loadCatalogue();
      if (id !== requestId) return;
      const modes = catalogue.production_modes ?? {baseline: "Rain-fed baseline"};
      select.replaceChildren(...Object.entries(modes).map(([id, label]) => new Option(label, id)));
      select.value = modeId;
      const species = [...catalogue.species, ...(catalogue.production_species ?? [])];
      if (!seedsByTile.has(tile)) seedsByTile.set(tile, new Set());
      const unavailableCropIds = seedsByTile.get(tile);
      const seedNote = seedControls(species, tile, unavailableCropIds, rerender);
      const foodCatalog = world.carrying_capacity_catalog;
      const ledger = root.ProductionLedger.build(cell, world.cell_width_km * world.cell_height_km * 100, foodCatalog,
        species, {modeId, modeLabel: modes[modeId], irrigableHa: irrigation.valueAsNumber, unavailableCropIds});
      let population;
      try {
        population = human.calculate(ledger, cell, foodCatalog, species, unavailableCropIds);
      } catch (error) {
        population = {worldPeople: cell.population_support_conservative_people,
          laborHoursPerPerson: root.SettlementSolver.LABOR_HOURS_PER_PERSON, error: error.message};
      }
      population.seedNote = seedNote;
      results.innerHTML = markup(ledger, population);
      bindDailyControls(population);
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
