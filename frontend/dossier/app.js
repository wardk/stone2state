"use strict";

const $ = (id) => document.getElementById(id);
const images = {
  giant: {src: "../../creative_input/ChatGPT-afbeelding 31 okt 2026, 12_29_04.png", title: "Dracotheuthis giganticus · Plate XXV", alt: "Antique anatomical plate of the airborne giant, showing feeding membranes and a cutaway of its body."},
  raptor: {src: "../../creative_input/ChatGPT-afbeelding 31 okt 2026, 12_29_36.png", title: "Dracotheuthis aeroraptor · Plate XXIV", alt: "Anatomical engraving of the Aeroraptor, showing its raptorial tentacles and internal organs."},
  falcon: {src: "../../creative_input/Mistvalk - Nebulastur protector.png", title: "Nebulastur protector · Plate XXVI", alt: "Mistvalk perched on a giant's keratin shell, with a small nesting study."},
  arx: {src: "../../creative_input/Arx Mineralis_ De Reuzentorenkolonie.png", title: "Arx Mineralis · Tab. XXXVII", alt: "Antique cutaway of a Lithothermes tower colony, with ventilation shafts, brood and queen chambers, workers, galleries and a thermal fissure."},
};
const profiles = {
  giant: {kicker: "THE DRIFTING GIANT", name: "Dracotheuthis giganticus", description: "A passive aerial filter-feeder and a moving refuge for other creatures. Its algal symbiont binds its life to moist air and mist-rich landscapes.", facts: [["Landscape", "Moist coastlands, wet lowlands, and wooded mountain belts"], ["Companions", "Mistfalcons, shell beetles, and the algal symbiont"], ["Legacy", "Algal pulp, shed keratin, and occasional strandings"]], action: "Find the giants' country"},
  raptor: {kicker: "THE AERIAL HUNTER", name: "Dracotheuthis aeroraptor", description: "An intelligent, social predator of warm uplands and rugged country. Its pods pass hunting traditions from one generation to the next.", facts: [["Landscape", "Warm plateaus, canyons, and rocky slopes"], ["Food", "Wild aerial herbivores and ground herds"], ["Relationship", "Healthy adult giants are usually left alone"]], action: "Find its territories"},
  falcon: {kicker: "THE MISTFALCON · MISTVALK", name: "Nebulastur protector", description: "A small, agile guardian with a home that never stays still. Colonies nest between the giant's shell plates, picking parasites and sounding the alarm when danger approaches.", facts: [["Home", "Sheltered keratin folds on living giants"], ["Food", "Parasites and small airborne organisms"], ["Service", "Skin cleaning, early warning, and coordinated mobbing"]], action: "Find its giant hosts"},
  arx: {kicker: "THE WHITE TOWERS · ARX MINERALIS", name: "Lithothermes titan", description: "The illustrated cutaway imagines a mineralised tower above ventilated brood chambers, galleries, and a thermal fissure. Selected hydrothermal sites in the generated world mark possible colonies, not observed towers.", facts: [["Setting", "A connected range of viable hydrothermal complexes"], ["Structure", "Mineralised tower with ventilation and underground chambers"], ["Legacy", "Abandoned aggregate, shed plates, and spent cocoon fibre"]], action: "Find possible colonies"},
};
let species = "raptor";
let world = null;
let mode = "giant";
let selected = null;
let places = [];
let cellLookup = null;
let selectedCell = null;
const canvas = $("world-map");
const context = canvas.getContext("2d");
const terrain = document.createElement("canvas");
const paint = terrain.getContext("2d");
const skyResources = {giant_pulp: "Pulp", shed_keratin: "Shed keratin", carcass_salvage: "Salvage"};
const geothermalResources = {abandoned_tower_aggregate: "Tower aggregate", shed_lithothermes_plates: "Shed plates", spent_cocoon_fibre: "Spent cocoon fibre"};
const resourceNames = {...skyResources, ...geothermalResources};
const modeInfo = {
  giant: {kind: "giganticus_region", field: "ecology_giganticus_presence", title: "THE GIANTS' COUNTRY", legend: "Plausible giant occurrence", color: [219, 194, 112]},
  raptor: {kind: "aeroraptor_territory", field: "ecology_aeroraptor_presence", title: "THE HUNTERS' HEIGHTS", legend: "Plausible Aeroraptor occurrence", color: [221, 146, 103]},
  lithothermes: {kind: "lithothermes_colony", field: "ecology_lithothermes_presence", title: "THE WHITE TOWERS", legend: "Possible selected colony sites", color: [220, 207, 135]},
  resources: {kind: "stranding_site", title: "GIFTS FROM THE SKY", color: [218, 197, 131]},
};

