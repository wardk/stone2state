"use strict";

(function (root) {
  let modes = {};
  const bands = [
    {limit: 100, label: "Up to 100", alpha: 120},
    {limit: 500, label: "100–500", alpha: 165},
    {limit: 2000, label: "500–2,000", alpha: 205},
    {limit: Infinity, label: "Over 2,000", alpha: 250},
  ];
  const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
  const cache = new WeakMap();
  let requestId = 0;
  let active = null;

  async function populate() {
    const select = document.getElementById("productionOverlay");
    try {
      const catalogue = await root.ProductionLedgerView.loadCatalogue();
      modes = Object.fromEntries(Object.entries(catalogue.production_mode_registry.modes)
        .filter(([, definition]) => definition.overlay)
        .map(([id, definition]) => [id, {...definition.overlay, label: definition.name,
          anchor: definition.documentation_anchor, managedWater: Boolean(definition.water_area_label)}]));
      select.replaceChildren(new Option("Off", ""), ...Object.entries(modes).flatMap(([id, mode]) => mode.managedWater
        ? [new Option(`${mode.label} · conservative`, `${id}:conservative`), new Option(`${mode.label} · upper`, `${id}:upper`)]
        : [new Option(mode.label, id)]));
      select.disabled = false;
    } catch (error) {
      const status = document.getElementById("productionOverlayStatus");
      status.hidden = false;
      status.textContent = error.message;
    }
  }

  function makeRaster(world, areas, rgb) {
    const raster = document.createElement("canvas");
    raster.width = world.grid_width;
    raster.height = world.grid_height;
    const context = raster.getContext("2d");
    const image = context.createImageData(raster.width, raster.height);
    let count = 0;
    areas.forEach((hectares, index) => {
      if (hectares <= 0) return;
      const band = bands.find(({limit}) => hectares <= limit);
      image.data.set([...rgb, band.alpha], index * 4);
      count++;
    });
    context.putImageData(image, 0, 0);
    return {count, raster};
  }

  async function activate(world, selection, refresh, selectedIndex) {
    const id = ++requestId;
    const legend = document.getElementById("productionOverlayLegend");
    const status = document.getElementById("productionOverlayStatus");
    const [modeId, waterCase] = selection.split(":");
    const mode = modes[modeId];
    const label = mode && waterCase ? `${mode.label} · ${waterCase} estimate` : mode?.label;
    active = null;
    status.hidden = !mode;
    legend.hidden = true;
    refresh();
    if (!mode || !world) return;
    status.textContent = "Screening the world’s farmable hectares…";
    try {
      const catalogue = await root.ProductionLedgerView.loadCatalogue();
      // Give the status text a chance to paint before the first full-map pass.
      await new Promise(resolve => setTimeout(resolve, 0));
      if (id !== requestId) return;
      if (!cache.has(world)) cache.set(world, new Map());
      const overlays = cache.get(world);
      if (!overlays.has(selection)) {
        const records = [...catalogue.species, ...(catalogue.production_species ?? [])];
        const areas = root.ProductionLedger.screenMode(world, records, modeId, waterCase);
        overlays.set(selection, {modeId, mode, waterCase, label, areas, ...makeRaster(world, areas, mode.rgb)});
      }
      active = overlays.get(selection);
      status.hidden = true;
      legend.hidden = false;
      document.getElementById("productionOverlayTitle").textContent = `${label} · potential hectares per tile`;
      document.getElementById("productionOverlayNote").textContent = `${mode.note} Seed access assumed. ${number.format(active.count)} highlighted tiles.`;
      document.getElementById("productionOverlayGuide").href = `../docs/production_modes.md#${mode.anchor}`;
      const key = document.getElementById("productionOverlayBands");
      key.replaceChildren(...bands.map(({label, alpha}) => {
        const item = document.createElement("span");
        const swatch = document.createElement("i");
        swatch.style.backgroundColor = `rgba(${mode.rgb.join(",")}, ${alpha / 255})`;
        item.append(swatch, label);
        return item;
      }));
      updateSelection(selectedIndex());
      refresh();
    } catch (error) {
      if (id === requestId) status.textContent = error.message;
    }
  }

  function describe(index) {
    if (!active || index == null) return "";
    const area = active.areas[index];
    return `${area > 0 && area < 0.01 ? "<0.01" : number.format(area)} ha · ${active.label}`;
  }

  function updateSelection(index) {
    document.getElementById("productionOverlayCell").textContent = describe(index) || "Select a tile to inspect its potential.";
    document.getElementById("openOverlayLedger").disabled = !active || index == null;
  }

  function draw(context, transform, firstLeft, seamCells) {
    if (!active) return;
    const {raster} = active;
    if (active.seam !== seamCells) {
      active.shifted ??= document.createElement("canvas");
      const shifted = active.shifted;
      shifted.width = raster.width;
      shifted.height = raster.height;
      const shiftedContext = shifted.getContext("2d");
      const cut = raster.width - seamCells;
      if (cut) shiftedContext.drawImage(raster, seamCells, 0, cut, raster.height, 0, 0, cut, raster.height);
      if (seamCells) shiftedContext.drawImage(raster, 0, 0, seamCells, raster.height, cut, 0, seamCells, raster.height);
      active.seam = seamCells;
    }
    context.save();
    context.imageSmoothingEnabled = false;
    for (let copy = -1; copy <= 2; copy++) {
      context.drawImage(active.shifted, firstLeft + copy * transform.drawW, transform.top, transform.drawW, transform.drawH);
    }
    context.restore();
  }

  root.ProductionMapOverlay = {populate, activate, draw, describe, updateSelection,
    get modeId() { return active?.modeId; }, get waterCase() { return active?.waterCase; }};
})(window);
