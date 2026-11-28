"use strict";

const fs = require("node:fs");
const ledger = require("../frontend/production_ledger.js");
const population = require("../frontend/production_population.js");
const catalogue = require("./data/species_catalog.json");

try {
  const {cell, areaHa, world, catalog, options, reference, columns} = JSON.parse(fs.readFileSync(0, "utf8"));
  if (reference) {
    const evaluate = population.prepareCatalogueReference(areaHa, catalog, reference);
    if (columns) {
      const fields = Object.entries(columns);
      const tiles = Array.from({length: columns.surface_class_code.length}, (_, i) => {
        const {population: result} = evaluate(Object.fromEntries(fields.map(([key, values]) => [key, values[i]])));
        const diet = result.grounded;
        const flags = result.constraints.reduce((mask, name) => mask | (1 << reference.constraints.indexOf(name)), 0);
        return [diet.population, flags, diet.storedKg, diet.activeLabor, result.fishKg,
          Math.max(diet.population, Math.min(...Object.values(diet.nutrientCeilings)))];
      });
      process.stdout.write(JSON.stringify(tiles));
    } else {
      process.stdout.write(JSON.stringify(evaluate(cell, true)));
    }
    return;
  }
  const modes = catalogue.production_mode_registry;
  if (!Object.hasOwn(modes.modes, options.modeId) || modes.modes[options.modeId].rule === "grazing_dairy") {
    throw Error("Unknown production scenario.");
  }
  ledger.configureModes(modes);
  const records = [...catalogue.species, ...(catalogue.production_species ?? [])];
  options.unavailableCropIds = new Set(options.unavailableCropIds);
  if (options.modeId === "irrigated_rice_terrace") {
    options.riceSources = ledger.riceWaterSources(world, cell.y_index * world.grid_width + cell.x_index);
  }
  process.stdout.write(JSON.stringify(population.evaluateScenario(cell, areaHa, catalog, records, options)));
} catch (error) {
  process.stderr.write(error.message);
  process.exitCode = 1;
}