function setSpecies(key) {
  species = key;
  const profile = profiles[key];
  document.querySelectorAll("[data-species]").forEach((tab) => {
    tab.setAttribute("aria-selected", String(tab.dataset.species === key));
    tab.tabIndex = tab.dataset.species === key ? 0 : -1;
  });
  $("creature-panel").setAttribute("aria-labelledby", `tab-${key}`);
  $("profile-image").src = images[key].src;
  $("profile-image").alt = images[key].alt;
  $("profile-plate").dataset.plate = key;
  $("profile-plate").setAttribute("aria-label", `Enlarge ${profile.name} illustration`);
  $("profile-kicker").textContent = profile.kicker;
  $("profile-name").textContent = profile.name;
  $("profile-description").textContent = profile.description;
  $("profile-facts").replaceChildren(...profile.facts.map(([label, value]) => {
    const row = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = label; dd.textContent = value; row.append(dt, dd); return row;
  }));
  $("profile-explore").textContent = `${profile.action} ↗`;
}
document.querySelectorAll("[data-species]").forEach((tab, index, tabs) => {
  tab.addEventListener("click", () => setSpecies(tab.dataset.species));
  tab.addEventListener("keydown", (event) => {
    let next = index;
    if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault(); setSpecies(tabs[next].dataset.species); tabs[next].focus();
  });
});
$("profile-explore").addEventListener("click", () => {
  setMode(species === "raptor" ? "raptor" : species === "arx" ? "lithothermes" : "giant");
  $("atlas").scrollIntoView({behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
});

document.querySelectorAll("[data-plate]").forEach((button) => button.addEventListener("click", () => {
  const image = images[button.dataset.plate];
  $("enlarged-plate").src = image.src; $("enlarged-plate").alt = image.alt;
  $("plate-caption").textContent = image.title; $("plate-dialog").showModal();
}));
$("close-plate").addEventListener("click", () => $("plate-dialog").close());
$("plate-dialog").addEventListener("click", (event) => {if (event.target === $("plate-dialog")) $("plate-dialog").close();});

function resourceId() {return $("resource-select").value;}
function activeField() {return mode === "resources" ? `resource_potential_${resourceId()}` : modeInfo[mode].field;}
function kindLabel(feature) {
  return {giganticus_region: "Giant habitat region", aeroraptor_territory: "Aerial hunting territory", stranding_site: "Potential stranding ground", lithothermes_colony: "Possible geothermal colony"}[feature.kind];
}
function placeName(feature) {
  const label = {giganticus_region: "Giant country", aeroraptor_territory: "Hunter's heights", stranding_site: "Stranding ground", lithothermes_colony: "White tower site"}[feature.kind];
  return feature.place_name ? `${label} · ${feature.place_name}` : `${label} · ${feature.x_index + 1}, ${feature.y_index + 1}`;
}
function setMode(next) {
  mode = next;
  document.querySelectorAll("[data-mode]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.mode === next)));
  $("resource-control").hidden = next !== "resources";
  $("map-title").textContent = modeInfo[next].title;
  $("legend-text").textContent = next === "resources" ? `${resourceNames[resourceId()]} collection opportunity` : modeInfo[next].legend;
  const color = modeInfo[next].color;
  document.querySelector(".legend-swatch").style.background = `rgb(${color.join(",")})`;
  document.querySelector(".gradient-key").style.background = `linear-gradient(90deg,#435a42,rgb(${color.join(",")}))`;
  if (!world) return;
  const kind = next === "resources" ? (resourceId() in geothermalResources ? "lithothermes_colony" : resourceId() === "carcass_salvage" ? "stranding_site" : "giganticus_region") : modeInfo[next].kind;
  places = world.features.filter((feature) => feature.kind === kind).sort((a, b) => b.strength - a.strength || a.id.localeCompare(b.id));
  cellLookup = new Int32Array(world.grid_width * world.grid_height).fill(-1);
  places.forEach((feature, i) => feature.cell_indices.forEach((cell) => {cellLookup[cell] = i;}));
  $("place-select").replaceChildren();
  places.forEach((feature, i) => {const option = document.createElement("option"); option.value = feature.id; option.textContent = `${i + 1}. ${placeName(feature)}`; $("place-select").append(option);});
  $("place-select").disabled = !places.length;
  $("next-place").disabled = places.length < 2;
  if (!places.length) {
    const option = document.createElement("option"); option.textContent = "No matching places in this world"; $("place-select").append(option);
  }
  showPlace(places[0] || null);
}
document.querySelectorAll("[data-mode]").forEach((button) => button.addEventListener("click", () => setMode(button.dataset.mode)));
$("resource-select").addEventListener("change", () => setMode("resources"));
$("place-select").addEventListener("change", () => showPlace(places.find((place) => place.id === $("place-select").value)));
$("next-place").addEventListener("click", () => {
  const index = places.findIndex((place) => place.id === selected?.id);
  showPlace(places[(index + 1) % places.length]);
});

function addResources(values) {
  $("place-resources").replaceChildren();
  const names = mode === "lithothermes" || mode === "resources" && resourceId() in geothermalResources ? geothermalResources : skyResources;
  for (const [key, label] of Object.entries(names)) {
    const value = values[key] || 0, line = document.createElement("div"), name = document.createElement("span"), meter = document.createElement("meter");
    line.className = "resource-line"; name.textContent = label;
    meter.min = 0; meter.max = 1; meter.value = value;
    meter.setAttribute("aria-label", `${label}: ${value < .05 ? "little" : value < .33 ? "low" : value < .66 ? "moderate" : "strong"} relative opportunity`);
    meter.title = meter.getAttribute("aria-label"); line.append(name, meter); $("place-resources").append(line);
  }
}
function showPlace(feature) {
  selected = feature; selectedCell = null;
  if (!feature) {
    $("place-kind").textContent = "An unoccupied page in the atlas";
    $("place-title").textContent = "No established region";
    $("place-story").textContent = "This world has no features that meet the current criteria for this subject. Faint shading can still show limited opportunity. Try another subject to continue exploring.";
    $("place-why").textContent = "Suitable terrain is not guaranteed in every generated world.";
    $("place-scale").textContent = ""; $("place-resources").replaceChildren();
    drawMap(); return;
  }
  $("place-select").value = feature.id;
  $("place-kind").textContent = kindLabel(feature);
  $("place-title").textContent = feature.place_name || (feature.kind === "aeroraptor_territory" ? "The hunters' heights" : feature.kind === "stranding_site" ? "Where giants may fall" : feature.kind === "lithothermes_colony" ? "A possible white tower" : "A country of giants");
  $("place-story").textContent = {
    giganticus_region: "Here the landscape offers a plausible refuge for drifting giants and their living communities. Mistfalcons travel with their hosts; fallen pulp and shed plates offer gathering opportunities on the ground.",
    aeroraptor_territory: "Warm, rocky country offers a plausible home for the aerial hunter. In the dossier, pods learn local hunting traditions. Exposed livestock and disturbed nesting grounds can bring people into conflict with them.",
    stranding_site: "A giant weakened in flight might come to rest against this coast or slope. A stranding could offer oils, hide, and shell material, but this marker identifies a possible location, rather than an existing carcass.",
    lithothermes_colony: "A named hydrothermal complex within a connected land range has been selected as a possible Lithothermes colony. The Arx Mineralis plate illustrates the authored tower design; this map does not survey a built tower or its materials.",
  }[feature.kind];
  $("place-why").textContent = feature.explanation;
  addResources(feature.resources);
  $("place-scale").textContent = feature.kind === "stranding_site" || feature.kind === "lithothermes_colony" ? `Possible local site within a ${Math.round(world.width_km / world.grid_width)} × ${Math.round(world.height_km / world.grid_height)} km world cell; exact structure unresolved.` : `${Math.round(feature.area_km2).toLocaleString()} km² of connected habitat · ${feature.cell_indices.length.toLocaleString()} world cells. Resource bars describe the marked location.`;
  drawMap();
}

function drawMap() {
  if (!world) return;
  const w = world.grid_width, h = world.grid_height, cols = world.cell_columns;
  terrain.width = w; terrain.height = h;
  const pixels = paint.createImageData(w, h), overlay = cols[activeField()], color = modeInfo[mode].color;
  const selectedCells = new Set(selected?.cell_indices || []);
  for (let i = 0; i < w * h; i++) {
    const x = i % w, y = Math.floor(i / w), surface = cols.surface_class_code[i];
    let rgb;
    if (surface === 0) rgb = [34, 65, 62];
    else if (surface === 1) rgb = [59, 94, 87];
    else {
      const tree = cols.tree_cover_fraction[i], height = Math.min(1, Math.max(0, (cols.elevation_m[i] - world.sea_level_m) / 3500));
      const shade = Math.max(-15, Math.min(15, (cols.elevation_m[y * w + (x + 1) % w] - cols.elevation_m[y * w + (x + w - 1) % w]) / 80));
      rgb = [136 - tree * 48 + height * 40 + shade, 147 - tree * 35 + height * 10 + shade, 107 - tree * 22 + height * 28 + shade];
    }
    const strength = Math.min(.82, overlay[i] * .9);
    rgb = rgb.map((channel, c) => channel * (1 - strength) + color[c] * strength);
    if (selectedCells.has(i)) {
      const boundary = !selectedCells.has(y * w + (x + w - 1) % w) || !selectedCells.has(y * w + (x + 1) % w) || !selectedCells.has(i - w) || !selectedCells.has(i + w);
      if (boundary) rgb = [245, 234, 185];
    }
    pixels.data.set([...rgb.map(Math.round), 255], i * 4);
  }
  paint.putImageData(pixels, 0, 0);
  canvas.height = Math.round(canvas.width * world.height_km / world.width_km);
  canvas.style.aspectRatio = `${world.width_km} / ${world.height_km}`;
  context.imageSmoothingEnabled = true;
  context.drawImage(terrain, 0, 0, canvas.width, canvas.height);
  const sx = canvas.width / w, sy = canvas.height / h;
  if (mode === "lithothermes" || mode === "resources" && (resourceId() === "carcass_salvage" || resourceId() in geothermalResources)) {
    context.strokeStyle = "#eddba2"; context.lineWidth = 1.5;
    for (const feature of places) {
      const x = (feature.x_index + .5) * sx, y = (feature.y_index + .5) * sy;
      context.beginPath(); context.moveTo(x, y - 4); context.lineTo(x + 4, y); context.lineTo(x, y + 4); context.lineTo(x - 4, y); context.closePath(); context.stroke();
    }
  }
  const point = selected || selectedCell;
  if (point) {
    const x = (point.x_index + .5) * sx, y = (point.y_index + .5) * sy;
    context.lineWidth = 1.5; context.strokeStyle = "#fff5d6"; context.fillStyle = "#203a33";
    context.beginPath(); context.arc(x, y, 8, 0, Math.PI * 2); context.fill(); context.stroke();
    context.fillStyle = "#fff5d6"; context.beginPath(); context.arc(x, y, 2, 0, Math.PI * 2); context.fill();
  }
}
canvas.addEventListener("click", (event) => {
  if (!world) return;
  const rect = canvas.getBoundingClientRect(), x = Math.min(world.grid_width - 1, Math.max(0, Math.floor((event.clientX - rect.left) / rect.width * world.grid_width))), y = Math.min(world.grid_height - 1, Math.max(0, Math.floor((event.clientY - rect.top) / rect.height * world.grid_height)));
  const index = y * world.grid_width + x;
  let placeIndex = cellLookup[index];
  // Sparse site markers have a visible hit area, rather than a one-cell target.
  if (placeIndex < 0 && (mode === "lithothermes" || mode === "resources" && (resourceId() === "carcass_salvage" || resourceId() in geothermalResources))) {
    let closest = 12;
    places.forEach((place, i) => {
      const dx = Math.abs(x - place.x_index), wrappedX = Math.min(dx, world.grid_width - dx);
      const distance = Math.hypot(wrappedX / world.grid_width * rect.width, (y - place.y_index) / world.grid_height * rect.height);
      if (distance < closest) {closest = distance; placeIndex = i;}
    });
  }
  if (placeIndex >= 0) {showPlace(places[placeIndex]); return;}
  selected = null; selectedCell = {x_index: x, y_index: y}; $("place-select").selectedIndex = -1;
  $("place-kind").textContent = "A glimpse of the landscape";
  $("place-title").textContent = world.cell_columns.surface_class_code[index] === 0 ? "The open sea" : "Beyond the marked regions";
  $("place-story").textContent = "This location is outside the highlighted features for this subject. Select a place from the list to visit an established region or potential site.";
  $("place-why").textContent = "The absence of a marked feature does not establish the absence of every animal.";
  addResources(Object.fromEntries(Object.keys(resourceNames).map((key) => [key, world.cell_columns[`resource_potential_${key}`][index]])));
  $("place-scale").textContent = `World cell ${x + 1}, ${y + 1}`; drawMap();
});

async function loadWorld() {
  $("atlas-error").hidden = true;
  $("world-label").textContent = "Opening the atlas…";
  try {
    const response = await fetch("../../output/dracotheuthis.json", {cache: "no-cache"});
    if (!response.ok) throw new Error("missing export");
    const data = await response.json();
    const count = data.grid_width * data.grid_height;
    const fields = ["surface_class_code", "elevation_m", "tree_cover_fraction", "ecology_giganticus_presence", "ecology_aeroraptor_presence", "ecology_lithothermes_presence", ...Object.keys(resourceNames).map((key) => `resource_potential_${key}`)];
    if (data.schema_version !== "1.0.0" || !Array.isArray(data.features) || !Number.isSafeInteger(count) || count < 1 || !fields.every((key) => data.cell_columns?.[key]?.length === count)) throw new Error("incompatible export");
    world = data;
    $("world-label").textContent = `WORLD ${world.seed} · ${world.width_km.toLocaleString()} × ${world.height_km.toLocaleString()} km`;
    setMode(mode);
  } catch {
    $("atlas-error").hidden = false;
    $("world-label").textContent = "Illustrated dossier · atlas unavailable";
    $("error-detail").textContent = location.protocol === "file:" ? "Open this page through the project launcher so it can load the generated map. The creature profiles and illustrations remain available here." : "Generate the world with the updated project launcher, then choose Try again. This will create the field atlas alongside the world export.";
  }
}
$("retry-data").addEventListener("click", loadWorld);
loadWorld();
